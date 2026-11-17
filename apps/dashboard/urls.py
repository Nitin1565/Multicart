"""URL configuration for Dashboard app."""
from django.urls import path
from apps.dashboard import views

app_name = "dashboard"

urlpatterns = [
    path("customer/", views.customer_overview_view, name="customer_overview"),
    path("seller/", views.seller_overview_view, name="seller_overview"),
    path("admin/", views.admin_overview_view, name="admin_overview"),
    path("admin/sellers/", views.admin_seller_approvals_view, name="admin_seller_approvals"),
    path(
        "admin/sellers/<int:seller_id>/action/",
        views.admin_seller_action_view,
        name="admin_seller_action",
    ),
    path("admin/products/", views.admin_product_moderation_view, name="admin_products"),
    path(
        "admin/products/<int:product_id>/moderate/",
        views.admin_product_moderate_action_view,
        name="admin_product_moderate",
    ),
    path("admin/categories/", views.admin_categories_view, name="admin_categories"),
    path(
        "admin/categories/<int:category_id>/toggle/",
        views.admin_category_toggle_view,
        name="admin_category_toggle",
    ),
    path("admin/orders/", views.admin_orders_view, name="admin_orders"),
    path("admin/settings/", views.admin_commission_settings_view, name="admin_settings"),
]
