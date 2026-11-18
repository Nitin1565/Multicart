"""
Models for Community Group Buying: GroupBuyingCampaign & GroupBuyingParticipation.
Implements explicit lifecycle states, SQLite-friendly constraints & indexes,
and separation between participant commitments and paid confirmed orders.
"""
from decimal import Decimal
import secrets
from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Sum
from django.utils import timezone
from django.utils.text import slugify
from apps.accounts.models import SellerProfile
from apps.catalog.models import Product
from apps.core.models import TimeStampedModel


class GroupBuyingCampaign(TimeStampedModel):
    """
    Seller-managed collective purchase campaign on a single approved product.
    Transitions through explicit states separating commitments from paid orders.
    """

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        SCHEDULED = "SCHEDULED", "Scheduled"
        ACTIVE = "ACTIVE", "Active"
        TARGET_REACHED = "TARGET_REACHED", "Target Reached"
        PAYMENT_PENDING = "PAYMENT_PENDING", "Payment Window Open"
        SUCCESSFUL = "SUCCESSFUL", "Successful"
        FAILED = "FAILED", "Failed"
        EXPIRED = "EXPIRED", "Expired"
        CANCELLED = "CANCELLED", "Cancelled"

    ACTIVE_PARTICIPATION_STATUSES = ("COMMITTED", "PAYMENT_INVITED", "PAID")
    TERMINAL_STATUSES = {
        Status.SUCCESSFUL,
        Status.FAILED,
        Status.EXPIRED,
        Status.CANCELLED,
    }

    seller = models.ForeignKey(
        SellerProfile,
        on_delete=models.PROTECT,
        related_name="group_campaigns",
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        related_name="group_campaigns",
    )
    title = models.CharField(max_length=180)
    slug = models.SlugField(max_length=210, unique=True, blank=True)
    description = models.TextField()
    terms_and_conditions = models.TextField(blank=True)

    reference_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    group_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    min_participants = models.PositiveIntegerField(validators=[MinValueValidator(2)])
    max_participants = models.PositiveIntegerField(validators=[MinValueValidator(2)])
    campaign_stock_limit = models.PositiveIntegerField(validators=[MinValueValidator(1)])

    start_at = models.DateTimeField()
    end_at = models.DateTimeField()
    payment_window_hours = models.PositiveIntegerField(
        default=24,
        validators=[MinValueValidator(1)],
    )
    payment_deadline_at = models.DateTimeField(null=True, blank=True)

    status = models.CharField(
        max_length=24,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
    )
    cancellation_reason = models.TextField(blank=True)

    class Meta:
        verbose_name = "Group Buying Campaign"
        verbose_name_plural = "Group Buying Campaigns"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["status", "end_at"]),
            models.Index(fields=["seller", "status"]),
            models.Index(fields=["product", "status"]),
        ]

    def __str__(self):
        return f"{self.title} ({self.get_status_display()})"

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.title) or "group-deal"
            slug = f"{base[:170]}-{secrets.token_hex(3)}"
            while GroupBuyingCampaign.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base[:170]}-{secrets.token_hex(3)}"
            self.slug = slug
        super().save(*args, **kwargs)

    @property
    def savings_amount(self) -> Decimal:
        diff = self.reference_price - self.group_price
        return diff if diff > Decimal("0.00") else Decimal("0.00")

    @property
    def savings_percent(self) -> int:
        if self.reference_price <= Decimal("0.00"):
            return 0
        return int(round((self.savings_amount / self.reference_price) * Decimal("100")))

    @property
    def active_commitments_count(self) -> int:
        return self.participations.filter(
            status__in=self.ACTIVE_PARTICIPATION_STATUSES
        ).count()

    @property
    def paid_participants_count(self) -> int:
        return self.participations.filter(
            status=GroupBuyingParticipation.Status.PAID
        ).count()

    @property
    def committed_quantity(self) -> int:
        agg = self.participations.filter(
            status__in=self.ACTIVE_PARTICIPATION_STATUSES
        ).aggregate(total=Sum("quantity"))
        return int(agg["total"] or 0)

    @property
    def remaining_slots(self) -> int:
        return max(0, self.max_participants - self.active_commitments_count)

    @property
    def remaining_campaign_stock(self) -> int:
        return max(0, min(self.campaign_stock_limit, self.product.stock) - self.committed_quantity)

    @property
    def progress_percent(self) -> int:
        if self.min_participants <= 0:
            return 0
        pct = int((self.active_commitments_count / self.min_participants) * 100)
        return min(100, pct)

    @property
    def time_remaining(self):
        now = timezone.now()
        if self.status == self.Status.PAYMENT_PENDING and self.payment_deadline_at:
            delta = self.payment_deadline_at - now
            return delta if delta.total_seconds() > 0 else None
        if self.status in {self.Status.ACTIVE, self.Status.SCHEDULED}:
            target = self.start_at if self.status == self.Status.SCHEDULED else self.end_at
            delta = target - now
            return delta if delta.total_seconds() > 0 else None
        return None


class GroupBuyingParticipation(TimeStampedModel):
    """
    Tracks a single customer's participation commitment, payment invitation,
    and resulting paid Order for a GroupBuyingCampaign.
    """

    class Status(models.TextChoices):
        COMMITTED = "COMMITTED", "Committed"
        PAYMENT_INVITED = "PAYMENT_INVITED", "Payment Invited"
        PAID = "PAID", "Paid & Confirmed"
        LEFT = "LEFT", "Left Before Target"
        PAYMENT_EXPIRED = "PAYMENT_EXPIRED", "Payment Window Expired"
        CANCELLED = "CANCELLED", "Cancelled"
        REFUNDED = "REFUNDED", "Refunded"

    campaign = models.ForeignKey(
        GroupBuyingCampaign,
        on_delete=models.CASCADE,
        related_name="participations",
    )
    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="group_participations",
    )
    quantity = models.PositiveIntegerField(default=1, validators=[MinValueValidator(1)])
    committed_unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(
        max_length=24,
        choices=Status.choices,
        default=Status.COMMITTED,
        db_index=True,
    )
    payment_due_at = models.DateTimeField(null=True, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    order = models.OneToOneField(
        "orders.Order",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="group_buy_participation",
    )
    idempotency_key = models.CharField(max_length=64, unique=True, blank=True)

    class Meta:
        verbose_name = "Group Buying Participation"
        verbose_name_plural = "Group Buying Participations"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["campaign", "customer"],
                name="unique_customer_per_group_campaign",
            )
        ]
        indexes = [
            models.Index(fields=["campaign", "status"]),
            models.Index(fields=["customer", "status"]),
        ]

    def __str__(self):
        return f"{self.customer.username} in {self.campaign.title} ({self.get_status_display()})"

    @property
    def total_amount(self) -> Decimal:
        return (self.committed_unit_price * Decimal(self.quantity)).quantize(Decimal("0.01"))

    def save(self, *args, **kwargs):
        if not self.idempotency_key:
            self.idempotency_key = f"GB-{secrets.token_hex(12)}"
        super().save(*args, **kwargs)
