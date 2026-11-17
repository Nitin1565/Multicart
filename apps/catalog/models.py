"""
Catalog models for MultiCart: Category, Product, ProductImage, and Review.
Enforces seller/category PROTECT relationships, image validation, and SQLite indexes.
"""
from decimal import Decimal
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
    Seller-owned marketplace product.
    Uses models.PROTECT on seller and category to preserve historical order integrity.
    """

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
    price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    stock = models.PositiveIntegerField(default=0)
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
        return (
            self.is_active
            and self.is_approved_by_admin
            and self.stock > 0
            and self.seller.is_approved
            and self.category.is_active
        )

    @property
    def average_rating(self) -> float:
        agg = self.reviews.aggregate(avg=Avg("rating"))
        return round(float(agg["avg"] or 0.0), 1)

    @property
    def review_count(self) -> int:
        return self.reviews.count()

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


class Review(TimeStampedModel):
    """Customer product review (1 review per customer per product)."""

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
    is_verified_purchase = models.BooleanField(default=False)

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
