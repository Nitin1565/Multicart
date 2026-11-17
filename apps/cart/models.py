"""
Shopping Cart and CartItem models for MultiCart.
Enforces one active persistent cart per customer and UniqueConstraint(cart, product).
"""
from decimal import Decimal
from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from apps.catalog.models import Product
from apps.core.models import TimeStampedModel


class Cart(TimeStampedModel):
    """Persistent shopping cart associated 1:1 with a registered customer."""

    customer = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="cart",
    )

    class Meta:
        verbose_name = "Shopping Cart"
        verbose_name_plural = "Shopping Carts"

    def __str__(self):
        return f"Cart of {self.customer.username}"


class CartItem(TimeStampedModel):
    """Individual product line in a customer's shopping cart."""

    cart = models.ForeignKey(
        Cart,
        on_delete=models.CASCADE,
        related_name="items",
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="cart_items",
    )
    quantity = models.PositiveIntegerField(
        default=1,
        validators=[MinValueValidator(1)],
    )

    class Meta:
        verbose_name = "Cart Item"
        verbose_name_plural = "Cart Items"
        ordering = ["created_at", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["cart", "product"],
                name="unique_cart_product",
            )
        ]

    def __str__(self):
        return f"{self.quantity} x {self.product.name} in {self.cart}"

    @property
    def unit_price(self) -> Decimal:
        """Always read authoritative current unit price from Product."""
        return self.product.price

    @property
    def line_total(self) -> Decimal:
        """Compute line total on the server using Decimal arithmetic."""
        return (self.product.price * Decimal(self.quantity)).quantize(Decimal("0.01"))
