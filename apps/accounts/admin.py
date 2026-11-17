"""Django Admin configuration for User and SellerProfile."""
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from apps.accounts.models import SellerProfile, User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("username", "email", "first_name", "last_name", "role", "is_active", "date_joined")
    list_filter = ("role", "is_active", "is_staff", "is_superuser")
    search_fields = ("username", "email", "first_name", "last_name", "phone")
    fieldsets = BaseUserAdmin.fieldsets + (
        (
            "Marketplace Role & Contact",
            {"fields": ("role", "phone")},
        ),
        (
            "Default Shipping Address",
            {
                "fields": (
                    "address_line1",
                    "address_line2",
                    "city",
                    "state",
                    "postal_code",
                    "country",
                )
            },
        ),
    )


@admin.register(SellerProfile)
class SellerProfileAdmin(admin.ModelAdmin):
    list_display = (
        "store_name",
        "user",
        "phone",
        "approval_status",
        "approved_at",
        "created_at",
    )
    list_filter = ("approval_status", "created_at")
    search_fields = ("store_name", "slug", "user__username", "user__email", "phone")
    prepopulated_fields = {"slug": ("store_name",)}
    actions = ["approve_sellers", "reject_sellers", "suspend_sellers"]

    @admin.action(description="Approve selected seller profiles")
    def approve_sellers(self, request, queryset):
        count = 0
        for profile in queryset:
            profile.approve()
            count += 1
        self.message_user(request, f"{count} seller profile(s) marked as APPROVED.")

    @admin.action(description="Reject selected seller profiles")
    def reject_sellers(self, request, queryset):
        count = 0
        for profile in queryset:
            profile.reject("Rejected via Django Admin")
            count += 1
        self.message_user(request, f"{count} seller profile(s) marked as REJECTED.")

    @admin.action(description="Suspend selected seller profiles")
    def suspend_sellers(self, request, queryset):
        count = 0
        for profile in queryset:
            profile.suspend("Suspended via Django Admin")
            count += 1
        self.message_user(request, f"{count} seller profile(s) marked as SUSPENDED.")
