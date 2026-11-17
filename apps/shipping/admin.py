"""Django Admin registration for Shipment."""
from django.contrib import admin
from apps.shipping.models import Shipment


@admin.register(Shipment)
class ShipmentAdmin(admin.ModelAdmin):
    list_display = (
        "seller_order",
        "carrier_name",
        "tracking_number",
        "status",
        "shipped_at",
        "delivered_at",
    )
    list_filter = ("status",)
    search_fields = (
        "seller_order__seller_order_number",
        "carrier_name",
        "tracking_number",
    )
