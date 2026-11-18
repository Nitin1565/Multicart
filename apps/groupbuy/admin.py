"""Django Admin registrations for Group Buying models."""
from django.contrib import admin
from apps.groupbuy.models import GroupBuyingCampaign, GroupBuyingParticipation


@admin.register(GroupBuyingCampaign)
class GroupBuyingCampaignAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "seller",
        "product",
        "group_price",
        "reference_price",
        "min_participants",
        "max_participants",
        "status",
        "end_at",
    )
    list_filter = ("status", "seller")
    search_fields = ("title", "product__name", "seller__store_name")


@admin.register(GroupBuyingParticipation)
class GroupBuyingParticipationAdmin(admin.ModelAdmin):
    list_display = (
        "campaign",
        "customer",
        "quantity",
        "committed_unit_price",
        "status",
        "payment_due_at",
        "paid_at",
    )
    list_filter = ("status",)
    search_fields = ("campaign__title", "customer__username", "customer__email")
