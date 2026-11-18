"""
Order, SellerOrder, OrderItem, OrderStatusHistory, Coupon, CouponUsage,
and ReturnRequest models for MultiCart.
Implements the parent-child multi-vendor order splitting data architecture
with immutable snapshots, PROTECT foreign keys, promotions, tracking timeline, and returns.
"""
from decimal import Decimal
import secrets
from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone
from apps.accounts.models import SellerProfile
from apps.catalog.models import Product, ProductVariant
from apps.core.models import TimeStampedModel
from apps.core.validators import validate_product_image


class Coupon(TimeStampedModel):
    """
    Promotional discount coupon supporting both platform-wide and seller-specific offers,
    percentage or fixed amounts, min order rules, usage limits, and first-order checks.
    """

    class DiscountType(models.TextChoices):
        PERCENTAGE = "PERCENTAGE", "Percentage (%)"
        FIXED = "FIXED", "Fixed Amount (₹)"

    code = models.CharField(max_length=40, unique=True, db_index=True)
    description = models.CharField(max_length=255, blank=True)
    discount_type = models.CharField(
        max_length=20,
        choices=DiscountType.choices,
        default=DiscountType.PERCENTAGE,
    )
    discount_value = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    seller = models.ForeignKey(
        SellerProfile,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="coupons",
        help_text="Leave blank for a platform-wide coupon; select a seller for a seller-specific promotion.",
    )
    min_order_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    max_discount_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    valid_from = models.DateTimeField(default=timezone.now)
    valid_until = models.DateTimeField(null=True, blank=True)
    usage_limit = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Maximum total uses across all customers (leave blank for unlimited).",
    )
    per_user_limit = models.PositiveIntegerField(
        default=1,
        validators=[MinValueValidator(1)],
        help_text="Maximum uses per customer.",
    )
    first_order_only = models.BooleanField(default=False)
    times_used = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        verbose_name = "Coupon"
        verbose_name_plural = "Coupons"
        ordering = ["-created_at"]

    def __str__(self):
        scope = self.seller.store_name if self.seller else "Platform-Wide"
        return f"{self.code} ({scope})"

    def save(self, *args, **kwargs):
        if self.code:
            self.code = self.code.strip().upper()
        super().save(*args, **kwargs)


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
    tax_total = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    grand_total = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))

    coupon = models.ForeignKey(
        Coupon,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="orders",
    )
    coupon_code_snapshot = models.CharField(max_length=40, blank=True)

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


class CouponUsage(TimeStampedModel):
    """Tracks per-customer coupon redemption for limit enforcement."""

    coupon = models.ForeignKey(
        Coupon,
        on_delete=models.CASCADE,
        related_name="usages",
    )
    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="coupon_usages",
    )
    order = models.ForeignKey(
        Order,
        on_delete=models.CASCADE,
        related_name="coupon_usages",
    )
    discount_applied = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        verbose_name = "Coupon Usage"
        verbose_name_plural = "Coupon Usages"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.coupon.code} used by {self.customer.username} on {self.order.order_number}"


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
        PACKED = "PACKED", "Packed & Ready"
        SHIPPED = "SHIPPED", "Shipped"
        OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY", "Out for Delivery"
        DELIVERED = "DELIVERED", "Delivered"
        COMPLETED = "COMPLETED", "Completed"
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
    discount_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    shipping_total = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    tax_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    commission_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("10.00"))
    commission_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    seller_net_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    refunded_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))

    status = models.CharField(
        max_length=25,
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

    @property
    def is_return_eligible(self) -> bool:
        """Orders in DELIVERED or COMPLETED stage may have items returned."""
        return self.status in {self.Status.DELIVERED, self.Status.COMPLETED}


class OrderItem(TimeStampedModel):
    """
    Individual product line item inside a SellerOrder.
    Snapshots product name, variant name, SKU, unit price, quantity, and line total at checkout time.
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
    variant = models.ForeignKey(
        ProductVariant,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="order_items",
    )
    product_name_snapshot = models.CharField(max_length=200)
    variant_name_snapshot = models.CharField(max_length=120, blank=True)
    product_sku_snapshot = models.CharField(max_length=64, blank=True)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    returned_quantity = models.PositiveIntegerField(default=0)
    line_total = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        verbose_name = "Order Item"
        verbose_name_plural = "Order Items"
        ordering = ["id"]

    def __str__(self):
        var = f" ({self.variant_name_snapshot})" if self.variant_name_snapshot else ""
        return f"{self.quantity} x {self.product_name_snapshot}{var} @ ₹{self.unit_price}"

    @property
    def returnable_quantity(self) -> int:
        return max(0, self.quantity - self.returned_quantity)


class OrderStatusHistory(TimeStampedModel):
    """Immutable fulfillment status transition timeline for each SellerOrder."""

    seller_order = models.ForeignKey(
        SellerOrder,
        on_delete=models.CASCADE,
        related_name="status_history",
    )
    previous_status = models.CharField(max_length=25, blank=True)
    new_status = models.CharField(max_length=25)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="order_status_actions",
    )
    note = models.CharField(max_length=255, blank=True)

    class Meta:
        verbose_name = "Order Status History"
        verbose_name_plural = "Order Status Histories"
        ordering = ["created_at", "id"]

    def __str__(self):
        return f"{self.seller_order.seller_order_number}: {self.previous_status or 'START'} -> {self.new_status}"


class ReturnRequest(TimeStampedModel):
    """Item-level return and refund request tied to a delivered SellerOrder."""

    class Status(models.TextChoices):
        REQUESTED = "REQUESTED", "Return Requested"
        APPROVED = "APPROVED", "Approved by Seller"
        REJECTED = "REJECTED", "Rejected"
        RETURN_IN_TRANSIT = "RETURN_IN_TRANSIT", "Return In Transit"
        RECEIVED = "RECEIVED", "Returned Item Received"
        REFUND_PENDING = "REFUND_PENDING", "Refund Pending"
        REFUNDED = "REFUNDED", "Refunded"
        CANCELLED = "CANCELLED", "Cancelled by Customer"

    class Reason(models.TextChoices):
        DEFECTIVE = "DEFECTIVE", "Defective or Not Working"
        WRONG_ITEM = "WRONG_ITEM", "Wrong Item Delivered"
        NOT_AS_DESCRIBED = "NOT_AS_DESCRIBED", "Not as Described"
        DAMAGED_IN_TRANSIT = "DAMAGED_IN_TRANSIT", "Damaged During Shipping"
        OTHER = "OTHER", "Other Reason"

    return_number = models.CharField(max_length=36, unique=True, db_index=True)
    seller_order = models.ForeignKey(
        SellerOrder,
        on_delete=models.CASCADE,
        related_name="return_requests",
    )
    order_item = models.ForeignKey(
        OrderItem,
        on_delete=models.CASCADE,
        related_name="return_requests",
    )
    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="return_requests",
    )
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    reason = models.CharField(max_length=30, choices=Reason.choices)
    description = models.TextField(max_length=1500)
    image = models.ImageField(
        upload_to="returns/%Y/%m/",
        blank=True,
        null=True,
        validators=[validate_product_image],
    )
    status = models.CharField(
        max_length=25,
        choices=Status.choices,
        default=Status.REQUESTED,
        db_index=True,
    )
    seller_response_note = models.TextField(blank=True)
    admin_resolution_note = models.TextField(blank=True)
    refund_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    is_restocked = models.BooleanField(default=False)

    class Meta:
        verbose_name = "Return Request"
        verbose_name_plural = "Return Requests"
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.return_number} ({self.get_status_display()})"

    def save(self, *args, **kwargs):
        if not self.return_number:
            date_part = timezone.now().strftime("%Y%m%d")
            self.return_number = f"RET-{date_part}-{secrets.token_hex(3).upper()}"
        super().save(*args, **kwargs)
