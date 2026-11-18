"""URL configuration for Catalog app."""
from django.urls import path
from apps.catalog import views

app_name = "catalog"

urlpatterns = [
    # Seller Product, Variant & Inventory Ledger Routes (Ownership Enforced — must precede seller/<slug:slug>/)
    path("seller/products/", views.seller_product_list_view, name="seller_product_list"),
    path("seller/products/add/", views.seller_product_create_view, name="seller_product_create"),
    path(
        "seller/products/<int:product_id>/edit/",
        views.seller_product_edit_view,
        name="seller_product_edit",
    ),
    path(
        "seller/products/<int:product_id>/toggle-active/",
        views.seller_product_toggle_active_view,
        name="seller_product_toggle_active",
    ),
    path(
        "seller/products/<int:product_id>/stock/",
        views.seller_product_stock_update_view,
        name="seller_product_stock_update",
    ),
    path(
        "seller/variants/<int:variant_id>/toggle/",
        views.seller_variant_toggle_view,
        name="seller_variant_toggle",
    ),
    path(
        "seller/gallery/<int:image_id>/delete/",
        views.seller_gallery_image_delete_view,
        name="seller_gallery_image_delete",
    ),
    path(
        "seller/inventory/",
        views.seller_inventory_ledger_view,
        name="seller_inventory_ledger",
    ),
    path(
        "seller/inventory/adjust/",
        views.seller_inventory_adjust_view,
        name="seller_inventory_adjust",
    ),
    # Customer Comparison & Wishlist Routes
    path("compare/", views.compare_view, name="compare"),
    path("compare/add/<int:product_id>/", views.compare_add_view, name="compare_add"),
    path("compare/remove/<int:product_id>/", views.compare_remove_view, name="compare_remove"),
    path("compare/clear/", views.compare_clear_view, name="compare_clear"),
    path("wishlist/", views.wishlist_view, name="wishlist"),
    path("wishlist/toggle/<int:product_id>/", views.wishlist_toggle_view, name="wishlist_toggle"),
    path(
        "wishlist/move-to-cart/<int:item_id>/",
        views.wishlist_move_to_cart_view,
        name="wishlist_move_to_cart",
    ),
    # Review Moderation & Seller Replies
    path("review/<int:review_id>/report/", views.report_review_view, name="report_review"),
    path(
        "review/<int:review_id>/reply/",
        views.seller_reply_review_view,
        name="seller_reply_review",
    ),
    # Public Marketplace Catalog
    path("products/", views.product_list_view, name="product_list"),
    path("category/<slug:slug>/", views.category_detail_view, name="category_detail"),
    path("seller/<slug:slug>/", views.seller_storefront_view, name="seller_storefront"),
    path("product/<slug:slug>/", views.product_detail_view, name="product_detail"),
    path("product/<slug:slug>/review/", views.submit_review_view, name="submit_review"),
]
