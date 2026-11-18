"""
Views for Community Group Buying:
- Public/Customer marketplace listing, detail, join/leave, participation history & payment checkout
- Seller campaign creation, activation, cancellation & participant tracking
- Admin governance monitor & cancellation override
"""
from django.contrib import messages
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from apps.catalog.models import Product
from apps.core.permissions import admin_required, approved_seller_required, customer_required
from apps.groupbuy.forms import GroupBuyingCampaignForm, GroupBuyPaymentForm
from apps.groupbuy.models import GroupBuyingCampaign, GroupBuyingParticipation
from apps.groupbuy.services import GroupBuyError, GroupBuyService
from apps.orders.models import Order


def _sync_visible_campaigns(campaigns_qs):
    """Evaluate start/end/payment timers lazily for displayed campaigns (SQLite MVP friendly)."""
    for camp in campaigns_qs:
        if camp.status in {
            GroupBuyingCampaign.Status.SCHEDULED,
            GroupBuyingCampaign.Status.ACTIVE,
            GroupBuyingCampaign.Status.PAYMENT_PENDING,
        }:
            GroupBuyService.evaluate_campaign_timers(camp)


def campaign_list_view(request):
    """Public Group Deals Marketplace listing ACTIVE, PAYMENT_PENDING, and SCHEDULED deals."""
    status_filter = request.GET.get("status", "").upper().strip()
    candidates = list(
        GroupBuyingCampaign.objects.select_related("product", "product__category", "seller").filter(
            status__in=[
                GroupBuyingCampaign.Status.SCHEDULED,
                GroupBuyingCampaign.Status.ACTIVE,
                GroupBuyingCampaign.Status.PAYMENT_PENDING,
            ]
        )
    )
    _sync_visible_campaigns(candidates)

    qs = GroupBuyingCampaign.objects.select_related(
        "product", "product__category", "seller"
    ).annotate(
        active_join_count=Count(
            "participations",
            filter=Q(participations__status__in=GroupBuyingCampaign.ACTIVE_PARTICIPATION_STATUSES),
        )
    )

    if status_filter in GroupBuyingCampaign.Status.values:
        qs = qs.filter(status=status_filter)
    else:
        qs = qs.filter(
            status__in=[
                GroupBuyingCampaign.Status.ACTIVE,
                GroupBuyingCampaign.Status.PAYMENT_PENDING,
                GroupBuyingCampaign.Status.SCHEDULED,
                GroupBuyingCampaign.Status.SUCCESSFUL,
            ]
        )

    return render(
        request,
        "groupbuy/campaign_list.html",
        {
            "campaigns": qs,
            "status_filter": status_filter,
        },
    )


def campaign_detail_view(request, slug: str):
    """Detailed view of a GroupBuyingCampaign with shareable invite URL, progress bar & join UI."""
    campaign = get_object_or_404(
        GroupBuyingCampaign.objects.select_related("product", "product__category", "seller"),
        slug=slug,
    )
    campaign = GroupBuyService.evaluate_campaign_timers(campaign)

    participation = None
    if request.user.is_authenticated:
        participation = GroupBuyingParticipation.objects.filter(
            campaign=campaign, customer=request.user
        ).first()

    share_url = request.build_absolute_uri(request.path)
    return render(
        request,
        "groupbuy/campaign_detail.html",
        {
            "campaign": campaign,
            "participation": participation,
            "share_url": share_url,
        },
    )


@customer_required
@require_POST
def join_campaign_view(request, campaign_id: int):
    """Join an ACTIVE GroupBuyingCampaign with 1+ units within campaign limits."""
    campaign = get_object_or_404(GroupBuyingCampaign, pk=campaign_id)
    try:
        qty = int(request.POST.get("quantity", "1") or "1")
    except ValueError:
        qty = 1

    try:
        part = GroupBuyService.join_campaign(request.user, campaign.id, quantity=qty)
        if part.status == GroupBuyingParticipation.Status.PAYMENT_INVITED:
            messages.success(
                request,
                f"Target reached for '{campaign.title}'! Please complete payment within the invitation window.",
            )
            return redirect("groupbuy:pay_participation", participation_id=part.id)
        messages.success(
            request,
            f"Commitment registered for '{campaign.title}' ({part.quantity} unit(s) at ₹{part.committed_unit_price:.2f}).",
        )
    except GroupBuyError as exc:
        messages.error(request, str(exc))

    return redirect("groupbuy:campaign_detail", slug=campaign.slug)


@customer_required
@require_POST
def leave_campaign_view(request, campaign_id: int):
    """Leave a campaign before target lock / end window."""
    campaign = get_object_or_404(GroupBuyingCampaign, pk=campaign_id)
    try:
        GroupBuyService.leave_campaign(request.user, campaign.id)
        messages.info(request, f"You have left the group deal '{campaign.title}'.")
    except GroupBuyError as exc:
        messages.error(request, str(exc))
    return redirect("groupbuy:campaign_detail", slug=campaign.slug)


@customer_required
def my_campaigns_view(request):
    """Customer's Group Buying participation history and pending payment invitations."""
    participations = list(
        GroupBuyingParticipation.objects.filter(customer=request.user)
        .select_related("campaign", "campaign__product", "campaign__seller", "order")
        .order_by("-created_at")
    )
    _sync_visible_campaigns({p.campaign for p in participations})
    participations = (
        GroupBuyingParticipation.objects.filter(customer=request.user)
        .select_related("campaign", "campaign__product", "campaign__seller", "order")
        .order_by("-created_at")
    )
    return render(
        request,
        "groupbuy/my_campaigns.html",
        {"participations": participations},
    )


@customer_required
def pay_participation_view(request, participation_id: int):
    """Checkout confirmation page for an invited Group Buying participant."""
    participation = get_object_or_404(
        GroupBuyingParticipation.objects.select_related(
            "campaign", "campaign__product", "campaign__seller", "order"
        ),
        pk=participation_id,
        customer=request.user,
    )
    campaign = GroupBuyService.evaluate_campaign_timers(participation.campaign)
    participation.refresh_from_db()

    if participation.status == GroupBuyingParticipation.Status.PAID and participation.order:
        return redirect("orders:customer_order_detail", order_number=participation.order.order_number)

    if participation.status != GroupBuyingParticipation.Status.PAYMENT_INVITED:
        messages.error(
            request,
            f"Payment is unavailable because your status is '{participation.get_status_display()}'.",
        )
        return redirect("groupbuy:my_campaigns")

    if request.method == "POST":
        form = GroupBuyPaymentForm(request.POST)
        if form.is_valid():
            try:
                part, order = GroupBuyService.complete_participation_payment(
                    customer=request.user,
                    participation_id=participation.id,
                    address_data=form.cleaned_data,
                    payment_method=form.cleaned_data["payment_method"],
                )
                if order.payment_method == Order.PaymentMethod.RAZORPAY and order.payment_status != Order.PaymentStatus.SUCCESS:
                    messages.info(
                        request,
                        f"Order {order.order_number} initiated. Complete Razorpay UPI/QR verification to confirm your slot.",
                    )
                    return redirect("payments:razorpay_pay", order_number=order.order_number)
                messages.success(
                    request,
                    f"Group Deal Order {order.order_number} confirmed at ₹{part.committed_unit_price:.2f}!",
                )
                return redirect("orders:order_confirmation", order_number=order.order_number)
            except GroupBuyError as exc:
                messages.error(request, str(exc))
    else:
        initial = {
            "full_name": request.user.full_name,
            "email": request.user.email,
            "phone": request.user.phone,
            "address_line1": request.user.address_line1,
            "address_line2": request.user.address_line2,
            "city": request.user.city,
            "state": request.user.state,
            "postal_code": request.user.postal_code,
            "country": request.user.country or "India",
        }
        form = GroupBuyPaymentForm(initial=initial)

    return render(
        request,
        "groupbuy/pay_participation.html",
        {
            "participation": participation,
            "campaign": campaign,
            "form": form,
        },
    )


# ==============================================================================
# Seller Group Buying Management
# ==============================================================================


@approved_seller_required
def seller_campaign_list_view(request):
    """List GroupBuyingCampaigns owned exclusively by the logged-in seller."""
    seller = request.user.seller_profile
    camps = list(
        GroupBuyingCampaign.objects.filter(seller=seller).select_related("product")
    )
    _sync_visible_campaigns(camps)
    campaigns = (
        GroupBuyingCampaign.objects.filter(seller=seller)
        .select_related("product")
        .order_by("-created_at")
    )
    return render(
        request,
        "groupbuy/seller_campaign_list.html",
        {"seller": seller, "campaigns": campaigns},
    )


@approved_seller_required
def seller_campaign_create_view(request):
    """Seller form to create a new GroupBuyingCampaign (optionally activating immediately)."""
    seller = request.user.seller_profile
    if request.method == "POST":
        form = GroupBuyingCampaignForm(request.POST, seller=seller)
        if form.is_valid():
            activate_now = request.POST.get("activate_now") == "1"
            try:
                campaign = GroupBuyService.create_campaign(
                    seller=seller,
                    cleaned_data=form.cleaned_data,
                    activate_immediately=activate_now,
                )
                messages.success(
                    request,
                    f"Campaign '{campaign.title}' created ({campaign.get_status_display()}).",
                )
                return redirect("groupbuy:seller_campaign_detail", campaign_id=campaign.id)
            except GroupBuyError as exc:
                messages.error(request, str(exc))
    else:
        initial = {}
        product_id = request.GET.get("product")
        if product_id:
            prod = Product.objects.filter(
                pk=product_id, seller=seller, is_active=True, is_approved_by_admin=True
            ).first()
            if prod:
                initial = {
                    "product": prod.id,
                    "reference_price": prod.price,
                    "title": f"{prod.name} Group Deal",
                    "campaign_stock_limit": min(5, max(2, prod.stock)),
                }
        form = GroupBuyingCampaignForm(seller=seller, initial=initial)

    return render(
        request,
        "groupbuy/seller_campaign_form.html",
        {"seller": seller, "form": form},
    )


@approved_seller_required
def seller_campaign_detail_view(request, campaign_id: int):
    """Seller campaign detail & participant tracker (strictly seller-owned)."""
    seller = request.user.seller_profile
    campaign = get_object_or_404(
        GroupBuyingCampaign.objects.select_related("product", "seller"),
        pk=campaign_id,
        seller=seller,
    )
    campaign = GroupBuyService.evaluate_campaign_timers(campaign)
    participations = campaign.participations.select_related("customer", "order").order_by("-created_at")

    return render(
        request,
        "groupbuy/seller_campaign_detail.html",
        {
            "seller": seller,
            "campaign": campaign,
            "participations": participations,
        },
    )


@approved_seller_required
@require_POST
def seller_campaign_activate_view(request, campaign_id: int):
    """Activate a DRAFT campaign owned by the seller."""
    seller = request.user.seller_profile
    try:
        campaign = GroupBuyService.activate_campaign(seller, campaign_id)
        messages.success(
            request,
            f"Campaign '{campaign.title}' is now {campaign.get_status_display()}.",
        )
    except GroupBuyError as exc:
        messages.error(request, str(exc))
    return redirect("groupbuy:seller_campaign_detail", campaign_id=campaign_id)


@approved_seller_required
@require_POST
def seller_campaign_cancel_view(request, campaign_id: int):
    """Cancel a non-terminal campaign owned by the seller and refund paid participants."""
    reason = request.POST.get("reason", "").strip()
    try:
        campaign = GroupBuyService.cancel_campaign(
            request.user, campaign_id, reason=reason, is_admin=False
        )
        messages.warning(request, f"Campaign '{campaign.title}' has been cancelled.")
    except GroupBuyError as exc:
        messages.error(request, str(exc))
    return redirect("groupbuy:seller_campaign_detail", campaign_id=campaign_id)


# ==============================================================================
# Admin Group Buying Monitoring & Governance
# ==============================================================================


@admin_required
def admin_campaign_list_view(request):
    """Admin overview across all sellers' group buying campaigns."""
    status_filter = request.GET.get("status", "").upper().strip()
    camps = list(GroupBuyingCampaign.objects.all())
    _sync_visible_campaigns(camps)

    campaigns = GroupBuyingCampaign.objects.select_related("seller", "product").order_by("-created_at")
    if status_filter in GroupBuyingCampaign.Status.values:
        campaigns = campaigns.filter(status=status_filter)

    return render(
        request,
        "groupbuy/admin_campaigns.html",
        {
            "campaigns": campaigns,
            "status_filter": status_filter,
            "status_choices": GroupBuyingCampaign.Status.choices,
        },
    )


@admin_required
@require_POST
def admin_campaign_cancel_view(request, campaign_id: int):
    """Admin governance override to cancel an active/pending campaign and log AdminAuditLog."""
    reason = request.POST.get("reason", "").strip() or "Cancelled by platform administrator."
    try:
        campaign = GroupBuyService.cancel_campaign(
            request.user, campaign_id, reason=reason, is_admin=True
        )
        messages.warning(request, f"Campaign '{campaign.title}' cancelled by administrator.")
    except GroupBuyError as exc:
        messages.error(request, str(exc))
    return redirect("groupbuy:admin_campaign_list")
