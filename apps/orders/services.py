"""
Multi-Vendor Order Splitting Engine, Commission Calculation, and Order Status Service.

Key architectural guarantees:
1. `CheckoutService.execute_checkout` runs inside `transaction.atomic()`.
2. Locks relevant `Product` rows via `select_for_update()` in ascending ID order AND
   executes an atomic conditional update (`Product.objects.filter(pk=..., stock__gte=qty).update(stock=F('stock') - qty)`)
   so stock can never become negative in SQLite or PostgreSQL.
3. Re-reads all prices, stock, and seller approval statuses from the database; never trusts browser data.
4. Groups cart lines by `product.seller_id`, creating 1 Parent `Order` and 1 `SellerOrder` per distinct seller.
5. Enforces idempotency via `Order.idempotency_key` to prevent duplicate checkouts.
6. `OrderStatusService` enforces valid state transitions, single-restock guarantee (`is_restocked=True`),
   and automatic parent `Order.order_status` aggregation.
"""
from collections import OrderedDict
from decimal import Decimal, ROUND_HALF_UP
import secrets
import uuid
from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone
from apps.cart.models import Cart, CartItem
from apps.catalog.models import Product
from apps.core.models import PlatformSetting
from apps.orders.models import Order, OrderItem, SellerOrder


class CheckoutError(Exception):
    """Raised when checkout validation or atomic stock deduction fails."""


class OrderStatusError(Exception):
    """Raised when an invalid or unauthorized order status transition is attempted."""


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
    ) -> Order:
        """
        Execute a complete, atomic multi-vendor checkout.
        Rolls back completely if any product is inactive, unapproved, or out of stock.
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

        # Idempotency check: if an Order with this idempotency_key already exists for this customer, return it
        existing_order = Order.objects.filter(
            customer=customer, idempotency_key=idem_key
        ).first()
        if existing_order:
            return existing_order

        if Order.objects.filter(idempotency_key=idem_key).exists():
            raise CheckoutError("Duplicate checkout token detected. Please refresh checkout.")

        try:
            with transaction.atomic():
                # Re-check idempotency inside transaction boundary
                existing_in_tx = Order.objects.filter(
                    customer=customer, idempotency_key=idem_key
                ).first()
                if existing_in_tx:
                    return existing_in_tx

                cart = Cart.objects.filter(customer=customer).first()
                if not cart:
                    raise CheckoutError("Your shopping cart is empty.")

                cart_items = list(
                    CartItem.objects.filter(cart=cart).order_by("product_id", "id")
                )
                if not cart_items:
                    raise CheckoutError("Your shopping cart is empty.")

                # Step 3: Lock relevant Product rows in deterministic ascending ID order
                product_ids = [ci.product_id for ci in cart_items]
                locked_products = {
                    p.id: p
                    for p in Product.objects.select_for_update()
                    .select_related("seller", "category")
                    .filter(id__in=product_ids)
                    .order_by("id")
                }

                platform_setting = PlatformSetting.get_solo()
                commission_rate = platform_setting.commission_percent
                default_shipping = platform_setting.default_shipping_fee
                free_threshold = platform_setting.free_shipping_threshold

                # Step 4 & 5: Validate stock/seller/active status and group by seller_id
                seller_groups: OrderedDict[int, dict] = OrderedDict()

                for ci in cart_items:
                    product = locked_products.get(ci.product_id)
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
                    if product.stock < ci.quantity:
                        raise CheckoutError(
                            f"Insufficient stock for '{product.name}'. "
                            f"Requested {ci.quantity}, but only {product.stock} available."
                        )

                    unit_price = product.price
                    line_total = (unit_price * Decimal(ci.quantity)).quantize(
                        Decimal("0.01"), rounding=ROUND_HALF_UP
                    )
                    seller = product.seller

                    if seller.id not in seller_groups:
                        seller_groups[seller.id] = {
                            "seller": seller,
                            "lines": [],
                            "subtotal": Decimal("0.00"),
                            "shipping_total": Decimal("0.00"),
                        }

                    group = seller_groups[seller.id]
                    group["lines"].append(
                        {
                            "product": product,
                            "product_name_snapshot": product.name,
                            "product_sku_snapshot": product.sku,
                            "unit_price": unit_price,
                            "quantity": ci.quantity,
                            "line_total": line_total,
                        }
                    )
                    group["subtotal"] = (group["subtotal"] + line_total).quantize(
                        Decimal("0.01"), rounding=ROUND_HALF_UP
                    )

                # Step 7: Calculate seller shipping fees & parent order totals
                parent_subtotal = Decimal("0.00")
                parent_shipping = Decimal("0.00")

                for group in seller_groups.values():
                    if default_shipping > Decimal("0.00") and group["subtotal"] < free_threshold:
                        group["shipping_total"] = default_shipping
                    else:
                        group["shipping_total"] = Decimal("0.00")

                    parent_subtotal = (parent_subtotal + group["subtotal"]).quantize(
                        Decimal("0.01"), rounding=ROUND_HALF_UP
                    )
                    parent_shipping = (parent_shipping + group["shipping_total"]).quantize(
                        Decimal("0.01"), rounding=ROUND_HALF_UP
                    )

                discount_total = Decimal("0.00")
                grand_total = (
                    parent_subtotal + parent_shipping - discount_total
                ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

                # Determine initial order & payment states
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

                # Step 8: Create Parent Order with address and total snapshots
                parent_order = Order.objects.create(
                    customer=customer,
                    order_number=order_number,
                    idempotency_key=idem_key,
                    subtotal=parent_subtotal,
                    shipping_total=parent_shipping,
                    discount_total=discount_total,
                    grand_total=grand_total,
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

                # Step 9, 10, 11, 12: Create SellerOrders, OrderItems, and deduct stock atomically
                for idx, group in enumerate(seller_groups.values(), start=1):
                    comm = CommissionService.calculate_commission(
                        group["subtotal"], commission_rate
                    )
                    seller_order_number = cls._generate_seller_order_number(order_number, idx)

                    seller_order = SellerOrder.objects.create(
                        order=parent_order,
                        seller=group["seller"],
                        seller_order_number=seller_order_number,
                        subtotal=group["subtotal"],
                        shipping_total=group["shipping_total"],
                        commission_rate=comm["commission_rate"],
                        commission_amount=comm["commission_amount"],
                        seller_net_amount=comm["seller_net_amount"],
                        status=SellerOrder.Status.NEW,
                    )

                    for line in group["lines"]:
                        product = line["product"]
                        qty = line["quantity"]

                        # Atomic conditional stock decrement (safe on both SQLite and PostgreSQL)
                        updated_rows = Product.objects.filter(
                            pk=product.pk,
                            is_active=True,
                            stock__gte=qty,
                        ).update(stock=F("stock") - qty)

                        if updated_rows != 1:
                            raise CheckoutError(
                                f"Concurrent stock conflict or insufficient inventory for '{product.name}'."
                            )

                        OrderItem.objects.create(
                            seller_order=seller_order,
                            product=product,
                            product_name_snapshot=line["product_name_snapshot"],
                            product_sku_snapshot=line["product_sku_snapshot"],
                            unit_price=line["unit_price"],
                            quantity=qty,
                            line_total=line["line_total"],
                        )

                    # Create initial Shipment tracking record if shipping app is migrated
                    try:
                        from apps.shipping.models import Shipment

                        Shipment.objects.create(
                            seller_order=seller_order,
                            status=Shipment.Status.NOT_SHIPPED,
                        )
                    except Exception:
                        pass

                # Step 13: Create Payment record if payments app is migrated
                try:
                    from apps.payments.services import PaymentService

                    PaymentService.create_payment_for_order(parent_order)
                except Exception:
                    pass

                # Step 14: Clear customer's cart
                cart.items.all().delete()

                return parent_order

        except IntegrityError as exc:
            # Handle concurrent duplicate idempotency_key submission gracefully
            existing = Order.objects.filter(
                customer=customer, idempotency_key=idem_key
            ).first()
            if existing:
                return existing
            raise CheckoutError("Could not complete checkout due to a concurrent request.") from exc


class OrderStatusService:
    """
    Manages valid status transitions for SellerOrders, enforces single-restock guarantees,
    updates Shipment state, and aggregates parent Order status.
    """

    ALLOWED_SELLER_TRANSITIONS = {
        SellerOrder.Status.NEW: {
            SellerOrder.Status.ACCEPTED,
            SellerOrder.Status.REJECTED,
        },
        SellerOrder.Status.ACCEPTED: {
            SellerOrder.Status.PROCESSING,
            SellerOrder.Status.CANCELLED,
        },
        SellerOrder.Status.PROCESSING: {
            SellerOrder.Status.SHIPPED,
            SellerOrder.Status.CANCELLED,
        },
        SellerOrder.Status.SHIPPED: {
            SellerOrder.Status.DELIVERED,
        },
        SellerOrder.Status.DELIVERED: set(),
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
        Restores inventory exactly once and recalculates parent Order status.
        """
        try:
            seller_order = (
                SellerOrder.objects.select_for_update()
                .select_related("order", "seller")
                .get(pk=seller_order_id, order__customer=customer)
            )
        except SellerOrder.DoesNotExist as exc:
            raise OrderStatusError("Sub-order not found or does not belong to you.") from exc

        if not seller_order.is_customer_cancellable:
            raise OrderStatusError(
                f"Order '{seller_order.seller_order_number}' is currently "
                f"'{seller_order.get_status_display()}' and can no longer be cancelled."
            )

        seller_order.status = SellerOrder.Status.CANCELLED
        seller_order.cancellation_reason = reason.strip() or "Cancelled by customer."
        seller_order.cancelled_at = timezone.now()
        seller_order.save(
            update_fields=["status", "cancellation_reason", "cancelled_at", "updated_at"]
        )

        cls._restore_stock_once(seller_order)
        cls.recalculate_parent_order_status(seller_order.order)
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
    ) -> SellerOrder:
        """
        Allow a seller to transition ONLY their own SellerOrder along valid workflow edges.
        Restores inventory once on REJECTED/CANCELLED and updates Shipment tracking on SHIPPED/DELIVERED.
        """
        try:
            seller_order = (
                SellerOrder.objects.select_for_update()
                .select_related("order", "seller")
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
            # Allow existing shipment tracking number if already saved
            existing_tracking = ""
            if hasattr(seller_order, "shipment"):
                existing_tracking = seller_order.shipment.tracking_number
            if not existing_tracking:
                raise OrderStatusError(
                    "A tracking number is required when marking an order as SHIPPED."
                )

        seller_order.status = new_status
        if new_status in {SellerOrder.Status.REJECTED, SellerOrder.Status.CANCELLED}:
            seller_order.cancellation_reason = (
                reason.strip() or f"Marked as {new_status} by seller."
            )
            seller_order.cancelled_at = timezone.now()

        seller_order.save()

        if new_status in {SellerOrder.Status.REJECTED, SellerOrder.Status.CANCELLED}:
            cls._restore_stock_once(seller_order)

        # Sync Shipment model if available
        try:
            from apps.shipping.models import Shipment

            shipment, _ = Shipment.objects.get_or_create(seller_order=seller_order)
            if carrier_name.strip():
                shipment.carrier_name = carrier_name.strip()
            if tracking_number.strip():
                shipment.tracking_number = tracking_number.strip()

            if new_status == SellerOrder.Status.SHIPPED:
                shipment.status = Shipment.Status.SHIPPED
                shipment.shipped_at = shipment.shipped_at or timezone.now()
            elif new_status == SellerOrder.Status.DELIVERED:
                shipment.status = Shipment.Status.DELIVERED
                shipment.shipped_at = shipment.shipped_at or timezone.now()
                shipment.delivered_at = timezone.now()
            shipment.save()
        except Exception:
            pass

        cls.recalculate_parent_order_status(seller_order.order)
        return seller_order

    @classmethod
    def _restore_stock_once(cls, seller_order: SellerOrder) -> bool:
        """
        Restore product inventory for a cancelled/rejected SellerOrder AT MOST ONCE.
        Protected by `is_restocked` flag inside `transaction.atomic()`.
        """
        locked_so = SellerOrder.objects.select_for_update().get(pk=seller_order.pk)
        if locked_so.is_restocked:
            return False

        for item in locked_so.items.select_related("product").all():
            if item.product_id:
                Product.objects.filter(pk=item.product_id).update(
                    stock=F("stock") + item.quantity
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
        - All DELIVERED -> COMPLETED
        - Some DELIVERED/SHIPPED and others pending/cancelled -> PARTIALLY_FULFILLED
        - Otherwise -> PLACED
        """
        child_statuses = list(
            order.seller_orders.values_list("status", flat=True)
        )
        if not child_statuses:
            return order.order_status

        inactive_set = {SellerOrder.Status.CANCELLED, SellerOrder.Status.REJECTED}

        if all(st in inactive_set for st in child_statuses):
            new_parent_status = Order.OrderStatus.CANCELLED
        elif all(st == SellerOrder.Status.DELIVERED for st in child_statuses):
            new_parent_status = Order.OrderStatus.COMPLETED
        else:
            active_statuses = [st for st in child_statuses if st not in inactive_set]
            if active_statuses and all(
                st == SellerOrder.Status.DELIVERED for st in active_statuses
            ):
                # Some child orders were cancelled/rejected, and all remaining active ones are delivered
                new_parent_status = Order.OrderStatus.PARTIALLY_FULFILLED
            elif any(
                st in {SellerOrder.Status.SHIPPED, SellerOrder.Status.DELIVERED, SellerOrder.Status.PROCESSING}
                for st in child_statuses
            ):
                new_parent_status = Order.OrderStatus.PARTIALLY_FULFILLED
            else:
                new_parent_status = Order.OrderStatus.PLACED

        if order.order_status != new_parent_status:
            order.order_status = new_parent_status
            order.save(update_fields=["order_status", "updated_at"])

        # If all active child orders are delivered on a COD order, mark payment SUCCESS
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
