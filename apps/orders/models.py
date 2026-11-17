"""
Order, SellerOrder, and OrderItem models for MultiCart.
Implements the parent-child multi-vendor order splitting data architecture
with immutable price/name/address snapshots and PROTECT foreign keys.
"""
from decimal import Decimal
from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from apps.accounts.models import SellerProfile
from apps.catalog.models import Product
from apps.core.models import TimeStampedModel


class Order(TimeStampedModel):
    """
    Parent Order representing the customer's unified checkout across one or more sellers.
    Snapshots shipping address and aggregate totals at checkout time.
    """

    class OrderStatus(models.TextChoices):
        PENDING_PAYMENT = "PENDING_PAYMENT", "Pending Payment"
        PLACED = "PLACED", "Order Placed"
        PARTIALLY_FULFILLED = "PARTIALLY_FULFILLED", "Partially Fulfilled"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"

    class PaymentStatus(models.TextChoices):
        INITIATED = "INITIATED", "Initiated"
        PENDING = "PENDING", "Pending / COD Due"
        SUCCESS = "SUCCESS", "Paid"
        FAILED = "FAILED", "Failed"
        REFUNDED = "REFUNDED", "Refunded"

    class PaymentMethod(models.TextChoices):
        COD = "COD", "Cash on Delivery (COD)"
        DEMO_ONLINE = "DEMO_ONLINE", "Instant Demo Online Payment"
        RAZORPAY = "RAZORPAY", "Razorpay Gateway"

    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="orders",
    )
    order_number = models.CharField(max_length=40, unique=True, db_index=True)
    idempotency_key = models.CharField(max_length=64, unique=True, db_index=True)

    subtotal = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    shipping_total = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    discount_total = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    grand_total = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))

    payment_method = models.CharField(
        max_length=20,
        choices=PaymentMethod.choices,
        default=PaymentMethod.COD,
    )
    payment_status = models.CharField(
        max_length=20,
        choices=PaymentStatus.choices,
        default=PaymentStatus.PENDING,
        db_index=True,
    )
    order_status = models.CharField(
        max_length=25,
        choices=OrderStatus.choices,
        default=OrderStatus.PLACED,
        db_index=True,
    )

    # Immutable Shipping Address Snapshot
    shipping_full_name = models.CharField(max_length=150)
    shipping_email = models.EmailField()
    shipping_phone = models.CharField(max_length=20)
    shipping_address_line1 = models.CharField(max_length=255)
    shipping_address_line2 = models.CharField(max_length=255, blank=True)
    shipping_city = models.CharField(max_length=100)
    shipping_state = models.CharField(max_length=100)
    shipping_postal_code = models.CharField(max_length=20)
    shipping_country = models.CharField(max_length=100, default="India")
    order_notes = models.TextField(blank=True)

    class Meta:
        verbose_name = "Parent Order"
        verbose_name_plural = "Parent Orders"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["customer", "-created_at"]),
            models.Index(fields=["order_status"]),
        ]

    def __str__(self):
        return f"{self.order_number} — {self.customer.username} (₹{self.grand_total})"

    @property
    def formatted_shipping_address(self) -> str:
        parts = [
            self.shipping_address_line1,
            self.shipping_address_line2,
            f"{self.shipping_city}, {self.shipping_state} - {self.shipping_postal_code}",
            self.shipping_country,
        ]
        return ", ".join(p for p in parts if p)


class SellerOrder(TimeStampedModel):
    """
    Child Order representing one distinct seller's fulfillment responsibility
    within a customer's parent Order.
    """

    class Status(models.TextChoices):
        NEW = "NEW", "New Order"
        ACCEPTED = "ACCEPTED", "Accepted by Seller"
        REJECTED = "REJECTED", "Rejected by Seller"
        PROCESSING = "PROCESSING", "Processing / Packing"
        SHIPPED = "SHIPPED", "Shipped"
        DELIVERED = "DELIVERED", "Delivered"
        CANCELLED = "CANCELLED", "Cancelled"

    order = models.ForeignKey(
        Order,
        on_delete=models.CASCADE,
        related_name="seller_orders",
    )
    seller = models.ForeignKey(
        SellerProfile,
        on_delete=models.PROTECT,
        related_name="seller_orders",
    )
    seller_order_number = models.CharField(max_length=45, unique=True, db_index=True)

    subtotal = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    shipping_total = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    commission_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("10.00"))
    commission_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    seller_net_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.NEW,
        db_index=True,
    )
    is_restocked = models.BooleanField(
        default=False,
        help_text="Guard flag ensuring cancelled/rejected orders restore inventory only once.",
    )
    cancellation_reason = models.TextField(blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Seller Sub-Order"
        verbose_name_plural = "Seller Sub-Orders"
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["order", "seller"],
                name="unique_seller_order_per_parent",
            )
        ]
        indexes = [
            models.Index(fields=["seller", "status", "-created_at"]),
        ]

    def __str__(self):
        return f"{self.seller_order_number} ({self.seller.store_name} — ₹{self.subtotal})"

    @property
    def is_customer_cancellable(self) -> bool:
        """Customers can cancel a SellerOrder only while status is NEW or ACCEPTED."""
        return self.status in {self.Status.NEW, self.Status.ACCEPTED}


class OrderItem(TimeStampedModel):
    """
    Individual product line item inside a SellerOrder.
    Snapshots product name, SKU, unit price, quantity, and line total at checkout time.
    """

    seller_order = models.ForeignKey(
        SellerOrder,
        on_delete=models.CASCADE,
        related_name="items",
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="order_items",
    )
    product_name_snapshot = models.CharField(max_length=200)
    product_sku_snapshot = models.CharField(max_length=64, blank=True)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    line_total = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        verbose_name = "Order Item"
        verbose_name_plural = "Order Items"
        ordering = ["id"]

    def __str__(self):
        return f"{self.quantity} x {self.product_name_snapshot} @ ₹{self.unit_price}"
