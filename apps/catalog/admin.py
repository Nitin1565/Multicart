"""Django Admin registration for Category, Product, Variants, Inventory, Wishlist, and Review."""
from django.contrib import admin
from apps.catalog.models import (
    Category,
    InventoryTransaction,
    Product,
    ProductImage,
    ProductVariant,
    Review,
    WishlistItem,
)


class ProductImageInline(admin.TabularInline):
    model = ProductImage
    extra = 1


class ProductVariantInline(admin.TabularInline):
    model = ProductVariant
    extra = 0


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "parent", "is_active", "created_at")
    list_filter = ("is_active", "parent")
    search_fields = ("name", "slug")
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "seller",
        "category",
        "price",
        "stock",
        "is_active",
        "is_approved_by_admin",
        "created_at",
    )
    list_filter = ("is_active", "is_approved_by_admin", "category", "seller")
    search_fields = ("name", "slug", "sku", "seller__store_name")
    prepopulated_fields = {"slug": ("name",)}
    inlines = [ProductVariantInline, ProductImageInline]


@admin.register(ProductVariant)
class ProductVariantAdmin(admin.ModelAdmin):
    list_display = ("product", "name", "sku", "price_override", "stock", "is_active")
    list_filter = ("is_active",)
    search_fields = ("product__name", "name", "sku")


@admin.register(InventoryTransaction)
class InventoryTransactionAdmin(admin.ModelAdmin):
    list_display = ("product", "variant", "quantity_change", "stock_after", "reason", "reference_order", "created_at")
    list_filter = ("reason", "created_at")
    search_fields = ("product__name", "reference_order", "note")


@admin.register(WishlistItem)
class WishlistItemAdmin(admin.ModelAdmin):
    list_display = ("customer", "product", "list_name", "price_at_addition", "created_at")
    search_fields = ("customer__username", "product__name", "list_name")


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ("product", "customer", "rating", "is_verified_purchase", "is_reported", "is_approved", "created_at")
    list_filter = ("rating", "is_verified_purchase", "is_reported", "is_approved")
    search_fields = ("product__name", "customer__username", "comment")
