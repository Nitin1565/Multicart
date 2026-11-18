"""
Dashboard views for Customer, Seller (Financial Ledger & Analytics), and
Platform Admin Governance Console (Approvals, Coupons, Reviews, Returns, Disputes, Audit Logs).
"""
import csv
from decimal import Decimal, InvalidOperation
import json
from django.contrib import messages
from django.db.models import Avg, Count, Q, Sum
from django.db.models.functions import TruncDate, TruncMonth
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.dateparse import parse_date
from django.utils.timezone import now
from django.views.decorators.http import require_POST
from apps.accounts.models import SellerProfile, User
from apps.catalog.forms import CategoryForm
from apps.catalog.models import Category, Product, Review
from apps.core.forms import TicketMessageForm
from apps.core.models import AdminAuditLog, Notification, PlatformSetting, SupportTicket
from apps.core.permissions import (
    admin_required,
    approved_seller_required,
    customer_required,
)
from apps.core.services import AuditService, NotificationService
from apps.orders.models import Coupon, Order, OrderItem, ReturnRequest, SellerOrder
from apps.orders.services import ReturnError, ReturnService
from apps.payments.models import Payment, RefundRecord, SellerLedgerEntry


@customer_required
def customer_overview_view(request):
    """Customer workspace overview with order history and spending summary."""
    orders_qs = (
        Order.objects.filter(customer=request.user)
        .prefetch_related("seller_orders__seller")
        .order_by("-created_at")
    )
    total_orders = orders_qs.count()
    total_spent = (
        orders_qs.exclude(order_status=Order.OrderStatus.CANCELLED).aggregate(
            total=Sum("grand_total")
        )["total"]
        or Decimal("0.00")
    )
    recent_orders = list(orders_qs[:5])

    return render(
        request,
        "accounts/customer_dashboard.html",
        {
            "recent_orders": recent_orders,
            "total_orders": total_orders,
            "total_spent": total_spent,
        },
    )


# ==============================================================================
# Seller Hub, Financial Ledger & Analytics Views (Strictly Seller-Isolated)
# ==============================================================================


@approved_seller_required
def seller_overview_view(request):
    """
    Seller workspace overview with real sales, commission, net earnings,
    inventory alerts, incoming orders, and Chart.js analytics.
    """
    seller = request.user.seller_profile
    products_qs = Product.objects.filter(seller=seller)
    total_products = products_qs.count()
    active_products = products_qs.filter(is_active=True).count()
    low_stock_products = list(products_qs.filter(stock__lte=5).order_by("stock")[:5])

    orders_qs = (
        SellerOrder.objects.filter(seller=seller)
        .select_related("order", "order__customer")
        .order_by("-created_at")
    )
    total_orders = orders_qs.count()
    recent_seller_orders = list(orders_qs[:8])

    active_orders_qs = orders_qs.exclude(
        status__in=[SellerOrder.Status.CANCELLED, SellerOrder.Status.REJECTED]
    )
    financials = active_orders_qs.aggregate(
        gross=Sum("subtotal"),
        commission=Sum("commission_amount"),
        net=Sum("seller_net_amount"),
    )
    gross_sales = financials["gross"] or Decimal("0.00")
    total_commission = financials["commission"] or Decimal("0.00")
    net_earnings = financials["net"] or Decimal("0.00")

    status_counts_raw = dict(
        orders_qs.values_list("status").annotate(cnt=Count("id")).values_list("status", "cnt")
    )
    status_labels = [label for _, label in SellerOrder.Status.choices]
    status_values = [status_counts_raw.get(code, 0) for code, _ in SellerOrder.Status.choices]

    return render(
        request,
        "seller/dashboard.html",
        {
            "seller": seller,
            "total_products": total_products,
            "active_products": active_products,
            "low_stock_products": low_stock_products,
            "recent_seller_orders": recent_seller_orders,
            "total_orders": total_orders,
            "gross_sales": gross_sales,
            "total_commission": total_commission,
            "net_earnings": net_earnings,
            "chart_status_labels": json.dumps(status_labels),
            "chart_status_values": json.dumps(status_values),
            "chart_financial_values": json.dumps(
                [float(gross_sales), float(net_earnings), float(total_commission)]
            ),
        },
    )


@approved_seller_required
def seller_finances_view(request):
    """
    Comprehensive Seller Financial Ledger & Performance Analytics:
    - Gross revenue, discounts, platform commission, refunds, net earnings
    - Pending vs Available ledger balances from immutable SellerLedgerEntry rows
    - Date filtering, Best-selling products, Fulfillment & Cancellation rates
    - Daily & Monthly Chart.js trends
    """
    seller = request.user.seller_profile
    start_date_str = request.GET.get("start_date", "").strip()
    end_date_str = request.GET.get("end_date", "").strip()
    start_date = parse_date(start_date_str) if start_date_str else None
    end_date = parse_date(end_date_str) if end_date_str else None

    orders_qs = SellerOrder.objects.filter(seller=seller)
    ledger_qs = SellerLedgerEntry.objects.filter(seller=seller).select_related(
        "seller_order", "return_request"
    )

    if start_date:
        orders_qs = orders_qs.filter(created_at__date__gte=start_date)
        ledger_qs = ledger_qs.filter(created_at__date__gte=start_date)
    if end_date:
        orders_qs = orders_qs.filter(created_at__date__lte=end_date)
        ledger_qs = ledger_qs.filter(created_at__date__lte=end_date)

    total_orders = orders_qs.count()
    cancelled_orders = orders_qs.filter(
        status__in=[SellerOrder.Status.CANCELLED, SellerOrder.Status.REJECTED]
    ).count()
    fulfilled_orders = orders_qs.filter(
        status__in=[SellerOrder.Status.DELIVERED, SellerOrder.Status.COMPLETED]
    ).count()

    fulfillment_rate = round((fulfilled_orders / total_orders) * 100, 1) if total_orders else 0.0
    cancellation_rate = round((cancelled_orders / total_orders) * 100, 1) if total_orders else 0.0

    valid_orders = orders_qs.exclude(
        status__in=[SellerOrder.Status.CANCELLED, SellerOrder.Status.REJECTED]
    )
    valid_count = valid_orders.count()
    agg = valid_orders.aggregate(
        gross=Sum("subtotal"),
        discounts=Sum("discount_amount"),
        commission=Sum("commission_amount"),
        net=Sum("seller_net_amount"),
        refunds=Sum("refunded_amount"),
    )
    gross_sales = agg["gross"] or Decimal("0.00")
    total_discounts = agg["discounts"] or Decimal("0.00")
    total_commission = agg["commission"] or Decimal("0.00")
    net_earnings = agg["net"] or Decimal("0.00")
    total_refunds = agg["refunds"] or Decimal("0.00")
    avg_order_value = (
        (gross_sales / Decimal(valid_count)).quantize(Decimal("0.01"))
        if valid_count > 0
        else Decimal("0.00")
    )

    # Immutable Ledger Balances
    all_seller_ledger = SellerLedgerEntry.objects.filter(seller=seller)
    pending_balance = (
        all_seller_ledger.filter(balance_status=SellerLedgerEntry.BalanceStatus.PENDING).aggregate(
            total=Sum("net_amount")
        )["total"]
        or Decimal("0.00")
    )
    available_balance = (
        all_seller_ledger.filter(balance_status=SellerLedgerEntry.BalanceStatus.AVAILABLE).aggregate(
            total=Sum("net_amount")
        )["total"]
        or Decimal("0.00")
    )

    # Best-selling products performance table
    top_products = (
        OrderItem.objects.filter(seller_order__in=valid_orders)
        .values("product_name_snapshot", "product_sku_snapshot")
        .annotate(units_sold=Sum("quantity"), revenue=Sum("line_total"))
        .order_by("-units_sold", "-revenue")[:10]
    )

    # Daily & Monthly Charts
    daily_series = list(
        valid_orders.annotate(day=TruncDate("created_at"))
        .values("day")
        .annotate(daily_sales=Sum("subtotal"), daily_net=Sum("seller_net_amount"))
        .order_by("day")[:30]
    )
    monthly_series = list(
        valid_orders.annotate(month=TruncMonth("created_at"))
        .values("month")
        .annotate(monthly_sales=Sum("subtotal"), monthly_net=Sum("seller_net_amount"))
        .order_by("month")[:12]
    )

    return render(
        request,
        "seller/finances.html",
        {
            "seller": seller,
            "start_date": start_date_str,
            "end_date": end_date_str,
            "total_orders": total_orders,
            "fulfilled_orders": fulfilled_orders,
            "cancelled_orders": cancelled_orders,
            "fulfillment_rate": fulfillment_rate,
            "cancellation_rate": cancellation_rate,
            "gross_sales": gross_sales,
            "total_discounts": total_discounts,
            "total_commission": total_commission,
            "total_refunds": total_refunds,
            "net_earnings": net_earnings,
            "avg_order_value": avg_order_value,
            "pending_balance": pending_balance,
            "available_balance": available_balance,
            "top_products": top_products,
            "ledger_entries": ledger_qs.order_by("-created_at", "-id")[:100],
            "daily_labels_json": json.dumps(
                [row["day"].strftime("%b %d") for row in daily_series if row["day"]]
            ),
            "daily_sales_json": json.dumps(
                [float(row["daily_sales"] or 0) for row in daily_series if row["day"]]
            ),
            "monthly_labels_json": json.dumps(
                [row["month"].strftime("%b %Y") for row in monthly_series if row["month"]]
            ),
            "monthly_sales_json": json.dumps(
                [float(row["monthly_sales"] or 0) for row in monthly_series if row["month"]]
            ),
        },
    )


@approved_seller_required
def seller_sales_csv_export_view(request):
    """Download CSV report of the logged-in seller's sub-orders & earnings."""
    seller = request.user.seller_profile
    orders = (
        SellerOrder.objects.filter(seller=seller)
        .select_related("order")
        .order_by("-created_at")
    )
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = (
        f'attachment; filename="seller-sales-{seller.slug}-{now().strftime("%Y%m%d")}.csv"'
    )
    writer = csv.writer(response)
    writer.writerow(
        [
            "Seller Order #",
            "Parent Order #",
            "Date",
            "Status",
            "Gross Subtotal",
            "Discount",
            "Commission %",
            "Commission Amount",
            "Net Earnings",
            "Refunded",
        ]
    )
    for so in orders:
        writer.writerow(
            [
                so.seller_order_number,
                so.order.order_number,
                so.created_at.strftime("%Y-%m-%d %H:%M"),
                so.get_status_display(),
                f"{so.subtotal:.2f}",
                f"{so.discount_amount:.2f}",
                f"{so.commission_rate:.2f}",
                f"{so.commission_amount:.2f}",
                f"{so.seller_net_amount:.2f}",
                f"{so.refunded_amount:.2f}",
            ]
        )
    return response


# ==============================================================================
# Custom Platform Admin Dashboard & Governance Views
# ==============================================================================


@admin_required
def admin_overview_view(request):
    """Custom Platform Admin Dashboard with marketplace KPIs, refunds, and Chart.js analytics."""
    platform_setting = PlatformSetting.get_solo()
    total_customers = User.objects.filter(role=User.Role.CUSTOMER).count()
    total_sellers = SellerProfile.objects.count()
    pending_sellers_count = SellerProfile.objects.filter(
        approval_status=SellerProfile.ApprovalStatus.PENDING
    ).count()
    approved_sellers_count = SellerProfile.objects.filter(
        approval_status=SellerProfile.ApprovalStatus.APPROVED
    ).count()
    total_products = Product.objects.count()
    active_products_count = Product.objects.filter(
        is_active=True, is_approved_by_admin=True
    ).count()

    total_parent_orders = Order.objects.count()
    total_seller_orders = SellerOrder.objects.count()

    valid_so_qs = SellerOrder.objects.exclude(
        status__in=[SellerOrder.Status.CANCELLED, SellerOrder.Status.REJECTED]
    )
    agg = valid_so_qs.aggregate(
        gmv=Sum("subtotal"),
        commission=Sum("commission_amount"),
        net_payout=Sum("seller_net_amount"),
        refunds=Sum("refunded_amount"),
    )
    gross_gmv = agg["gmv"] or Decimal("0.00")
    platform_commission_earned = agg["commission"] or Decimal("0.00")
    seller_net_payouts = agg["net_payout"] or Decimal("0.00")
    total_refunds = agg["refunds"] or Decimal("0.00")

    open_returns_count = ReturnRequest.objects.filter(
        status__in=[ReturnRequest.Status.REQUESTED, ReturnRequest.Status.APPROVED]
    ).count()
    open_tickets_count = SupportTicket.objects.filter(
        status__in=[SupportTicket.Status.OPEN, SupportTicket.Status.IN_PROGRESS]
    ).count()

    seller_metrics = (
        SellerProfile.objects.filter(approval_status=SellerProfile.ApprovalStatus.APPROVED)
        .annotate(
            seller_gmv=Sum("seller_orders__subtotal"),
            seller_comm=Sum("seller_orders__commission_amount"),
            seller_net=Sum("seller_orders__seller_net_amount"),
        )
        .order_by("-seller_gmv")[:8]
    )
    chart_seller_labels = [s.store_name for s in seller_metrics]
    chart_seller_gmv = [float(s.seller_gmv or 0) for s in seller_metrics]
    chart_seller_comm = [float(s.seller_comm or 0) for s in seller_metrics]

    order_status_counts = dict(
        Order.objects.values_list("order_status")
        .annotate(cnt=Count("id"))
        .values_list("order_status", "cnt")
    )
    chart_order_labels = [label for _, label in Order.OrderStatus.choices]
    chart_order_values = [order_status_counts.get(code, 0) for code, _ in Order.OrderStatus.choices]

    pending_sellers = list(
        SellerProfile.objects.filter(approval_status=SellerProfile.ApprovalStatus.PENDING)
        .select_related("user")
        .order_by("-created_at")[:6]
    )
    recent_orders = list(
        Order.objects.select_related("customer")
        .prefetch_related("seller_orders__seller")
        .order_by("-created_at")[:8]
    )

    return render(
        request,
        "admin_dashboard/overview.html",
        {
            "platform_setting": platform_setting,
            "total_customers": total_customers,
            "total_sellers": total_sellers,
            "pending_sellers_count": pending_sellers_count,
            "approved_sellers_count": approved_sellers_count,
            "total_products": total_products,
            "active_products_count": active_products_count,
            "total_parent_orders": total_parent_orders,
            "total_seller_orders": total_seller_orders,
            "gross_gmv": gross_gmv,
            "platform_commission_earned": platform_commission_earned,
            "seller_net_payouts": seller_net_payouts,
            "total_refunds": total_refunds,
            "open_returns_count": open_returns_count,
            "open_tickets_count": open_tickets_count,
            "pending_sellers": pending_sellers,
            "recent_orders": recent_orders,
            "chart_seller_labels": json.dumps(chart_seller_labels),
            "chart_seller_gmv": json.dumps(chart_seller_gmv),
            "chart_seller_comm": json.dumps(chart_seller_comm),
            "chart_order_labels": json.dumps(chart_order_labels),
            "chart_order_values": json.dumps(chart_order_values),
        },
    )


@admin_required
def admin_seller_approvals_view(request):
    """Admin seller approval & management queue with performance aggregates."""
    status_filter = request.GET.get("status", "").upper()
    sellers_qs = (
        SellerProfile.objects.select_related("user")
        .annotate(
            product_count=Count("products", distinct=True),
            order_count=Count("seller_orders", distinct=True),
            total_sales=Sum("seller_orders__subtotal"),
        )
        .order_by("-created_at")
    )
    if status_filter in SellerProfile.ApprovalStatus.values:
        sellers_qs = sellers_qs.filter(approval_status=status_filter)

    return render(
        request,
        "admin_dashboard/seller_approvals.html",
        {
            "sellers": sellers_qs,
            "status_filter": status_filter,
            "approval_choices": SellerProfile.ApprovalStatus.choices,
        },
    )


@admin_required
@require_POST
def admin_seller_action_view(request, seller_id: int):
    """Approve, reject, or suspend a SellerProfile, logging an AdminAuditLog and notifying the seller."""
    seller = get_object_or_404(SellerProfile, pk=seller_id)
    prev_status = seller.approval_status
    action = request.POST.get("action", "").lower().strip()
    reason = request.POST.get("reason", "").strip()

    if action == "approve":
        seller.approve()
        messages.success(request, f"Seller '{seller.store_name}' has been APPROVED.")
        NotificationService.notify(
            recipient=seller.user,
            category=Notification.Category.SELLER_APPROVAL,
            title="Seller Application Approved!",
            message=f"Congratulations! Your store '{seller.store_name}' is now verified and active on MultiCart.",
            target_url=reverse("dashboard:seller_overview"),
        )
    elif action == "reject":
        seller.reject(reason=reason or "Application did not meet marketplace criteria.")
        messages.warning(request, f"Seller '{seller.store_name}' has been REJECTED.")
        NotificationService.notify(
            recipient=seller.user,
            category=Notification.Category.SELLER_APPROVAL,
            title="Seller Application Rejected",
            message=f"Your store '{seller.store_name}' application was rejected: {seller.rejection_reason}",
            target_url=reverse("accounts:seller_onboarding"),
        )
    elif action == "suspend":
        seller.suspend(reason=reason or "Store suspended by platform administrator.")
        messages.error(request, f"Seller '{seller.store_name}' has been SUSPENDED.")
        NotificationService.notify(
            recipient=seller.user,
            category=Notification.Category.SELLER_APPROVAL,
            title="Store Suspended",
            message=f"Your store '{seller.store_name}' was suspended: {seller.rejection_reason}",
            target_url=reverse("accounts:seller_onboarding"),
        )
    else:
        messages.error(request, "Invalid seller action requested.")
        return redirect(request.POST.get("next") or "dashboard:admin_seller_approvals")

    AuditService.log(
        actor=request.user,
        action=f"SELLER_{action.upper()}",
        target_obj=seller,
        before_state={"approval_status": prev_status},
        after_state={"approval_status": seller.approval_status, "reason": seller.rejection_reason},
    )

    next_url = request.POST.get("next") or "dashboard:admin_seller_approvals"
    return redirect(next_url)


@admin_required
@require_POST
def admin_seller_commission_override_view(request, seller_id: int):
    """Set or clear a seller-specific commission rate override and record an AdminAuditLog."""
    seller = get_object_or_404(SellerProfile, pk=seller_id)
    prev_val = str(seller.commission_rate_override) if seller.commission_rate_override is not None else "DEFAULT"
    raw_rate = request.POST.get("commission_rate_override", "").strip()

    try:
        if raw_rate == "":
            seller.commission_rate_override = None
        else:
            val = Decimal(raw_rate)
            if val < Decimal("0.00") or val > Decimal("50.00"):
                raise ValueError("Seller commission override must be between 0.00% and 50.00%.")
            seller.commission_rate_override = val.quantize(Decimal("0.01"))
        seller.save(update_fields=["commission_rate_override", "updated_at"])
        AuditService.log(
            actor=request.user,
            action="SELLER_COMMISSION_OVERRIDE",
            target_obj=seller,
            before_state={"commission_rate_override": prev_val},
            after_state={
                "commission_rate_override": str(seller.commission_rate_override)
                if seller.commission_rate_override is not None
                else "DEFAULT"
            },
        )
        messages.success(
            request,
            f"Updated effective commission rate for '{seller.store_name}' to {seller.effective_commission_rate}%.",
        )
    except (InvalidOperation, ValueError) as exc:
        messages.error(request, str(exc))

    return redirect("dashboard:admin_seller_approvals")


@admin_required
def admin_product_moderation_view(request):
    """Admin product moderation queue across all sellers."""
    products_qs = Product.objects.select_related("seller", "category").order_by("-created_at")
    q = request.GET.get("q", "").strip()
    if q:
        products_qs = products_qs.filter(name__icontains=q)

    return render(
        request,
        "admin_dashboard/products.html",
        {
            "products": products_qs,
            "q": q,
        },
    )


@admin_required
@require_POST
def admin_product_moderate_action_view(request, product_id: int):
    """Approve or hide a product from the public marketplace and log audit trail."""
    product = get_object_or_404(Product, pk=product_id)
    prev = product.is_approved_by_admin
    product.is_approved_by_admin = not product.is_approved_by_admin
    product.save(update_fields=["is_approved_by_admin", "updated_at"])

    AuditService.log(
        actor=request.user,
        action="PRODUCT_MODERATION_TOGGLE",
        target_obj=product,
        before_state={"is_approved_by_admin": prev},
        after_state={"is_approved_by_admin": product.is_approved_by_admin},
    )

    status_str = "approved for public display" if product.is_approved_by_admin else "hidden by moderator"
    messages.info(request, f"Product '{product.name}' is now {status_str}.")
    return redirect("dashboard:admin_products")


@admin_required
def admin_categories_view(request):
    """Admin category management view (list & create categories)."""
    if request.method == "POST":
        form = CategoryForm(request.POST)
        if form.is_valid():
            cat = form.save()
            AuditService.log(
                actor=request.user,
                action="CATEGORY_CREATED",
                target_obj=cat,
                after_state={"name": cat.name, "is_active": cat.is_active},
            )
            messages.success(request, f"Category '{cat.name}' created successfully.")
            return redirect("dashboard:admin_categories")
    else:
        form = CategoryForm()

    categories = Category.objects.select_related("parent").annotate(
        product_count=Count("products")
    )
    return render(
        request,
        "admin_dashboard/categories.html",
        {
            "categories": categories,
            "form": form,
        },
    )


@admin_required
@require_POST
def admin_category_toggle_view(request, category_id: int):
    """Toggle category active status."""
    category = get_object_or_404(Category, pk=category_id)
    prev = category.is_active
    category.is_active = not category.is_active
    category.save(update_fields=["is_active", "updated_at"])
    AuditService.log(
        actor=request.user,
        action="CATEGORY_TOGGLE",
        target_obj=category,
        before_state={"is_active": prev},
        after_state={"is_active": category.is_active},
    )
    messages.info(
        request,
        f"Category '{category.name}' marked as {'active' if category.is_active else 'inactive'}.",
    )
    return redirect("dashboard:admin_categories")


@admin_required
def admin_orders_view(request):
    """Admin order, refund, and payment monitoring across all parent Orders and SellerOrders."""
    orders = (
        Order.objects.select_related("customer")
        .prefetch_related("seller_orders__seller", "seller_orders__items", "payments")
        .order_by("-created_at")
    )
    payments = Payment.objects.select_related("order", "order__customer").order_by("-created_at")[:30]
    refunds = RefundRecord.objects.select_related("order", "seller_order", "processed_by").order_by(
        "-created_at"
    )[:30]
    return render(
        request,
        "admin_dashboard/orders.html",
        {
            "orders": orders,
            "payments": payments,
            "refunds": refunds,
        },
    )


@admin_required
def admin_commission_csv_export_view(request):
    """Export platform-wide seller order and commission report as CSV."""
    seller_orders = SellerOrder.objects.select_related("order", "seller").order_by("-created_at")
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = (
        f'attachment; filename="multicart-commission-report-{now().strftime("%Y%m%d")}.csv"'
    )
    writer = csv.writer(response)
    writer.writerow(
        [
            "Seller Order #",
            "Parent Order #",
            "Seller Store",
            "Date",
            "Status",
            "Subtotal",
            "Discount",
            "Commission Rate %",
            "Commission Amount",
            "Seller Net",
            "Refunded Amount",
        ]
    )
    for so in seller_orders:
        writer.writerow(
            [
                so.seller_order_number,
                so.order.order_number,
                so.seller.store_name,
                so.created_at.strftime("%Y-%m-%d %H:%M"),
                so.get_status_display(),
                f"{so.subtotal:.2f}",
                f"{so.discount_amount:.2f}",
                f"{so.commission_rate:.2f}",
                f"{so.commission_amount:.2f}",
                f"{so.seller_net_amount:.2f}",
                f"{so.refunded_amount:.2f}",
            ]
        )
    return response


@admin_required
def admin_commission_settings_view(request):
    """Configure marketplace-wide commission percentage, tax %, return window, and shipping rules."""
    setting = PlatformSetting.get_solo()
    if request.method == "POST":
        prev_state = {
            "commission_percent": str(setting.commission_percent),
            "tax_percent": str(setting.tax_percent),
            "return_window_days": setting.return_window_days,
            "default_shipping_fee": str(setting.default_shipping_fee),
            "free_shipping_threshold": str(setting.free_shipping_threshold),
        }
        try:
            comm = Decimal(request.POST.get("commission_percent", "10.00"))
            tax = Decimal(request.POST.get("tax_percent", str(setting.tax_percent)))
            ret_days = int(request.POST.get("return_window_days", str(setting.return_window_days)))
            ship_fee = Decimal(request.POST.get("default_shipping_fee", "0.00"))
            free_thresh = Decimal(request.POST.get("free_shipping_threshold", "500.00"))
            if comm < Decimal("0.00") or comm > Decimal("50.00"):
                raise ValueError("Commission percentage must be between 0.00% and 50.00%.")
            if tax < Decimal("0.00") or tax > Decimal("30.00"):
                raise ValueError("Tax percentage must be between 0.00% and 30.00%.")
            if ret_days < 1 or ret_days > 90:
                raise ValueError("Return window days must be between 1 and 90.")
            if ship_fee < Decimal("0.00") or free_thresh < Decimal("0.00"):
                raise ValueError("Shipping values cannot be negative.")

            setting.commission_percent = comm.quantize(Decimal("0.01"))
            setting.tax_percent = tax.quantize(Decimal("0.01"))
            setting.return_window_days = ret_days
            setting.default_shipping_fee = ship_fee.quantize(Decimal("0.01"))
            setting.free_shipping_threshold = free_thresh.quantize(Decimal("0.01"))
            setting.save()

            AuditService.log(
                actor=request.user,
                action="PLATFORM_SETTINGS_UPDATED",
                target_obj=setting,
                before_state=prev_state,
                after_state={
                    "commission_percent": str(setting.commission_percent),
                    "tax_percent": str(setting.tax_percent),
                    "return_window_days": setting.return_window_days,
                    "default_shipping_fee": str(setting.default_shipping_fee),
                    "free_shipping_threshold": str(setting.free_shipping_threshold),
                },
            )
            messages.success(
                request,
                f"Platform settings updated: Commission set to {setting.commission_percent}%.",
            )
            return redirect("dashboard:admin_settings")
        except (InvalidOperation, ValueError) as exc:
            messages.error(request, str(exc))

    return render(
        request,
        "admin_dashboard/settings.html",
        {"platform_setting": setting},
    )


@admin_required
def admin_coupons_view(request):
    """Create and manage platform-wide or seller-specific coupons."""
    if request.method == "POST":
        code = request.POST.get("code", "").strip().upper()
        description = request.POST.get("description", "").strip()
        discount_type = request.POST.get("discount_type", Coupon.DiscountType.PERCENTAGE)
        seller_id = request.POST.get("seller_id") or None
        first_order_only = request.POST.get("first_order_only") == "1"

        try:
            discount_value = Decimal(request.POST.get("discount_value", "0"))
            min_order_amount = Decimal(request.POST.get("min_order_amount", "0") or "0")
            max_disc_raw = request.POST.get("max_discount_amount", "").strip()
            max_discount_amount = Decimal(max_disc_raw) if max_disc_raw else None
            usage_raw = request.POST.get("usage_limit", "").strip()
            usage_limit = int(usage_raw) if usage_raw else None
            per_user_limit = int(request.POST.get("per_user_limit", "1") or "1")
            valid_until_raw = request.POST.get("valid_until", "").strip()
            valid_until = parse_date(valid_until_raw) if valid_until_raw else None

            if not code or discount_value <= Decimal("0"):
                raise ValueError("Coupon code and a positive discount value are required.")
            if Coupon.objects.filter(code=code).exists():
                raise ValueError(f"Coupon code '{code}' already exists.")

            seller_obj = SellerProfile.objects.get(pk=seller_id) if seller_id else None
            coupon = Coupon.objects.create(
                code=code,
                description=description,
                discount_type=discount_type,
                discount_value=discount_value,
                seller=seller_obj,
                min_order_amount=min_order_amount,
                max_discount_amount=max_discount_amount,
                usage_limit=usage_limit,
                per_user_limit=max(1, per_user_limit),
                first_order_only=first_order_only,
                valid_until=valid_until,
                is_active=True,
            )
            AuditService.log(
                actor=request.user,
                action="COUPON_CREATED",
                target_obj=coupon,
                after_state={"code": coupon.code, "discount_value": str(coupon.discount_value)},
            )
            messages.success(request, f"Coupon '{coupon.code}' created successfully.")
            return redirect("dashboard:admin_coupons")
        except (InvalidOperation, ValueError, SellerProfile.DoesNotExist) as exc:
            messages.error(request, str(exc))

    coupons = Coupon.objects.select_related("seller").order_by("-created_at")
    sellers = SellerProfile.objects.filter(
        approval_status=SellerProfile.ApprovalStatus.APPROVED
    ).order_by("store_name")
    return render(
        request,
        "admin_dashboard/coupons.html",
        {
            "coupons": coupons,
            "sellers": sellers,
            "discount_types": Coupon.DiscountType.choices,
        },
    )


@admin_required
@require_POST
def admin_coupon_toggle_view(request, coupon_id: int):
    """Activate or deactivate a promotional coupon."""
    coupon = get_object_or_404(Coupon, pk=coupon_id)
    prev = coupon.is_active
    coupon.is_active = not coupon.is_active
    coupon.save(update_fields=["is_active", "updated_at"])
    AuditService.log(
        actor=request.user,
        action="COUPON_TOGGLED",
        target_obj=coupon,
        before_state={"is_active": prev},
        after_state={"is_active": coupon.is_active},
    )
    messages.info(
        request,
        f"Coupon '{coupon.code}' is now {'active' if coupon.is_active else 'inactive'}.",
    )
    return redirect("dashboard:admin_coupons")


@admin_required
def admin_reviews_view(request):
    """Admin review moderation queue (prioritizing reported reviews)."""
    reviews = Review.objects.select_related("product", "customer").order_by(
        "-is_reported", "-created_at"
    )
    return render(request, "admin_dashboard/reviews.html", {"reviews": reviews})


@admin_required
@require_POST
def admin_review_moderate_view(request, review_id: int):
    """Approve or hide a customer review and clear report flag."""
    review = get_object_or_404(Review, pk=review_id)
    prev = review.is_approved
    review.is_approved = not review.is_approved
    review.is_reported = False
    review.save(update_fields=["is_approved", "is_reported", "updated_at"])
    AuditService.log(
        actor=request.user,
        action="REVIEW_MODERATED",
        target_obj=review,
        before_state={"is_approved": prev},
        after_state={"is_approved": review.is_approved},
    )
    messages.info(
        request,
        f"Review #{review.id} is now {'visible' if review.is_approved else 'hidden'}.",
    )
    return redirect("dashboard:admin_reviews")


@admin_required
def admin_returns_view(request):
    """Admin return & dispute oversight queue."""
    returns = ReturnRequest.objects.select_related(
        "seller_order", "seller_order__seller", "seller_order__order", "order_item", "customer"
    ).order_by("-created_at")
    return render(request, "admin_dashboard/returns.html", {"return_requests": returns})


@admin_required
@require_POST
def admin_return_resolve_view(request, return_id: int):
    """Allow Admin to resolve a return dispute by approving refund or confirming rejection."""
    action = request.POST.get("action", "").lower().strip()
    note = request.POST.get("note", "").strip()
    restock = request.POST.get("restock", "1") == "1"

    try:
        if action == "refund":
            ret = ReturnService.process_return_refund(
                actor=request.user,
                return_id=return_id,
                restock=restock,
                note=note or "Admin dispute resolution refund",
                is_admin_override=True,
            )
            AuditService.log(
                actor=request.user,
                action="ADMIN_RETURN_REFUND",
                target_obj=ret,
                after_state={"status": ret.status, "refund_amount": str(ret.refund_amount)},
            )
            messages.success(
                request,
                f"Return {ret.return_number} resolved and refunded (₹{ret.refund_amount:.2f}).",
            )
        elif action == "reject":
            ret = get_object_or_404(ReturnRequest, pk=return_id)
            prev = ret.status
            if ret.status != ReturnRequest.Status.REJECTED:
                oi = ret.order_item
                oi.returned_quantity = max(0, oi.returned_quantity - ret.quantity)
                oi.save(update_fields=["returned_quantity", "updated_at"])
            ret.status = ReturnRequest.Status.REJECTED
            ret.admin_resolution_note = note or "Rejected after admin review."
            ret.save(update_fields=["status", "admin_resolution_note", "updated_at"])
            AuditService.log(
                actor=request.user,
                action="ADMIN_RETURN_REJECT",
                target_obj=ret,
                before_state={"status": prev},
                after_state={"status": ret.status},
            )
            messages.warning(request, f"Return {ret.return_number} rejected.")
        else:
            messages.error(request, "Invalid return resolution action.")
    except ReturnError as exc:
        messages.error(request, str(exc))

    return redirect("dashboard:admin_returns")


@admin_required
def admin_tickets_view(request):
    """Admin customer support & dispute ticket queue."""
    status_filter = request.GET.get("status", "").upper().strip()
    tickets = SupportTicket.objects.select_related(
        "customer", "order", "seller_order", "assigned_to"
    ).order_by("-updated_at")
    if status_filter in SupportTicket.Status.values:
        tickets = tickets.filter(status=status_filter)

    return render(
        request,
        "admin_dashboard/tickets.html",
        {
            "tickets": tickets,
            "status_filter": status_filter,
            "status_choices": SupportTicket.Status.choices,
        },
    )


@admin_required
def admin_ticket_detail_view(request, ticket_number: str):
    """Admin ticket conversation & status management view."""
    ticket = get_object_or_404(
        SupportTicket.objects.select_related("customer", "order", "seller_order", "assigned_to").prefetch_related(
            "messages__sender"
        ),
        ticket_number=ticket_number,
    )
    if request.method == "POST":
        if "update_status" in request.POST:
            new_status = request.POST.get("status", ticket.status)
            if new_status in SupportTicket.Status.values:
                prev = ticket.status
                ticket.status = new_status
                ticket.assigned_to = request.user
                ticket.save(update_fields=["status", "assigned_to", "updated_at"])
                AuditService.log(
                    actor=request.user,
                    action="SUPPORT_TICKET_STATUS",
                    target_obj=ticket,
                    before_state={"status": prev},
                    after_state={"status": ticket.status},
                )
                messages.success(request, f"Ticket {ticket.ticket_number} status updated.")
                return redirect("dashboard:admin_ticket_detail", ticket_number=ticket.ticket_number)
        else:
            reply_form = TicketMessageForm(request.POST, request.FILES)
            if reply_form.is_valid():
                msg = reply_form.save(commit=False)
                msg.ticket = ticket
                msg.sender = request.user
                msg.save()
                ticket.assigned_to = request.user
                if ticket.status == SupportTicket.Status.OPEN:
                    ticket.status = SupportTicket.Status.WAITING_FOR_CUSTOMER
                ticket.save(update_fields=["assigned_to", "status", "updated_at"])
                NotificationService.notify(
                    recipient=ticket.customer,
                    category=Notification.Category.SUPPORT,
                    title=f"Support Reply: {ticket.ticket_number}",
                    message=f"An administrator responded to your ticket '{ticket.subject}'.",
                    target_url=reverse("core:support_ticket_detail", args=[ticket.ticket_number]),
                )
                messages.success(request, "Admin reply posted to support ticket.")
                return redirect("dashboard:admin_ticket_detail", ticket_number=ticket.ticket_number)
    else:
        reply_form = TicketMessageForm()

    return render(
        request,
        "admin_dashboard/ticket_detail.html",
        {
            "ticket": ticket,
            "reply_form": reply_form,
            "status_choices": SupportTicket.Status.choices,
        },
    )


@admin_required
def admin_audit_logs_view(request):
    """Read-only viewer for immutable AdminAuditLog entries."""
    logs = AdminAuditLog.objects.select_related("actor").order_by("-created_at", "-id")[:150]
    return render(request, "admin_dashboard/audit_logs.html", {"logs": logs})
