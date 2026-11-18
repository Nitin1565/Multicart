"""Core models including abstract base classes, PlatformSetting, Notification, AdminAuditLog, and SupportTicket."""
from decimal import Decimal
import secrets
from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone
from apps.core.validators import validate_support_attachment


class TimeStampedModel(models.Model):
    """Abstract base class with created_at and updated_at timestamps."""

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class PlatformSetting(TimeStampedModel):
    """
    Singleton configuration record managed by platform administrators.
    Controls marketplace commission percentage, tax configuration, return windows, and shipping defaults.
    """

    site_name = models.CharField(max_length=100, default="MultiCart")
    tagline = models.CharField(
        max_length=255,
        default="India's Premier Multi-Vendor Marketplace — One Cart, Multiple Independent Sellers",
    )
    commission_percent = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("10.00"),
        validators=[
            MinValueValidator(Decimal("0.00")),
            MaxValueValidator(Decimal("50.00")),
        ],
        help_text="Platform commission percentage deducted from each SellerOrder subtotal (0.00 to 50.00%).",
    )
    tax_percent = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[
            MinValueValidator(Decimal("0.00")),
            MaxValueValidator(Decimal("30.00")),
        ],
        help_text="Optional platform-configured tax rate (%) applied during checkout (0.00% disables extra tax line).",
    )
    return_window_days = models.PositiveIntegerField(
        default=7,
        validators=[MinValueValidator(1), MaxValueValidator(90)],
        help_text="Number of days after delivery within which customers may request a return.",
    )
    default_shipping_fee = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
        help_text="Flat shipping fee per seller order when below free shipping threshold.",
    )
    free_shipping_threshold = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("500.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
        help_text="Seller order subtotal threshold for free shipping.",
    )
    support_email = models.EmailField(default="support@multicart.example.com")

    class Meta:
        verbose_name = "Platform Setting"
        verbose_name_plural = "Platform Settings"

    def __str__(self):
        return f"{self.site_name} Settings (Commission: {self.commission_percent}%)"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def get_solo(cls) -> "PlatformSetting":
        """Retrieve or create the singleton PlatformSetting record."""
        obj, _ = cls.objects.get_or_create(
            pk=1,
            defaults={
                "commission_percent": getattr(
                    settings, "DEFAULT_COMMISSION_PERCENT", Decimal("10.00")
                ),
            },
        )
        return obj


class Notification(TimeStampedModel):
    """User-scoped in-app notification for marketplace events."""

    class Category(models.TextChoices):
        ORDER = "ORDER", "Order Update"
        PAYMENT = "PAYMENT", "Payment"
        SHIPMENT = "SHIPMENT", "Shipment"
        RETURN = "RETURN", "Return & Refund"
        PRICE_DROP = "PRICE_DROP", "Wishlist Price Drop"
        RESTOCK = "RESTOCK", "Back in Stock"
        SELLER_APPROVAL = "SELLER_APPROVAL", "Seller Verification"
        LOW_STOCK = "LOW_STOCK", "Low Stock Alert"
        REVIEW = "REVIEW", "Product Review"
        SUPPORT = "SUPPORT", "Support Ticket"
        GROUP_BUY = "GROUP_BUY", "Group Buying"
        TRADE_IN = "TRADE_IN", "Trade-In & Circular Commerce"
        CREDIT = "CREDIT", "Marketplace Credit"

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    category = models.CharField(
        max_length=25,
        choices=Category.choices,
        default=Category.ORDER,
        db_index=True,
    )
    title = models.CharField(max_length=160)
    message = models.TextField(max_length=600)
    target_url = models.CharField(max_length=255, blank=True)
    is_read = models.BooleanField(default=False, db_index=True)

    class Meta:
        verbose_name = "Notification"
        verbose_name_plural = "Notifications"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["recipient", "is_read", "-created_at"]),
        ]

    def __str__(self):
        return f"[{self.category}] {self.title} -> {self.recipient.username}"


class AdminAuditLog(TimeStampedModel):
    """Immutable audit log capturing sensitive administrative governance actions."""

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="admin_audit_logs",
    )
    action = models.CharField(max_length=80, db_index=True)
    target_model = models.CharField(max_length=80)
    target_id = models.CharField(max_length=64, blank=True)
    target_repr = models.CharField(max_length=200)
    before_state = models.JSONField(default=dict, blank=True)
    after_state = models.JSONField(default=dict, blank=True)

    class Meta:
        verbose_name = "Admin Audit Log"
        verbose_name_plural = "Admin Audit Logs"
        ordering = ["-created_at", "-id"]

    def __str__(self):
        actor_name = self.actor.username if self.actor else "System"
        return f"{actor_name}: {self.action} ({self.target_repr})"


class SupportTicket(TimeStampedModel):
    """Customer support ticket and marketplace dispute resolution record."""

    class Category(models.TextChoices):
        ORDER_ISSUE = "ORDER_ISSUE", "Order / Fulfillment Issue"
        PAYMENT_REFUND = "PAYMENT_REFUND", "Payment or Refund Query"
        SELLER_DISPUTE = "SELLER_DISPUTE", "Seller / Return Dispute"
        PRODUCT_QUALITY = "PRODUCT_QUALITY", "Product Quality / Damage"
        OTHER = "OTHER", "General Marketplace Support"

    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        IN_PROGRESS = "IN_PROGRESS", "In Progress"
        WAITING_FOR_CUSTOMER = "WAITING_FOR_CUSTOMER", "Waiting for Customer"
        RESOLVED = "RESOLVED", "Resolved"
        CLOSED = "CLOSED", "Closed"

    ticket_number = models.CharField(max_length=32, unique=True, db_index=True)
    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="support_tickets",
    )
    category = models.CharField(
        max_length=25,
        choices=Category.choices,
        default=Category.ORDER_ISSUE,
    )
    subject = models.CharField(max_length=180)
    description = models.TextField(max_length=2500)
    attachment = models.FileField(
        upload_to="support/%Y/%m/",
        blank=True,
        null=True,
        validators=[validate_support_attachment],
    )
    order = models.ForeignKey(
        "orders.Order",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="support_tickets",
    )
    seller_order = models.ForeignKey(
        "orders.SellerOrder",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="support_tickets",
    )
    status = models.CharField(
        max_length=25,
        choices=Status.choices,
        default=Status.OPEN,
        db_index=True,
    )
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_support_tickets",
    )

    class Meta:
        verbose_name = "Support Ticket"
        verbose_name_plural = "Support Tickets"
        ordering = ["-updated_at", "-id"]

    def __str__(self):
        return f"{self.ticket_number} — {self.subject}"

    def save(self, *args, **kwargs):
        if not self.ticket_number:
            date_part = timezone.now().strftime("%Y%m%d")
            self.ticket_number = f"TKT-{date_part}-{secrets.token_hex(3).upper()}"
        super().save(*args, **kwargs)


class TicketMessage(TimeStampedModel):
    """Conversation reply inside a customer SupportTicket."""

    ticket = models.ForeignKey(
        SupportTicket,
        on_delete=models.CASCADE,
        related_name="messages",
    )
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="ticket_messages",
    )
    message = models.TextField(max_length=2000)
    attachment = models.FileField(
        upload_to="support/replies/%Y/%m/",
        blank=True,
        null=True,
        validators=[validate_support_attachment],
    )

    class Meta:
        verbose_name = "Ticket Message"
        verbose_name_plural = "Ticket Messages"
        ordering = ["created_at", "id"]

    def __str__(self):
        return f"Reply by {self.sender.username} on {self.ticket.ticket_number}"
