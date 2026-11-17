"""
CartService — Business logic for MultiCart's mixed-vendor shopping cart.
Handles server-side stock validation, active/approved checks, seller grouping,
and Decimal subtotal/grand-total calculations.
"""
from collections import OrderedDict
from decimal import Decimal
from django.db import transaction
from apps.cart.models import Cart, CartItem
from apps.catalog.models import Product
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
    def add_product(cls, user, product_id: int, quantity: int = 1) -> CartItem:
        """
        Add a product to the customer's cart or increment existing CartItem quantity.
        Validates positive quantity, product active state, seller approval, and available stock.
        """
        if quantity <= 0:
            raise CartError("Quantity must be at least 1.")

        try:
            product = Product.objects.select_related("seller", "category").get(pk=product_id)
        except Product.DoesNotExist as exc:
            raise CartError("The requested product does not exist.") from exc

        cls._validate_product_purchasable(product)

        cart = cls.get_or_create_cart(user)
        existing_item = CartItem.objects.filter(cart=cart, product=product).first()
        target_quantity = (existing_item.quantity + quantity) if existing_item else quantity

        if target_quantity > product.stock:
            raise CartError(
                f"Cannot add {quantity} unit(s) of '{product.name}'. "
                f"Only {product.stock} unit(s) available in stock "
                f"(you already have {existing_item.quantity if existing_item else 0} in your cart)."
            )

        if existing_item:
            existing_item.quantity = target_quantity
            existing_item.save(update_fields=["quantity", "updated_at"])
            return existing_item

        return CartItem.objects.create(
            cart=cart,
            product=product,
            quantity=target_quantity,
        )

    @classmethod
    @transaction.atomic
    def update_item_quantity(cls, user, item_id: int, quantity: int):
        """
        Update quantity of a CartItem owned by `user`.
        If quantity == 0, removes the item.
        """
        try:
            item = CartItem.objects.select_related(
                "cart", "product", "product__seller", "product__category"
            ).get(pk=item_id, cart__customer=user)
        except CartItem.DoesNotExist as exc:
            raise CartError("Cart item not found in your cart.") from exc

        if quantity <= 0:
            item.delete()
            return None

        cls._validate_product_purchasable(item.product)

        if quantity > item.product.stock:
            raise CartError(
                f"Requested quantity ({quantity}) exceeds available stock ({item.product.stock}) "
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
    def _validate_product_purchasable(product: Product):
        if not product.is_active or not product.is_approved_by_admin:
            raise CartError(f"'{product.name}' is currently inactive and cannot be purchased.")
        if not product.seller.is_approved:
            raise CartError(
                f"Seller '{product.seller.store_name}' is not currently approved for orders."
            )
        if not product.category.is_active:
            raise CartError(f"Category '{product.category.name}' is currently inactive.")
        if product.stock <= 0:
            raise CartError(f"'{product.name}' is currently out of stock.")

    @classmethod
    def get_cart_summary(cls, user) -> dict:
        """
        Re-read live database prices, stock, and seller statuses for the user's cart.
        Groups items by distinct SellerProfile and computes seller subtotals and grand total.
        """
        cart = cls.get_or_create_cart(user)
        items = list(
            cart.items.select_related("product", "product__seller", "product__category").order_by(
                "product__seller_id", "id"
            )
        )

        platform_setting = PlatformSetting.get_solo()
        default_shipping = platform_setting.default_shipping_fee
        free_threshold = platform_setting.free_shipping_threshold

        grouped: OrderedDict[int, dict] = OrderedDict()
        validation_errors: list[str] = []
        total_items = 0

        for item in items:
            product = item.product
            seller = product.seller
            line_total = (product.price * Decimal(item.quantity)).quantize(Decimal("0.01"))

            item_errors = []
            if not product.is_active or not product.is_approved_by_admin:
                item_errors.append(f"'{product.name}' is no longer active.")
            if not seller.is_approved:
                item_errors.append(f"Seller '{seller.store_name}' is no longer active.")
            if not product.category.is_active:
                item_errors.append(f"Category '{product.category.name}' is inactive.")
            if product.stock < item.quantity:
                item_errors.append(
                    f"'{product.name}' has only {product.stock} unit(s) left in stock "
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
                    "shipping_fee": Decimal("0.00"),
                    "group_total": Decimal("0.00"),
                }

            group = grouped[seller.id]
            group["items"].append(
                {
                    "cart_item": item,
                    "product": product,
                    "quantity": item.quantity,
                    "unit_price": product.price,
                    "line_total": line_total,
                    "is_valid": len(item_errors) == 0,
                    "errors": item_errors,
                }
            )
            group["item_count"] += item.quantity
            group["subtotal"] = (group["subtotal"] + line_total).quantize(Decimal("0.01"))
            total_items += item.quantity

        subtotal = Decimal("0.00")
        shipping_total = Decimal("0.00")

        for group in grouped.values():
            if group["subtotal"] > Decimal("0.00"):
                if default_shipping > Decimal("0.00") and group["subtotal"] < free_threshold:
                    group["shipping_fee"] = default_shipping
                else:
                    group["shipping_fee"] = Decimal("0.00")
            group["group_total"] = (group["subtotal"] + group["shipping_fee"]).quantize(
                Decimal("0.01")
            )
            subtotal = (subtotal + group["subtotal"]).quantize(Decimal("0.01"))
            shipping_total = (shipping_total + group["shipping_fee"]).quantize(Decimal("0.01"))

        discount_total = Decimal("0.00")
        grand_total = (subtotal + shipping_total - discount_total).quantize(Decimal("0.01"))

        return {
            "cart": cart,
            "items": items,
            "seller_groups": list(grouped.values()),
            "seller_count": len(grouped),
            "total_items": total_items,
            "subtotal": subtotal,
            "shipping_total": shipping_total,
            "discount_total": discount_total,
            "grand_total": grand_total,
            "is_empty": len(items) == 0,
            "has_validation_errors": len(validation_errors) > 0,
            "validation_errors": validation_errors,
        }
