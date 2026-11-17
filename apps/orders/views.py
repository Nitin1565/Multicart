"""
Customer and Seller Order Management views for MultiCart.
Enforces strict object-level ownership on every query:
- Customers can view/cancel ONLY their own orders (`customer=request.user`).
- Sellers can view/update ONLY their own SellerOrders (`seller=request.user.seller_profile`).
"""
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from apps.core.permissions import approved_seller_required, customer_required
from apps.orders.models import Order, SellerOrder
from apps.orders.services import OrderStatusError, OrderStatusService


@customer_required
def order_confirmation_view(request, order_number: str):
    """Display post-checkout confirmation showing parent Order and all split SellerOrders."""
    order = get_object_or_404(
        Order.objects.prefetch_related(
            "seller_orders__seller",
            "seller_orders__items",
            "seller_orders__shipment",
        ),
        order_number=order_number,
        customer=request.user,
    )
    return render(request, "orders/order_confirmation.html", {"order": order})


@customer_required
def customer_order_list_view(request):
    """Display the authenticated customer's parent order history."""
    orders = (
        Order.objects.filter(customer=request.user)
        .prefetch_related("seller_orders__seller")
        .order_by("-created_at")
    )
    return render(request, "orders/customer_order_list.html", {"orders": orders})


@customer_required
def customer_order_detail_view(request, order_number: str):
    """
    Display full details of a customer's parent Order, shipping snapshot,
    and each independent SellerOrder with shipment tracking and cancellation controls.
    """
    order = get_object_or_404(
        Order.objects.prefetch_related(
            "seller_orders__seller",
            "seller_orders__items__product",
            "seller_orders__shipment",
            "payments",
        ),
        order_number=order_number,
        customer=request.user,
    )
    return render(request, "orders/customer_order_detail.html", {"order": order})


@customer_required
@require_POST
def customer_cancel_seller_order_view(request, seller_order_id: int):
    """Allow customer to cancel an eligible SellerOrder (NEW or ACCEPTED)."""
    reason = request.POST.get("reason", "").strip()
    try:
        seller_order = OrderStatusService.cancel_seller_order_by_customer(
            customer=request.user,
            seller_order_id=seller_order_id,
            reason=reason,
        )
        messages.success(
            request,
            f"Sub-order {seller_order.seller_order_number} ({seller_order.seller.store_name}) "
            "has been cancelled and product stock has been restored.",
        )
        return redirect("orders:customer_order_detail", order_number=seller_order.order.order_number)
    except OrderStatusError as exc:
        messages.error(request, str(exc))
        next_url = request.POST.get("next") or "orders:customer_order_list"
        return redirect(next_url)


# ==============================================================================
# Seller-Specific Order Management Views (Strictly Isolated by SellerProfile)
# ==============================================================================


@approved_seller_required
def seller_order_list_view(request):
    """List ONLY the incoming SellerOrders belonging to the logged-in seller."""
    seller = request.user.seller_profile
    status_filter = request.GET.get("status", "").upper().strip()

    seller_orders_qs = (
        SellerOrder.objects.filter(seller=seller)
        .select_related("order", "order__customer", "shipment")
        .prefetch_related("items")
        .order_by("-created_at")
    )

    if status_filter in SellerOrder.Status.values:
        seller_orders_qs = seller_orders_qs.filter(status=status_filter)

    return render(
        request,
        "seller/order_list.html",
        {
            "seller": seller,
            "seller_orders": seller_orders_qs,
            "status_filter": status_filter,
            "status_choices": SellerOrder.Status.choices,
        },
    )


@approved_seller_required
def seller_order_detail_view(request, seller_order_number: str):
    """
    Display details of ONE SellerOrder belonging exclusively to `request.user.seller_profile`.
    Other sellers' sub-orders from the same parent Order are never exposed.
    """
    seller = request.user.seller_profile
    seller_order = get_object_or_404(
        SellerOrder.objects.select_related("order", "order__customer", "shipment").prefetch_related(
            "items__product"
        ),
        seller_order_number=seller_order_number,
        seller=seller,
    )
    allowed_transitions = sorted(
        OrderStatusService.ALLOWED_SELLER_TRANSITIONS.get(seller_order.status, set())
    )

    return render(
        request,
        "seller/order_detail.html",
        {
            "seller": seller,
            "seller_order": seller_order,
            "allowed_transitions": allowed_transitions,
        },
    )


@approved_seller_required
@require_POST
def seller_order_status_update_view(request, seller_order_id: int):
    """Transition a SellerOrder status along valid fulfillment workflow edges."""
    seller = request.user.seller_profile
    new_status = request.POST.get("new_status", "").upper().strip()
    reason = request.POST.get("reason", "").strip()
    carrier_name = request.POST.get("carrier_name", "").strip()
    tracking_number = request.POST.get("tracking_number", "").strip()

    try:
        seller_order = OrderStatusService.update_status_by_seller(
            seller_profile=seller,
            seller_order_id=seller_order_id,
            new_status=new_status,
            reason=reason,
            carrier_name=carrier_name,
            tracking_number=tracking_number,
        )
        messages.success(
            request,
            f"Sub-order {seller_order.seller_order_number} status updated to "
            f"'{seller_order.get_status_display()}'.",
        )
        return redirect(
            "orders:seller_order_detail",
            seller_order_number=seller_order.seller_order_number,
        )
    except OrderStatusError as exc:
        messages.error(request, str(exc))
        so = SellerOrder.objects.filter(pk=seller_order_id, seller=seller).first()
        if so:
            return redirect("orders:seller_order_detail", seller_order_number=so.seller_order_number)
        return redirect("orders:seller_order_list")
