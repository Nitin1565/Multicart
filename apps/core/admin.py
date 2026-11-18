"""Admin registration for Core models."""
from django.contrib import admin
from apps.core.models import AdminAuditLog, Notification, PlatformSetting, SupportTicket, TicketMessage


@admin.register(PlatformSetting)
class PlatformSettingAdmin(admin.ModelAdmin):
    list_display = (
        "site_name",
        "commission_percent",
        "tax_percent",
        "return_window_days",
        "default_shipping_fee",
        "free_shipping_threshold",
        "updated_at",
    )

    def has_add_permission(self, request):
        return not PlatformSetting.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("title", "recipient", "category", "is_read", "created_at")
    list_filter = ("category", "is_read", "created_at")
    search_fields = ("title", "message", "recipient__username")


@admin.register(AdminAuditLog)
class AdminAuditLogAdmin(admin.ModelAdmin):
    list_display = ("action", "actor", "target_model", "target_repr", "created_at")
    list_filter = ("action", "target_model", "created_at")
    search_fields = ("action", "target_repr", "actor__username")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class TicketMessageInline(admin.TabularInline):
    model = TicketMessage
    extra = 0


@admin.register(SupportTicket)
class SupportTicketAdmin(admin.ModelAdmin):
    list_display = ("ticket_number", "customer", "category", "subject", "status", "assigned_to", "updated_at")
    list_filter = ("status", "category", "created_at")
    search_fields = ("ticket_number", "subject", "customer__username")
    inlines = [TicketMessageInline]
