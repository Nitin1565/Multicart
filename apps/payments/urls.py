"""URL configuration for Payments app."""
from django.urls import path
from apps.payments import views

app_name = "payments"

urlpatterns = [
    path("razorpay/<str:order_number>/", views.razorpay_pay_view, name="razorpay_pay"),
    path(
        "razorpay/<str:order_number>/upi-pay/",
        views.razorpay_upi_submit_view,
        name="razorpay_upi_submit",
    ),
    path(
        "razorpay/<str:order_number>/verify/",
        views.razorpay_verify_view,
        name="razorpay_verify",
    ),
    path(
        "razorpay/<str:order_number>/fail/",
        views.razorpay_simulate_failure_view,
        name="razorpay_fail",
    ),
]
