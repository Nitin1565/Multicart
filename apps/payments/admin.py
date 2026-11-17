"""Django Admin registration for Payment."""
from django.contrib import admin
from apps.payments.models import Payment


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = (
        "order",
        "provider",
        "provider_order_id",
        "provider_payment_id",
        "amount",
        "status",
        "created_at",
    )
    list_filter = ("provider", "status", "created_at")
    search_fields = (
        "order__order_number",
        "provider_order_id",
        "provider_payment_id",
        "idempotency_key",
    )
