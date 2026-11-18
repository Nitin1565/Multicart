"""
Customer and Seller Order Management, Tracking Timeline, Returns & Refunds,
and PDF Invoice / Packing Slip views for MultiCart.
Enforces strict object-level ownership on every query.
"""
from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST
from apps.core.permissions import approved_seller_required, customer_required
from apps.orders.invoices import build_customer_invoice_pdf, build_seller_packing_slip_pdf
from apps.orders.models import Order, OrderItem, ReturnRequest, SellerOrder
from apps.orders.services import (
    OrderStatusError,
    OrderStatusService,
    ReturnError,
    ReturnService,
)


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
    and each independent SellerOrder with status timeline, shipment tracking,
    return eligibility, and cancellation controls.
    """
    order = get_object_or_404(
        Order.objects.prefetch_related(
            "seller_orders__seller",
            "seller_orders__items__product",
            "seller_orders__shipment",
            "seller_orders__status_history__actor",
            "seller_orders__return_requests",
            "payments",
            "refunds",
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


@customer_required
def customer_order_invoice_pdf_view(request, order_number: str):
    """Download PDF Invoice for a customer's own Parent Order."""
    order = get_object_or_404(
        Order.objects.prefetch_related("seller_orders__seller", "seller_orders__items"),
        order_number=order_number,
        customer=request.user,
    )
    pdf_bytes = build_customer_invoice_pdf(order)
    response = HttpResponse(pdf_bytes, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="Invoice-{order.order_number}.pdf"'
    return response


# ==============================================================================
# Customer Returns & Refunds
# ==============================================================================


@customer_required
def customer_return_list_view(request):
    """List return requests submitted by the authenticated customer."""
    returns = (
        ReturnRequest.objects.filter(customer=request.user)
        .select_related("seller_order", "seller_order__order", "seller_order__seller", "order_item")
        .order_by("-created_at")
    )
    return render(request, "orders/customer_returns.html", {"return_requests": returns})


@customer_required
def customer_request_return_view(request, order_item_id: int):
    """Submit a return request for an eligible delivered OrderItem."""
    order_item = get_object_or_404(
        OrderItem.objects.select_related("seller_order", "seller_order__order", "seller_order__seller"),
        pk=order_item_id,
        seller_order__order__customer=request.user,
    )
    if request.method == "POST":
        try:
            quantity = int(request.POST.get("quantity", "1"))
        except ValueError:
            quantity = 0
        reason = request.POST.get("reason", ReturnRequest.Reason.DEFECTIVE)
        description = request.POST.get("description", "").strip()
        image = request.FILES.get("image")

        try:
            ret = ReturnService.create_return_request(
                customer=request.user,
                order_item_id=order_item.id,
                quantity=quantity,
                reason=reason,
                description=description,
                image=image,
            )
            messages.success(
                request,
                f"Return request {ret.return_number} submitted for {ret.quantity} unit(s) "
                f"(Estimated refund: ₹{ret.refund_amount:.2f}).",
            )
            return redirect("orders:customer_return_list")
        except ReturnError as exc:
            messages.error(request, str(exc))

    return render(
        request,
        "orders/customer_return_form.html",
        {
            "order_item": order_item,
            "reason_choices": ReturnRequest.Reason.choices,
        },
    )


@customer_required
@require_POST
def customer_cancel_return_view(request, return_id: int):
    """Allow customer to withdraw a pending return request."""
    try:
        ret = ReturnService.cancel_return_by_customer(request.user, return_id)
        messages.info(request, f"Return request {ret.return_number} has been cancelled.")
    except ReturnError as exc:
        messages.error(request, str(exc))
    return redirect("orders:customer_return_list")


# ==============================================================================
# Seller-Specific Order, Packing Slip & Return Management (Strictly Isolated)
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
            "items__product", "status_history__actor", "return_requests"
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
    tracking_url = request.POST.get("tracking_url", "").strip()
    est_date_raw = request.POST.get("estimated_delivery_date", "").strip()
    est_date = parse_date(est_date_raw) if est_date_raw else None

    try:
        seller_order = OrderStatusService.update_status_by_seller(
            seller_profile=seller,
            seller_order_id=seller_order_id,
            new_status=new_status,
            reason=reason,
            carrier_name=carrier_name,
            tracking_number=tracking_number,
            tracking_url=tracking_url,
            estimated_delivery_date=est_date,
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


@approved_seller_required
def seller_packing_slip_pdf_view(request, seller_order_number: str):
    """Download PDF Packing Slip for a SellerOrder owned by request.user.seller_profile."""
    seller = request.user.seller_profile
    seller_order = get_object_or_404(
        SellerOrder.objects.select_related("order", "seller").prefetch_related("items"),
        seller_order_number=seller_order_number,
        seller=seller,
    )
    pdf_bytes = build_seller_packing_slip_pdf(seller_order)
    response = HttpResponse(pdf_bytes, content_type="application/pdf")
    response["Content-Disposition"] = (
        f'attachment; filename="PackingSlip-{seller_order.seller_order_number}.pdf"'
    )
    return response


@approved_seller_required
def seller_return_list_view(request):
    """List return requests belonging exclusively to the logged-in seller's sub-orders."""
    seller = request.user.seller_profile
    returns = (
        ReturnRequest.objects.filter(seller_order__seller=seller)
        .select_related("seller_order", "order_item", "customer")
        .order_by("-created_at")
    )
    return render(
        request,
        "seller/return_list.html",
        {
            "seller": seller,
            "return_requests": returns,
        },
    )


@approved_seller_required
@require_POST
def seller_return_action_view(request, return_id: int):
    """Allow seller to approve, reject, or confirm receipt & refund of their own return request."""
    seller = request.user.seller_profile
    action = request.POST.get("action", "").lower().strip()
    note = request.POST.get("note", "").strip()
    restock = request.POST.get("restock", "1") == "1"

    try:
        if action in {"approve", "reject"}:
            ret = ReturnService.seller_respond_return(seller, return_id, action, note=note)
            messages.success(
                request,
                f"Return {ret.return_number} marked as {ret.get_status_display()}.",
            )
        elif action == "refund":
            ret = ReturnService.process_return_refund(
                actor=request.user,
                return_id=return_id,
                restock=restock,
                note=note,
                is_admin_override=False,
            )
            messages.success(
                request,
                f"Return {ret.return_number} marked REFUNDED (₹{ret.refund_amount:.2f}).",
            )
        else:
            messages.error(request, "Invalid return action.")
    except ReturnError as exc:
        messages.error(request, str(exc))

    return redirect("orders:seller_return_list")
