"""Django Admin registration for Order, SellerOrder, and OrderItem."""
from django.contrib import admin
from apps.orders.models import Order, OrderItem, SellerOrder


class SellerOrderInline(admin.TabularInline):
    model = SellerOrder
    extra = 0
    readonly_fields = (
        "seller_order_number",
        "seller",
        "subtotal",
        "shipping_total",
        "commission_rate",
        "commission_amount",
        "seller_net_amount",
        "is_restocked",
    )


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = (
        "product",
        "product_name_snapshot",
        "product_sku_snapshot",
        "unit_price",
        "quantity",
        "line_total",
    )


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        "order_number",
        "customer",
        "grand_total",
        "payment_method",
        "payment_status",
        "order_status",
        "created_at",
    )
    list_filter = ("order_status", "payment_status", "payment_method", "created_at")
    search_fields = ("order_number", "customer__username", "customer__email", "shipping_full_name")
    inlines = [SellerOrderInline]


@admin.register(SellerOrder)
class SellerOrderAdmin(admin.ModelAdmin):
    list_display = (
        "seller_order_number",
        "order",
        "seller",
        "subtotal",
        "commission_amount",
        "seller_net_amount",
        "status",
        "is_restocked",
        "created_at",
    )
    list_filter = ("status", "is_restocked", "seller")
    search_fields = ("seller_order_number", "order__order_number", "seller__store_name")
    inlines = [OrderItemInline]
