"""URL configuration for Cart app."""
from django.urls import path
from apps.cart import views

app_name = "cart"

urlpatterns = [
    path("", views.cart_detail_view, name="cart_detail"),
    path("add/<int:product_id>/", views.cart_add_view, name="cart_add"),
    path("item/<int:item_id>/update/", views.cart_update_view, name="cart_update"),
    path("item/<int:item_id>/remove/", views.cart_remove_view, name="cart_remove"),
    path("checkout/", views.checkout_view, name="checkout"),
]
