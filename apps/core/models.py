"""Core models including abstract base classes and singleton PlatformSetting."""
from decimal import Decimal
from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class TimeStampedModel(models.Model):
    """Abstract base class with created_at and updated_at timestamps."""

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class PlatformSetting(TimeStampedModel):
    """
    Singleton configuration record managed by platform administrators.
    Controls marketplace commission percentage and shipping defaults.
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
