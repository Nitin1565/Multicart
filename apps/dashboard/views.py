"""Dashboard views for Customer, Seller, and Platform Admin workspaces."""
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from apps.accounts.models import SellerProfile, User
from apps.core.models import PlatformSetting
from apps.core.permissions import (
    admin_required,
    approved_seller_required,
    customer_required,
)


@customer_required
def customer_overview_view(request):
    """Customer workspace overview."""
    recent_orders = []
    total_orders = 0
    try:
        from apps.orders.models import Order

        qs = Order.objects.filter(customer=request.user).order_by("-created_at")
        total_orders = qs.count()
        recent_orders = list(qs[:5])
    except Exception:
        pass

    return render(
        request,
        "accounts/customer_dashboard.html",
        {
            "recent_orders": recent_orders,
            "total_orders": total_orders,
        },
    )


@approved_seller_required
def seller_overview_view(request):
    """Seller workspace overview (requires APPROVED SellerProfile)."""
    seller = request.user.seller_profile
    total_products = 0
    active_products = 0
    low_stock_products = []
    recent_seller_orders = []
    total_orders = 0

    try:
        from apps.catalog.models import Product

        products_qs = Product.objects.filter(seller=seller)
        total_products = products_qs.count()
        active_products = products_qs.filter(is_active=True).count()
        low_stock_products = list(products_qs.filter(stock__lte=5).order_by("stock")[:5])
    except Exception:
        pass

    try:
        from apps.orders.models import SellerOrder

        orders_qs = SellerOrder.objects.filter(seller=seller).select_related("order", "order__customer")
        total_orders = orders_qs.count()
        recent_seller_orders = list(orders_qs.order_by("-created_at")[:5])
    except Exception:
        pass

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
        },
    )


@admin_required
def admin_overview_view(request):
    """Custom Platform Admin Dashboard overview."""
    platform_setting = PlatformSetting.get_solo()
    total_customers = User.objects.filter(role=User.Role.CUSTOMER).count()
    total_sellers = SellerProfile.objects.count()
    pending_sellers_count = SellerProfile.objects.filter(
        approval_status=SellerProfile.ApprovalStatus.PENDING
    ).count()
    approved_sellers_count = SellerProfile.objects.filter(
        approval_status=SellerProfile.ApprovalStatus.APPROVED
    ).count()
    pending_sellers = list(
        SellerProfile.objects.filter(approval_status=SellerProfile.ApprovalStatus.PENDING)
        .select_related("user")
        .order_by("-created_at")[:10]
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
            "pending_sellers": pending_sellers,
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
