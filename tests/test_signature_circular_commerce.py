"""
Phase B & C Automated Tests — Circular Commerce (`apps.circular`).
Verifies:
- Trade-in submission & image upload validation
- Deterministic rule-based valuation range calculations
- Authorized refurbisher seller enforcement (standard seller blocked)
- Inspection records, adjustment explanation, & final seller offer workflow
- Customer offer acceptance/rejection, expiry enforcement & duplicate acceptance prevention
- Immutable MarketplaceCreditTransaction ledger (PENDING cannot be spent before handover; AVAILABLE after handover; spend & reversal)
- Refurbished product listing permissions & marketplace NEW/USED/REFURBISHED condition filtering
- Admin refurbisher authorization, dispute resolution, credit ledger monitor & cross-user privacy checks
"""
from datetime import timedelta
from decimal import Decimal
import io
from PIL import Image
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from apps.accounts.models import SellerProfile, User
from apps.catalog.models import Category, InventoryTransaction, Product
from apps.circular.models import (
    MarketplaceCreditTransaction,
    TradeInInspection,
    TradeInOffer,
    TradeInRequest,
    ValuationRule,
)
from apps.circular.services import CircularError, CreditService, TradeInService, ValuationEngine
from apps.core.models import AdminAuditLog, Notification
from apps.orders.models import Order


class CircularCommerceTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username="cc_admin",
            email="cc_admin@multicart.test",
            password="AdminPass123!",
        )
        self.refurb_user = User.objects.create_user(
            username="cc_refurb",
            email="cc_refurb@multicart.test",
            password="SellerPass123!",
            role=User.Role.SELLER,
        )
        self.refurb_seller = SellerProfile.objects.create(
            user=self.refurb_user,
            store_name="ReNew Certified Tech",
            phone="9800002001",
            approval_status=SellerProfile.ApprovalStatus.APPROVED,
            is_authorized_refurbisher=True,
        )
        self.plain_seller_user = User.objects.create_user(
            username="cc_plain_seller",
            email="cc_plain@multicart.test",
            password="SellerPass123!",
            role=User.Role.SELLER,
        )
        self.plain_seller = SellerProfile.objects.create(
            user=self.plain_seller_user,
            store_name="Plain Retail Store",
            phone="9800002002",
            approval_status=SellerProfile.ApprovalStatus.APPROVED,
            is_authorized_refurbisher=False,
        )
        self.c1 = User.objects.create_user(
            username="cc_cust1",
            email="cc_cust1@multicart.test",
            password="CustPass123!",
            role=User.Role.CUSTOMER,
            first_name="Meera",
            last_name="Circular",
        )
        self.c2 = User.objects.create_user(
            username="cc_cust2",
            email="cc_cust2@multicart.test",
            password="CustPass123!",
            role=User.Role.CUSTOMER,
            first_name="Vikram",
            last_name="Other",
        )
        self.category = Category.objects.create(name="Smartphones & Audio")
        ValuationRule.objects.create(
            category=self.category,
            max_reference_cap=Decimal("100000.00"),
            like_new_multiplier=Decimal("0.75"),
            excellent_multiplier=Decimal("0.65"),
            good_multiplier=Decimal("0.50"),
            fair_multiplier=Decimal("0.35"),
            damaged_multiplier=Decimal("0.20"),
            monthly_depreciation_percent=Decimal("1.00"),
            max_age_depreciation_percent=Decimal("30.00"),
            defect_penalty_percent=Decimal("10.00"),
        )
        self.new_product = Product.objects.create(
            seller=self.plain_seller,
            category=self.category,
            name="Brand New Flagship Phone",
            sku="NEW-PHN-01",
            price=Decimal("45000.00"),
            stock=5,
            condition=Product.Condition.NEW,
            is_active=True,
            is_approved_by_admin=True,
        )

    def _make_png(self, name="device.png"):
        buf = io.BytesIO()
        img = Image.new("RGB", (40, 40), color=(40, 120, 180))
        img.save(buf, format="PNG")
        return SimpleUploadedFile(name, buf.getvalue(), content_type="image/png")

    def test_valuation_engine_and_image_upload_validation(self):
        # Deterministic calculation check
        est_clean = ValuationEngine.calculate_estimate(
            category=self.category,
            base_reference_value=Decimal("50000.00"),
            age_months=10,
            declared_condition=TradeInRequest.ConditionGrade.GOOD,
            declared_defects="",
        )
        est_defected = ValuationEngine.calculate_estimate(
            category=self.category,
            base_reference_value=Decimal("50000.00"),
            age_months=10,
            declared_condition=TradeInRequest.ConditionGrade.GOOD,
            declared_defects="cracked back glass, weak battery",
        )
        # 50000 * 0.50 * 0.90 = 22500 midpoint
        self.assertEqual(est_clean["midpoint"], Decimal("22500.00"))
        self.assertLess(est_defected["midpoint"], est_clean["midpoint"])
        self.assertLess(est_defected["estimated_max_value"], est_clean["estimated_max_value"])

        # Customer submits with invalid non-image file -> rejected by form validator
        self.client.force_login(self.c1)
        bad_file = SimpleUploadedFile("bad.txt", b"not a real image", content_type="text/plain")
        res_bad = self.client.post(
            reverse("circular:trade_in_create"),
            {
                "category": self.category.id,
                "brand": "Pixel",
                "model_name": "Pixel 8",
                "age_months": 12,
                "base_reference_value": "50000.00",
                "declared_condition": TradeInRequest.ConditionGrade.EXCELLENT,
                "condition_description": "Clean screen and frame",
                "photo_1": bad_file,
            },
        )
        self.assertEqual(res_bad.status_code, 200)
        self.assertEqual(TradeInRequest.objects.count(), 0)

        # Customer submits valid request with valid PNG
        res_ok = self.client.post(
            reverse("circular:trade_in_create"),
            {
                "category": self.category.id,
                "brand": "Pixel",
                "model_name": "Pixel 8",
                "age_months": 12,
                "base_reference_value": "50000.00",
                "declared_condition": TradeInRequest.ConditionGrade.EXCELLENT,
                "condition_description": "Clean screen and battery at 94%",
                "photo_1": self._make_png(),
            },
        )
        self.assertEqual(res_ok.status_code, 302)
        ti = TradeInRequest.objects.get(customer=self.c1)
        self.assertEqual(ti.images.count(), 1)
        self.assertEqual(ti.status, TradeInRequest.Status.SUBMITTED)

    def test_authorization_inspection_offer_handover_credit_ledger_and_refurbished_listing(self):
        ti = TradeInService.submit_trade_in(
            self.c1,
            {
                "category": self.category,
                "brand": "Sony",
                "model_name": "WH-1000XM5",
                "age_months": 8,
                "base_reference_value": Decimal("30000.00"),
                "declared_condition": TradeInRequest.ConditionGrade.EXCELLENT,
                "condition_description": "Includes carrying case",
                "declared_defects": "",
            },
        )

        # Standard seller without is_authorized_refurbisher cannot inspect or publish refurbished listings (403)
        self.client.force_login(self.plain_seller_user)
        self.assertEqual(
            self.client.get(reverse("circular:seller_trade_in_list")).status_code, 403
        )
        self.assertEqual(
            self.client.post(reverse("circular:seller_claim_trade_in", args=[ti.id])).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(reverse("circular:seller_create_refurbished")).status_code, 403
        )

        # Other customer cannot view c1's private trade-in detail
        self.client.force_login(self.c2)
        self.assertEqual(
            self.client.get(reverse("circular:trade_in_detail", args=[ti.request_number])).status_code,
            404,
        )

        # Authorized refurbisher claims & submits inspection + final offer
        self.client.force_login(self.refurb_user)
        self.client.post(reverse("circular:seller_claim_trade_in", args=[ti.id]))
        ti.refresh_from_db()
        self.assertEqual(ti.status, TradeInRequest.Status.UNDER_INSPECTION)

        self.client.post(
            reverse("circular:seller_inspect_trade_in", args=[ti.request_number]),
            {
                "verified_condition": TradeInRequest.ConditionGrade.GOOD,
                "functional_check_passed": "on",
                "findings": "Slight headband scuff, ANC & battery test 100% pass.",
                "evidence_image": self._make_png("inspect.png"),
                "offer_amount": "16500.00",
                "adjustment_explanation": "Adjusted from Excellent to Good for scuff.",
                "validity_days": 5,
            },
        )
        ti.refresh_from_db()
        self.assertEqual(ti.status, TradeInRequest.Status.OFFER_MADE)
        self.assertEqual(ti.offer.offer_amount, Decimal("16500.00"))
        self.assertTrue(
            Notification.objects.filter(recipient=self.c1, category=Notification.Category.TRADE_IN).exists()
        )

        # Customer accepts offer -> PENDING credit created, AVAILABLE credit STILL 0.00 (cannot spend yet!)
        self.client.force_login(self.c1)
        self.client.post(
            reverse("circular:respond_offer", args=[ti.request_number]),
            {"decision": "accept"},
        )
        ti.refresh_from_db()
        self.assertEqual(ti.status, TradeInRequest.Status.OFFER_ACCEPTED)
        self.assertEqual(CreditService.get_pending_balance(self.c1), Decimal("16500.00"))
        self.assertEqual(CreditService.get_available_balance(self.c1), Decimal("0.00"))

        # Duplicate acceptance rejected cleanly
        with self.assertRaises(CircularError):
            TradeInService.respond_to_offer(self.c1, ti.id, "accept")

        # Dummy order to test spending rule before handover completes
        dummy_order = Order.objects.create(
            customer=self.c1,
            order_number="MC-CRD-TEST-1",
            idempotency_key="CRD-ORD-1",
            subtotal=Decimal("5000.00"),
            grand_total=Decimal("5000.00"),
            shipping_full_name=self.c1.full_name,
            shipping_email=self.c1.email,
            shipping_phone="9999999999",
            shipping_address_line1="123 Main St",
            shipping_city="Mumbai",
            shipping_state="MH",
            shipping_postal_code="400001",
        )
        with self.assertRaises(CircularError):
            CreditService.spend_credit(self.c1, Decimal("1000.00"), dummy_order, "SPEND-BEFORE-HANDOVER")

        # Authorized refurbisher confirms handover -> credit becomes AVAILABLE & trade-in COMPLETED
        self.client.force_login(self.refurb_user)
        self.client.post(
            reverse("circular:seller_confirm_handover", args=[ti.request_number]),
            {"handover_notes": "Collected via courier pickup."},
        )
        ti.refresh_from_db()
        self.assertEqual(ti.status, TradeInRequest.Status.COMPLETED)
        self.assertEqual(CreditService.get_pending_balance(self.c1), Decimal("0.00"))
        self.assertEqual(CreditService.get_available_balance(self.c1), Decimal("16500.00"))

        # Spend credit & reverse credit via immutable append-only ledger
        CreditService.spend_credit(self.c1, Decimal("4000.00"), dummy_order, "SPEND-AFTER-1")
        self.assertEqual(CreditService.get_available_balance(self.c1), Decimal("12500.00"))
        CreditService.reverse_credit_spend(dummy_order, reason="Order cancelled test")
        self.assertEqual(CreditService.get_available_balance(self.c1), Decimal("16500.00"))
        self.assertEqual(
            MarketplaceCreditTransaction.objects.filter(customer=self.c1).count(), 4
        )  # PENDING, AVAILABLE, SPENT, REVERSAL — never mutated!

        # Authorized refurbisher publishes refurbished product linked to acquired device
        res_ref = self.client.post(
            reverse("circular:seller_create_refurbished"),
            {
                "trade_in_id": ti.id,
                "category": self.category.id,
                "name": "Sony WH-1000XM5 Certified Refurbished",
                "original_model": "Sony WH-1000XM5",
                "condition": Product.Condition.REFURBISHED,
                "refurbished_grade": Product.RefurbishedGrade.EXCELLENT,
                "warranty_months": 6,
                "is_return_eligible": "on",
                "price": "21999.00",
                "stock": 1,
                "description": "Professionally sanitized & battery-tested ANC headphones.",
                "inspection_summary": "Passed 24-point acoustic & ANC check.",
            },
            follow=True,
        )
        self.assertEqual(res_ref.status_code, 200)
        ref_prod = Product.objects.get(original_model="Sony WH-1000XM5")
        self.assertEqual(ref_prod.condition, Product.Condition.REFURBISHED)

        # Marketplace search condition filter clearly distinguishes NEW vs REFURBISHED
        new_res = self.client.get(reverse("catalog:product_list"), {"condition": Product.Condition.NEW})
        self.assertIn(self.new_product, new_res.context["page_obj"].object_list)
        self.assertNotIn(ref_prod, new_res.context["page_obj"].object_list)
        self.assertContains(new_res, self.new_product.name)
        self.assertNotContains(new_res, ref_prod.name)

        ref_filter_res = self.client.get(
            reverse("catalog:product_list"), {"condition": Product.Condition.REFURBISHED}
        )
        self.assertIn(ref_prod, ref_filter_res.context["page_obj"].object_list)
        self.assertNotIn(self.new_product, ref_filter_res.context["page_obj"].object_list)
        self.assertContains(ref_filter_res, ref_prod.name)
        self.assertNotContains(ref_filter_res, self.new_product.name)

    def test_offer_expiry_rejection_and_admin_governance_pages(self):
        # 1. Expired offer cannot be accepted
        ti_exp = TradeInService.submit_trade_in(
            self.c1,
            {
                "category": self.category,
                "brand": "Apple",
                "model_name": "AirPods Pro",
                "age_months": 14,
                "base_reference_value": Decimal("24000.00"),
                "declared_condition": TradeInRequest.ConditionGrade.FAIR,
                "condition_description": "Minor scuffs on charging case",
                "declared_defects": "",
            },
        )
        TradeInService.claim_for_inspection(self.refurb_seller, ti_exp.id)
        offer = TradeInService.submit_inspection_and_offer(
            self.refurb_seller,
            ti_exp.id,
            verified_condition=TradeInRequest.ConditionGrade.FAIR,
            findings="Battery wear normal for age",
            functional_check_passed=True,
            offer_amount=Decimal("7500.00"),
            adjustment_explanation="Matched Fair tier valuation.",
            validity_days=1,
        )
        TradeInOffer.objects.filter(pk=offer.pk).update(
            expires_at=timezone.now() - timedelta(hours=2)
        )
        with self.assertRaises(CircularError):
            TradeInService.respond_to_offer(self.c1, ti_exp.id, "accept")
        ti_exp.refresh_from_db()
        self.assertEqual(ti_exp.status, TradeInRequest.Status.OFFER_EXPIRED)

        # 2. Offer rejection & dispute resolution by Admin + Admin toggle refurbisher
        ti_rej = TradeInService.submit_trade_in(
            self.c2,
            {
                "category": self.category,
                "brand": "Bose",
                "model_name": "QC45",
                "age_months": 6,
                "base_reference_value": Decimal("28000.00"),
                "declared_condition": TradeInRequest.ConditionGrade.LIKE_NEW,
                "condition_description": "Mint condition",
                "declared_defects": "",
            },
        )
        TradeInService.claim_for_inspection(self.refurb_seller, ti_rej.id)
        TradeInService.submit_inspection_and_offer(
            self.refurb_seller,
            ti_rej.id,
            verified_condition=TradeInRequest.ConditionGrade.GOOD,
            findings="Case missing",
            functional_check_passed=True,
            offer_amount=Decimal("12000.00"),
            adjustment_explanation="Deducted for missing case.",
        )
        self.client.force_login(self.c2)
        self.client.post(
            reverse("circular:respond_offer", args=[ti_rej.request_number]),
            {"decision": "reject"},
        )
        ti_rej.refresh_from_db()
        self.assertEqual(ti_rej.status, TradeInRequest.Status.OFFER_REJECTED)

        self.client.post(
            reverse("circular:raise_dispute", args=[ti_rej.request_number]),
            {"dispute_reason": "Included case photos cleanly"},
        )
        ti_rej.refresh_from_db()
        self.assertEqual(ti_rej.status, TradeInRequest.Status.DISPUTED)

        # Admin resolves dispute and authorizes plain_seller as refurbisher
        self.client.force_login(self.admin)
        self.client.post(
            reverse("circular:admin_resolve_dispute", args=[ti_rej.id]),
            {"status": TradeInRequest.Status.OFFER_MADE, "admin_resolution_note": "Reopened for revised offer."},
        )
        self.client.post(
            reverse("circular:admin_toggle_refurbisher", args=[self.plain_seller.id]),
        )
        self.plain_seller.refresh_from_db()
        self.assertTrue(self.plain_seller.is_authorized_refurbisher)
        self.assertTrue(AdminAuditLog.objects.filter(action="CIRCULAR_DISPUTE_RESOLVED").exists())
        self.assertTrue(AdminAuditLog.objects.filter(action="SELLER_REFURBISHER_TOGGLE").exists())

        # Render checks across Circular Commerce views
        for url_name, kwargs in [
            ("circular:landing", {}),
            ("circular:refurbished_catalog", {}),
            ("circular:admin_trade_in_list", {}),
            ("circular:admin_credit_ledger", {}),
        ]:
            self.assertEqual(self.client.get(reverse(url_name, kwargs=kwargs)).status_code, 200)

        self.client.force_login(self.c1)
        for url_name in ["circular:my_trade_ins", "circular:credit_wallet", "circular:trade_in_create"]:
            self.assertEqual(self.client.get(reverse(url_name)).status_code, 200)

        self.client.force_login(self.refurb_user)
        for url_name, kwargs in [
            ("circular:seller_trade_in_list", {}),
            ("circular:seller_inspect_trade_in", {"request_number": ti_exp.request_number}),
            ("circular:seller_create_refurbished", {}),
        ]:
            self.assertEqual(self.client.get(reverse(url_name, kwargs=kwargs)).status_code, 200)
