"""
Multi-Vendor Order Splitting Engine, Coupon Engine, Commission Calculation,
Order Status Service (with History Timeline), and Return & Refund Service.
"""
from collections import OrderedDict
from decimal import Decimal, ROUND_HALF_UP
import secrets
import uuid
from django.db import IntegrityError, transaction
from django.db.models import F
from django.urls import reverse
from django.utils import timezone
from apps.cart.models import Cart, CartItem
from apps.catalog.models import InventoryTransaction, Product, ProductVariant
from apps.catalog.services import InventoryService
from apps.core.models import Notification, PlatformSetting
from apps.core.services import NotificationService
from apps.orders.models import (
    Coupon,
    CouponUsage,
    Order,
    OrderItem,
    OrderStatusHistory,
    ReturnRequest,
    SellerOrder,
)


class CheckoutError(Exception):
    """Raised when checkout validation or atomic stock deduction fails."""


class CouponError(Exception):
    """Raised when a promotional coupon code fails validation."""


class OrderStatusError(Exception):
    """Raised when an invalid or unauthorized order status transition is attempted."""


class ReturnError(Exception):
    """Raised when a return or refund operation violates business or ownership rules."""


class CommissionService:
    """Calculates platform commission and seller net payout using Decimal arithmetic."""

    @staticmethod
    def calculate_commission(
        subtotal: Decimal, commission_percent: Decimal | None = None
    ) -> dict[str, Decimal]:
        if commission_percent is None:
            commission_percent = PlatformSetting.get_solo().commission_percent

        rate = Decimal(commission_percent).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        commission_amount = (
            (Decimal(subtotal) * rate) / Decimal("100.00")
        ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        seller_net_amount = (Decimal(subtotal) - commission_amount).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        return {
            "commission_rate": rate,
            "commission_amount": commission_amount,
            "seller_net_amount": seller_net_amount,
        }


class CouponService:
    """Server-side coupon validation and per-seller discount allocation."""

    @classmethod
    def validate_and_calculate_discount(
        cls,
        code: str,
        customer,
        seller_groups: list[dict],
        parent_subtotal: Decimal,
    ) -> dict:
        cleaned_code = (code or "").strip().upper()
        if not cleaned_code:
            raise CouponError("Please enter a coupon code.")

        coupon = Coupon.objects.select_related("seller").filter(code=cleaned_code).first()
        if not coupon:
            raise CouponError(f"Coupon '{cleaned_code}' does not exist.")
        if not coupon.is_active:
            raise CouponError(f"Coupon '{cleaned_code}' is currently inactive.")

        now = timezone.now()
        if coupon.valid_from and now < coupon.valid_from:
            raise CouponError(f"Coupon '{cleaned_code}' is not active yet.")
        if coupon.valid_until and now > coupon.valid_until:
            raise CouponError(f"Coupon '{cleaned_code}' has expired.")
        if coupon.usage_limit is not None and coupon.times_used >= coupon.usage_limit:
            raise CouponError(f"Coupon '{cleaned_code}' has reached its maximum redemption limit.")

        if customer and getattr(customer, "is_authenticated", False):
            user_uses = CouponUsage.objects.filter(coupon=coupon, customer=customer).count()
            if user_uses >= coupon.per_user_limit:
                raise CouponError(
                    f"You have already used coupon '{cleaned_code}' the maximum number of times."
                )
            if coupon.first_order_only:
                has_prior = (
                    Order.objects.filter(customer=customer)
                    .exclude(order_status=Order.OrderStatus.CANCELLED)
                    .exists()
                )
                if has_prior:
                    raise CouponError(
                        f"Coupon '{cleaned_code}' is valid only on your first order."
                    )

        # Determine eligible base amount (either one seller's group or full cart)
        seller_discounts: dict[int, Decimal] = {
            g["seller"].id: Decimal("0.00") for g in seller_groups
        }

        if coupon.seller_id:
            matching_groups = [g for g in seller_groups if g["seller"].id == coupon.seller_id]
            if not matching_groups:
                raise CouponError(
                    f"Coupon '{cleaned_code}' applies only to products from '{coupon.seller.store_name}'."
                )
            eligible_subtotal = matching_groups[0]["subtotal"]
            if eligible_subtotal < coupon.min_order_amount:
                raise CouponError(
                    f"Minimum spend of ₹{coupon.min_order_amount} on '{coupon.seller.store_name}' "
                    f"items is required for coupon '{cleaned_code}'."
                )
            discount = cls._compute_raw_discount(coupon, eligible_subtotal)
            seller_discounts[coupon.seller_id] = discount
        else:
            if parent_subtotal < coupon.min_order_amount:
                raise CouponError(
                    f"Minimum order subtotal of ₹{coupon.min_order_amount} is required for coupon '{cleaned_code}'."
                )
            discount = cls._compute_raw_discount(coupon, parent_subtotal)

            # Allocate platform-wide discount proportionally across seller groups
            if parent_subtotal > Decimal("0.00") and discount > Decimal("0.00"):
                allocated = Decimal("0.00")
                for idx, g in enumerate(seller_groups):
                    if idx == len(seller_groups) - 1:
                        share = (discount - allocated).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                    else:
                        ratio = g["subtotal"] / parent_subtotal
                        share = (discount * ratio).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                        allocated += share
                    seller_discounts[g["seller"].id] = min(share, g["subtotal"])

        total_discount = sum(seller_discounts.values(), Decimal("0.00")).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        return {
            "coupon": coupon,
            "discount_total": total_discount,
            "seller_discounts": seller_discounts,
        }

    @staticmethod
    def _compute_raw_discount(coupon: Coupon, eligible_subtotal: Decimal) -> Decimal:
        if eligible_subtotal <= Decimal("0.00"):
            return Decimal("0.00")
        if coupon.discount_type == Coupon.DiscountType.PERCENTAGE:
            raw = (
                (eligible_subtotal * coupon.discount_value) / Decimal("100.00")
            ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        else:
            raw = coupon.discount_value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        if coupon.max_discount_amount is not None:
            raw = min(raw, coupon.max_discount_amount)
        return min(raw, eligible_subtotal).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class CheckoutService:
    """
    Core Multi-Vendor Order Splitting Engine.
    Transforms a customer's mixed-seller cart into 1 Parent Order and N SellerOrders atomically.
    """

    @staticmethod
    def _generate_order_number() -> str:
        date_part = timezone.now().strftime("%Y%m%d")
        rand_part = secrets.token_hex(3).upper()
        return f"MC-{date_part}-{rand_part}"

    @staticmethod
    def _generate_seller_order_number(parent_order_number: str, index: int) -> str:
        suffix = secrets.token_hex(2).upper()
        return f"{parent_order_number}-S{index}-{suffix}"

    @classmethod
    def execute_checkout(
        cls,
        customer,
        address_data: dict,
        payment_method: str = Order.PaymentMethod.COD,
        idempotency_key: str | None = None,
        coupon_code: str | None = None,
    ) -> Order:
        """
        Execute a complete, atomic multi-vendor checkout.
        Rolls back completely if any product/variant is inactive, unapproved, or out of stock.
        """
        if not customer or not customer.is_authenticated:
            raise CheckoutError("Customer authentication is required to complete checkout.")

        required_fields = [
            "full_name",
            "email",
            "phone",
            "address_line1",
            "city",
            "state",
            "postal_code",
        ]
        for field_name in required_fields:
            if not str(address_data.get(field_name, "")).strip():
                raise CheckoutError(f"Shipping field '{field_name}' is required.")

        idem_key = (idempotency_key or "").strip() or uuid.uuid4().hex

        existing_order = Order.objects.filter(
            customer=customer, idempotency_key=idem_key
        ).first()
        if existing_order:
            return existing_order

        if Order.objects.filter(idempotency_key=idem_key).exists():
            raise CheckoutError("Duplicate checkout token detected. Please refresh checkout.")

        try:
            with transaction.atomic():
                existing_in_tx = Order.objects.filter(
                    customer=customer, idempotency_key=idem_key
                ).first()
                if existing_in_tx:
                    return existing_in_tx

                cart = Cart.objects.filter(customer=customer).first()
                if not cart:
                    raise CheckoutError("Your shopping cart is empty.")

                cart_items = list(
                    CartItem.objects.filter(cart=cart).order_by("product_id", "variant_id", "id")
                )
                if not cart_items:
                    raise CheckoutError("Your shopping cart is empty.")

                # Lock relevant Product and ProductVariant rows in deterministic ascending ID order
                product_ids = sorted({ci.product_id for ci in cart_items})
                variant_ids = sorted({ci.variant_id for ci in cart_items if ci.variant_id})

                locked_products = {
                    p.id: p
                    for p in Product.objects.select_for_update()
                    .select_related("seller", "category")
                    .filter(id__in=product_ids)
                    .order_by("id")
                }
                locked_variants = {
                    v.id: v
                    for v in ProductVariant.objects.select_for_update()
                    .filter(id__in=variant_ids)
                    .order_by("id")
                }

                platform_setting = PlatformSetting.get_solo()
                default_shipping = platform_setting.default_shipping_fee
                free_threshold = platform_setting.free_shipping_threshold
                tax_percent = platform_setting.tax_percent

                # Validate stock/seller/active status and group by seller_id
                seller_groups: OrderedDict[int, dict] = OrderedDict()

                for ci in cart_items:
                    product = locked_products.get(ci.product_id)
                    variant = locked_variants.get(ci.variant_id) if ci.variant_id else None

                    if not product:
                        raise CheckoutError("A product in your cart no longer exists.")
                    if ci.quantity <= 0:
                        raise CheckoutError(f"Invalid quantity for '{product.name}'.")
                    if not product.is_active or not product.is_approved_by_admin:
                        raise CheckoutError(
                            f"Product '{product.name}' is no longer active and cannot be purchased."
                        )
                    if not product.seller.is_approved:
                        raise CheckoutError(
                            f"Seller '{product.seller.store_name}' is not currently approved."
                        )
                    if not product.category.is_active:
                        raise CheckoutError(
                            f"Category '{product.category.name}' is currently inactive."
                        )

                    if variant is not None:
                        if not variant.is_active or variant.product_id != product.id:
                            raise CheckoutError(
                                f"Selected variant '{variant.name}' for '{product.name}' is unavailable."
                            )
                        if variant.stock < ci.quantity:
                            raise CheckoutError(
                                f"Insufficient stock for '{product.name} ({variant.name})'. "
                                f"Requested {ci.quantity}, only {variant.stock} available."
                            )
                        unit_price = variant.effective_price
                        sku_snap = variant.sku
                        variant_snap = variant.name
                    else:
                        if product.stock < ci.quantity:
                            raise CheckoutError(
                                f"Insufficient stock for '{product.name}'. "
                                f"Requested {ci.quantity}, but only {product.stock} available."
                            )
                        unit_price = product.price
                        sku_snap = product.sku
                        variant_snap = ""

                    line_total = (unit_price * Decimal(ci.quantity)).quantize(
                        Decimal("0.01"), rounding=ROUND_HALF_UP
                    )
                    seller = product.seller

                    if seller.id not in seller_groups:
                        seller_groups[seller.id] = {
                            "seller": seller,
                            "lines": [],
                            "subtotal": Decimal("0.00"),
                            "discount_amount": Decimal("0.00"),
                            "shipping_total": Decimal("0.00"),
                            "tax_amount": Decimal("0.00"),
                        }

                    group = seller_groups[seller.id]
                    group["lines"].append(
                        {
                            "product": product,
                            "variant": variant,
                            "product_name_snapshot": product.name,
                            "variant_name_snapshot": variant_snap,
                            "product_sku_snapshot": sku_snap,
                            "unit_price": unit_price,
                            "quantity": ci.quantity,
                            "line_total": line_total,
                        }
                    )
                    group["subtotal"] = (group["subtotal"] + line_total).quantize(
                        Decimal("0.01"), rounding=ROUND_HALF_UP
                    )

                parent_subtotal = sum(
                    (g["subtotal"] for g in seller_groups.values()), Decimal("0.00")
                ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

                # Server-side Coupon Validation & Per-Seller Discount Allocation
                applied_coupon = None
                discount_total = Decimal("0.00")
                if coupon_code and str(coupon_code).strip():
                    try:
                        coupon_res = CouponService.validate_and_calculate_discount(
                            code=coupon_code,
                            customer=customer,
                            seller_groups=list(seller_groups.values()),
                            parent_subtotal=parent_subtotal,
                        )
                        applied_coupon = coupon_res["coupon"]
                        discount_total = coupon_res["discount_total"]
                        for sid, disc in coupon_res["seller_discounts"].items():
                            if sid in seller_groups:
                                seller_groups[sid]["discount_amount"] = disc
                    except CouponError as exc:
                        raise CheckoutError(str(exc)) from exc

                # Calculate seller shipping fees, optional configured tax, and parent totals
                parent_shipping = Decimal("0.00")
                parent_tax = Decimal("0.00")

                for group in seller_groups.values():
                    if default_shipping > Decimal("0.00") and group["subtotal"] < free_threshold:
                        group["shipping_total"] = default_shipping
                    else:
                        group["shipping_total"] = Decimal("0.00")

                    taxable_base = max(
                        Decimal("0.00"),
                        group["subtotal"] - group["discount_amount"],
                    )
                    if tax_percent > Decimal("0.00"):
                        group["tax_amount"] = (
                            (taxable_base * tax_percent) / Decimal("100.00")
                        ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                    else:
                        group["tax_amount"] = Decimal("0.00")

                    parent_shipping = (parent_shipping + group["shipping_total"]).quantize(
                        Decimal("0.01"), rounding=ROUND_HALF_UP
                    )
                    parent_tax = (parent_tax + group["tax_amount"]).quantize(
                        Decimal("0.01"), rounding=ROUND_HALF_UP
                    )

                grand_total = (
                    parent_subtotal + parent_shipping + parent_tax - discount_total
                ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

                if payment_method == Order.PaymentMethod.DEMO_ONLINE:
                    initial_payment_status = Order.PaymentStatus.SUCCESS
                    initial_order_status = Order.OrderStatus.PLACED
                elif payment_method == Order.PaymentMethod.RAZORPAY:
                    initial_payment_status = Order.PaymentStatus.PENDING
                    initial_order_status = Order.OrderStatus.PENDING_PAYMENT
                else:
                    payment_method = Order.PaymentMethod.COD
                    initial_payment_status = Order.PaymentStatus.PENDING
                    initial_order_status = Order.OrderStatus.PLACED

                order_number = cls._generate_order_number()
                while Order.objects.filter(order_number=order_number).exists():
                    order_number = cls._generate_order_number()

                parent_order = Order.objects.create(
                    customer=customer,
                    order_number=order_number,
                    idempotency_key=idem_key,
                    subtotal=parent_subtotal,
                    shipping_total=parent_shipping,
                    discount_total=discount_total,
                    tax_total=parent_tax,
                    grand_total=grand_total,
                    coupon=applied_coupon,
                    coupon_code_snapshot=applied_coupon.code if applied_coupon else "",
                    payment_method=payment_method,
                    payment_status=initial_payment_status,
                    order_status=initial_order_status,
                    shipping_full_name=address_data["full_name"].strip(),
                    shipping_email=address_data["email"].strip(),
                    shipping_phone=address_data["phone"].strip(),
                    shipping_address_line1=address_data["address_line1"].strip(),
                    shipping_address_line2=address_data.get("address_line2", "").strip(),
                    shipping_city=address_data["city"].strip(),
                    shipping_state=address_data["state"].strip(),
                    shipping_postal_code=address_data["postal_code"].strip(),
                    shipping_country=address_data.get("country", "India").strip() or "India",
                    order_notes=address_data.get("order_notes", "").strip(),
                )

                # Record CouponUsage if applied
                if applied_coupon is not None and discount_total > Decimal("0.00"):
                    CouponUsage.objects.create(
                        coupon=applied_coupon,
                        customer=customer,
                        order=parent_order,
                        discount_applied=discount_total,
                    )
                    Coupon.objects.filter(pk=applied_coupon.pk).update(
                        times_used=F("times_used") + 1
                    )

                # Create SellerOrders, OrderItems, StatusHistory, LedgerEntries, and deduct stock
                from apps.payments.models import SellerLedgerEntry

                for idx, group in enumerate(seller_groups.values(), start=1):
                    seller_obj = group["seller"]
                    net_merchandise = max(
                        Decimal("0.00"),
                        group["subtotal"] - group["discount_amount"],
                    )
                    comm = CommissionService.calculate_commission(
                        net_merchandise, seller_obj.effective_commission_rate
                    )
                    seller_order_number = cls._generate_seller_order_number(order_number, idx)

                    seller_order = SellerOrder.objects.create(
                        order=parent_order,
                        seller=seller_obj,
                        seller_order_number=seller_order_number,
                        subtotal=group["subtotal"],
                        discount_amount=group["discount_amount"],
                        shipping_total=group["shipping_total"],
                        tax_amount=group["tax_amount"],
                        commission_rate=comm["commission_rate"],
                        commission_amount=comm["commission_amount"],
                        seller_net_amount=comm["seller_net_amount"],
                        status=SellerOrder.Status.NEW,
                    )

                    OrderStatusHistory.objects.create(
                        seller_order=seller_order,
                        previous_status="",
                        new_status=SellerOrder.Status.NEW,
                        actor=customer,
                        note="Sub-order created during multi-vendor checkout.",
                    )

                    SellerLedgerEntry.objects.create(
                        seller=seller_obj,
                        seller_order=seller_order,
                        entry_type=SellerLedgerEntry.EntryType.SALE_CREDIT,
                        balance_status=SellerLedgerEntry.BalanceStatus.PENDING,
                        gross_amount=group["subtotal"],
                        discount_amount=group["discount_amount"],
                        commission_amount=comm["commission_amount"],
                        net_amount=comm["seller_net_amount"],
                        description=f"Sale from sub-order {seller_order_number}",
                    )

                    for line in group["lines"]:
                        product = line["product"]
                        variant = line["variant"]
                        qty = line["quantity"]

                        if variant is not None:
                            updated_rows = ProductVariant.objects.filter(
                                pk=variant.pk,
                                is_active=True,
                                stock__gte=qty,
                            ).update(stock=F("stock") - qty)
                            if updated_rows != 1:
                                raise CheckoutError(
                                    f"Concurrent stock conflict or insufficient inventory for '{product.name} ({variant.name})'."
                                )
                            variant.refresh_from_db()
                            InventoryService.record_ledger_only(
                                product=product,
                                variant=variant,
                                quantity_change=-qty,
                                stock_after=variant.stock,
                                reason=InventoryTransaction.Reason.SALE,
                                actor=customer,
                                note=f"Sold in {seller_order_number}",
                                reference_order=seller_order_number,
                            )
                        else:
                            old_stock = product.stock
                            updated_rows = Product.objects.filter(
                                pk=product.pk,
                                is_active=True,
                                stock__gte=qty,
                            ).update(stock=F("stock") - qty)
                            if updated_rows != 1:
                                raise CheckoutError(
                                    f"Concurrent stock conflict or insufficient inventory for '{product.name}'."
                                )
                            product.refresh_from_db()
                            InventoryService.record_ledger_only(
                                product=product,
                                quantity_change=-qty,
                                stock_after=product.stock,
                                reason=InventoryTransaction.Reason.SALE,
                                actor=customer,
                                note=f"Sold in {seller_order_number}",
                                reference_order=seller_order_number,
                            )
                            NotificationService.notify_restock(product, old_stock, product.stock)

                        OrderItem.objects.create(
                            seller_order=seller_order,
                            product=product,
                            variant=variant,
                            product_name_snapshot=line["product_name_snapshot"],
                            variant_name_snapshot=line["variant_name_snapshot"],
                            product_sku_snapshot=line["product_sku_snapshot"],
                            unit_price=line["unit_price"],
                            quantity=qty,
                            line_total=line["line_total"],
                        )

                    try:
                        from apps.shipping.models import Shipment

                        Shipment.objects.create(
                            seller_order=seller_order,
                            status=Shipment.Status.NOT_SHIPPED,
                        )
                    except Exception:
                        pass

                    # Notify Seller about new incoming sub-order
                    NotificationService.notify(
                        recipient=seller_obj.user,
                        category=Notification.Category.ORDER,
                        title=f"New Sub-Order: {seller_order_number}",
                        message=(
                            f"Received new order worth ₹{group['subtotal']:.2f} "
                            f"from {parent_order.shipping_full_name}."
                        ),
                        target_url=reverse(
                            "orders:seller_order_detail", args=[seller_order_number]
                        ),
                    )

                try:
                    from apps.payments.services import PaymentService

                    PaymentService.create_payment_for_order(parent_order)
                except Exception:
                    pass

                # Notify Customer of Order Placement
                NotificationService.notify(
                    recipient=customer,
                    category=Notification.Category.ORDER,
                    title=f"Order Placed: {order_number}",
                    message=(
                        f"Your multi-vendor order ({order_number}) for ₹{grand_total:.2f} "
                        f"was split into {len(seller_groups)} seller sub-order(s)."
                    ),
                    target_url=reverse("orders:customer_order_detail", args=[order_number]),
                )

                cart.items.all().delete()
                return parent_order

        except IntegrityError as exc:
            existing = Order.objects.filter(
                customer=customer, idempotency_key=idem_key
            ).first()
            if existing:
                return existing
            raise CheckoutError("Could not complete checkout due to a concurrent request.") from exc


class OrderStatusService:
    """
    Manages valid status transitions for SellerOrders, records immutable OrderStatusHistory,
    enforces single-restock guarantees, updates Shipment tracking & SellerLedgerEntry balances,
    and aggregates parent Order status.
    """

    ALLOWED_SELLER_TRANSITIONS = {
        SellerOrder.Status.NEW: {
            SellerOrder.Status.ACCEPTED,
            SellerOrder.Status.REJECTED,
        },
        SellerOrder.Status.ACCEPTED: {
            SellerOrder.Status.PROCESSING,
            SellerOrder.Status.PACKED,
            SellerOrder.Status.CANCELLED,
        },
        SellerOrder.Status.PROCESSING: {
            SellerOrder.Status.PACKED,
            SellerOrder.Status.SHIPPED,
            SellerOrder.Status.CANCELLED,
        },
        SellerOrder.Status.PACKED: {
            SellerOrder.Status.SHIPPED,
            SellerOrder.Status.CANCELLED,
        },
        SellerOrder.Status.SHIPPED: {
            SellerOrder.Status.OUT_FOR_DELIVERY,
            SellerOrder.Status.DELIVERED,
        },
        SellerOrder.Status.OUT_FOR_DELIVERY: {
            SellerOrder.Status.DELIVERED,
        },
        SellerOrder.Status.DELIVERED: {
            SellerOrder.Status.COMPLETED,
        },
        SellerOrder.Status.COMPLETED: set(),
        SellerOrder.Status.REJECTED: set(),
        SellerOrder.Status.CANCELLED: set(),
    }

    @classmethod
    @transaction.atomic
    def cancel_seller_order_by_customer(
        cls, customer, seller_order_id: int, reason: str = ""
    ) -> SellerOrder:
        """
        Allow a customer to cancel their own SellerOrder ONLY while status is NEW or ACCEPTED.
        Restores inventory once, records status history & ledger reversal, and updates parent status.
        """
        try:
            seller_order = (
                SellerOrder.objects.select_for_update()
                .select_related("order", "seller", "seller__user")
                .get(pk=seller_order_id, order__customer=customer)
            )
        except SellerOrder.DoesNotExist as exc:
            raise OrderStatusError("Sub-order not found or does not belong to you.") from exc

        if not seller_order.is_customer_cancellable:
            raise OrderStatusError(
                f"Order '{seller_order.seller_order_number}' is currently "
                f"'{seller_order.get_status_display()}' and can no longer be cancelled."
            )

        prev_status = seller_order.status
        cancel_note = reason.strip() or "Cancelled by customer."
        seller_order.status = SellerOrder.Status.CANCELLED
        seller_order.cancellation_reason = cancel_note
        seller_order.cancelled_at = timezone.now()
        seller_order.save(
            update_fields=["status", "cancellation_reason", "cancelled_at", "updated_at"]
        )

        OrderStatusHistory.objects.create(
            seller_order=seller_order,
            previous_status=prev_status,
            new_status=SellerOrder.Status.CANCELLED,
            actor=customer,
            note=cancel_note[:255],
        )

        restocked = cls._restore_stock_once(seller_order, actor=customer)
        if restocked:
            cls._record_cancellation_ledger_reversal(seller_order, cancel_note)

        cls.recalculate_parent_order_status(seller_order.order)

        NotificationService.notify(
            recipient=seller_order.seller.user,
            category=Notification.Category.ORDER,
            title=f"Sub-Order Cancelled: {seller_order.seller_order_number}",
            message=f"Customer cancelled sub-order {seller_order.seller_order_number}. Reason: {cancel_note}",
            target_url=reverse(
                "orders:seller_order_detail", args=[seller_order.seller_order_number]
            ),
        )
        return seller_order

    @classmethod
    @transaction.atomic
    def update_status_by_seller(
        cls,
        seller_profile,
        seller_order_id: int,
        new_status: str,
        reason: str = "",
        carrier_name: str = "",
        tracking_number: str = "",
        tracking_url: str = "",
        estimated_delivery_date=None,
    ) -> SellerOrder:
        """
        Allow a seller to transition ONLY their own SellerOrder along valid workflow edges.
        Records OrderStatusHistory, updates Shipment, settles ledger earnings on delivery,
        and restores inventory once on rejection/cancellation.
        """
        try:
            seller_order = (
                SellerOrder.objects.select_for_update()
                .select_related("order", "order__customer", "seller", "seller__user")
                .get(pk=seller_order_id, seller=seller_profile)
            )
        except SellerOrder.DoesNotExist as exc:
            raise OrderStatusError("Seller order not found in your fulfillment queue.") from exc

        allowed_next = cls.ALLOWED_SELLER_TRANSITIONS.get(seller_order.status, set())
        if new_status not in allowed_next:
            raise OrderStatusError(
                f"Invalid status transition from '{seller_order.status}' to '{new_status}'."
            )

        if new_status == SellerOrder.Status.SHIPPED and not tracking_number.strip():
            existing_tracking = ""
            if hasattr(seller_order, "shipment"):
                existing_tracking = seller_order.shipment.tracking_number
            if not existing_tracking:
                raise OrderStatusError(
                    "A tracking number is required when marking an order as SHIPPED."
                )

        prev_status = seller_order.status
        seller_order.status = new_status
        note_text = reason.strip()

        if new_status in {SellerOrder.Status.REJECTED, SellerOrder.Status.CANCELLED}:
            seller_order.cancellation_reason = (
                note_text or f"Marked as {new_status} by seller."
            )
            seller_order.cancelled_at = timezone.now()

        seller_order.save()

        OrderStatusHistory.objects.create(
            seller_order=seller_order,
            previous_status=prev_status,
            new_status=new_status,
            actor=seller_profile.user,
            note=note_text[:255] or f"Updated by {seller_profile.store_name}",
        )

        if new_status in {SellerOrder.Status.REJECTED, SellerOrder.Status.CANCELLED}:
            restocked = cls._restore_stock_once(seller_order, actor=seller_profile.user)
            if restocked:
                cls._record_cancellation_ledger_reversal(
                    seller_order, seller_order.cancellation_reason
                )

        if new_status in {SellerOrder.Status.DELIVERED, SellerOrder.Status.COMPLETED}:
            from apps.payments.models import SellerLedgerEntry

            SellerLedgerEntry.objects.filter(
                seller_order=seller_order,
                entry_type=SellerLedgerEntry.EntryType.SALE_CREDIT,
                balance_status=SellerLedgerEntry.BalanceStatus.PENDING,
            ).update(balance_status=SellerLedgerEntry.BalanceStatus.AVAILABLE)

        # Sync Shipment model
        try:
            from apps.shipping.models import Shipment

            shipment, _ = Shipment.objects.get_or_create(seller_order=seller_order)
            if carrier_name.strip():
                shipment.carrier_name = carrier_name.strip()
            if tracking_number.strip():
                shipment.tracking_number = tracking_number.strip()
            if tracking_url.strip():
                shipment.tracking_url = tracking_url.strip()
            if estimated_delivery_date:
                shipment.estimated_delivery_date = estimated_delivery_date

            if new_status == SellerOrder.Status.SHIPPED:
                shipment.status = Shipment.Status.SHIPPED
                shipment.shipped_at = shipment.shipped_at or timezone.now()
            elif new_status == SellerOrder.Status.OUT_FOR_DELIVERY:
                shipment.status = Shipment.Status.OUT_FOR_DELIVERY
                shipment.shipped_at = shipment.shipped_at or timezone.now()
            elif new_status in {SellerOrder.Status.DELIVERED, SellerOrder.Status.COMPLETED}:
                shipment.status = Shipment.Status.DELIVERED
                shipment.shipped_at = shipment.shipped_at or timezone.now()
                shipment.delivered_at = shipment.delivered_at or timezone.now()
            shipment.save()
        except Exception:
            pass

        cls.recalculate_parent_order_status(seller_order.order)

        # Notify customer of fulfillment update
        NotificationService.notify(
            recipient=seller_order.order.customer,
            category=Notification.Category.SHIPMENT
            if new_status in {SellerOrder.Status.SHIPPED, SellerOrder.Status.OUT_FOR_DELIVERY}
            else Notification.Category.ORDER,
            title=f"{seller_order.seller.store_name}: {seller_order.get_status_display()}",
            message=(
                f"Sub-order {seller_order.seller_order_number} (Order {seller_order.order.order_number}) "
                f"is now '{seller_order.get_status_display()}'."
            ),
            target_url=reverse(
                "orders:customer_order_detail", args=[seller_order.order.order_number]
            ),
        )
        return seller_order

    @staticmethod
    def _record_cancellation_ledger_reversal(seller_order: SellerOrder, reason: str):
        from apps.payments.models import SellerLedgerEntry

        SellerLedgerEntry.objects.create(
            seller=seller_order.seller,
            seller_order=seller_order,
            entry_type=SellerLedgerEntry.EntryType.REFUND_DEBIT,
            balance_status=SellerLedgerEntry.BalanceStatus.PENDING,
            gross_amount=-seller_order.subtotal,
            discount_amount=-seller_order.discount_amount,
            commission_amount=-seller_order.commission_amount,
            net_amount=-seller_order.seller_net_amount,
            description=f"Cancellation reversal for {seller_order.seller_order_number}: {reason[:120]}",
        )

    @classmethod
    def _restore_stock_once(cls, seller_order: SellerOrder, actor=None) -> bool:
        """
        Restore product/variant inventory for a cancelled/rejected SellerOrder AT MOST ONCE.
        Protected by `is_restocked` flag inside `transaction.atomic()`.
        """
        locked_so = SellerOrder.objects.select_for_update().get(pk=seller_order.pk)
        if locked_so.is_restocked:
            return False

        for item in locked_so.items.select_related("product", "variant").all():
            if item.variant_id:
                ProductVariant.objects.filter(pk=item.variant_id).update(
                    stock=F("stock") + item.quantity
                )
                item.variant.refresh_from_db()
                InventoryService.record_ledger_only(
                    product=item.product,
                    variant=item.variant,
                    quantity_change=item.quantity,
                    stock_after=item.variant.stock,
                    reason=InventoryTransaction.Reason.CANCELLATION_RESTOCK,
                    actor=actor,
                    note=f"Restocked from {locked_so.seller_order_number}",
                    reference_order=locked_so.seller_order_number,
                )
            elif item.product_id:
                Product.objects.filter(pk=item.product_id).update(
                    stock=F("stock") + item.quantity
                )
                item.product.refresh_from_db()
                InventoryService.record_ledger_only(
                    product=item.product,
                    quantity_change=item.quantity,
                    stock_after=item.product.stock,
                    reason=InventoryTransaction.Reason.CANCELLATION_RESTOCK,
                    actor=actor,
                    note=f"Restocked from {locked_so.seller_order_number}",
                    reference_order=locked_so.seller_order_number,
                )

        locked_so.is_restocked = True
        locked_so.save(update_fields=["is_restocked", "updated_at"])
        seller_order.is_restocked = True
        return True

    @classmethod
    def recalculate_parent_order_status(cls, order: Order) -> str:
        """
        Derive parent Order.order_status from its child SellerOrders:
        - All CANCELLED or REJECTED -> CANCELLED
        - All DELIVERED or COMPLETED -> COMPLETED
        - Some shipped/delivered/processing/packed and others pending -> PARTIALLY_FULFILLED
        - Otherwise -> PLACED
        """
        child_statuses = list(
            order.seller_orders.values_list("status", flat=True)
        )
        if not child_statuses:
            return order.order_status

        inactive_set = {SellerOrder.Status.CANCELLED, SellerOrder.Status.REJECTED}
        fulfilled_set = {SellerOrder.Status.DELIVERED, SellerOrder.Status.COMPLETED}
        in_progress_set = {
            SellerOrder.Status.PROCESSING,
            SellerOrder.Status.PACKED,
            SellerOrder.Status.SHIPPED,
            SellerOrder.Status.OUT_FOR_DELIVERY,
            SellerOrder.Status.DELIVERED,
            SellerOrder.Status.COMPLETED,
        }

        if all(st in inactive_set for st in child_statuses):
            new_parent_status = Order.OrderStatus.CANCELLED
        elif all(st in fulfilled_set for st in child_statuses):
            new_parent_status = Order.OrderStatus.COMPLETED
        else:
            active_statuses = [st for st in child_statuses if st not in inactive_set]
            if active_statuses and all(st in fulfilled_set for st in active_statuses):
                new_parent_status = Order.OrderStatus.PARTIALLY_FULFILLED
            elif any(st in in_progress_set for st in child_statuses):
                new_parent_status = Order.OrderStatus.PARTIALLY_FULFILLED
            else:
                new_parent_status = Order.OrderStatus.PLACED

        if order.order_status != new_parent_status:
            order.order_status = new_parent_status
            order.save(update_fields=["order_status", "updated_at"])

        if (
            new_parent_status == Order.OrderStatus.COMPLETED
            and order.payment_method == Order.PaymentMethod.COD
            and order.payment_status != Order.PaymentStatus.SUCCESS
        ):
            order.payment_status = Order.PaymentStatus.SUCCESS
            order.save(update_fields=["payment_status", "updated_at"])
            try:
                from apps.payments.models import Payment

                Payment.objects.filter(order=order).update(status=Payment.Status.SUCCESS)
            except Exception:
                pass

        return order.order_status


class ReturnService:
    """Manages customer return requests, seller approvals, admin dispute resolution, and refunds."""

    @classmethod
    @transaction.atomic
    def create_return_request(
        cls,
        customer,
        order_item_id: int,
        quantity: int,
        reason: str,
        description: str,
        image=None,
    ) -> ReturnRequest:
        try:
            order_item = (
                OrderItem.objects.select_for_update()
                .select_related(
                    "seller_order",
                    "seller_order__order",
                    "seller_order__seller",
                    "seller_order__seller__user",
                    "seller_order__shipment",
                )
                .get(pk=order_item_id, seller_order__order__customer=customer)
            )
        except OrderItem.DoesNotExist as exc:
            raise ReturnError("Order item not found or does not belong to you.") from exc

        seller_order = order_item.seller_order
        if not seller_order.is_return_eligible:
            raise ReturnError(
                "Returns can only be requested after the sub-order has been delivered."
            )

        # Enforce configured return window
        window_days = PlatformSetting.get_solo().return_window_days
        delivered_at = None
        if hasattr(seller_order, "shipment") and seller_order.shipment.delivered_at:
            delivered_at = seller_order.shipment.delivered_at
        if delivered_at and (timezone.now() - delivered_at).days > window_days:
            raise ReturnError(
                f"Return window ({window_days} days after delivery) has expired for this item."
            )

        if quantity <= 0 or quantity > order_item.returnable_quantity:
            raise ReturnError(
                f"Invalid return quantity. You can return up to {order_item.returnable_quantity} unit(s)."
            )

        # Proportional refund calculation (respecting item share of any order discount)
        raw_item_refund = (order_item.unit_price * Decimal(quantity)).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        if seller_order.discount_amount > Decimal("0.00") and seller_order.subtotal > Decimal("0.00"):
            discount_ratio = seller_order.discount_amount / seller_order.subtotal
            proportional_discount = (raw_item_refund * discount_ratio).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            refund_amount = max(Decimal("0.00"), raw_item_refund - proportional_discount)
        else:
            refund_amount = raw_item_refund

        return_req = ReturnRequest.objects.create(
            seller_order=seller_order,
            order_item=order_item,
            customer=customer,
            quantity=quantity,
            reason=reason,
            description=description.strip(),
            image=image,
            status=ReturnRequest.Status.REQUESTED,
            refund_amount=refund_amount,
        )

        # Reserve returned_quantity immediately so duplicate parallel return requests cannot exceed quantity
        order_item.returned_quantity += quantity
        order_item.save(update_fields=["returned_quantity", "updated_at"])

        NotificationService.notify(
            recipient=seller_order.seller.user,
            category=Notification.Category.RETURN,
            title=f"Return Requested: {return_req.return_number}",
            message=(
                f"{customer.full_name} requested a return of {quantity} x "
                f"'{order_item.product_name_snapshot}' (Refund ₹{refund_amount:.2f})."
            ),
            target_url=reverse("orders:seller_return_list"),
        )
        return return_req

    @classmethod
    @transaction.atomic
    def cancel_return_by_customer(cls, customer, return_id: int) -> ReturnRequest:
        try:
            ret = ReturnRequest.objects.select_for_update().select_related("order_item").get(
                pk=return_id, customer=customer
            )
        except ReturnRequest.DoesNotExist as exc:
            raise ReturnError("Return request not found.") from exc

        if ret.status != ReturnRequest.Status.REQUESTED:
            raise ReturnError("Only pending return requests can be cancelled.")

        ret.status = ReturnRequest.Status.CANCELLED
        ret.save(update_fields=["status", "updated_at"])

        # Release reserved returned_quantity
        oi = ret.order_item
        oi.returned_quantity = max(0, oi.returned_quantity - ret.quantity)
        oi.save(update_fields=["returned_quantity", "updated_at"])
        return ret

    @classmethod
    @transaction.atomic
    def seller_respond_return(
        cls, seller_profile, return_id: int, action: str, note: str = ""
    ) -> ReturnRequest:
        try:
            ret = (
                ReturnRequest.objects.select_for_update()
                .select_related("seller_order", "order_item", "customer")
                .get(pk=return_id, seller_order__seller=seller_profile)
            )
        except ReturnRequest.DoesNotExist as exc:
            raise ReturnError("Return request not found in your store queue.") from exc

        action_lower = (action or "").strip().lower()
        if ret.status != ReturnRequest.Status.REQUESTED:
            raise ReturnError(f"Return '{ret.return_number}' is already '{ret.get_status_display()}'.")

        if action_lower == "approve":
            ret.status = ReturnRequest.Status.APPROVED
            ret.seller_response_note = note.strip() or "Approved by seller for return pickup."
            ret.save(update_fields=["status", "seller_response_note", "updated_at"])
        elif action_lower == "reject":
            ret.status = ReturnRequest.Status.REJECTED
            ret.seller_response_note = note.strip() or "Rejected by seller."
            ret.save(update_fields=["status", "seller_response_note", "updated_at"])
            # Release reserved quantity if rejected
            oi = ret.order_item
            oi.returned_quantity = max(0, oi.returned_quantity - ret.quantity)
            oi.save(update_fields=["returned_quantity", "updated_at"])
        else:
            raise ReturnError("Invalid return action.")

        NotificationService.notify(
            recipient=ret.customer,
            category=Notification.Category.RETURN,
            title=f"Return {ret.return_number}: {ret.get_status_display()}",
            message=f"Seller {seller_profile.store_name} marked return {ret.return_number} as {ret.get_status_display()}.",
            target_url=reverse("orders:customer_return_list"),
        )
        return ret

    @classmethod
    @transaction.atomic
    def process_return_refund(
        cls,
        actor,
        return_id: int,
        restock: bool = True,
        note: str = "",
        is_admin_override: bool = False,
    ) -> ReturnRequest:
        """
        Mark a return received & refunded, restore inventory once if requested,
        create an explicit RefundRecord, and post an immutable SellerLedgerEntry debit.
        """
        from apps.payments.models import Payment, RefundRecord, SellerLedgerEntry

        try:
            qs = ReturnRequest.objects.select_for_update().select_related(
                "seller_order",
                "seller_order__order",
                "seller_order__seller",
                "order_item",
                "order_item__product",
                "order_item__variant",
                "customer",
            )
            if not is_admin_override:
                qs = qs.filter(seller_order__seller=actor.seller_profile)
            ret = qs.get(pk=return_id)
        except ReturnRequest.DoesNotExist as exc:
            raise ReturnError("Return request not found or unauthorized.") from exc

        if ret.status == ReturnRequest.Status.REFUNDED:
            return ret

        allowed_for_refund = {
            ReturnRequest.Status.APPROVED,
            ReturnRequest.Status.RETURN_IN_TRANSIT,
            ReturnRequest.Status.RECEIVED,
            ReturnRequest.Status.REFUND_PENDING,
        }
        if is_admin_override:
            allowed_for_refund.update(
                {ReturnRequest.Status.REQUESTED, ReturnRequest.Status.REJECTED}
            )

        if ret.status not in allowed_for_refund:
            raise ReturnError(
                f"Cannot refund return '{ret.return_number}' from status '{ret.get_status_display()}'."
            )

        # If previously rejected by seller and overridden by admin, re-reserve returned_quantity
        if ret.status == ReturnRequest.Status.REJECTED:
            oi = ret.order_item
            oi.returned_quantity = min(oi.quantity, oi.returned_quantity + ret.quantity)
            oi.save(update_fields=["returned_quantity", "updated_at"])

        ret.status = ReturnRequest.Status.REFUNDED
        if is_admin_override:
            ret.admin_resolution_note = note.strip() or "Approved and refunded by administrator."

        # Restock inventory at most once
        if restock and not ret.is_restocked:
            oi = ret.order_item
            if oi.product_id:
                InventoryService.adjust_stock(
                    product=oi.product,
                    variant=oi.variant,
                    quantity_change=ret.quantity,
                    reason=InventoryTransaction.Reason.RETURN,
                    actor=actor,
                    note=f"Restocked from return {ret.return_number}",
                    reference_order=ret.seller_order.seller_order_number,
                )
            ret.is_restocked = True

        ret.save()

        seller_order = ret.seller_order
        parent_order = seller_order.order

        # Determine refund method label honestly (manual vs COD adjustment)
        if parent_order.payment_method == Order.PaymentMethod.COD and parent_order.payment_status != Order.PaymentStatus.SUCCESS:
            refund_method = RefundRecord.RefundMethod.COD_ADJUSTMENT
        else:
            refund_method = RefundRecord.RefundMethod.MANUAL_ADMIN

        RefundRecord.objects.get_or_create(
            return_request=ret,
            defaults={
                "order": parent_order,
                "seller_order": seller_order,
                "amount": ret.refund_amount,
                "refund_method": refund_method,
                "status": RefundRecord.Status.PROCESSED,
                "processed_by": actor,
                "notes": note.strip() or f"Refund for return {ret.return_number} ({ret.quantity} unit(s))",
            },
        )

        # Update SellerOrder.refunded_amount and post immutable ledger debit
        seller_order.refunded_amount = (
            seller_order.refunded_amount + ret.refund_amount
        ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        seller_order.save(update_fields=["refunded_amount", "updated_at"])

        # Proportional commission credit back to seller on refund
        comm_info = CommissionService.calculate_commission(
            ret.refund_amount, seller_order.commission_rate
        )
        SellerLedgerEntry.objects.create(
            seller=seller_order.seller,
            seller_order=seller_order,
            return_request=ret,
            entry_type=SellerLedgerEntry.EntryType.REFUND_DEBIT,
            balance_status=SellerLedgerEntry.BalanceStatus.AVAILABLE,
            gross_amount=-ret.refund_amount,
            commission_amount=-comm_info["commission_amount"],
            net_amount=-comm_info["seller_net_amount"],
            description=f"Refund debit for return {ret.return_number}",
        )

        # If full parent order has been refunded, reflect REFUNDED status
        total_order_refunded = sum(
            (so.refunded_amount for so in parent_order.seller_orders.all()), Decimal("0.00")
        )
        if total_order_refunded >= parent_order.grand_total and parent_order.payment_status == Order.PaymentStatus.SUCCESS:
            parent_order.payment_status = Order.PaymentStatus.REFUNDED
            parent_order.save(update_fields=["payment_status", "updated_at"])
            Payment.objects.filter(order=parent_order).update(status=Payment.Status.REFUNDED)

        NotificationService.notify(
            recipient=ret.customer,
            category=Notification.Category.RETURN,
            title=f"Refund Processed: {ret.return_number}",
            message=f"Your refund of ₹{ret.refund_amount:.2f} for return {ret.return_number} has been processed.",
            target_url=reverse("orders:customer_return_list"),
        )
        return ret
