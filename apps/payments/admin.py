"""Django Admin registration for Payment, RefundRecord, and SellerLedgerEntry."""
from django.contrib import admin
from apps.payments.models import Payment, RefundRecord, SellerLedgerEntry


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


@admin.register(RefundRecord)
class RefundRecordAdmin(admin.ModelAdmin):
    list_display = ("refund_number", "order", "seller_order", "amount", "refund_method", "status", "created_at")
    list_filter = ("refund_method", "status", "created_at")
    search_fields = ("refund_number", "order__order_number", "seller_order__seller_order_number")


@admin.register(SellerLedgerEntry)
class SellerLedgerEntryAdmin(admin.ModelAdmin):
    list_display = ("seller", "entry_type", "balance_status", "gross_amount", "commission_amount", "net_amount", "created_at")
    list_filter = ("entry_type", "balance_status", "seller")
    search_fields = ("seller__store_name", "description")
