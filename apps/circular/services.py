"""
Circular Commerce Services:
- ValuationEngine: Deterministic rule-based trade-in estimate calculation.
- TradeInService: Submission, authorized refurbisher claim/inspection/offer, customer decision,
  handover confirmation & refurbished listing creation.
- CreditService: Append-only immutable MarketplaceCreditTransaction ledger.
"""
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from django.db import transaction
from django.db.models import Sum
from django.urls import reverse
from django.utils import timezone
from apps.catalog.models import InventoryTransaction, Product
from apps.catalog.services import InventoryService
from apps.circular.models import (
    MarketplaceCreditTransaction,
    TradeInImage,
    TradeInInspection,
    TradeInOffer,
    TradeInRequest,
    ValuationRule,
)
from apps.core.models import Notification
from apps.core.services import AuditService, NotificationService


class CircularError(Exception):
    """Raised when a trade-in, valuation, authorization, or credit ledger rule fails."""


class ValuationEngine:
    """
    Deterministic, rule-based valuation calculator producing an estimated value range
    based on Category rules, Condition grade, Device age, and Declared defects.
    Estimates are non-binding until physical inspection & final seller offer.
    """

    DEFAULT_MULTIPLIERS = {
        TradeInRequest.ConditionGrade.LIKE_NEW: Decimal("0.75"),
        TradeInRequest.ConditionGrade.EXCELLENT: Decimal("0.65"),
        TradeInRequest.ConditionGrade.GOOD: Decimal("0.52"),
        TradeInRequest.ConditionGrade.FAIR: Decimal("0.38"),
        TradeInRequest.ConditionGrade.DAMAGED: Decimal("0.20"),
    }

    @classmethod
    def calculate_estimate(
        cls,
        category,
        base_reference_value: Decimal,
        age_months: int,
        declared_condition: str,
        declared_defects: str = "",
    ) -> dict:
        rule = ValuationRule.objects.filter(category=category).first()
        base_val = Decimal(base_reference_value)
        if rule:
            base_val = min(base_val, rule.max_reference_cap)
            mult_map = {
                TradeInRequest.ConditionGrade.LIKE_NEW: rule.like_new_multiplier,
                TradeInRequest.ConditionGrade.EXCELLENT: rule.excellent_multiplier,
                TradeInRequest.ConditionGrade.GOOD: rule.good_multiplier,
                TradeInRequest.ConditionGrade.FAIR: rule.fair_multiplier,
                TradeInRequest.ConditionGrade.DAMAGED: rule.damaged_multiplier,
            }
            monthly_dep = rule.monthly_depreciation_percent
            max_dep = rule.max_age_depreciation_percent
            defect_pct = rule.defect_penalty_percent
        else:
            mult_map = cls.DEFAULT_MULTIPLIERS
            monthly_dep = Decimal("1.00")
            max_dep = Decimal("40.00")
            defect_pct = Decimal("12.00")

        cond_mult = mult_map.get(declared_condition, Decimal("0.45"))

        # Age depreciation factor (capped)
        age_dep_pct = min(max_dep, Decimal(max(0, age_months)) * monthly_dep)
        age_factor = (Decimal("100.00") - age_dep_pct) / Decimal("100.00")

        # Count comma/newline-separated defects (capped at 3 defects penalty)
        defects_list = [
            d.strip() for d in (declared_defects or "").replace("\n", ",").split(",") if d.strip()
        ]
        defect_count = min(3, len(defects_list))
        defect_factor = max(
            Decimal("0.40"),
            (Decimal("100.00") - Decimal(defect_count) * defect_pct) / Decimal("100.00"),
        )

        midpoint = (base_val * cond_mult * age_factor * defect_factor).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        midpoint = max(Decimal("50.00"), midpoint)
        est_min = (midpoint * Decimal("0.85")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        est_max = (midpoint * Decimal("1.10")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        return {
            "midpoint": midpoint,
            "estimated_min_value": est_min,
            "estimated_max_value": est_max,
        }


class CreditService:
    """Append-only ledger manager for Marketplace Credit balances."""

    @staticmethod
    def get_available_balance(customer) -> Decimal:
        """
        Compute spendable credit balance exclusively from non-PENDING ledger entries:
        AVAILABLE + SPENT (negative) + ORDER_REFUND_REVERSAL + ADMIN_ADJUSTMENT.
        PENDING trade-in credits awaiting handover are strictly excluded.
        """
        if not customer or not getattr(customer, "is_authenticated", False):
            return Decimal("0.00")
        agg = MarketplaceCreditTransaction.objects.filter(
            customer=customer,
            status__in=[
                MarketplaceCreditTransaction.Status.AVAILABLE,
                MarketplaceCreditTransaction.Status.SPENT,
                MarketplaceCreditTransaction.Status.REVERSED,
            ],
        ).aggregate(total=Sum("amount"))
        total = Decimal(agg["total"] or "0.00").quantize(Decimal("0.01"))
        return max(Decimal("0.00"), total)

    @staticmethod
    def get_pending_balance(customer) -> Decimal:
        """Compute pending trade-in credits for offers accepted but awaiting physical handover."""
        if not customer or not getattr(customer, "is_authenticated", False):
            return Decimal("0.00")
        pending_qs = MarketplaceCreditTransaction.objects.filter(
            customer=customer,
            status=MarketplaceCreditTransaction.Status.PENDING,
            trade_in__status=TradeInRequest.Status.OFFER_ACCEPTED,
        )
        agg = pending_qs.aggregate(total=Sum("amount"))
        return Decimal(agg["total"] or "0.00").quantize(Decimal("0.01"))

    @classmethod
    @transaction.atomic
    def spend_credit(
        cls,
        customer,
        amount: Decimal,
        order,
        idempotency_key: str,
        description: str = "",
    ) -> MarketplaceCreditTransaction:
        """
        Spend AVAILABLE marketplace credit toward a customer Order cleanly & idempotently.
        Never allows spending PENDING credits or overdrawing balance.
        """
        existing = MarketplaceCreditTransaction.objects.filter(
            idempotency_key=idempotency_key
        ).first()
        if existing:
            return existing

        amt = Decimal(amount).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if amt <= Decimal("0.00"):
            raise CircularError("Credit spend amount must be positive.")

        avail = cls.get_available_balance(customer)
        if avail < amt:
            raise CircularError(
                f"Insufficient available marketplace credit (Available: ₹{avail:.2f}, Requested: ₹{amt:.2f})."
            )

        new_balance = (avail - amt).quantize(Decimal("0.01"))
        return MarketplaceCreditTransaction.objects.create(
            customer=customer,
            order=order,
            entry_type=MarketplaceCreditTransaction.EntryType.ORDER_SPEND,
            status=MarketplaceCreditTransaction.Status.SPENT,
            amount=-amt,
            balance_after=new_balance,
            description=description or f"Credit applied to order {order.order_number}",
            idempotency_key=idempotency_key,
        )

    @classmethod
    @transaction.atomic
    def reverse_credit_spend(cls, order, reason: str = "") -> MarketplaceCreditTransaction | None:
        """Reverse spent marketplace credit back to AVAILABLE when an order is refunded/cancelled."""
        spent = MarketplaceCreditTransaction.objects.filter(
            order=order,
            entry_type=MarketplaceCreditTransaction.EntryType.ORDER_SPEND,
        ).first()
        if not spent:
            return None

        idem = f"REV-{order.order_number}-{spent.id}"
        existing = MarketplaceCreditTransaction.objects.filter(idempotency_key=idem).first()
        if existing:
            return existing

        refund_amt = abs(spent.amount)
        avail = cls.get_available_balance(spent.customer)
        new_balance = (avail + refund_amt).quantize(Decimal("0.01"))
        tx = MarketplaceCreditTransaction.objects.create(
            customer=spent.customer,
            order=order,
            entry_type=MarketplaceCreditTransaction.EntryType.ORDER_REFUND_REVERSAL,
            status=MarketplaceCreditTransaction.Status.AVAILABLE,
            amount=refund_amt,
            balance_after=new_balance,
            description=reason or f"Credit reversed for cancelled/refunded order {order.order_number}",
            idempotency_key=idem,
        )
        NotificationService.notify(
            recipient=spent.customer,
            category=Notification.Category.CREDIT,
            title=f"Credit Reversed: ₹{refund_amt:.2f}",
            message=tx.description,
            target_url=reverse("circular:credit_wallet"),
        )
        return tx


class TradeInService:
    """Lifecycle orchestration for Trade-In submission, inspection, offer, acquisition, and refurbishing."""

    @classmethod
    @transaction.atomic
    def submit_trade_in(cls, customer, cleaned_data: dict, image_files: list = None) -> TradeInRequest:
        """Create a customer TradeInRequest with non-binding valuation estimate and photos."""
        est = ValuationEngine.calculate_estimate(
            category=cleaned_data["category"],
            base_reference_value=cleaned_data["base_reference_value"],
            age_months=cleaned_data["age_months"],
            declared_condition=cleaned_data["declared_condition"],
            declared_defects=cleaned_data.get("declared_defects", ""),
        )
        trade_in = TradeInRequest.objects.create(
            customer=customer,
            category=cleaned_data["category"],
            brand=cleaned_data["brand"].strip(),
            model_name=cleaned_data["model_name"].strip(),
            age_months=cleaned_data["age_months"],
            base_reference_value=cleaned_data["base_reference_value"],
            declared_condition=cleaned_data["declared_condition"],
            condition_description=cleaned_data["condition_description"].strip(),
            declared_defects=cleaned_data.get("declared_defects", "").strip(),
            estimated_min_value=est["estimated_min_value"],
            estimated_max_value=est["estimated_max_value"],
            status=TradeInRequest.Status.SUBMITTED,
        )
        for img in (image_files or []):
            if img:
                TradeInImage.objects.create(trade_in=trade_in, image=img)

        return trade_in

    @classmethod
    @transaction.atomic
    def claim_for_inspection(cls, seller, trade_in_id: int) -> TradeInRequest:
        """Assign an open SUBMITTED trade-in request exclusively to an authorized refurbisher."""
        if not seller.is_approved or not seller.is_authorized_refurbisher:
            raise CircularError("Only admin-authorized refurbishers may inspect trade-in requests.")

        trade_in = TradeInRequest.objects.filter(pk=trade_in_id).first()
        if not trade_in:
            raise CircularError("Trade-in request not found.")
        if trade_in.customer_id == seller.user_id:
            raise CircularError("Sellers cannot claim their own trade-in request.")

        updated = TradeInRequest.objects.filter(
            pk=trade_in.pk,
            status=TradeInRequest.Status.SUBMITTED,
            assigned_seller__isnull=True,
        ).update(
            assigned_seller=seller,
            status=TradeInRequest.Status.UNDER_INSPECTION,
        )
        if updated != 1:
            raise CircularError("This trade-in request has already been claimed or closed.")

        trade_in.refresh_from_db()
        NotificationService.notify(
            recipient=trade_in.customer,
            category=Notification.Category.TRADE_IN,
            title=f"Trade-In Under Inspection: {trade_in.request_number}",
            message=f"{seller.store_name} is inspecting your {trade_in.brand} {trade_in.model_name}.",
            target_url=reverse("circular:trade_in_detail", args=[trade_in.request_number]),
        )
        return trade_in

    @classmethod
    @transaction.atomic
    def submit_inspection_and_offer(
        cls,
        seller,
        trade_in_id: int,
        verified_condition: str,
        findings: str,
        functional_check_passed: bool,
        offer_amount: Decimal,
        adjustment_explanation: str,
        validity_days: int = 7,
        evidence_image=None,
    ) -> TradeInOffer:
        """Record inspection findings and issue a time-bound TradeInOffer by the assigned refurbisher."""
        if not seller.is_approved or not seller.is_authorized_refurbisher:
            raise CircularError("Only authorized refurbishers may submit trade-in offers.")

        trade_in = TradeInRequest.objects.filter(
            pk=trade_in_id, assigned_seller=seller
        ).first()
        if not trade_in:
            raise CircularError("Assigned trade-in request not found.")
        if trade_in.status not in {
            TradeInRequest.Status.ASSIGNED,
            TradeInRequest.Status.UNDER_INSPECTION,
        }:
            raise CircularError(
                f"Cannot submit inspection/offer when status is '{trade_in.get_status_display()}'."
            )

        amt = Decimal(offer_amount).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if amt <= Decimal("0.00"):
            raise CircularError("Final offer amount must be positive.")

        TradeInInspection.objects.update_or_create(
            trade_in=trade_in,
            defaults={
                "inspector_seller": seller,
                "verified_condition": verified_condition,
                "findings": findings.strip(),
                "functional_check_passed": bool(functional_check_passed),
                "evidence_image": evidence_image,
                "inspected_at": timezone.now(),
            },
        )

        expires_at = timezone.now() + timedelta(days=validity_days)
        offer, _ = TradeInOffer.objects.update_or_create(
            trade_in=trade_in,
            defaults={
                "seller": seller,
                "offer_amount": amt,
                "adjustment_explanation": adjustment_explanation.strip(),
                "expires_at": expires_at,
                "status": TradeInOffer.Status.PENDING,
                "responded_at": None,
            },
        )

        trade_in.status = TradeInRequest.Status.OFFER_MADE
        trade_in.save(update_fields=["status", "updated_at"])

        NotificationService.notify(
            recipient=trade_in.customer,
            category=Notification.Category.TRADE_IN,
            title=f"Final Trade-In Offer: ₹{amt:.2f} ({trade_in.request_number})",
            message=(
                f"{seller.store_name} inspected your {trade_in.brand} {trade_in.model_name} "
                f"and offered ₹{amt:.2f} in Marketplace Credit. Respond before {expires_at.strftime('%b %d, %Y')}."
            ),
            target_url=reverse("circular:trade_in_detail", args=[trade_in.request_number]),
        )
        return offer

    @classmethod
    def respond_to_offer(cls, customer, trade_in_id: int, decision: str) -> TradeInRequest:
        """
        Customer accepts or rejects a PENDING TradeInOffer.
        Prevents duplicate acceptance and persists OFFER_EXPIRED before raising CircularError.
        On acceptance, creates an append-only PENDING MarketplaceCreditTransaction awaiting handover.
        """
        trade_in = TradeInRequest.objects.select_related("assigned_seller").filter(
            pk=trade_in_id, customer=customer
        ).first()
        if not trade_in:
            raise CircularError("Trade-in request not found.")

        offer = TradeInOffer.objects.filter(trade_in=trade_in).first()
        if not offer:
            raise CircularError("No offer exists for this trade-in request.")

        if offer.status != TradeInOffer.Status.PENDING or trade_in.status != TradeInRequest.Status.OFFER_MADE:
            raise CircularError("This trade-in offer has already been responded to or closed.")

        now = timezone.now()
        if now > offer.expires_at:
            with transaction.atomic():
                offer.status = TradeInOffer.Status.EXPIRED
                offer.save(update_fields=["status", "updated_at"])
                trade_in.status = TradeInRequest.Status.OFFER_EXPIRED
                trade_in.save(update_fields=["status", "updated_at"])
            raise CircularError("This trade-in offer has expired and can no longer be accepted.")

        decision_clean = (decision or "").strip().lower()
        with transaction.atomic():
            if decision_clean == "accept":
                # Guard against duplicate acceptance under concurrent requests
                updated = TradeInOffer.objects.filter(
                    pk=offer.pk, status=TradeInOffer.Status.PENDING
                ).update(status=TradeInOffer.Status.ACCEPTED, responded_at=now)
                if updated != 1:
                    raise CircularError("Offer has already been accepted or closed.")

                trade_in.status = TradeInRequest.Status.OFFER_ACCEPTED
                trade_in.save(update_fields=["status", "updated_at"])

                # Append-only PENDING credit ledger entry (NOT spendable until handover completes)
                MarketplaceCreditTransaction.objects.get_or_create(
                    idempotency_key=f"TRD-PENDING-{trade_in.request_number}",
                    defaults={
                        "customer": customer,
                        "trade_in": trade_in,
                        "entry_type": MarketplaceCreditTransaction.EntryType.TRADE_IN_CREDIT,
                        "status": MarketplaceCreditTransaction.Status.PENDING,
                        "amount": offer.offer_amount,
                        "balance_after": CreditService.get_available_balance(customer),
                        "description": f"Pending trade-in credit for {trade_in.request_number} (awaiting handover)",
                    },
                )

                NotificationService.notify(
                    recipient=trade_in.assigned_seller.user,
                    category=Notification.Category.TRADE_IN,
                    title=f"Trade-In Offer Accepted: {trade_in.request_number}",
                    message=(
                        f"{customer.full_name} accepted your ₹{offer.offer_amount:.2f} offer. "
                        "Confirm physical handover to release credit and finalize acquisition."
                    ),
                    target_url=reverse("circular:seller_inspect_trade_in", args=[trade_in.request_number]),
                )
            elif decision_clean == "reject":
                offer.status = TradeInOffer.Status.REJECTED
                offer.responded_at = now
                offer.save(update_fields=["status", "responded_at", "updated_at"])
                trade_in.status = TradeInRequest.Status.OFFER_REJECTED
                trade_in.save(update_fields=["status", "updated_at"])

                NotificationService.notify(
                    recipient=trade_in.assigned_seller.user,
                    category=Notification.Category.TRADE_IN,
                    title=f"Trade-In Offer Declined: {trade_in.request_number}",
                    message=f"{customer.full_name} declined the trade-in offer for {trade_in.request_number}.",
                    target_url=reverse("circular:seller_inspect_trade_in", args=[trade_in.request_number]),
                )
            else:
                raise CircularError("Invalid offer decision.")

        return trade_in

    @classmethod
    @transaction.atomic
    def confirm_handover_and_acquire(
        cls, seller, trade_in_id: int, handover_notes: str = ""
    ) -> TradeInRequest:
        """
        Confirm physical handover/collection of the accepted trade-in device, mark COMPLETED,
        and release AVAILABLE Marketplace Credit in an append-only ledger entry.
        """
        if not seller.is_approved or not seller.is_authorized_refurbisher:
            raise CircularError("Only authorized refurbishers can confirm device handover.")

        trade_in = TradeInRequest.objects.select_related("customer").filter(
            pk=trade_in_id, assigned_seller=seller
        ).first()
        if not trade_in:
            raise CircularError("Assigned trade-in request not found.")
        if trade_in.status != TradeInRequest.Status.OFFER_ACCEPTED:
            raise CircularError("Handover can only be confirmed after customer offer acceptance.")

        offer = TradeInOffer.objects.filter(
            trade_in=trade_in, status=TradeInOffer.Status.ACCEPTED
        ).first()
        if not offer:
            raise CircularError("Accepted trade-in offer not found.")

        now = timezone.now()
        updated = TradeInRequest.objects.filter(
            pk=trade_in.pk, status=TradeInRequest.Status.OFFER_ACCEPTED
        ).update(
            status=TradeInRequest.Status.COMPLETED,
            handover_notes=handover_notes.strip() or "Device received & verified at refurbishing desk.",
            handover_confirmed_at=now,
            completed_at=now,
        )
        if updated != 1:
            raise CircularError("Handover has already been confirmed.")

        trade_in.refresh_from_db()

        # Idempotent append-only AVAILABLE credit release
        idem_key = f"TRD-AVAIL-{trade_in.request_number}"
        if not MarketplaceCreditTransaction.objects.filter(idempotency_key=idem_key).exists():
            current_avail = CreditService.get_available_balance(trade_in.customer)
            new_balance = (current_avail + offer.offer_amount).quantize(Decimal("0.01"))
            MarketplaceCreditTransaction.objects.create(
                customer=trade_in.customer,
                trade_in=trade_in,
                entry_type=MarketplaceCreditTransaction.EntryType.TRADE_IN_CREDIT,
                status=MarketplaceCreditTransaction.Status.AVAILABLE,
                amount=offer.offer_amount,
                balance_after=new_balance,
                description=f"Trade-in credit released after handover ({trade_in.request_number})",
                idempotency_key=idem_key,
            )

        NotificationService.notify(
            recipient=trade_in.customer,
            category=Notification.Category.CREDIT,
            title=f"₹{offer.offer_amount:.2f} Marketplace Credit Credited!",
            message=(
                f"Handover confirmed for {trade_in.request_number}. Your Marketplace Credit "
                "is now available in your wallet."
            ),
            target_url=reverse("circular:credit_wallet"),
        )
        return trade_in

    @classmethod
    @transaction.atomic
    def create_refurbished_product(cls, seller, cleaned_data: dict, trade_in_id: int | None = None) -> Product:
        """Allow an authorized refurbisher to list a certified REFURBISHED or USED product."""
        if not seller.is_approved or not seller.is_authorized_refurbisher:
            raise CircularError("Only authorized refurbishers can publish refurbished listings.")

        trade_in = None
        if trade_in_id:
            trade_in = TradeInRequest.objects.filter(
                pk=trade_in_id, assigned_seller=seller
            ).first()
            if not trade_in or trade_in.status != TradeInRequest.Status.COMPLETED:
                raise CircularError("Refurbished listing can only link to a COMPLETED acquisition owned by your store.")
            if trade_in.refurbished_product_id is not None:
                raise CircularError("A refurbished product is already linked to this trade-in.")

        product = Product.objects.create(
            seller=seller,
            category=cleaned_data["category"],
            name=cleaned_data["name"].strip(),
            original_model=cleaned_data.get("original_model", "").strip(),
            condition=cleaned_data.get("condition") or Product.Condition.REFURBISHED,
            refurbished_grade=cleaned_data.get("refurbished_grade", "") or Product.RefurbishedGrade.EXCELLENT,
            warranty_months=int(cleaned_data.get("warranty_months") or 6),
            is_return_eligible=bool(cleaned_data.get("is_return_eligible", True)),
            price=cleaned_data["price"],
            stock=cleaned_data["stock"],
            description=cleaned_data["description"].strip(),
            inspection_summary=cleaned_data.get("inspection_summary", "").strip(),
            image=cleaned_data.get("image"),
            is_active=True,
            is_approved_by_admin=True,
        )

        if product.stock > 0:
            InventoryService.record_ledger_only(
                product=product,
                quantity_change=product.stock,
                stock_after=product.stock,
                reason=InventoryTransaction.Reason.INITIAL,
                actor=seller.user,
                note="Initial stock for refurbished product listing",
            )

        if trade_in is not None:
            trade_in.refurbished_product = product
            trade_in.save(update_fields=["refurbished_product", "updated_at"])

        return product

    @classmethod
    @transaction.atomic
    def resolve_dispute_by_admin(
        cls,
        admin_user,
        trade_in_id: int,
        resolution_note: str,
        new_status: str,
    ) -> TradeInRequest:
        """Admin dispute oversight and AuditService logging."""
        trade_in = TradeInRequest.objects.select_related("customer", "assigned_seller").filter(
            pk=trade_in_id
        ).first()
        if not trade_in:
            raise CircularError("Trade-in request not found.")

        prev_status = trade_in.status
        if new_status not in TradeInRequest.Status.values:
            raise CircularError("Invalid target status.")

        trade_in.status = new_status
        trade_in.admin_resolution_note = resolution_note.strip() or "Resolved by marketplace administrator."
        trade_in.save(update_fields=["status", "admin_resolution_note", "updated_at"])

        AuditService.log(
            actor=admin_user,
            action="CIRCULAR_DISPUTE_RESOLVED",
            target_obj=trade_in,
            before_state={"status": prev_status},
            after_state={"status": trade_in.status, "note": trade_in.admin_resolution_note},
        )
        NotificationService.notify(
            recipient=trade_in.customer,
            category=Notification.Category.TRADE_IN,
            title=f"Admin Update on {trade_in.request_number}",
            message=f"Administrator reviewed your trade-in: {trade_in.admin_resolution_note}",
            target_url=reverse("circular:trade_in_detail", args=[trade_in.request_number]),
        )
        return trade_in
