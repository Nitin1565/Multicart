"""
Payment, RefundRecord, and SellerLedgerEntry models for MultiCart financial tracking.
"""
from decimal import Decimal
import secrets
from django.conf import settings
from django.db import models
from apps.accounts.models import SellerProfile
from apps.core.models import TimeStampedModel
from apps.orders.models import Order, ReturnRequest, SellerOrder


class Payment(TimeStampedModel):
    """Stores payment state, gateway identifiers, and idempotency reference for an Order."""

    class Provider(models.TextChoices):
        COD = "COD", "Cash on Delivery"
        DEMO = "DEMO", "Simulated Online Demo Gateway"
        RAZORPAY = "RAZORPAY", "Razorpay Test Mode"

    class Status(models.TextChoices):
        INITIATED = "INITIATED", "Initiated"
        PENDING = "PENDING", "Pending"
        SUCCESS = "SUCCESS", "Success"
        FAILED = "FAILED", "Failed"
        REFUNDED = "REFUNDED", "Refunded"

    order = models.ForeignKey(
        Order,
        on_delete=models.CASCADE,
        related_name="payments",
    )
    provider = models.CharField(
        max_length=20,
        choices=Provider.choices,
        default=Provider.COD,
    )
    provider_order_id = models.CharField(max_length=120, blank=True, db_index=True)
    provider_payment_id = models.CharField(max_length=120, blank=True, null=True, db_index=True)
    provider_signature = models.CharField(max_length=255, blank=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    idempotency_key = models.CharField(max_length=80, unique=True, db_index=True)
    notes = models.TextField(blank=True)

    class Meta:
        verbose_name = "Payment"
        verbose_name_plural = "Payments"
        ordering = ["-created_at"]

    def __str__(self):
        return f"Payment {self.idempotency_key} for {self.order.order_number} ({self.get_status_display()})"


class RefundRecord(TimeStampedModel):
    """
    Financial audit record for a refund issued on a SellerOrder or ReturnRequest.
    Explicitly distinguishes manual/admin-recorded refunds from gateway-confirmed refunds.
    """

    class RefundMethod(models.TextChoices):
        MANUAL_ADMIN = "MANUAL_ADMIN", "Admin-Recorded / Manual Refund"
        RAZORPAY_API = "RAZORPAY_API", "Razorpay Gateway Refund"
        COD_ADJUSTMENT = "COD_ADJUSTMENT", "COD Order Adjustment (No Charge)"

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        PROCESSED = "PROCESSED", "Processed"
        FAILED = "FAILED", "Failed"

    refund_number = models.CharField(max_length=40, unique=True, db_index=True)
    order = models.ForeignKey(
        Order,
        on_delete=models.CASCADE,
        related_name="refunds",
    )
    seller_order = models.ForeignKey(
        SellerOrder,
        on_delete=models.CASCADE,
        related_name="refunds",
    )
    return_request = models.OneToOneField(
        ReturnRequest,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="refund_record",
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    refund_method = models.CharField(
        max_length=25,
        choices=RefundMethod.choices,
        default=RefundMethod.MANUAL_ADMIN,
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PROCESSED,
    )
    provider_refund_id = models.CharField(max_length=120, blank=True)
    processed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="processed_refunds",
    )
    notes = models.TextField(blank=True)

    class Meta:
        verbose_name = "Refund Record"
        verbose_name_plural = "Refund Records"
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.refund_number} — ₹{self.amount} ({self.get_refund_method_display()})"

    def save(self, *args, **kwargs):
        if not self.refund_number:
            self.refund_number = f"RFD-{secrets.token_hex(4).upper()}"
        super().save(*args, **kwargs)


class SellerLedgerEntry(TimeStampedModel):
    """
    Immutable double-entry-style seller financial ledger record.
    Never overwrites historical earnings; records credits, commissions, refunds, and payouts.
    """

    class EntryType(models.TextChoices):
        SALE_CREDIT = "SALE_CREDIT", "Order Sale Credit"
        REFUND_DEBIT = "REFUND_DEBIT", "Return / Cancellation Debit"
        PAYOUT_DEBIT = "PAYOUT_DEBIT", "Seller Payout Released"
        ADJUSTMENT = "ADJUSTMENT", "Platform Adjustment"

    class BalanceStatus(models.TextChoices):
        PENDING = "PENDING", "Pending Fulfillment"
        AVAILABLE = "AVAILABLE", "Available Balance"
        SETTLED = "SETTLED", "Settled / Paid Out"

    seller = models.ForeignKey(
        SellerProfile,
        on_delete=models.PROTECT,
        related_name="ledger_entries",
    )
    seller_order = models.ForeignKey(
        SellerOrder,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="ledger_entries",
    )
    return_request = models.ForeignKey(
        ReturnRequest,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="ledger_entries",
    )
    entry_type = models.CharField(
        max_length=25,
        choices=EntryType.choices,
        db_index=True,
    )
    balance_status = models.CharField(
        max_length=20,
        choices=BalanceStatus.choices,
        default=BalanceStatus.PENDING,
        db_index=True,
    )
    gross_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    discount_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    commission_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    net_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    description = models.CharField(max_length=255)

    class Meta:
        verbose_name = "Seller Ledger Entry"
        verbose_name_plural = "Seller Ledger Entries"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["seller", "balance_status", "-created_at"]),
        ]

    def __str__(self):
        return f"{self.seller.store_name} | {self.entry_type}: ₹{self.net_amount}"
