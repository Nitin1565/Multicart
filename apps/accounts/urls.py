"""URL configuration for Accounts app."""
from django.urls import path
from apps.accounts import views

app_name = "accounts"

urlpatterns = [
    path("register/customer/", views.register_customer_view, name="register_customer"),
    path("register/seller/", views.register_seller_view, name="register_seller"),
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("profile/", views.profile_view, name="profile"),
    path("seller/onboarding/", views.seller_onboarding_view, name="seller_onboarding"),
]
