"""Admin registration for Core models."""
from django.contrib import admin
from apps.core.models import PlatformSetting


@admin.register(PlatformSetting)
class PlatformSettingAdmin(admin.ModelAdmin):
    list_display = (
        "site_name",
        "commission_percent",
        "default_shipping_fee",
        "free_shipping_threshold",
        "support_email",
        "updated_at",
    )

    def has_add_permission(self, request):
        return not PlatformSetting.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False
