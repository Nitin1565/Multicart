"""
Circular Commerce models:
- ValuationRule: Configurable per-category rule-based trade-in multipliers.
- TradeInRequest & TradeInImage: Customer device submissions & estimated valuation ranges.
- TradeInInspection & TradeInOffer: Authorized refurbisher inspection findings & time-bound offers.
- MarketplaceCreditTransaction: Immutable ledger for trade-in credits earned, spent, and reversed.
"""
from decimal import Decimal
import secrets
from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone
from apps.accounts.models import SellerProfile
from apps.catalog.models import Category, Product
from apps.core.models import TimeStampedModel
from apps.core.validators import validate_product_image


class ValuationRule(TimeStampedModel):
    """Rule-based valuation parameters per Category for estimating device trade-in ranges."""

    category = models.OneToOneField(
        Category,
        on_delete=models.CASCADE,
        related_name="valuation_rule",
    )
    max_reference_cap = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("150000.00")
    )
    like_new_multiplier = models.DecimalField(
        max_digits=4, decimal_places=2, default=Decimal("0.75")
    )
    excellent_multiplier = models.DecimalField(
        max_digits=4, decimal_places=2, default=Decimal("0.65")
    )
    good_multiplier = models.DecimalField(
        max_digits=4, decimal_places=2, default=Decimal("0.52")
    )
    fair_multiplier = models.DecimalField(
        max_digits=4, decimal_places=2, default=Decimal("0.38")
    )
    damaged_multiplier = models.DecimalField(
        max_digits=4, decimal_places=2, default=Decimal("0.20")
    )
    monthly_depreciation_percent = models.DecimalField(
        max_digits=4, decimal_places=2, default=Decimal("1.00")
    )
    max_age_depreciation_percent = models.DecimalField(
        max_digits=4, decimal_places=2, default=Decimal("40.00")
    )
    defect_penalty_percent = models.DecimalField(
        max_digits=4, decimal_places=2, default=Decimal("12.00")
    )

    class Meta:
        verbose_name = "Valuation Rule"
        verbose_name_plural = "Valuation Rules"

    def __str__(self):
        return f"Valuation Rule for {self.category.name}"


class TradeInRequest(TimeStampedModel):
    """Customer submission to trade in a used device for inspection and marketplace credit."""

    class ConditionGrade(models.TextChoices):
        LIKE_NEW = "LIKE_NEW", "Like New"
        EXCELLENT = "EXCELLENT", "Excellent"
        GOOD = "GOOD", "Good"
        FAIR = "FAIR", "Fair"
        DAMAGED = "DAMAGED", "Damaged"

    class Status(models.TextChoices):
        SUBMITTED = "SUBMITTED", "Submitted"
        ASSIGNED = "ASSIGNED", "Assigned to Refurbisher"
        UNDER_INSPECTION = "UNDER_INSPECTION", "Under Inspection"
        OFFER_MADE = "OFFER_MADE", "Final Offer Submitted"
        OFFER_ACCEPTED = "OFFER_ACCEPTED", "Offer Accepted — Awaiting Handover"
        OFFER_REJECTED = "OFFER_REJECTED", "Offer Rejected"
        OFFER_EXPIRED = "OFFER_EXPIRED", "Offer Expired"
        HANDOVER_CONFIRMED = "HANDOVER_CONFIRMED", "Handover Confirmed"
        COMPLETED = "COMPLETED", "Acquired & Credit Issued"
        DISPUTED = "DISPUTED", "Under Admin Dispute Review"
        CANCELLED = "CANCELLED", "Cancelled"

    request_number = models.CharField(max_length=36, unique=True, db_index=True)
    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="trade_in_requests",
    )
    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name="trade_in_requests",
    )
    assigned_seller = models.ForeignKey(
        SellerProfile,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="assigned_trade_ins",
    )

    brand = models.CharField(max_length=100)
    model_name = models.CharField(max_length=150)
    age_months = models.PositiveIntegerField(default=12)
    base_reference_value = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("1.00"))],
    )
    declared_condition = models.CharField(
        max_length=20,
        choices=ConditionGrade.choices,
        default=ConditionGrade.GOOD,
    )
    condition_description = models.TextField(max_length=1500)
    declared_defects = models.TextField(max_length=1000, blank=True)

    estimated_min_value = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    estimated_max_value = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))

    status = models.CharField(
        max_length=28,
        choices=Status.choices,
        default=Status.SUBMITTED,
        db_index=True,
    )

    handover_notes = models.TextField(blank=True)
    handover_confirmed_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    dispute_reason = models.TextField(blank=True)
    admin_resolution_note = models.TextField(blank=True)

    refurbished_product = models.OneToOneField(
        Product,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="source_trade_in",
    )

    class Meta:
        verbose_name = "Trade-In Request"
        verbose_name_plural = "Trade-In Requests"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["customer", "status"]),
            models.Index(fields=["assigned_seller", "status"]),
            models.Index(fields=["status", "-created_at"]),
        ]

    def __str__(self):
        return f"{self.request_number} — {self.brand} {self.model_name} ({self.get_status_display()})"

    def save(self, *args, **kwargs):
        if not self.request_number:
            date_part = timezone.now().strftime("%Y%m%d")
            self.request_number = f"TRD-{date_part}-{secrets.token_hex(3).upper()}"
        super().save(*args, **kwargs)


class TradeInImage(TimeStampedModel):
    """Customer-uploaded photograph of a device submitted for trade-in."""

    trade_in = models.ForeignKey(
        TradeInRequest,
        on_delete=models.CASCADE,
        related_name="images",
    )
    image = models.ImageField(
        upload_to="tradeins/%Y/%m/",
        validators=[validate_product_image],
    )
    caption = models.CharField(max_length=150, blank=True)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"Image for {self.trade_in.request_number}"


class TradeInInspection(TimeStampedModel):
    """Authorized refurbisher's physical verification & inspection findings for a TradeInRequest."""

    trade_in = models.OneToOneField(
        TradeInRequest,
        on_delete=models.CASCADE,
        related_name="inspection",
    )
    inspector_seller = models.ForeignKey(
        SellerProfile,
        on_delete=models.PROTECT,
        related_name="trade_in_inspections",
    )
    verified_condition = models.CharField(
        max_length=20,
        choices=TradeInRequest.ConditionGrade.choices,
    )
    findings = models.TextField(max_length=1500)
    functional_check_passed = models.BooleanField(default=True)
    evidence_image = models.ImageField(
        upload_to="tradein_inspections/%Y/%m/",
        blank=True,
        null=True,
        validators=[validate_product_image],
    )
    inspected_at = models.DateTimeField(default=timezone.now)

    class Meta:
        verbose_name = "Trade-In Inspection"
        verbose_name_plural = "Trade-In Inspections"

    def __str__(self):
        return f"Inspection for {self.trade_in.request_number} by {self.inspector_seller.store_name}"


class TradeInOffer(TimeStampedModel):
    """Time-bound final valuation offer submitted by an authorized refurbisher."""

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending Customer Decision"
        ACCEPTED = "ACCEPTED", "Accepted"
        REJECTED = "REJECTED", "Rejected"
        EXPIRED = "EXPIRED", "Expired"

    trade_in = models.OneToOneField(
        TradeInRequest,
        on_delete=models.CASCADE,
        related_name="offer",
    )
    seller = models.ForeignKey(
        SellerProfile,
        on_delete=models.PROTECT,
        related_name="trade_in_offers",
    )
    offer_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("1.00"))],
    )
    adjustment_explanation = models.TextField(max_length=1200)
    expires_at = models.DateTimeField()
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    responded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Trade-In Offer"
        verbose_name_plural = "Trade-In Offers"

    def __str__(self):
        return f"Offer ₹{self.offer_amount} for {self.trade_in.request_number} ({self.get_status_display()})"


class MarketplaceCreditTransaction(TimeStampedModel):
    """
    Append-only immutable financial ledger tracking customer Marketplace Credit
    earned from verified trade-ins, spent on orders, or reversed.
    PENDING entries track uncollected trade-in offers and are NEVER spendable until handover completes.
    """

    class EntryType(models.TextChoices):
        TRADE_IN_CREDIT = "TRADE_IN_CREDIT", "Trade-In Acquisition Credit"
        ORDER_SPEND = "ORDER_SPEND", "Applied to Order"
        ORDER_REFUND_REVERSAL = "ORDER_REFUND_REVERSAL", "Order Refund Credit Reversal"
        ADMIN_ADJUSTMENT = "ADMIN_ADJUSTMENT", "Administrator Adjustment"

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending Handover"
        AVAILABLE = "AVAILABLE", "Available / Settled"
        SPENT = "SPENT", "Spent"
        REVERSED = "REVERSED", "Reversed"

    transaction_number = models.CharField(max_length=40, unique=True, db_index=True)
    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="credit_transactions",
    )
    trade_in = models.ForeignKey(
        TradeInRequest,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="credit_transactions",
    )
    order = models.ForeignKey(
        "orders.Order",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="credit_transactions",
    )
    entry_type = models.CharField(
        max_length=30,
        choices=EntryType.choices,
        db_index=True,
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.AVAILABLE,
        db_index=True,
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    balance_after = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    description = models.CharField(max_length=255)
    idempotency_key = models.CharField(max_length=80, unique=True, db_index=True)

    class Meta:
        verbose_name = "Marketplace Credit Transaction"
        verbose_name_plural = "Marketplace Credit Transactions"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["customer", "status", "-created_at"]),
        ]

    def __str__(self):
        return f"{self.transaction_number} ({self.customer.username}: ₹{self.amount} [{self.status}])"

    def save(self, *args, **kwargs):
        if not self.transaction_number:
            self.transaction_number = f"CRD-{secrets.token_hex(4).upper()}"
        if not self.idempotency_key:
            self.idempotency_key = f"CRD-{secrets.token_hex(10)}"
        super().save(*args, **kwargs)
