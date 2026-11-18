"""
Views for Circular Commerce:
- Landing showcase & certified Refurbished Catalog
- Customer Trade-In submission, status tracking, offer decision, dispute escalation & Credit Wallet
- Authorized Refurbisher queue, inspection/offer form, handover confirmation & Refurbished listing
- Admin refurbisher authorization, trade-in governance, dispute resolution & credit ledger
"""
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST
from apps.accounts.models import SellerProfile
from apps.catalog.models import Category, Product
from apps.circular.forms import (
    RefurbishedProductForm,
    SellerInspectionOfferForm,
    TradeInRequestForm,
)
from apps.circular.models import (
    MarketplaceCreditTransaction,
    TradeInRequest,
)
from apps.circular.services import CircularError, CreditService, TradeInService
from apps.core.models import Notification
from apps.core.permissions import admin_required, authorized_refurbisher_required, customer_required
from apps.core.services import AuditService, NotificationService


def circular_landing_view(request):
    """Public Circular Commerce & Trade-In Landing Page with Refurbished highlights."""
    refurbished_products = (
        Product.objects.filter(
            is_active=True,
            is_approved_by_admin=True,
            seller__approval_status=SellerProfile.ApprovalStatus.APPROVED,
            condition__in=[Product.Condition.REFURBISHED, Product.Condition.USED],
        )
        .select_related("seller", "category")
        .order_by("-created_at")[:6]
    )
    categories = Category.objects.filter(is_active=True).order_by("name")
    return render(
        request,
        "circular/landing.html",
        {
            "refurbished_products": refurbished_products,
            "categories": categories,
        },
    )


def refurbished_catalog_view(request):
    """Dedicated browse page for Certified Refurbished & Pre-Owned products."""
    grade = request.GET.get("grade", "").upper().strip()
    products_qs = Product.objects.filter(
        is_active=True,
        is_approved_by_admin=True,
        seller__approval_status=SellerProfile.ApprovalStatus.APPROVED,
        condition__in=[Product.Condition.REFURBISHED, Product.Condition.USED],
    ).select_related("seller", "category")

    if grade in Product.RefurbishedGrade.values:
        products_qs = products_qs.filter(refurbished_grade=grade)

    return render(
        request,
        "circular/refurbished_catalog.html",
        {
            "products": products_qs.order_by("-created_at"),
            "grade": grade,
            "grade_choices": Product.RefurbishedGrade.choices,
        },
    )


@customer_required
def trade_in_create_view(request):
    """Customer form to submit a used device for Trade-In evaluation."""
    if request.method == "POST":
        form = TradeInRequestForm(request.POST, request.FILES)
        if form.is_valid():
            images = [
                form.cleaned_data.get("photo_1"),
                form.cleaned_data.get("photo_2"),
            ]
            trade_in = TradeInService.submit_trade_in(
                request.user, form.cleaned_data, image_files=images
            )
            messages.success(
                request,
                f"Trade-In Request {trade_in.request_number} submitted! Estimated credit range: "
                f"₹{trade_in.estimated_min_value:.2f} – ₹{trade_in.estimated_max_value:.2f} (subject to inspection).",
            )
            return redirect("circular:trade_in_detail", request_number=trade_in.request_number)
    else:
        form = TradeInRequestForm()

    return render(request, "circular/trade_in_form.html", {"form": form})


@customer_required
def my_trade_ins_view(request):
    """Customer's personal trade-in history & inspection statuses."""
    trade_ins = (
        TradeInRequest.objects.filter(customer=request.user)
        .select_related("category", "assigned_seller", "offer")
        .order_by("-created_at")
    )
    return render(
        request,
        "circular/my_trade_ins.html",
        {
            "trade_ins": trade_ins,
            "available_credit": CreditService.get_available_balance(request.user),
            "pending_credit": CreditService.get_pending_balance(request.user),
        },
    )


@customer_required
def trade_in_detail_view(request, request_number: str):
    """Customer view tracking one TradeInRequest, inspection report, and offer acceptance."""
    trade_in = get_object_or_404(
        TradeInRequest.objects.select_related(
            "category", "assigned_seller", "inspection", "offer", "refurbished_product"
        ).prefetch_related("images"),
        request_number=request_number,
        customer=request.user,
    )
    return render(
        request,
        "circular/trade_in_detail.html",
        {"trade_in": trade_in},
    )


@customer_required
@require_POST
def respond_offer_view(request, request_number: str):
    """Customer accepts or rejects an authorized refurbisher's final TradeInOffer."""
    trade_in = get_object_or_404(TradeInRequest, request_number=request_number, customer=request.user)
    decision = request.POST.get("decision", "").lower().strip()
    try:
        TradeInService.respond_to_offer(request.user, trade_in.id, decision)
        if decision == "accept":
            messages.success(
                request,
                "Offer accepted! Your Marketplace Credit will unlock once the seller confirms physical handover.",
            )
        else:
            messages.info(request, "Trade-in offer declined.")
    except CircularError as exc:
        messages.error(request, str(exc))

    return redirect("circular:trade_in_detail", request_number=request_number)


@customer_required
@require_POST
def raise_dispute_view(request, request_number: str):
    """Customer escalates a trade-in valuation/inspection dispute to Admin."""
    trade_in = get_object_or_404(TradeInRequest, request_number=request_number, customer=request.user)
    reason = request.POST.get("dispute_reason", "").strip()
    if not reason:
        messages.error(request, "Please provide a clear reason to raise a dispute.")
        return redirect("circular:trade_in_detail", request_number=request_number)

    trade_in.status = TradeInRequest.Status.DISPUTED
    trade_in.dispute_reason = reason[:1000]
    trade_in.save(update_fields=["status", "dispute_reason", "updated_at"])
    messages.warning(
        request,
        f"Trade-In {trade_in.request_number} has been flagged for administrator review.",
    )
    return redirect("circular:trade_in_detail", request_number=request_number)


@customer_required
def credit_wallet_view(request):
    """Customer Marketplace Credit balance and immutable transaction ledger."""
    transactions = MarketplaceCreditTransaction.objects.filter(customer=request.user).select_related(
        "trade_in", "order"
    )
    return render(
        request,
        "circular/credit_wallet.html",
        {
            "available_credit": CreditService.get_available_balance(request.user),
            "pending_credit": CreditService.get_pending_balance(request.user),
            "transactions": transactions,
        },
    )


# ==============================================================================
# Authorized Refurbisher / Seller Circular Commerce Operations
# ==============================================================================


@authorized_refurbisher_required
def seller_trade_in_list_view(request):
    """Authorized refurbisher workspace: open submissions + assigned queue."""
    seller = request.user.seller_profile
    open_requests = TradeInRequest.objects.filter(
        status=TradeInRequest.Status.SUBMITTED, assigned_seller__isnull=True
    ).select_related("category", "customer")
    assigned_requests = TradeInRequest.objects.filter(
        assigned_seller=seller
    ).select_related("category", "customer", "offer", "refurbished_product")

    return render(
        request,
        "circular/seller_trade_in_list.html",
        {
            "seller": seller,
            "open_requests": open_requests,
            "assigned_requests": assigned_requests,
        },
    )


@authorized_refurbisher_required
@require_POST
def seller_claim_trade_in_view(request, trade_in_id: int):
    """Claim an open SUBMITTED trade-in request for inspection."""
    seller = request.user.seller_profile
    try:
        ti = TradeInService.claim_for_inspection(seller, trade_in_id)
        messages.success(request, f"Claimed {ti.request_number} for physical inspection.")
        return redirect("circular:seller_inspect_trade_in", request_number=ti.request_number)
    except CircularError as exc:
        messages.error(request, str(exc))
        return redirect("circular:seller_trade_in_list")


@authorized_refurbisher_required
def seller_inspect_trade_in_view(request, request_number: str):
    """Authorized refurbisher views customer submission and records inspection + final offer."""
    seller = request.user.seller_profile
    trade_in = get_object_or_404(
        TradeInRequest.objects.select_related(
            "category", "customer", "inspection", "offer", "refurbished_product"
        ).prefetch_related("images"),
        request_number=request_number,
        assigned_seller=seller,
    )

    if request.method == "POST":
        form = SellerInspectionOfferForm(request.POST, request.FILES)
        if form.is_valid():
            try:
                TradeInService.submit_inspection_and_offer(
                    seller=seller,
                    trade_in_id=trade_in.id,
                    verified_condition=form.cleaned_data["verified_condition"],
                    findings=form.cleaned_data["findings"],
                    functional_check_passed=form.cleaned_data["functional_check_passed"],
                    offer_amount=form.cleaned_data["offer_amount"],
                    adjustment_explanation=form.cleaned_data["adjustment_explanation"],
                    validity_days=form.cleaned_data["validity_days"],
                    evidence_image=form.cleaned_data.get("evidence_image"),
                )
                messages.success(
                    request,
                    f"Inspection recorded and offer submitted for {trade_in.request_number}.",
                )
                return redirect("circular:seller_inspect_trade_in", request_number=request_number)
            except CircularError as exc:
                messages.error(request, str(exc))
    else:
        form = SellerInspectionOfferForm(
            initial={"verified_condition": trade_in.declared_condition}
        )

    return render(
        request,
        "circular/seller_inspect_detail.html",
        {
            "seller": seller,
            "trade_in": trade_in,
            "form": form,
        },
    )


@authorized_refurbisher_required
@require_POST
def seller_confirm_handover_view(request, request_number: str):
    """Confirm handover of customer device and release AVAILABLE marketplace credit."""
    seller = request.user.seller_profile
    trade_in = get_object_or_404(
        TradeInRequest, request_number=request_number, assigned_seller=seller
    )
    notes = request.POST.get("handover_notes", "").strip()
    try:
        TradeInService.confirm_handover_and_acquire(seller, trade_in.id, handover_notes=notes)
        messages.success(
            request,
            f"Handover confirmed! Acquisition completed and Marketplace Credit released to customer.",
        )
    except CircularError as exc:
        messages.error(request, str(exc))
    return redirect("circular:seller_inspect_trade_in", request_number=request_number)


@authorized_refurbisher_required
def seller_create_refurbished_view(request):
    """Publish a Certified Refurbished or Used product listing (optionally linked to TradeInRequest)."""
    seller = request.user.seller_profile
    trade_in_id = request.GET.get("trade_in") or request.POST.get("trade_in_id") or None
    linked_trade_in = None
    if trade_in_id:
        linked_trade_in = get_object_or_404(
            TradeInRequest, pk=trade_in_id, assigned_seller=seller
        )

    if request.method == "POST":
        form = RefurbishedProductForm(request.POST, request.FILES)
        if form.is_valid():
            try:
                product = TradeInService.create_refurbished_product(
                    seller=seller,
                    cleaned_data=form.cleaned_data,
                    trade_in_id=linked_trade_in.id if linked_trade_in else None,
                )
                messages.success(
                    request,
                    f"Refurbished listing '{product.name}' published to the marketplace.",
                )
                return redirect("catalog:product_detail", slug=product.slug)
            except CircularError as exc:
                messages.error(request, str(exc))
    else:
        initial = {}
        if linked_trade_in:
            initial = {
                "category": linked_trade_in.category,
                "name": f"{linked_trade_in.brand} {linked_trade_in.model_name} (Refurbished)",
                "original_model": f"{linked_trade_in.brand} {linked_trade_in.model_name}",
                "condition": Product.Condition.REFURBISHED,
                "stock": 1,
            }
        form = RefurbishedProductForm(initial=initial)

    return render(
        request,
        "circular/seller_refurbished_form.html",
        {
            "seller": seller,
            "form": form,
            "linked_trade_in": linked_trade_in,
        },
    )


# ==============================================================================
# Admin Circular Commerce Governance Views
# ==============================================================================


@admin_required
def admin_trade_in_list_view(request):
    """Admin governance console for all Trade-In lifecycle requests & disputes."""
    status_filter = request.GET.get("status", "").upper().strip()
    trade_ins = TradeInRequest.objects.select_related(
        "customer", "category", "assigned_seller", "offer", "refurbished_product"
    ).order_by("-created_at")
    if status_filter in TradeInRequest.Status.values:
        trade_ins = trade_ins.filter(status=status_filter)

    sellers = SellerProfile.objects.filter(
        approval_status=SellerProfile.ApprovalStatus.APPROVED
    ).order_by("store_name")

    return render(
        request,
        "circular/admin_trade_ins.html",
        {
            "trade_ins": trade_ins,
            "sellers": sellers,
            "status_filter": status_filter,
            "status_choices": TradeInRequest.Status.choices,
        },
    )


@admin_required
@require_POST
def admin_toggle_refurbisher_view(request, seller_id: int):
    """Grant or revoke Authorized Refurbisher privileges for an approved SellerProfile."""
    seller = get_object_or_404(SellerProfile, pk=seller_id)
    prev = seller.is_authorized_refurbisher
    seller.is_authorized_refurbisher = not seller.is_authorized_refurbisher
    seller.save(update_fields=["is_authorized_refurbisher", "updated_at"])

    AuditService.log(
        actor=request.user,
        action="SELLER_REFURBISHER_TOGGLE",
        target_obj=seller,
        before_state={"is_authorized_refurbisher": prev},
        after_state={"is_authorized_refurbisher": seller.is_authorized_refurbisher},
    )
    NotificationService.notify(
        recipient=seller.user,
        category=Notification.Category.TRADE_IN,
        title="Refurbisher Authorization Updated",
        message=(
            f"Store '{seller.store_name}' refurbisher authorization is now "
            f"{'ENABLED' if seller.is_authorized_refurbisher else 'REVOKED'}."
        ),
        target_url=reverse("accounts:seller_onboarding"),
    )
    messages.success(
        request,
        f"Refurbisher authorization for '{seller.store_name}' is now "
        f"{'enabled' if seller.is_authorized_refurbisher else 'disabled'}.",
    )
    return redirect(request.POST.get("next") or "dashboard:admin_seller_approvals")


@admin_required
@require_POST
def admin_resolve_dispute_view(request, trade_in_id: int):
    """Admin resolves a disputed TradeInRequest and writes AdminAuditLog."""
    new_status = request.POST.get("status", TradeInRequest.Status.CANCELLED)
    note = request.POST.get("admin_resolution_note", "").strip()
    try:
        ti = TradeInService.resolve_dispute_by_admin(request.user, trade_in_id, note, new_status)
        messages.success(request, f"Dispute on {ti.request_number} updated to {ti.get_status_display()}.")
    except CircularError as exc:
        messages.error(request, str(exc))
    return redirect("circular:admin_trade_in_list")


@admin_required
def admin_credit_ledger_view(request):
    """Admin monitor for immutable MarketplaceCreditTransaction records."""
    transactions = MarketplaceCreditTransaction.objects.select_related(
        "customer", "trade_in", "order"
    ).order_by("-created_at", "-id")[:150]
    return render(
        request,
        "circular/admin_credits.html",
        {"transactions": transactions},
    )
