"""Core views for MultiCart homepage, Notification Center, and Customer Support Tickets."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.utils import OperationalError, ProgrammingError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST
from apps.accounts.models import SellerProfile
from apps.core.forms import SupportTicketForm, TicketMessageForm
from apps.core.models import Notification, SupportTicket
from apps.core.permissions import customer_required
from apps.core.services import NotificationService


def home_view(request):
    """
    Public Marketplace Homepage.
    Displays featured categories, featured active products from approved sellers,
    and verified seller storefronts.
    """
    categories = []
    featured_products = []
    approved_sellers = []
    active_group_campaigns = []

    try:
        approved_sellers = list(
            SellerProfile.objects.filter(
                approval_status=SellerProfile.ApprovalStatus.APPROVED,
                user__is_active=True,
            ).select_related("user")[:6]
        )
    except (OperationalError, ProgrammingError):
        pass

    try:
        from apps.catalog.models import Category, Product

        categories = list(
            Category.objects.filter(is_active=True, parent__isnull=True).order_by("name")[:8]
        )
        featured_products = list(
            Product.objects.filter(
                is_active=True,
                is_approved_by_admin=True,
                seller__approval_status=SellerProfile.ApprovalStatus.APPROVED,
            )
            .select_related("seller", "category")
            .order_by("-created_at")[:8]
        )
    except (OperationalError, ProgrammingError, ImportError, Exception):
        pass

    try:
        from apps.groupbuy.models import GroupBuyingCampaign
        from apps.groupbuy.services import GroupBuyService

        cands = list(
            GroupBuyingCampaign.objects.filter(
                status__in=[
                    GroupBuyingCampaign.Status.SCHEDULED,
                    GroupBuyingCampaign.Status.ACTIVE,
                    GroupBuyingCampaign.Status.PAYMENT_PENDING,
                ]
            )
            .select_related("product", "seller")
            .order_by("-created_at")[:6]
        )
        for camp in cands:
            synced = GroupBuyService.evaluate_campaign_timers(camp)
            if synced.status in {
                GroupBuyingCampaign.Status.ACTIVE,
                GroupBuyingCampaign.Status.PAYMENT_PENDING,
            }:
                active_group_campaigns.append(synced)
                if len(active_group_campaigns) >= 3:
                    break
    except (OperationalError, ProgrammingError, ImportError, Exception):
        pass

    return render(
        request,
        "core/home.html",
        {
            "categories": categories,
            "featured_products": featured_products,
            "approved_sellers": approved_sellers,
            "active_group_campaigns": active_group_campaigns,
        },
    )


# ==============================================================================
# In-App Notification Center (Strictly User-Scoped)
# ==============================================================================


@login_required
def notification_list_view(request):
    """Display the authenticated user's notification center."""
    notifications = Notification.objects.filter(recipient=request.user).order_by("-created_at")
    unread_count = notifications.filter(is_read=False).count()
    return render(
        request,
        "core/notifications.html",
        {
            "notifications": notifications,
            "unread_count": unread_count,
        },
    )


@login_required
@require_POST
def notification_mark_read_view(request, notification_id: int):
    """Mark one notification owned by request.user as read and optionally redirect to target_url."""
    notification = get_object_or_404(
        Notification, pk=notification_id, recipient=request.user
    )
    if not notification.is_read:
        notification.is_read = True
        notification.save(update_fields=["is_read", "updated_at"])

    if request.POST.get("follow") == "1" and notification.target_url:
        return redirect(notification.target_url)
    return redirect("core:notifications")


@login_required
@require_POST
def notification_mark_all_read_view(request):
    """Mark all notifications for the current user as read."""
    Notification.objects.filter(recipient=request.user, is_read=False).update(is_read=True)
    messages.success(request, "All notifications marked as read.")
    return redirect("core:notifications")


# ==============================================================================
# Customer Support Tickets & Dispute Resolution
# ==============================================================================


@customer_required
def support_ticket_list_view(request):
    """List support tickets owned exclusively by request.user."""
    tickets = SupportTicket.objects.filter(customer=request.user).select_related(
        "order", "seller_order", "assigned_to"
    )
    return render(request, "core/support_ticket_list.html", {"tickets": tickets})


@customer_required
def support_ticket_create_view(request):
    """Create a new customer support ticket or dispute."""
    if request.method == "POST":
        form = SupportTicketForm(request.POST, request.FILES, user=request.user)
        if form.is_valid():
            ticket = form.save(commit=False)
            ticket.customer = request.user
            ticket.save()
            messages.success(
                request,
                f"Support ticket {ticket.ticket_number} submitted. Our team will respond shortly.",
            )
            return redirect("core:support_ticket_detail", ticket_number=ticket.ticket_number)
    else:
        initial = {}
        order_id = request.GET.get("order")
        so_id = request.GET.get("seller_order")
        if order_id:
            initial["order"] = order_id
        if so_id:
            initial["seller_order"] = so_id
        form = SupportTicketForm(initial=initial, user=request.user)

    return render(request, "core/support_ticket_form.html", {"form": form})


@customer_required
def support_ticket_detail_view(request, ticket_number: str):
    """View conversation thread and reply on a support ticket owned by request.user."""
    ticket = get_object_or_404(
        SupportTicket.objects.select_related("order", "seller_order", "assigned_to").prefetch_related(
            "messages__sender"
        ),
        ticket_number=ticket_number,
        customer=request.user,
    )

    if request.method == "POST":
        reply_form = TicketMessageForm(request.POST, request.FILES)
        if reply_form.is_valid():
            msg = reply_form.save(commit=False)
            msg.ticket = ticket
            msg.sender = request.user
            msg.save()
            if ticket.status == SupportTicket.Status.WAITING_FOR_CUSTOMER:
                ticket.status = SupportTicket.Status.IN_PROGRESS
                ticket.save(update_fields=["status", "updated_at"])
            if ticket.assigned_to:
                NotificationService.notify(
                    recipient=ticket.assigned_to,
                    category=Notification.Category.SUPPORT,
                    title=f"Customer Reply on {ticket.ticket_number}",
                    message=f"{request.user.full_name} replied on ticket {ticket.ticket_number}.",
                    target_url=reverse("dashboard:admin_ticket_detail", args=[ticket.ticket_number]),
                )
            messages.success(request, "Reply added to your support ticket.")
            return redirect("core:support_ticket_detail", ticket_number=ticket.ticket_number)
    else:
        reply_form = TicketMessageForm()

    return render(
        request,
        "core/support_ticket_detail.html",
        {
            "ticket": ticket,
            "reply_form": reply_form,
        },
    )
