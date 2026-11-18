"""
GroupBuyService — Complete lifecycle management for Community Group Buying.
Uses SQLite-safe @transaction.atomic + conditional SQL updates rather than
relying on PostgreSQL-style row locking.
"""
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
import secrets
from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import F, Sum
from django.urls import reverse
from django.utils import timezone
from apps.catalog.models import InventoryTransaction, Product
from apps.catalog.services import InventoryService
from apps.core.models import Notification, PlatformSetting
from apps.core.services import AuditService, NotificationService
from apps.groupbuy.models import GroupBuyingCampaign, GroupBuyingParticipation
from apps.orders.models import Order, OrderItem, OrderStatusHistory, SellerOrder
from apps.orders.services import CommissionService
from apps.payments.models import Payment, RefundRecord, SellerLedgerEntry


class GroupBuyError(Exception):
    """Raised when a Group Buying validation, permission, capacity, or state rule fails."""


class GroupBuyService:
    """Service layer managing Group Buying campaigns, commitments, payments, and order creation."""

    ALLOWED_TRANSITIONS = {
        GroupBuyingCampaign.Status.DRAFT: {
            GroupBuyingCampaign.Status.SCHEDULED,
            GroupBuyingCampaign.Status.ACTIVE,
            GroupBuyingCampaign.Status.CANCELLED,
        },
        GroupBuyingCampaign.Status.SCHEDULED: {
            GroupBuyingCampaign.Status.ACTIVE,
            GroupBuyingCampaign.Status.CANCELLED,
        },
        GroupBuyingCampaign.Status.ACTIVE: {
            GroupBuyingCampaign.Status.TARGET_REACHED,
            GroupBuyingCampaign.Status.EXPIRED,
            GroupBuyingCampaign.Status.CANCELLED,
        },
        GroupBuyingCampaign.Status.TARGET_REACHED: {
            GroupBuyingCampaign.Status.PAYMENT_PENDING,
            GroupBuyingCampaign.Status.CANCELLED,
        },
        GroupBuyingCampaign.Status.PAYMENT_PENDING: {
            GroupBuyingCampaign.Status.SUCCESSFUL,
            GroupBuyingCampaign.Status.FAILED,
            GroupBuyingCampaign.Status.CANCELLED,
        },
        GroupBuyingCampaign.Status.SUCCESSFUL: set(),
        GroupBuyingCampaign.Status.FAILED: set(),
        GroupBuyingCampaign.Status.EXPIRED: set(),
        GroupBuyingCampaign.Status.CANCELLED: set(),
    }

    @classmethod
    def _transition_campaign(cls, campaign: GroupBuyingCampaign, new_status: str) -> None:
        allowed = cls.ALLOWED_TRANSITIONS.get(campaign.status, set())
        if new_status not in allowed:
            raise GroupBuyError(
                f"Invalid campaign transition from '{campaign.status}' to '{new_status}'."
            )
        campaign.status = new_status

    @classmethod
    @transaction.atomic
    def create_campaign(cls, seller, cleaned_data: dict, activate_immediately: bool = False) -> GroupBuyingCampaign:
        """Create a validated seller group-buy campaign in DRAFT, SCHEDULED, or ACTIVE state."""
        if not seller.is_approved:
            raise GroupBuyError("Only approved sellers can create group buying campaigns.")

        product = cleaned_data["product"]
        if product.seller_id != seller.id:
            raise GroupBuyError("You can only create campaigns for your own products.")
        if not product.is_active or not product.is_approved_by_admin:
            raise GroupBuyError("Selected product must be active and admin-approved.")

        ref_price = Decimal(cleaned_data["reference_price"]).quantize(Decimal("0.01"))
        grp_price = Decimal(cleaned_data["group_price"]).quantize(Decimal("0.01"))
        min_p = int(cleaned_data["min_participants"])
        max_p = int(cleaned_data["max_participants"])
        stock_limit = int(cleaned_data["campaign_stock_limit"])
        start_at = cleaned_data["start_at"]
        end_at = cleaned_data["end_at"]

        if grp_price <= Decimal("0.00") or grp_price >= ref_price:
            raise GroupBuyError("Group price must be positive and strictly less than reference price.")
        if ref_price > product.price:
            raise GroupBuyError("Reference price cannot exceed product catalog price.")
        if min_p < 2 or max_p < min_p:
            raise GroupBuyError("Participant limits are invalid.")
        if stock_limit < min_p or stock_limit > product.stock:
            raise GroupBuyError(
                "Campaign stock limit must cover min participants and cannot exceed product stock."
            )
        if end_at <= start_at:
            raise GroupBuyError("Campaign end time must be after start time.")

        now = timezone.now()
        status = GroupBuyingCampaign.Status.DRAFT
        if activate_immediately:
            if end_at <= now:
                raise GroupBuyError("Cannot activate a campaign whose end date is in the past.")
            status = (
                GroupBuyingCampaign.Status.SCHEDULED
                if start_at > now
                else GroupBuyingCampaign.Status.ACTIVE
            )

        return GroupBuyingCampaign.objects.create(
            seller=seller,
            product=product,
            title=cleaned_data["title"].strip(),
            description=cleaned_data["description"].strip(),
            terms_and_conditions=cleaned_data.get("terms_and_conditions", "").strip(),
            reference_price=ref_price,
            group_price=grp_price,
            min_participants=min_p,
            max_participants=max_p,
            campaign_stock_limit=stock_limit,
            start_at=start_at,
            end_at=end_at,
            payment_window_hours=int(cleaned_data.get("payment_window_hours") or 24),
            status=status,
        )

    @classmethod
    @transaction.atomic
    def activate_campaign(cls, seller, campaign_id: int) -> GroupBuyingCampaign:
        """Activate a DRAFT campaign into SCHEDULED or ACTIVE based on start_at."""
        campaign = GroupBuyingCampaign.objects.select_related("product", "seller").filter(
            pk=campaign_id, seller=seller
        ).first()
        if not campaign:
            raise GroupBuyError("Group buying campaign not found.")
        if campaign.status != GroupBuyingCampaign.Status.DRAFT:
            raise GroupBuyError("Only DRAFT campaigns can be activated.")

        now = timezone.now()
        if campaign.end_at <= now:
            raise GroupBuyError("Cannot activate a campaign whose end date has passed.")
        if not campaign.product.is_active or not campaign.product.is_approved_by_admin:
            raise GroupBuyError("Product must remain active and approved to launch campaign.")
        if campaign.campaign_stock_limit > campaign.product.stock:
            raise GroupBuyError(
                f"Product stock ({campaign.product.stock}) is below campaign stock limit ({campaign.campaign_stock_limit})."
            )

        target_status = (
            GroupBuyingCampaign.Status.SCHEDULED
            if campaign.start_at > now
            else GroupBuyingCampaign.Status.ACTIVE
        )
        cls._transition_campaign(campaign, target_status)
        campaign.save(update_fields=["status", "updated_at"])
        return campaign

    @classmethod
    @transaction.atomic
    def evaluate_campaign_timers(cls, campaign: GroupBuyingCampaign) -> GroupBuyingCampaign:
        """
        Synchronize campaign status transitions for SCHEDULED -> ACTIVE,
        ACTIVE -> EXPIRED / PAYMENT_PENDING, and PAYMENT_PENDING -> SUCCESSFUL / FAILED.
        """
        now = timezone.now()
        campaign.refresh_from_db()

        if campaign.status == GroupBuyingCampaign.Status.SCHEDULED and campaign.start_at <= now:
            if campaign.end_at > now:
                cls._transition_campaign(campaign, GroupBuyingCampaign.Status.ACTIVE)
                campaign.save(update_fields=["status", "updated_at"])

        if campaign.status == GroupBuyingCampaign.Status.ACTIVE and campaign.end_at <= now:
            active_count = campaign.participations.filter(
                status__in=GroupBuyingCampaign.ACTIVE_PARTICIPATION_STATUSES
            ).count()
            if active_count < campaign.min_participants:
                cls._transition_campaign(campaign, GroupBuyingCampaign.Status.EXPIRED)
                campaign.save(update_fields=["status", "updated_at"])
                committed = list(
                    campaign.participations.filter(
                        status=GroupBuyingParticipation.Status.COMMITTED
                    ).select_related("customer")
                )
                for part in committed:
                    part.status = GroupBuyingParticipation.Status.CANCELLED
                    part.save(update_fields=["status", "updated_at"])
                    NotificationService.notify(
                        recipient=part.customer,
                        category=Notification.Category.GROUP_BUY,
                        title=f"Group Deal Expired: {campaign.title}",
                        message=(
                            f"'{campaign.title}' closed without reaching the minimum target "
                            f"of {campaign.min_participants} participants. No charges were made."
                        ),
                        target_url=reverse("groupbuy:campaign_detail", args=[campaign.slug]),
                    )
            else:
                cls._open_payment_window(campaign)

        if (
            campaign.status == GroupBuyingCampaign.Status.PAYMENT_PENDING
            and campaign.payment_deadline_at
            and campaign.payment_deadline_at <= now
        ):
            # Expire all unpaid invited participations
            unpaid = list(
                campaign.participations.filter(
                    status__in=[
                        GroupBuyingParticipation.Status.COMMITTED,
                        GroupBuyingParticipation.Status.PAYMENT_INVITED,
                    ]
                ).select_related("customer", "order")
            )
            for part in unpaid:
                part.status = GroupBuyingParticipation.Status.PAYMENT_EXPIRED
                part.save(update_fields=["status", "updated_at"])
                if part.order_id and part.order.payment_status != Order.PaymentStatus.SUCCESS:
                    cls._cancel_unpaid_order(part.order, reason="Group buy payment window expired.")
                NotificationService.notify(
                    recipient=part.customer,
                    category=Notification.Category.GROUP_BUY,
                    title=f"Payment Window Expired: {campaign.title}",
                    message=f"Your payment invitation for '{campaign.title}' has expired.",
                    target_url=reverse("groupbuy:my_campaigns"),
                )

            paid_count = campaign.participations.filter(
                status=GroupBuyingParticipation.Status.PAID
            ).count()
            if paid_count >= campaign.min_participants:
                cls._transition_campaign(campaign, GroupBuyingCampaign.Status.SUCCESSFUL)
                campaign.save(update_fields=["status", "updated_at"])
                NotificationService.notify(
                    recipient=campaign.seller.user,
                    category=Notification.Category.GROUP_BUY,
                    title=f"Group Deal Succeeded: {campaign.title}",
                    message=f"'{campaign.title}' finished with {paid_count} paid orders.",
                    target_url=reverse("groupbuy:seller_campaign_detail", args=[campaign.id]),
                )
            else:
                cls._transition_campaign(campaign, GroupBuyingCampaign.Status.FAILED)
                campaign.save(update_fields=["status", "updated_at"])
                cls._handle_failed_or_cancelled_paid_participations(
                    campaign,
                    actor=None,
                    reason="Campaign failed because fewer than minimum required participants completed payment.",
                )

        return campaign

    @classmethod
    def _open_payment_window(cls, campaign: GroupBuyingCampaign) -> None:
        """Transition ACTIVE -> TARGET_REACHED -> PAYMENT_PENDING and invite participants."""
        cls._transition_campaign(campaign, GroupBuyingCampaign.Status.TARGET_REACHED)
        cls._transition_campaign(campaign, GroupBuyingCampaign.Status.PAYMENT_PENDING)
        deadline = timezone.now() + timedelta(hours=campaign.payment_window_hours)
        campaign.payment_deadline_at = deadline
        campaign.save(update_fields=["status", "payment_deadline_at", "updated_at"])

        to_invite = list(
            campaign.participations.filter(
                status=GroupBuyingParticipation.Status.COMMITTED
            ).select_related("customer")
        )
        for part in to_invite:
            part.status = GroupBuyingParticipation.Status.PAYMENT_INVITED
            part.payment_due_at = deadline
            part.save(update_fields=["status", "payment_due_at", "updated_at"])
            NotificationService.notify(
                recipient=part.customer,
                category=Notification.Category.GROUP_BUY,
                title=f"Target Reached — Complete Payment: {campaign.title}",
                message=(
                    f"Group deal '{campaign.title}' reached {campaign.min_participants} participants! "
                    f"Complete payment at ₹{part.committed_unit_price:.2f} before "
                    f"{deadline.strftime('%b %d, %H:%M UTC')} to confirm your order."
                ),
                target_url=reverse("groupbuy:pay_participation", args=[part.id]),
            )

        NotificationService.notify(
            recipient=campaign.seller.user,
            category=Notification.Category.GROUP_BUY,
            title=f"Target Reached: {campaign.title}",
            message=(
                f"Minimum target reached for '{campaign.title}'. "
                "Eligible participants have been invited to complete payment."
            ),
            target_url=reverse("groupbuy:seller_campaign_detail", args=[campaign.id]),
        )

    @classmethod
    @transaction.atomic
    def join_campaign(cls, customer, campaign_id: int, quantity: int = 1) -> GroupBuyingParticipation:
        """Register a customer's commitment in an ACTIVE group buying campaign."""
        if quantity < 1:
            raise GroupBuyError("Quantity must be at least 1.")

        campaign = GroupBuyingCampaign.objects.select_related("product", "seller").filter(
            pk=campaign_id
        ).first()
        if not campaign:
            raise GroupBuyError("Group buying campaign not found.")

        campaign = cls.evaluate_campaign_timers(campaign)
        if campaign.status != GroupBuyingCampaign.Status.ACTIVE:
            raise GroupBuyError(
                f"Cannot join campaign '{campaign.title}' because it is currently '{campaign.get_status_display()}'."
            )
        if campaign.seller.user_id == customer.id:
            raise GroupBuyError("Sellers cannot participate in their own group buying campaign.")
        if not campaign.product.is_active or not campaign.product.is_approved_by_admin:
            raise GroupBuyError("This product is currently unavailable.")

        existing = GroupBuyingParticipation.objects.filter(
            campaign=campaign, customer=customer
        ).first()
        if existing and existing.status in GroupBuyingCampaign.ACTIVE_PARTICIPATION_STATUSES:
            raise GroupBuyError("You have already joined this group buying campaign.")

        # Enforce participant slots & stock allocation safely inside atomic transaction
        active_count = campaign.participations.filter(
            status__in=GroupBuyingCampaign.ACTIVE_PARTICIPATION_STATUSES
        ).count()
        if active_count + 1 > campaign.max_participants:
            raise GroupBuyError("This campaign has reached its maximum participant capacity.")

        committed_qty = (
            campaign.participations.filter(
                status__in=GroupBuyingCampaign.ACTIVE_PARTICIPATION_STATUSES
            ).aggregate(total=Sum("quantity"))["total"]
            or 0
        )
        max_allocatable = min(campaign.campaign_stock_limit, campaign.product.stock)
        if committed_qty + quantity > max_allocatable:
            raise GroupBuyError(
                f"Only {max(0, max_allocatable - committed_qty)} unit(s) remaining within campaign stock limit."
            )

        if existing:
            # Previously LEFT -> allow re-joining cleanly
            existing.quantity = quantity
            existing.committed_unit_price = campaign.group_price
            existing.status = GroupBuyingParticipation.Status.COMMITTED
            existing.payment_due_at = None
            existing.save(
                update_fields=["quantity", "committed_unit_price", "status", "payment_due_at", "updated_at"]
            )
            participation = existing
        else:
            try:
                participation = GroupBuyingParticipation.objects.create(
                    campaign=campaign,
                    customer=customer,
                    quantity=quantity,
                    committed_unit_price=campaign.group_price,
                    status=GroupBuyingParticipation.Status.COMMITTED,
                )
            except IntegrityError:
                raise GroupBuyError("Duplicate participation detected for this campaign.")

        new_count = campaign.participations.filter(
            status__in=GroupBuyingCampaign.ACTIVE_PARTICIPATION_STATUSES
        ).count()
        if new_count >= campaign.min_participants:
            cls._open_payment_window(campaign)

        return participation

    @classmethod
    @transaction.atomic
    def leave_campaign(cls, customer, campaign_id: int) -> GroupBuyingParticipation:
        """Allow customer to leave an ACTIVE campaign before target commitment locks."""
        campaign = GroupBuyingCampaign.objects.filter(pk=campaign_id).first()
        if not campaign:
            raise GroupBuyError("Campaign not found.")
        campaign = cls.evaluate_campaign_timers(campaign)

        participation = GroupBuyingParticipation.objects.filter(
            campaign=campaign, customer=customer
        ).first()
        if not participation or participation.status != GroupBuyingParticipation.Status.COMMITTED:
            raise GroupBuyError("No withdrawable commitment found for this campaign.")
        if campaign.status != GroupBuyingCampaign.Status.ACTIVE:
            raise GroupBuyError(
                "Cannot leave a campaign after the commitment target has been reached or closed."
            )

        participation.status = GroupBuyingParticipation.Status.LEFT
        participation.save(update_fields=["status", "updated_at"])
        return participation

    @classmethod
    @transaction.atomic
    def cancel_campaign(cls, actor, campaign_id: int, reason: str = "", is_admin: bool = False) -> GroupBuyingCampaign:
        """Cancel a non-terminal campaign by seller owner or administrator."""
        qs = GroupBuyingCampaign.objects.select_related("seller", "product")
        campaign = qs.filter(pk=campaign_id).first() if is_admin else qs.filter(
            pk=campaign_id, seller=actor.seller_profile
        ).first()
        if not campaign:
            raise GroupBuyError("Campaign not found or permission denied.")
        if campaign.status in GroupBuyingCampaign.TERMINAL_STATUSES:
            raise GroupBuyError(
                f"Campaign is already in terminal state '{campaign.get_status_display()}'."
            )

        prev_status = campaign.status
        cls._transition_campaign(campaign, GroupBuyingCampaign.Status.CANCELLED)
        campaign.cancellation_reason = reason.strip() or "Cancelled."
        campaign.save(update_fields=["status", "cancellation_reason", "updated_at"])

        # Cancel unpaid participations
        unpaid = list(
            campaign.participations.filter(
                status__in=[
                    GroupBuyingParticipation.Status.COMMITTED,
                    GroupBuyingParticipation.Status.PAYMENT_INVITED,
                ]
            ).select_related("customer", "order")
        )
        for part in unpaid:
            part.status = GroupBuyingParticipation.Status.CANCELLED
            part.save(update_fields=["status", "updated_at"])
            if part.order_id and part.order.payment_status != Order.PaymentStatus.SUCCESS:
                cls._cancel_unpaid_order(part.order, reason=campaign.cancellation_reason)
            NotificationService.notify(
                recipient=part.customer,
                category=Notification.Category.GROUP_BUY,
                title=f"Group Deal Cancelled: {campaign.title}",
                message=f"'{campaign.title}' was cancelled: {campaign.cancellation_reason}",
                target_url=reverse("groupbuy:my_campaigns"),
            )

        # Handle any already PAID orders transparently via payment refund pipeline
        cls._handle_failed_or_cancelled_paid_participations(
            campaign,
            actor=actor,
            reason=campaign.cancellation_reason,
        )

        if is_admin:
            AuditService.log(
                actor=actor,
                action="GROUPBUY_ADMIN_CANCEL",
                target_obj=campaign,
                before_state={"status": prev_status},
                after_state={"status": campaign.status, "reason": campaign.cancellation_reason},
            )
            NotificationService.notify(
                recipient=campaign.seller.user,
                category=Notification.Category.GROUP_BUY,
                title=f"Campaign Cancelled by Admin: {campaign.title}",
                message=f"Administrator cancelled '{campaign.title}': {campaign.cancellation_reason}",
                target_url=reverse("groupbuy:seller_campaign_detail", args=[campaign.id]),
            )

        return campaign

    @classmethod
    def _cancel_unpaid_order(cls, order: Order, reason: str) -> None:
        """Cancel an unpaid Order/SellerOrder without creating a fake refund record."""
        for so in order.seller_orders.select_related("order").prefetch_related("items__product"):
            if so.status in {SellerOrder.Status.CANCELLED, SellerOrder.Status.REJECTED}:
                continue
            prev = so.status
            so.status = SellerOrder.Status.CANCELLED
            so.cancellation_reason = reason
            so.cancelled_at = timezone.now()
            if not so.is_restocked:
                for item in so.items.all():
                    if item.product_id:
                        InventoryService.adjust_stock(
                            product=item.product,
                            variant=item.variant,
                            quantity_change=item.quantity,
                            reason=InventoryTransaction.Reason.CANCELLATION_RESTOCK,
                            note=f"Restocked unpaid group-buy order {so.seller_order_number}",
                            reference_order=so.seller_order_number,
                        )
                so.is_restocked = True
            so.save()
            OrderStatusHistory.objects.create(
                seller_order=so,
                previous_status=prev,
                new_status=SellerOrder.Status.CANCELLED,
                note=reason,
            )
        order.order_status = Order.OrderStatus.CANCELLED
        order.save(update_fields=["order_status", "updated_at"])

    @classmethod
    def _handle_failed_or_cancelled_paid_participations(
        cls,
        campaign: GroupBuyingCampaign,
        actor=None,
        reason: str = "",
    ) -> None:
        """
        Handle PAID participations when a campaign fails or is cancelled:
        - Restocks inventory once via SellerOrder.is_restocked
        - Records honest RefundRecord (DEMO_ONLINE -> PROCESSED manual/demo refund;
          RAZORPAY -> calls live gateway refund if credentials exist, otherwise records
          PENDING RAZORPAY_API refund rather than faking gateway success)
        - Posts REFUND_DEBIT to SellerLedgerEntry and notifies customer.
        """
        paid_parts = list(
            campaign.participations.filter(
                status=GroupBuyingParticipation.Status.PAID
            ).select_related("customer", "order")
        )
        for part in paid_parts:
            order = part.order
            part.status = GroupBuyingParticipation.Status.REFUNDED
            part.save(update_fields=["status", "updated_at"])

            if order is None:
                continue

            for so in order.seller_orders.prefetch_related("items__product"):
                prev = so.status
                so.status = SellerOrder.Status.CANCELLED
                so.cancellation_reason = reason
                so.cancelled_at = timezone.now()
                if not so.is_restocked:
                    for item in so.items.all():
                        if item.product_id:
                            InventoryService.adjust_stock(
                                product=item.product,
                                variant=item.variant,
                                quantity_change=item.quantity,
                                reason=InventoryTransaction.Reason.CANCELLATION_RESTOCK,
                                actor=actor,
                                note=f"Restocked cancelled group-buy {so.seller_order_number}",
                                reference_order=so.seller_order_number,
                            )
                    so.is_restocked = True
                so.refunded_amount = so.subtotal
                so.save()

                OrderStatusHistory.objects.create(
                    seller_order=so,
                    previous_status=prev,
                    new_status=SellerOrder.Status.CANCELLED,
                    actor=actor,
                    note=f"Group deal cancelled/failed: {reason}",
                )

                SellerLedgerEntry.objects.create(
                    seller=so.seller,
                    seller_order=so,
                    entry_type=SellerLedgerEntry.EntryType.REFUND_DEBIT,
                    balance_status=SellerLedgerEntry.BalanceStatus.AVAILABLE,
                    gross_amount=-so.subtotal,
                    commission_amount=-so.commission_amount,
                    net_amount=-so.seller_net_amount,
                    description=f"Group deal reversal for {so.seller_order_number}",
                )

                refund_method = RefundRecord.RefundMethod.MANUAL_ADMIN
                refund_status = RefundRecord.Status.PROCESSED
                provider_refund_id = ""
                refund_notes = reason or "Group deal cancelled/failed — demo online refund recorded."

                if order.payment_method == Order.PaymentMethod.RAZORPAY:
                    refund_method = RefundRecord.RefundMethod.RAZORPAY_API
                    provider_refund_id, gateway_ok = cls._attempt_razorpay_gateway_refund(order, so.subtotal)
                    if gateway_ok:
                        refund_status = RefundRecord.Status.PROCESSED
                        refund_notes = f"Razorpay gateway refund processed ({provider_refund_id})."
                    else:
                        refund_status = RefundRecord.Status.PENDING
                        refund_notes = (
                            "Campaign cancelled/failed; Razorpay provider refund is PENDING gateway execution."
                        )

                RefundRecord.objects.create(
                    order=order,
                    seller_order=so,
                    amount=order.grand_total,
                    refund_method=refund_method,
                    status=refund_status,
                    provider_refund_id=provider_refund_id,
                    processed_by=actor,
                    notes=refund_notes,
                )

            order.order_status = Order.OrderStatus.CANCELLED
            if order.payment_method == Order.PaymentMethod.DEMO_ONLINE or (
                RefundRecord.objects.filter(order=order, status=RefundRecord.Status.PROCESSED).exists()
            ):
                order.payment_status = Order.PaymentStatus.REFUNDED
                Payment.objects.filter(order=order).update(status=Payment.Status.REFUNDED)
            order.save(update_fields=["order_status", "payment_status", "updated_at"])

            NotificationService.notify(
                recipient=part.customer,
                category=Notification.Category.GROUP_BUY,
                title=f"Group Deal Refund Initiated: {campaign.title}",
                message=(
                    f"Order {order.order_number} for cancelled/failed group deal '{campaign.title}' "
                    "has been cancelled and refund initiated."
                ),
                target_url=reverse("orders:customer_order_detail", args=[order.order_number]),
            )

    @staticmethod
    def _attempt_razorpay_gateway_refund(order: Order, amount: Decimal) -> tuple[str, bool]:
        """Attempt live Razorpay refund ONLY when real gateway credentials & live payment_id exist."""
        key_id = getattr(settings, "RAZORPAY_KEY_ID", "")
        key_secret = getattr(settings, "RAZORPAY_KEY_SECRET", "")
        payment = Payment.objects.filter(
            order=order, provider=Payment.Provider.RAZORPAY, status=Payment.Status.SUCCESS
        ).first()
        if key_id and key_secret and payment and payment.provider_payment_id and not payment.provider_payment_id.startswith(("pay_upi_", "pay_qr_")):
            try:
                import razorpay

                client = razorpay.Client(auth=(key_id, key_secret))
                res = client.payment.refund(payment.provider_payment_id, int(amount * 100))
                return res.get("id", ""), True
            except Exception:
                return "", False
        return "", False

    @classmethod
    @transaction.atomic
    def complete_participation_payment(
        cls,
        customer,
        participation_id: int,
        address_data: dict,
        payment_method: str = Order.PaymentMethod.DEMO_ONLINE,
    ) -> tuple[GroupBuyingParticipation, Order]:
        """
        Convert a PAYMENT_INVITED participation into an Order + SellerOrder + OrderItem
        snapshotting campaign.group_price cleanly via guarded atomic SQL stock updates.
        Only confirmed paid orders mark participation as PAID; Razorpay orders start INITIATED
        and transition to PAID exclusively via verify_razorpay_payment -> confirm_paid_order.
        """
        participation = GroupBuyingParticipation.objects.select_related(
            "campaign", "campaign__product", "campaign__seller", "order"
        ).filter(pk=participation_id, customer=customer).first()
        if not participation:
            raise GroupBuyError("Participation record not found.")

        campaign = cls.evaluate_campaign_timers(participation.campaign)
        participation.refresh_from_db()

        if participation.status == GroupBuyingParticipation.Status.PAID and participation.order_id:
            return participation, participation.order

        if participation.status != GroupBuyingParticipation.Status.PAYMENT_INVITED:
            raise GroupBuyError(
                f"Cannot complete payment when participation status is '{participation.get_status_display()}'."
            )
        if campaign.status not in {
            GroupBuyingCampaign.Status.PAYMENT_PENDING,
            GroupBuyingCampaign.Status.SUCCESSFUL,
        }:
            raise GroupBuyError("Campaign payment window is not active.")

        now = timezone.now()
        if participation.payment_due_at and now > participation.payment_due_at:
            participation.status = GroupBuyingParticipation.Status.PAYMENT_EXPIRED
            participation.save(update_fields=["status", "updated_at"])
            raise GroupBuyError("Your payment window has expired.")

        if payment_method not in {Order.PaymentMethod.DEMO_ONLINE, Order.PaymentMethod.RAZORPAY}:
            raise GroupBuyError("Group deals require verified online payment.")

        # Idempotent reuse if customer already initiated an unpaid Order for this participation
        if participation.order_id and participation.order.payment_status != Order.PaymentStatus.SUCCESS:
            existing_order = participation.order
            if payment_method == Order.PaymentMethod.DEMO_ONLINE:
                existing_order.payment_method = Order.PaymentMethod.DEMO_ONLINE
                existing_order.payment_status = Order.PaymentStatus.SUCCESS
                existing_order.order_status = Order.OrderStatus.PLACED
                existing_order.save(update_fields=["payment_method", "payment_status", "order_status", "updated_at"])
                Payment.objects.filter(order=existing_order).update(
                    provider=Payment.Provider.DEMO, status=Payment.Status.SUCCESS
                )
                cls.confirm_paid_order(existing_order)
                participation.refresh_from_db()
            return participation, existing_order

        product = campaign.product
        seller = campaign.seller
        qty = participation.quantity
        unit_price = participation.committed_unit_price

        # Guarded atomic SQL stock decrement (SQLite concurrency-safe without select_for_update)
        updated_rows = Product.objects.filter(
            pk=product.pk,
            is_active=True,
            is_approved_by_admin=True,
            stock__gte=qty,
        ).update(stock=F("stock") - qty)
        if updated_rows != 1:
            raise GroupBuyError(f"Insufficient available inventory for '{product.name}'.")

        product.refresh_from_db()
        subtotal = (unit_price * Decimal(qty)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        setting = PlatformSetting.get_solo()
        shipping_total = (
            Decimal("0.00")
            if subtotal >= setting.free_shipping_threshold
            else setting.default_shipping_fee
        )
        tax_total = (
            (subtotal * setting.tax_percent / Decimal("100.00")).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            if setting.tax_percent > Decimal("0.00")
            else Decimal("0.00")
        )
        grand_total = (subtotal + shipping_total + tax_total).quantize(Decimal("0.01"))

        comm = CommissionService.calculate_commission(subtotal, seller.effective_commission_rate)

        order_number = f"MC-GB-{timezone.now().strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}"
        while Order.objects.filter(order_number=order_number).exists():
            order_number = f"MC-GB-{timezone.now().strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}"

        is_instant_paid = payment_method == Order.PaymentMethod.DEMO_ONLINE
        order = Order.objects.create(
            customer=customer,
            order_number=order_number,
            idempotency_key=f"GRP-{participation.idempotency_key}",
            subtotal=subtotal,
            shipping_total=shipping_total,
            discount_total=Decimal("0.00"),
            tax_total=tax_total,
            grand_total=grand_total,
            payment_method=payment_method,
            payment_status=(
                Order.PaymentStatus.SUCCESS if is_instant_paid else Order.PaymentStatus.INITIATED
            ),
            order_status=(
                Order.OrderStatus.PLACED if is_instant_paid else Order.OrderStatus.PENDING_PAYMENT
            ),
            shipping_full_name=address_data["full_name"].strip(),
            shipping_email=address_data["email"].strip(),
            shipping_phone=address_data["phone"].strip(),
            shipping_address_line1=address_data["address_line1"].strip(),
            shipping_address_line2=address_data.get("address_line2", "").strip(),
            shipping_city=address_data["city"].strip(),
            shipping_state=address_data["state"].strip(),
            shipping_postal_code=address_data["postal_code"].strip(),
            shipping_country=address_data.get("country", "India").strip() or "India",
            order_notes=address_data.get("order_notes", "").strip()
            or f"Group Buying Campaign: {campaign.title}",
        )

        seller_order_number = f"{order_number}-S1"
        seller_order = SellerOrder.objects.create(
            order=order,
            seller=seller,
            seller_order_number=seller_order_number,
            subtotal=subtotal,
            discount_amount=Decimal("0.00"),
            shipping_total=shipping_total,
            tax_amount=tax_total,
            commission_rate=comm["commission_rate"],
            commission_amount=comm["commission_amount"],
            seller_net_amount=comm["seller_net_amount"],
            status=SellerOrder.Status.NEW,
        )

        OrderStatusHistory.objects.create(
            seller_order=seller_order,
            previous_status="",
            new_status=SellerOrder.Status.NEW,
            actor=customer,
            note=f"Created from Group Buy Campaign '{campaign.title}' at ₹{unit_price:.2f}.",
        )

        OrderItem.objects.create(
            seller_order=seller_order,
            product=product,
            product_name_snapshot=f"{product.name} [Group Deal]",
            product_sku_snapshot=product.sku,
            unit_price=unit_price,
            quantity=qty,
            line_total=subtotal,
        )

        InventoryService.record_ledger_only(
            product=product,
            quantity_change=-qty,
            stock_after=product.stock,
            reason=InventoryTransaction.Reason.SALE,
            actor=customer,
            note=f"Group deal sale ({campaign.title}) in {seller_order_number}",
            reference_order=seller_order_number,
        )

        from apps.shipping.models import Shipment
        from apps.payments.services import PaymentService

        Shipment.objects.create(seller_order=seller_order, status=Shipment.Status.NOT_SHIPPED)

        SellerLedgerEntry.objects.create(
            seller=seller,
            seller_order=seller_order,
            entry_type=SellerLedgerEntry.EntryType.SALE_CREDIT,
            balance_status=SellerLedgerEntry.BalanceStatus.PENDING,
            gross_amount=subtotal,
            discount_amount=Decimal("0.00"),
            commission_amount=comm["commission_amount"],
            net_amount=comm["seller_net_amount"],
            description=f"Group deal sale {seller_order_number}",
        )

        PaymentService.create_payment_for_order(order)

        participation.order = order
        if is_instant_paid:
            participation.status = GroupBuyingParticipation.Status.PAID
            participation.paid_at = now
            participation.save(update_fields=["order", "status", "paid_at", "updated_at"])
            cls._check_campaign_completion_after_payment(campaign)
        else:
            # Remains PAYMENT_INVITED until Razorpay signature is verified server-side
            participation.save(update_fields=["order", "updated_at"])

        return participation, order

    @classmethod
    def _check_campaign_completion_after_payment(cls, campaign: GroupBuyingCampaign) -> None:
        """Transition PAYMENT_PENDING -> SUCCESSFUL once minimum paid orders threshold is met."""
        paid_count = campaign.participations.filter(
            status=GroupBuyingParticipation.Status.PAID
        ).count()
        if (
            campaign.status == GroupBuyingCampaign.Status.PAYMENT_PENDING
            and paid_count >= campaign.min_participants
        ):
            cls._transition_campaign(campaign, GroupBuyingCampaign.Status.SUCCESSFUL)
            campaign.save(update_fields=["status", "updated_at"])
            NotificationService.notify(
                recipient=campaign.seller.user,
                category=Notification.Category.GROUP_BUY,
                title=f"Group Deal Confirmed Successful: {campaign.title}",
                message=(
                    f"'{campaign.title}' reached {paid_count} confirmed paid order(s) "
                    f"and is now ready for seller fulfillment."
                ),
                target_url=reverse("groupbuy:seller_campaign_detail", args=[campaign.id]),
            )

    @classmethod
    @transaction.atomic
    def confirm_paid_order(cls, order: Order) -> None:
        """Called once an online/Razorpay payment succeeds to convert participation -> PAID."""
        part = GroupBuyingParticipation.objects.select_related("campaign", "campaign__seller").filter(
            order=order
        ).first()
        if not part:
            return
        if order.payment_status != Order.PaymentStatus.SUCCESS:
            return
        if part.status != GroupBuyingParticipation.Status.PAID:
            part.status = GroupBuyingParticipation.Status.PAID
            part.paid_at = timezone.now()
            part.save(update_fields=["status", "paid_at", "updated_at"])
            cls._check_campaign_completion_after_payment(part.campaign)
