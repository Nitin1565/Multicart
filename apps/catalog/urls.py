"""URL configuration for Catalog app."""
from django.urls import path
from apps.catalog import views

app_name = "catalog"

urlpatterns = [
    # Seller Product Management (Ownership Enforced — must precede seller/<slug:slug>/)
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
        "seller/gallery/<int:image_id>/delete/",
        views.seller_gallery_image_delete_view,
        name="seller_gallery_image_delete",
    ),
    # Public Marketplace Catalog
    path("products/", views.product_list_view, name="product_list"),
    path("category/<slug:slug>/", views.category_detail_view, name="category_detail"),
    path("seller/<slug:slug>/", views.seller_storefront_view, name="seller_storefront"),
    path("product/<slug:slug>/", views.product_detail_view, name="product_detail"),
    path("product/<slug:slug>/review/", views.submit_review_view, name="submit_review"),
]
