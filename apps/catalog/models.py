"""
Catalog models for MultiCart: Category, Product, ProductImage, ProductVariant,
InventoryTransaction, WishlistItem, and Review.
Enforces seller/category PROTECT relationships, image validation, and SQLite indexes.
"""
from decimal import Decimal
import secrets
from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Avg
from django.utils.text import slugify
from apps.accounts.models import SellerProfile
from apps.core.models import TimeStampedModel
from apps.core.validators import validate_product_image


class Category(TimeStampedModel):
    """Product category with optional hierarchical parent category."""

    name = models.CharField(max_length=120, unique=True)
    slug = models.SlugField(max_length=140, unique=True, blank=True)
    parent = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="subcategories",
    )
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        verbose_name = "Category"
        verbose_name_plural = "Categories"
        ordering = ["name"]

    def __str__(self):
        if self.parent:
            return f"{self.parent.name} > {self.name}"
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            base_slug = slugify(self.name) or "category"
            slug = base_slug
            counter = 1
            while Category.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base_slug}-{counter}"
                counter += 1
            self.slug = slug
        super().save(*args, **kwargs)


class Product(TimeStampedModel):
    """
    Seller-owned marketplace product supporting New, Used, and Refurbished listings.
    Uses models.PROTECT on seller and category to preserve historical order integrity.
    """

    class Condition(models.TextChoices):
        NEW = "NEW", "Brand New"
        USED = "USED", "Pre-Owned / Used"
        REFURBISHED = "REFURBISHED", "Certified Refurbished"

    class RefurbishedGrade(models.TextChoices):
        LIKE_NEW = "LIKE_NEW", "Like New"
        EXCELLENT = "EXCELLENT", "Excellent"
        GOOD = "GOOD", "Good"
        FAIR = "FAIR", "Fair"

    seller = models.ForeignKey(
        SellerProfile,
        on_delete=models.PROTECT,
        related_name="products",
    )
    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name="products",
    )
    name = models.CharField(max_length=200)
    slug = models.SlugField(max_length=220, unique=True, blank=True)
    sku = models.CharField(max_length=64, blank=True, db_index=True)
    description = models.TextField()
    specifications = models.JSONField(
        default=dict,
        blank=True,
        help_text="Structured key-value product specifications for side-by-side comparison.",
    )
    price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    stock = models.PositiveIntegerField(default=0)
    low_stock_threshold = models.PositiveIntegerField(
        default=5,
        help_text="Seller alert threshold when product stock falls to or below this level.",
    )
    image = models.ImageField(
        upload_to="products/%Y/%m/",
        blank=True,
        null=True,
        validators=[validate_product_image],
    )
    is_active = models.BooleanField(default=True, db_index=True)
    is_approved_by_admin = models.BooleanField(
        default=True,
        db_index=True,
        help_text="Admin moderation state; if False, product is hidden from marketplace.",
    )
    condition = models.CharField(
        max_length=20,
        choices=Condition.choices,
        default=Condition.NEW,
        db_index=True,
    )
    refurbished_grade = models.CharField(
        max_length=20,
        choices=RefurbishedGrade.choices,
        blank=True,
    )
    original_model = models.CharField(max_length=150, blank=True)
    inspection_summary = models.TextField(blank=True)
    warranty_months = models.PositiveIntegerField(default=0)
    is_return_eligible = models.BooleanField(default=True)

    class Meta:
        verbose_name = "Product"
        verbose_name_plural = "Products"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["seller", "is_active"]),
            models.Index(fields=["category", "is_active"]),
            models.Index(fields=["price"]),
        ]

    def __str__(self):
        return f"{self.name} ({self.seller.store_name})"

    @property
    def is_purchasable(self) -> bool:
        """Return True if product can be added to cart or checked out."""
        has_stock = self.stock > 0 or self.variants.filter(is_active=True, stock__gt=0).exists()
        return (
            self.is_active
            and self.is_approved_by_admin
            and has_stock
            and self.seller.is_approved
            and self.category.is_active
        )

    @property
    def total_available_stock(self) -> int:
        active_variants = list(self.variants.filter(is_active=True))
        if active_variants:
            return sum(v.stock for v in active_variants)
        return self.stock

    @property
    def is_low_stock(self) -> bool:
        return self.total_available_stock <= self.low_stock_threshold

    @property
    def average_rating(self) -> float:
        agg = self.reviews.filter(is_approved=True).aggregate(avg=Avg("rating"))
        return round(float(agg["avg"] or 0.0), 1)

    @property
    def review_count(self) -> int:
        return self.reviews.filter(is_approved=True).count()

    def save(self, *args, **kwargs):
        if not self.slug:
            base_slug = slugify(self.name) or "product"
            slug = base_slug
            counter = 1
            while Product.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base_slug}-{counter}"
                counter += 1
            self.slug = slug
        if not self.sku:
            prefix = slugify(self.seller.store_name)[:3].upper() or "MC"
            self.sku = f"{prefix}-{self.slug[:12].upper()}"
        # Pending/unapproved sellers cannot activate products
        if not self.seller.is_approved:
            self.is_active = False
        super().save(*args, **kwargs)


class ProductImage(TimeStampedModel):
    """Additional gallery images for a Product."""

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="gallery_images",
    )
    image = models.ImageField(
        upload_to="products/gallery/%Y/%m/",
        validators=[validate_product_image],
    )
    alt_text = models.CharField(max_length=150, blank=True)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        verbose_name = "Product Image"
        verbose_name_plural = "Product Images"
        ordering = ["sort_order", "id"]

    def __str__(self):
        return f"Gallery Image for {self.product.name}"


class ProductVariant(TimeStampedModel):
    """
    Optional configurable product variant (e.g., Size/Color, RAM/Storage)
    with independent SKU, price override, stock count, and optional image.
    """

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="variants",
    )
    name = models.CharField(max_length=120, help_text="Display name, e.g., 'Black / Large' or '16GB / 512GB'")
    sku = models.CharField(max_length=64, unique=True, blank=True)
    attributes = models.JSONField(default=dict, blank=True)
    price_override = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    stock = models.PositiveIntegerField(default=0)
    image = models.ImageField(
        upload_to="products/variants/%Y/%m/",
        blank=True,
        null=True,
        validators=[validate_product_image],
    )
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        verbose_name = "Product Variant"
        verbose_name_plural = "Product Variants"
        ordering = ["id"]

    def __str__(self):
        return f"{self.product.name} — {self.name}"

    @property
    def effective_price(self) -> Decimal:
        if self.price_override is not None:
            return self.price_override
        return self.product.price

    def save(self, *args, **kwargs):
        if not self.sku:
            base = slugify(f"{self.product.sku}-{self.name}")[:20].upper() or "VAR"
            self.sku = f"{base}-{secrets.token_hex(2).upper()}"
        super().save(*args, **kwargs)


class InventoryTransaction(TimeStampedModel):
    """Immutable inventory movement ledger tracking every stock change."""

    class Reason(models.TextChoices):
        INITIAL = "INITIAL", "Initial Stock"
        RESTOCK = "RESTOCK", "Seller Restock"
        SALE = "SALE", "Customer Purchase Deduction"
        RETURN = "RETURN", "Return Restock"
        CANCELLATION_RESTOCK = "CANCELLATION_RESTOCK", "Order Cancellation / Rejection Restock"
        DAMAGE = "DAMAGE", "Damaged / Write-Off"
        MANUAL_ADJUSTMENT = "MANUAL_ADJUSTMENT", "Manual Seller Adjustment"

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="inventory_transactions",
    )
    variant = models.ForeignKey(
        ProductVariant,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="inventory_transactions",
    )
    quantity_change = models.IntegerField()
    stock_after = models.PositiveIntegerField()
    reason = models.CharField(max_length=30, choices=Reason.choices, db_index=True)
    note = models.CharField(max_length=255, blank=True)
    reference_order = models.CharField(max_length=64, blank=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="inventory_movements",
    )

    class Meta:
        verbose_name = "Inventory Transaction"
        verbose_name_plural = "Inventory Transactions"
        ordering = ["-created_at", "-id"]

    def __str__(self):
        sign = "+" if self.quantity_change > 0 else ""
        return f"{self.product.name} ({sign}{self.quantity_change}) -> {self.stock_after} [{self.reason}]"


class WishlistItem(TimeStampedModel):
    """Customer wishlist item supporting named lists and price-drop/restock alerts."""

    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="wishlist_items",
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="wishlisted_by",
    )
    list_name = models.CharField(max_length=80, default="Saved Items")
    price_at_addition = models.DecimalField(max_digits=10, decimal_places=2)
    notify_on_price_drop = models.BooleanField(default=True)
    notify_on_restock = models.BooleanField(default=True)

    class Meta:
        verbose_name = "Wishlist Item"
        verbose_name_plural = "Wishlist Items"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["customer", "product"],
                name="unique_customer_wishlist_product",
            )
        ]

    def __str__(self):
        return f"{self.customer.username} saved {self.product.name}"

    @property
    def has_price_dropped(self) -> bool:
        return self.product.price < self.price_at_addition

    @property
    def price_drop_amount(self) -> Decimal:
        if self.has_price_dropped:
            return (self.price_at_addition - self.product.price).quantize(Decimal("0.01"))
        return Decimal("0.00")


class Review(TimeStampedModel):
    """Customer product review with verified purchase indicator, image, seller reply, and moderation."""

    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="reviews",
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="reviews",
    )
    rating = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    comment = models.TextField(max_length=1500)
    image = models.ImageField(
        upload_to="reviews/%Y/%m/",
        blank=True,
        null=True,
        validators=[validate_product_image],
    )
    is_verified_purchase = models.BooleanField(default=False)
    seller_response = models.TextField(max_length=1000, blank=True)
    seller_responded_at = models.DateTimeField(null=True, blank=True)
    is_reported = models.BooleanField(default=False, db_index=True)
    report_reason = models.CharField(max_length=255, blank=True)
    is_approved = models.BooleanField(default=True, db_index=True)

    class Meta:
        verbose_name = "Product Review"
        verbose_name_plural = "Product Reviews"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["customer", "product"],
                name="unique_customer_product_review",
            )
        ]

    def __str__(self):
        return f"{self.product.name} — {self.rating}/5 by {self.customer.username}"
