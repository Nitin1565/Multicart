"""
CartService — Business logic for MultiCart's mixed-vendor shopping cart.
Handles server-side stock validation (including variants), active/approved checks,
seller grouping, server-validated coupon application, and Decimal subtotal/grand-total calculations.
"""
from collections import OrderedDict
from decimal import Decimal, ROUND_HALF_UP
from django.db import transaction
from apps.cart.models import Cart, CartItem
from apps.catalog.models import Product, ProductVariant
from apps.core.models import PlatformSetting


class CartError(Exception):
    """Domain exception raised when a cart operation violates stock or availability rules."""


class CartService:
    """Service layer encapsulating all shopping cart operations and seller grouping."""

    @staticmethod
    def get_or_create_cart(user) -> Cart:
        cart, _ = Cart.objects.get_or_create(customer=user)
        return cart

    @classmethod
    @transaction.atomic
    def add_product(
        cls, user, product_id: int, quantity: int = 1, variant_id: int | None = None
    ) -> CartItem:
        """
        Add a product (or specific variant) to the customer's cart or increment existing CartItem.
        Validates positive quantity, product active state, seller approval, and available stock.
        """
        if quantity <= 0:
            raise CartError("Quantity must be at least 1.")

        try:
            product = Product.objects.select_related("seller", "category").get(pk=product_id)
        except Product.DoesNotExist as exc:
            raise CartError("The requested product does not exist.") from exc

        cls._validate_product_purchasable(product, check_base_stock=(variant_id is None))

        variant = None
        if variant_id is not None:
            variant = ProductVariant.objects.filter(
                pk=variant_id, product=product, is_active=True
            ).first()
            if not variant:
                raise CartError("Selected product variant is invalid or unavailable.")
            if variant.stock <= 0:
                raise CartError(f"Selected variant '{variant.name}' is out of stock.")

        cart = cls.get_or_create_cart(user)
        existing_item = CartItem.objects.filter(
            cart=cart, product=product, variant=variant
        ).first()
        target_quantity = (existing_item.quantity + quantity) if existing_item else quantity
        available = variant.stock if variant is not None else product.stock

        if target_quantity > available:
            label = f"{product.name} ({variant.name})" if variant else product.name
            raise CartError(
                f"Cannot add {quantity} unit(s) of '{label}'. "
                f"Only {available} unit(s) available in stock "
                f"(you already have {existing_item.quantity if existing_item else 0} in your cart)."
            )

        if existing_item:
            existing_item.quantity = target_quantity
            existing_item.save(update_fields=["quantity", "updated_at"])
            return existing_item

        return CartItem.objects.create(
            cart=cart,
            product=product,
            variant=variant,
            quantity=target_quantity,
        )

    @classmethod
    @transaction.atomic
    def update_item_quantity(cls, user, item_id: int, quantity: int):
        """
        Update quantity of a CartItem owned by `user`.
        If quantity <= 0, removes the item.
        """
        try:
            item = CartItem.objects.select_related(
                "cart", "product", "product__seller", "product__category", "variant"
            ).get(pk=item_id, cart__customer=user)
        except CartItem.DoesNotExist as exc:
            raise CartError("Cart item not found in your cart.") from exc

        if quantity <= 0:
            item.delete()
            return None

        cls._validate_product_purchasable(
            item.product, check_base_stock=(item.variant_id is None)
        )
        if item.variant_id and not item.variant.is_active:
            raise CartError(f"Variant '{item.variant.name}' is no longer active.")

        available = item.available_stock
        if quantity > available:
            raise CartError(
                f"Requested quantity ({quantity}) exceeds available stock ({available}) "
                f"for '{item.product.name}'."
            )

        item.quantity = quantity
        item.save(update_fields=["quantity", "updated_at"])
        return item

    @classmethod
    def remove_item(cls, user, item_id: int) -> str:
        """Remove a CartItem owned by `user` and return the product name."""
        try:
            item = CartItem.objects.select_related("product").get(
                pk=item_id, cart__customer=user
            )
        except CartItem.DoesNotExist as exc:
            raise CartError("Cart item not found in your cart.") from exc

        product_name = item.product.name
        item.delete()
        return product_name

    @classmethod
    def clear_cart(cls, user):
        """Remove all items from the user's cart."""
        CartItem.objects.filter(cart__customer=user).delete()

    @staticmethod
    def _validate_product_purchasable(product: Product, check_base_stock: bool = True):
        if not product.is_active or not product.is_approved_by_admin:
            raise CartError(f"'{product.name}' is currently inactive and cannot be purchased.")
        if not product.seller.is_approved:
            raise CartError(
                f"Seller '{product.seller.store_name}' is not currently approved for orders."
            )
        if not product.category.is_active:
            raise CartError(f"Category '{product.category.name}' is currently inactive.")
        if check_base_stock and product.stock <= 0:
            raise CartError(f"'{product.name}' is currently out of stock.")

    @classmethod
    def get_cart_summary(cls, user, coupon_code: str | None = None) -> dict:
        """
        Re-read live database prices, stock, and seller statuses for the user's cart.
        Groups items by distinct SellerProfile and computes seller subtotals,
        server-validated coupon discounts, optional tax, and grand total.
        """
        cart = cls.get_or_create_cart(user)
        items = list(
            cart.items.select_related(
                "product", "product__seller", "product__category", "variant"
            ).order_by("product__seller_id", "id")
        )

        platform_setting = PlatformSetting.get_solo()
        default_shipping = platform_setting.default_shipping_fee
        free_threshold = platform_setting.free_shipping_threshold
        tax_percent = platform_setting.tax_percent

        grouped: OrderedDict[int, dict] = OrderedDict()
        validation_errors: list[str] = []
        total_items = 0

        for item in items:
            product = item.product
            variant = item.variant
            seller = product.seller
            unit_price = item.unit_price
            line_total = (unit_price * Decimal(item.quantity)).quantize(Decimal("0.01"))
            available_stock = item.available_stock

            item_errors = []
            if not product.is_active or not product.is_approved_by_admin:
                item_errors.append(f"'{product.name}' is no longer active.")
            if variant and not variant.is_active:
                item_errors.append(f"Variant '{variant.name}' of '{product.name}' is inactive.")
            if not seller.is_approved:
                item_errors.append(f"Seller '{seller.store_name}' is no longer active.")
            if not product.category.is_active:
                item_errors.append(f"Category '{product.category.name}' is inactive.")
            if available_stock < item.quantity:
                item_errors.append(
                    f"'{product.name}' has only {available_stock} unit(s) left in stock "
                    f"(cart has {item.quantity})."
                )

            if item_errors:
                validation_errors.extend(item_errors)

            if seller.id not in grouped:
                grouped[seller.id] = {
                    "seller": seller,
                    "items": [],
                    "item_count": 0,
                    "subtotal": Decimal("0.00"),
                    "discount_amount": Decimal("0.00"),
                    "shipping_fee": Decimal("0.00"),
                    "tax_amount": Decimal("0.00"),
                    "group_total": Decimal("0.00"),
                }

            group = grouped[seller.id]
            group["items"].append(
                {
                    "cart_item": item,
                    "product": product,
                    "variant": variant,
                    "quantity": item.quantity,
                    "unit_price": unit_price,
                    "line_total": line_total,
                    "is_valid": len(item_errors) == 0,
                    "errors": item_errors,
                }
            )
            group["item_count"] += item.quantity
            group["subtotal"] = (group["subtotal"] + line_total).quantize(Decimal("0.01"))
            total_items += item.quantity

        subtotal = sum(
            (g["subtotal"] for g in grouped.values()), Decimal("0.00")
        ).quantize(Decimal("0.01"))

        applied_coupon = None
        coupon_error = ""
        discount_total = Decimal("0.00")

        if coupon_code and str(coupon_code).strip() and items:
            from apps.orders.services import CouponError, CouponService

            try:
                res = CouponService.validate_and_calculate_discount(
                    code=coupon_code,
                    customer=user,
                    seller_groups=list(grouped.values()),
                    parent_subtotal=subtotal,
                )
                applied_coupon = res["coupon"]
                discount_total = res["discount_total"]
                for sid, disc in res["seller_discounts"].items():
                    if sid in grouped:
                        grouped[sid]["discount_amount"] = disc
            except CouponError as exc:
                coupon_error = str(exc)

        shipping_total = Decimal("0.00")
        tax_total = Decimal("0.00")

        for group in grouped.values():
            if group["subtotal"] > Decimal("0.00"):
                if default_shipping > Decimal("0.00") and group["subtotal"] < free_threshold:
                    group["shipping_fee"] = default_shipping
                else:
                    group["shipping_fee"] = Decimal("0.00")

            taxable_base = max(Decimal("0.00"), group["subtotal"] - group["discount_amount"])
            if tax_percent > Decimal("0.00"):
                group["tax_amount"] = (
                    (taxable_base * tax_percent) / Decimal("100.00")
                ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

            group["group_total"] = (
                group["subtotal"]
                + group["shipping_fee"]
                + group["tax_amount"]
                - group["discount_amount"]
            ).quantize(Decimal("0.01"))

            shipping_total = (shipping_total + group["shipping_fee"]).quantize(Decimal("0.01"))
            tax_total = (tax_total + group["tax_amount"]).quantize(Decimal("0.01"))

        grand_total = (subtotal + shipping_total + tax_total - discount_total).quantize(
            Decimal("0.01")
        )

        return {
            "cart": cart,
            "items": items,
            "seller_groups": list(grouped.values()),
            "seller_count": len(grouped),
            "total_items": total_items,
            "subtotal": subtotal,
            "shipping_total": shipping_total,
            "tax_total": tax_total,
            "discount_total": discount_total,
            "applied_coupon": applied_coupon,
            "coupon_error": coupon_error,
            "grand_total": grand_total,
            "is_empty": len(items) == 0,
            "has_validation_errors": len(validation_errors) > 0,
            "validation_errors": validation_errors,
        }
