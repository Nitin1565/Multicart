"""
Custom User and SellerProfile models for MultiCart.
Established prior to initial migration as recommended by Django best practices.
"""
from decimal import Decimal
from django.contrib.auth.models import AbstractUser
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone
from django.utils.text import slugify
from apps.core.models import PlatformSetting, TimeStampedModel


class User(AbstractUser):
    """
    Custom User model supporting Customer, Seller, and Admin roles.
    Includes default shipping address fields for seamless checkout pre-filling.
    """

    class Role(models.TextChoices):
        CUSTOMER = "CUSTOMER", "Customer"
        SELLER = "SELLER", "Seller"
        ADMIN = "ADMIN", "Admin"

    email = models.EmailField("email address", unique=True)
    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.CUSTOMER,
        db_index=True,
    )
    phone = models.CharField(max_length=20, blank=True)

    # Customer default shipping address fields
    address_line1 = models.CharField(max_length=255, blank=True)
    address_line2 = models.CharField(max_length=255, blank=True)
    city = models.CharField(max_length=100, blank=True)
    state = models.CharField(max_length=100, blank=True)
    postal_code = models.CharField(max_length=20, blank=True)
    country = models.CharField(max_length=100, default="India")

    class Meta:
        verbose_name = "User"
        verbose_name_plural = "Users"
        ordering = ["-date_joined"]

    def __str__(self):
        return f"{self.username} ({self.get_role_display()})"

    @property
    def full_name(self) -> str:
        name = f"{self.first_name} {self.last_name}".strip()
        return name or self.username

    @property
    def is_customer(self) -> bool:
        return self.role == self.Role.CUSTOMER

    @property
    def is_seller(self) -> bool:
        return self.role == self.Role.SELLER

    @property
    def is_platform_admin(self) -> bool:
        return self.role == self.Role.ADMIN or self.is_superuser or self.is_staff

    @property
    def is_approved_seller(self) -> bool:
        if not self.is_seller:
            return False
        try:
            return self.seller_profile.is_approved
        except SellerProfile.DoesNotExist:
            return False

    @property
    def is_refurbisher(self) -> bool:
        if not self.is_approved_seller:
            return False
        return self.seller_profile.is_authorized_refurbisher

    def save(self, *args, **kwargs):
        if self.is_superuser and self.role == self.Role.CUSTOMER:
            self.role = self.Role.ADMIN
        if self.email:
            self.email = self.email.lower().strip()
        super().save(*args, **kwargs)


class SellerProfile(TimeStampedModel):
    """
    Independent storefront identity and approval state for a seller on MultiCart.
    Only APPROVED sellers can list active products or receive orders.
    """

    class ApprovalStatus(models.TextChoices):
        PENDING = "PENDING", "Pending Approval"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"
        SUSPENDED = "SUSPENDED", "Suspended"

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="seller_profile",
    )
    store_name = models.CharField(max_length=150, unique=True)
    slug = models.SlugField(max_length=160, unique=True, blank=True)
    description = models.TextField(
        blank=True,
        help_text="Public description shown on your seller storefront.",
    )
    phone = models.CharField(max_length=20)
    business_address = models.TextField(blank=True)
    gst_number = models.CharField(max_length=30, blank=True)
    approval_status = models.CharField(
        max_length=20,
        choices=ApprovalStatus.choices,
        default=ApprovalStatus.PENDING,
        db_index=True,
    )
    rejection_reason = models.TextField(blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    commission_rate_override = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[
            MinValueValidator(Decimal("0.00")),
            MaxValueValidator(Decimal("50.00")),
        ],
        help_text="Optional seller-specific commission % override. Leave blank to use platform default.",
    )
    low_stock_threshold = models.PositiveIntegerField(
        default=5,
        help_text="Default low-stock threshold for seller dashboard alerts.",
    )
    is_authorized_refurbisher = models.BooleanField(
        default=False,
        db_index=True,
        help_text="Admin authorization allowing this seller to inspect trade-ins and list refurbished products.",
    )

    class Meta:
        verbose_name = "Seller Profile"
        verbose_name_plural = "Seller Profiles"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["approval_status", "slug"]),
        ]

    def __str__(self):
        return f"{self.store_name} ({self.get_approval_status_display()})"

    @property
    def is_approved(self) -> bool:
        return self.approval_status == self.ApprovalStatus.APPROVED

    @property
    def effective_commission_rate(self) -> Decimal:
        """Return seller-specific commission rate override if set, otherwise platform default."""
        if self.commission_rate_override is not None:
            return self.commission_rate_override
        return PlatformSetting.get_solo().commission_percent

    def approve(self):
        """Mark the seller profile as APPROVED and record timestamp."""
        self.approval_status = self.ApprovalStatus.APPROVED
        self.rejection_reason = ""
        self.approved_at = timezone.now()
        self.save(update_fields=["approval_status", "rejection_reason", "approved_at", "updated_at"])

    def reject(self, reason: str = ""):
        """Mark the seller profile as REJECTED and deactivate any active products."""
        self.approval_status = self.ApprovalStatus.REJECTED
        if reason:
            self.rejection_reason = reason
        self.save(update_fields=["approval_status", "rejection_reason", "updated_at"])
        self._deactivate_seller_products()

    def suspend(self, reason: str = ""):
        """Mark the seller profile as SUSPENDED and deactivate any active products."""
        self.approval_status = self.ApprovalStatus.SUSPENDED
        if reason:
            self.rejection_reason = reason
        self.save(update_fields=["approval_status", "rejection_reason", "updated_at"])
        self._deactivate_seller_products()

    def _deactivate_seller_products(self):
        """Ensure non-approved sellers have no active marketplace listings."""
        if hasattr(self, "products"):
            self.products.filter(is_active=True).update(is_active=False)

    def save(self, *args, **kwargs):
        if not self.slug:
            base_slug = slugify(self.store_name) or f"seller-{self.user_id}"
            if base_slug in {"products", "gallery"}:
                base_slug = f"store-{base_slug}"
            slug = base_slug
            counter = 1
            while SellerProfile.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base_slug}-{counter}"
                counter += 1
            self.slug = slug
        super().save(*args, **kwargs)
