"""Django Admin registrations for Circular Commerce models."""
from django.contrib import admin
from apps.circular.models import (
    MarketplaceCreditTransaction,
    TradeInImage,
    TradeInInspection,
    TradeInOffer,
    TradeInRequest,
    ValuationRule,
)


@admin.register(ValuationRule)
class ValuationRuleAdmin(admin.ModelAdmin):
    list_display = (
        "category",
        "max_reference_cap",
        "like_new_multiplier",
        "good_multiplier",
        "damaged_multiplier",
        "defect_penalty_percent",
    )


@admin.register(TradeInRequest)
class TradeInRequestAdmin(admin.ModelAdmin):
    list_display = (
        "request_number",
        "customer",
        "brand",
        "model_name",
        "declared_condition",
        "estimated_min_value",
        "estimated_max_value",
        "assigned_seller",
        "status",
    )
    list_filter = ("status", "declared_condition", "category")
    search_fields = ("request_number", "brand", "model_name", "customer__username")


admin.site.register(TradeInImage)
admin.site.register(TradeInInspection)
admin.site.register(TradeInOffer)


@admin.register(MarketplaceCreditTransaction)
class MarketplaceCreditTransactionAdmin(admin.ModelAdmin):
    list_display = (
        "transaction_number",
        "customer",
        "entry_type",
        "status",
        "amount",
        "balance_after",
        "created_at",
    )
    list_filter = ("entry_type", "status")
    search_fields = ("transaction_number", "customer__username", "description")

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
