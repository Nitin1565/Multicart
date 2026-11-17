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
]
