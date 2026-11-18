"""URL configuration for Dashboard app."""
from django.urls import path
from apps.dashboard import views

app_name = "dashboard"

urlpatterns = [
    path("customer/", views.customer_overview_view, name="customer_overview"),
    # Seller Hub, Financial Ledger & Reports
    path("seller/", views.seller_overview_view, name="seller_overview"),
    path("seller/finances/", views.seller_finances_view, name="seller_finances"),
    path("seller/export/csv/", views.seller_sales_csv_export_view, name="seller_sales_csv"),
    # Platform Admin Governance Console
    path("admin/", views.admin_overview_view, name="admin_overview"),
    path("admin/sellers/", views.admin_seller_approvals_view, name="admin_seller_approvals"),
    path(
        "admin/sellers/<int:seller_id>/action/",
        views.admin_seller_action_view,
        name="admin_seller_action",
    ),
    path(
        "admin/sellers/<int:seller_id>/commission/",
        views.admin_seller_commission_override_view,
        name="admin_seller_commission_override",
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
    path(
        "admin/export/commission-csv/",
        views.admin_commission_csv_export_view,
        name="admin_commission_csv",
    ),
    path("admin/settings/", views.admin_commission_settings_view, name="admin_settings"),
    path("admin/coupons/", views.admin_coupons_view, name="admin_coupons"),
    path(
        "admin/coupons/<int:coupon_id>/toggle/",
        views.admin_coupon_toggle_view,
        name="admin_coupon_toggle",
    ),
    path("admin/reviews/", views.admin_reviews_view, name="admin_reviews"),
    path(
        "admin/reviews/<int:review_id>/moderate/",
        views.admin_review_moderate_view,
        name="admin_review_moderate",
    ),
    path("admin/returns/", views.admin_returns_view, name="admin_returns"),
    path(
        "admin/returns/<int:return_id>/resolve/",
        views.admin_return_resolve_view,
        name="admin_return_resolve",
    ),
    path("admin/tickets/", views.admin_tickets_view, name="admin_tickets"),
    path(
        "admin/tickets/<str:ticket_number>/",
        views.admin_ticket_detail_view,
        name="admin_ticket_detail",
    ),
    path("admin/audit-logs/", views.admin_audit_logs_view, name="admin_audit_logs"),
]
