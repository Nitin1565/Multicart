"""URL configuration for Orders app."""
from django.urls import path
from apps.orders import views

app_name = "orders"

urlpatterns = [
    # Customer Order Routes
    path("my-orders/", views.customer_order_list_view, name="customer_order_list"),
    path(
        "confirmation/<str:order_number>/",
        views.order_confirmation_view,
        name="order_confirmation",
    ),
    path(
        "sub-order/<int:seller_order_id>/cancel/",
        views.customer_cancel_seller_order_view,
        name="customer_cancel_seller_order",
    ),
    # Seller Fulfillment Routes (must precede <str:order_number>/ wildcard)
    path("seller/orders/", views.seller_order_list_view, name="seller_order_list"),
    path(
        "seller/orders/<int:seller_order_id>/status/",
        views.seller_order_status_update_view,
        name="seller_order_status_update",
    ),
    path(
        "seller/orders/<str:seller_order_number>/",
        views.seller_order_detail_view,
        name="seller_order_detail",
    ),
    # Customer Parent Order Detail
    path("<str:order_number>/", views.customer_order_detail_view, name="customer_order_detail"),
]
