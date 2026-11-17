"""
Payment model for tracking parent Order payment lifecycle and gateway verification.
"""
from django.db import models
from apps.core.models import TimeStampedModel
from apps.orders.models import Order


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
