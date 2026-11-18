"""Django Admin registration for Order, SellerOrder, OrderItem, Coupon, ReturnRequest, and History."""
from django.contrib import admin
from apps.orders.models import (
    Coupon,
    CouponUsage,
    Order,
    OrderItem,
    OrderStatusHistory,
    ReturnRequest,
    SellerOrder,
)


class SellerOrderInline(admin.TabularInline):
    model = SellerOrder
    extra = 0
    readonly_fields = (
        "seller_order_number",
        "seller",
        "subtotal",
        "discount_amount",
        "shipping_total",
        "tax_amount",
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
        "variant",
        "product_name_snapshot",
        "variant_name_snapshot",
        "product_sku_snapshot",
        "unit_price",
        "quantity",
        "returned_quantity",
        "line_total",
    )


class OrderStatusHistoryInline(admin.TabularInline):
    model = OrderStatusHistory
    extra = 0
    readonly_fields = ("previous_status", "new_status", "actor", "note", "created_at")


@admin.register(Coupon)
class CouponAdmin(admin.ModelAdmin):
    list_display = ("code", "discount_type", "discount_value", "seller", "times_used", "usage_limit", "is_active")
    list_filter = ("discount_type", "is_active", "first_order_only", "seller")
    search_fields = ("code", "description")


@admin.register(CouponUsage)
class CouponUsageAdmin(admin.ModelAdmin):
    list_display = ("coupon", "customer", "order", "discount_applied", "created_at")
    search_fields = ("coupon__code", "customer__username", "order__order_number")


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
        "discount_amount",
        "commission_amount",
        "seller_net_amount",
        "status",
        "is_restocked",
        "created_at",
    )
    list_filter = ("status", "is_restocked", "seller")
    search_fields = ("seller_order_number", "order__order_number", "seller__store_name")
    inlines = [OrderItemInline, OrderStatusHistoryInline]


@admin.register(ReturnRequest)
class ReturnRequestAdmin(admin.ModelAdmin):
    list_display = ("return_number", "seller_order", "order_item", "customer", "quantity", "refund_amount", "status", "created_at")
    list_filter = ("status", "reason", "created_at")
    search_fields = ("return_number", "seller_order__seller_order_number", "customer__username")
