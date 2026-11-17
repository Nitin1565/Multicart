"""
Dashboard views for Customer, Seller, and Platform Admin workspaces.
Provides real database-driven analytics, Chart.js datasets, seller approval workflows,
product moderation, category management, order/payment monitoring, and commission settings.
"""
from decimal import Decimal, InvalidOperation
import json
from django.contrib import messages
from django.db.models import Count, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from apps.accounts.models import SellerProfile, User
from apps.catalog.forms import CategoryForm
from apps.catalog.models import Category, Product
from apps.core.models import PlatformSetting
from apps.core.permissions import (
    admin_required,
    approved_seller_required,
    customer_required,
)
from apps.orders.models import Order, SellerOrder
from apps.payments.models import Payment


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


@approved_seller_required
def seller_overview_view(request):
    """
    Seller workspace overview with real sales, commission, net earnings,
    inventory alerts, incoming orders, and Chart.js analytics.
    Strictly filtered to `request.user.seller_profile`.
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


# ==============================================================================
# Custom Platform Admin Dashboard Views
# ==============================================================================


@admin_required
def admin_overview_view(request):
    """Custom Platform Admin Dashboard with marketplace KPIs and Chart.js analytics."""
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
    )
    gross_gmv = agg["gmv"] or Decimal("0.00")
    platform_commission_earned = agg["commission"] or Decimal("0.00")
    seller_net_payouts = agg["net_payout"] or Decimal("0.00")

    # Seller-wise revenue & commission breakdown for Chart.js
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

    # Order status distribution for Chart.js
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
    """Admin seller approval & management queue."""
    status_filter = request.GET.get("status", "").upper()
    sellers_qs = SellerProfile.objects.select_related("user").order_by("-created_at")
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
    """Approve, reject, or suspend a SellerProfile."""
    seller = get_object_or_404(SellerProfile, pk=seller_id)
    action = request.POST.get("action", "").lower().strip()
    reason = request.POST.get("reason", "").strip()

    if action == "approve":
        seller.approve()
        messages.success(request, f"Seller '{seller.store_name}' has been APPROVED.")
    elif action == "reject":
        seller.reject(reason=reason or "Application did not meet marketplace criteria.")
        messages.warning(request, f"Seller '{seller.store_name}' has been REJECTED.")
    elif action == "suspend":
        seller.suspend(reason=reason or "Store suspended by platform administrator.")
        messages.error(request, f"Seller '{seller.store_name}' has been SUSPENDED.")
    else:
        messages.error(request, "Invalid seller action requested.")

    next_url = request.POST.get("next") or "dashboard:admin_seller_approvals"
    return redirect(next_url)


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
    """Approve or hide a product from the public marketplace."""
    product = get_object_or_404(Product, pk=product_id)
    product.is_approved_by_admin = not product.is_approved_by_admin
    product.save(update_fields=["is_approved_by_admin", "updated_at"])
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
    category.is_active = not category.is_active
    category.save(update_fields=["is_active", "updated_at"])
    messages.info(
        request,
        f"Category '{category.name}' marked as {'active' if category.is_active else 'inactive'}.",
    )
    return redirect("dashboard:admin_categories")


@admin_required
def admin_orders_view(request):
    """Admin order & payment monitoring across all parent Orders and SellerOrders."""
    orders = (
        Order.objects.select_related("customer")
        .prefetch_related("seller_orders__seller", "seller_orders__items", "payments")
        .order_by("-created_at")
    )
    payments = Payment.objects.select_related("order", "order__customer").order_by("-created_at")[:25]
    return render(
        request,
        "admin_dashboard/orders.html",
        {
            "orders": orders,
            "payments": payments,
        },
    )


@admin_required
def admin_commission_settings_view(request):
    """Configure marketplace-wide commission percentage and shipping rules."""
    setting = PlatformSetting.get_solo()
    if request.method == "POST":
        try:
            comm = Decimal(request.POST.get("commission_percent", "10.00"))
            ship_fee = Decimal(request.POST.get("default_shipping_fee", "0.00"))
            free_thresh = Decimal(request.POST.get("free_shipping_threshold", "500.00"))
            if comm < Decimal("0.00") or comm > Decimal("50.00"):
                raise ValueError("Commission percentage must be between 0.00% and 50.00%.")
            if ship_fee < Decimal("0.00") or free_thresh < Decimal("0.00"):
                raise ValueError("Shipping values cannot be negative.")

            setting.commission_percent = comm.quantize(Decimal("0.01"))
            setting.default_shipping_fee = ship_fee.quantize(Decimal("0.01"))
            setting.free_shipping_threshold = free_thresh.quantize(Decimal("0.01"))
            setting.save()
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
