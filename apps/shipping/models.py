"""
Shipment model for tracking independent seller sub-order fulfillment.
Linked 1:1 with SellerOrder.
"""
from django.db import models
from apps.core.models import TimeStampedModel
from apps.orders.models import SellerOrder


class Shipment(TimeStampedModel):
    """Tracks carrier, tracking number/URL, dispatch & delivery dates for one SellerOrder."""

    class Status(models.TextChoices):
        NOT_SHIPPED = "NOT_SHIPPED", "Not Shipped"
        SHIPPED = "SHIPPED", "Shipped"
        IN_TRANSIT = "IN_TRANSIT", "In Transit"
        OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY", "Out for Delivery"
        DELIVERED = "DELIVERED", "Delivered"
        LOST = "LOST", "Lost in Transit"

    seller_order = models.OneToOneField(
        SellerOrder,
        on_delete=models.CASCADE,
        related_name="shipment",
    )
    carrier_name = models.CharField(max_length=100, blank=True)
    tracking_number = models.CharField(max_length=100, blank=True, db_index=True)
    tracking_url = models.URLField(blank=True)
    status = models.CharField(
        max_length=25,
        choices=Status.choices,
        default=Status.NOT_SHIPPED,
        db_index=True,
    )
    estimated_delivery_date = models.DateField(null=True, blank=True)
    shipped_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        verbose_name = "Shipment"
        verbose_name_plural = "Shipments"
        ordering = ["-updated_at"]

    def __str__(self):
        return f"Shipment for {self.seller_order.seller_order_number} ({self.get_status_display()})"
