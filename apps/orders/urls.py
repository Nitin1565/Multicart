"""URL configuration for Orders app."""
from django.urls import path
from apps.orders import views

app_name = "orders"

urlpatterns = [
    # Customer Order & Return Routes
    path("my-orders/", views.customer_order_list_view, name="customer_order_list"),
    path("returns/", views.customer_return_list_view, name="customer_return_list"),
    path(
        "item/<int:order_item_id>/return/",
        views.customer_request_return_view,
        name="customer_request_return",
    ),
    path(
        "returns/<int:return_id>/cancel/",
        views.customer_cancel_return_view,
        name="customer_cancel_return",
    ),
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
    path(
        "<str:order_number>/invoice/pdf/",
        views.customer_order_invoice_pdf_view,
        name="customer_order_invoice_pdf",
    ),
    # Seller Fulfillment, Packing Slip & Return Routes (must precede <str:order_number>/ wildcard)
    path("seller/orders/", views.seller_order_list_view, name="seller_order_list"),
    path("seller/returns/", views.seller_return_list_view, name="seller_return_list"),
    path(
        "seller/returns/<int:return_id>/action/",
        views.seller_return_action_view,
        name="seller_return_action",
    ),
    path(
        "seller/orders/<int:seller_order_id>/status/",
        views.seller_order_status_update_view,
        name="seller_order_status_update",
    ),
    path(
        "seller/orders/<str:seller_order_number>/packing-slip/pdf/",
        views.seller_packing_slip_pdf_view,
        name="seller_packing_slip_pdf",
    ),
    path(
        "seller/orders/<str:seller_order_number>/",
        views.seller_order_detail_view,
        name="seller_order_detail",
    ),
    # Customer Parent Order Detail
    path("<str:order_number>/", views.customer_order_detail_view, name="customer_order_detail"),
]
