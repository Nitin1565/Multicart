"""URL configuration for Shipping app."""
from django.urls import path
from apps.shipping import views

app_name = "shipping"

urlpatterns = [
    path(
        "seller-order/<int:seller_order_id>/update/",
        views.update_shipment_tracking_view,
        name="update_shipment_tracking",
    ),
]
