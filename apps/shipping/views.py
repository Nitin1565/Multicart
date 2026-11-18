"""Views for seller shipment & tracking updates."""
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST
from apps.core.permissions import approved_seller_required
from apps.orders.models import SellerOrder
from apps.shipping.models import Shipment


@approved_seller_required
@require_POST
def update_shipment_tracking_view(request, seller_order_id: int):
    """
    Allow an approved seller to update carrier name, tracking number, tracking URL,
    estimated delivery date, and shipment notes for ONLY their own SellerOrder.
    """
    seller = request.user.seller_profile
    seller_order = get_object_or_404(SellerOrder, pk=seller_order_id, seller=seller)
    shipment, _ = Shipment.objects.get_or_create(seller_order=seller_order)

    carrier_name = request.POST.get("carrier_name", "").strip()
    tracking_number = request.POST.get("tracking_number", "").strip()
    tracking_url = request.POST.get("tracking_url", "").strip()
    est_date_raw = request.POST.get("estimated_delivery_date", "").strip()
    shipment_status = request.POST.get("shipment_status", "").strip()
    notes = request.POST.get("notes", "").strip()

    shipment.carrier_name = carrier_name
    shipment.tracking_number = tracking_number
    shipment.tracking_url = tracking_url
    if est_date_raw:
        parsed = parse_date(est_date_raw)
        if parsed:
            shipment.estimated_delivery_date = parsed
    shipment.notes = notes

    if shipment_status in Shipment.Status.values:
        shipment.status = shipment_status
        if shipment_status in {
            Shipment.Status.SHIPPED,
            Shipment.Status.IN_TRANSIT,
            Shipment.Status.OUT_FOR_DELIVERY,
        } and not shipment.shipped_at:
            shipment.shipped_at = timezone.now()
        elif shipment_status == Shipment.Status.DELIVERED and not shipment.delivered_at:
            shipment.delivered_at = timezone.now()

    shipment.save()
    messages.success(
        request,
        f"Shipment tracking updated for sub-order {seller_order.seller_order_number}.",
    )
    return redirect(
        "orders:seller_order_detail",
        seller_order_number=seller_order.seller_order_number,
    )
