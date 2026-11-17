"""Django Admin registration for Cart and CartItem."""
from django.contrib import admin
from apps.cart.models import Cart, CartItem


class CartItemInline(admin.TabularInline):
    model = CartItem
    extra = 0


@admin.register(Cart)
class CartAdmin(admin.ModelAdmin):
    list_display = ("customer", "created_at", "updated_at")
    search_fields = ("customer__username", "customer__email")
    inlines = [CartItemInline]
