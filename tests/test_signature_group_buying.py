"""
Phase A Automated Tests — Community Group Buying (`apps.groupbuy`).
Verifies:
- Campaign creation permissions & seller ownership isolation
- Group price & campaign stock limit validations
- Duplicate participation prevention & participant capacity enforcement
- Leaving campaign before target lock & rejection after target lock
- Campaign expiry when minimum target not reached
- Explicit state lifecycle separation: ACTIVE -> TARGET_REACHED -> PAYMENT_PENDING (not prematurely SUCCESSFUL)
- Payment invitation expiry -> FAILED, auto-cancellation & honest refund/restock of already-paid orders
- Successful payment -> Order / SellerOrder / OrderItem with snapshotted group_price & inventory safety
- Admin campaign monitoring & cancellation audit trail
- Cross-customer & cross-seller privacy isolation
"""
from datetime import timedelta
from decimal import Decimal
from django.core.exceptions import PermissionDenied
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from apps.accounts.models import SellerProfile, User
from apps.catalog.models import Category, InventoryTransaction, Product
from apps.core.models import AdminAuditLog, Notification
from apps.groupbuy.models import GroupBuyingCampaign, GroupBuyingParticipation
from apps.groupbuy.services import GroupBuyError, GroupBuyService
from apps.orders.models import Order, SellerOrder
from apps.payments.models import Payment, RefundRecord, SellerLedgerEntry


class CommunityGroupBuyingTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username="gb_admin",
            email="gb_admin@multicart.test",
            password="AdminPass123!",
        )
        self.seller_user = User.objects.create_user(
            username="gb_seller",
            email="gb_seller@multicart.test",
            password="SellerPass123!",
            role=User.Role.SELLER,
        )
        self.seller = SellerProfile.objects.create(
            user=self.seller_user,
            store_name="Collective Audio Store",
            phone="9800001001",
            approval_status=SellerProfile.ApprovalStatus.APPROVED,
        )
        self.other_seller_user = User.objects.create_user(
            username="gb_seller2",
            email="gb_seller2@multicart.test",
            password="SellerPass123!",
            role=User.Role.SELLER,
        )
        self.other_seller = SellerProfile.objects.create(
            user=self.other_seller_user,
            store_name="Other Store",
            phone="9800001002",
            approval_status=SellerProfile.ApprovalStatus.APPROVED,
        )
        self.c1 = User.objects.create_user(
            username="gb_cust1",
            email="gb_cust1@multicart.test",
            password="CustPass123!",
            role=User.Role.CUSTOMER,
            first_name="Asha",
            last_name="One",
        )
        self.c2 = User.objects.create_user(
            username="gb_cust2",
            email="gb_cust2@multicart.test",
            password="CustPass123!",
            role=User.Role.CUSTOMER,
            first_name="Bala",
            last_name="Two",
        )
        self.c3 = User.objects.create_user(
            username="gb_cust3",
            email="gb_cust3@multicart.test",
            password="CustPass123!",
            role=User.Role.CUSTOMER,
            first_name="Charu",
            last_name="Three",
        )
        self.category = Category.objects.create(name="Audio Group Deals")
        self.product = Product.objects.create(
            seller=self.seller,
            category=self.category,
            name="Collective ANC Headphones",
            sku="GB-ANC-01",
            price=Decimal("4000.00"),
            stock=10,
            is_active=True,
            is_approved_by_admin=True,
        )

    def _shipping_payload(self, user, payment_method=Order.PaymentMethod.DEMO_ONLINE):
        return {
            "full_name": user.full_name,
            "email": user.email,
            "phone": "9988776655",
            "address_line1": "42 Market Street",
            "address_line2": "",
            "city": "Pune",
            "state": "Maharashtra",
            "postal_code": "411001",
            "country": "India",
            "order_notes": "Group buy checkout",
            "payment_method": payment_method,
        }

    def _create_campaign(self, **overrides):
        now = timezone.now()
        data = {
            "product": self.product,
            "title": "Group Deal ANC Pro",
            "reference_price": Decimal("4000.00"),
            "group_price": Decimal("2800.00"),
            "min_participants": 2,
            "max_participants": 3,
            "campaign_stock_limit": 5,
            "start_at": now - timedelta(hours=1),
            "end_at": now + timedelta(days=2),
            "payment_window_hours": 24,
            "description": "Collective discount for ANC headphones.",
            "terms_and_conditions": "Pay within 24h once target is reached.",
        }
        data.update(overrides)
        return GroupBuyService.create_campaign(
            self.seller, data, activate_immediately=True
        )

    def test_permissions_and_campaign_validations(self):
        # Customer cannot access seller campaign creation route
        self.client.force_login(self.c1)
        res = self.client.get(reverse("groupbuy:seller_campaign_create"))
        self.assertEqual(res.status_code, 403)

        # Invalid group price >= reference price rejected
        with self.assertRaises(GroupBuyError):
            self._create_campaign(group_price=Decimal("4000.00"))

        # Stock limit exceeding Product.stock rejected
        with self.assertRaises(GroupBuyError):
            self._create_campaign(campaign_stock_limit=25)

        # Cannot create campaign on another seller's product
        other_prod = Product.objects.create(
            seller=self.other_seller,
            category=self.category,
            name="Other Mic",
            sku="OTH-MIC",
            price=Decimal("1000.00"),
            stock=10,
            is_active=True,
            is_approved_by_admin=True,
        )
        with self.assertRaises(GroupBuyError):
            self._create_campaign(product=other_prod)

    def test_participation_lifecycle_order_creation_and_inventory(self):
        campaign = self._create_campaign(min_participants=2, max_participants=2, campaign_stock_limit=4)
        self.assertEqual(campaign.status, GroupBuyingCampaign.Status.ACTIVE)

        # Customer 1 joins & leaves before target reached, then rejoins
        GroupBuyService.join_campaign(self.c1, campaign.id, quantity=1)
        GroupBuyService.leave_campaign(self.c1, campaign.id)
        p1 = GroupBuyService.join_campaign(self.c1, campaign.id, quantity=1)

        # Duplicate join by same customer blocked
        with self.assertRaises(GroupBuyError):
            GroupBuyService.join_campaign(self.c1, campaign.id, quantity=1)

        # Customer 2 joins -> target reached -> campaign moves to PAYMENT_PENDING (NOT SUCCESSFUL yet!)
        p2 = GroupBuyService.join_campaign(self.c2, campaign.id, quantity=2)
        campaign.refresh_from_db()
        p1.refresh_from_db()
        p2.refresh_from_db()
        self.assertEqual(campaign.status, GroupBuyingCampaign.Status.PAYMENT_PENDING)
        self.assertEqual(p1.status, GroupBuyingParticipation.Status.PAYMENT_INVITED)
        self.assertEqual(p2.status, GroupBuyingParticipation.Status.PAYMENT_INVITED)
        self.assertTrue(
            Notification.objects.filter(recipient=self.c1, category=Notification.Category.GROUP_BUY).exists()
        )

        # Cannot leave once payment window is open
        with self.assertRaises(GroupBuyError):
            GroupBuyService.leave_campaign(self.c1, campaign.id)

        # Capacity enforcement: c3 cannot join (campaign is PAYMENT_PENDING & max_participants=2)
        with self.assertRaises(GroupBuyError):
            GroupBuyService.join_campaign(self.c3, campaign.id, quantity=1)

        # Cross-customer privacy check: c2 cannot open c1's payment link
        self.client.force_login(self.c2)
        idor_res = self.client.get(reverse("groupbuy:pay_participation", args=[p1.id]))
        self.assertEqual(idor_res.status_code, 404)

        # Customer 1 pays via HTTP view -> still PAYMENT_PENDING because only 1 of 2 paid!
        self.client.force_login(self.c1)
        pay1_res = self.client.post(
            reverse("groupbuy:pay_participation", args=[p1.id]),
            self._shipping_payload(self.c1),
        )
        self.assertEqual(pay1_res.status_code, 302)
        p1.refresh_from_db()
        campaign.refresh_from_db()
        self.assertEqual(p1.status, GroupBuyingParticipation.Status.PAID)
        self.assertIsNotNone(p1.order)
        self.assertEqual(campaign.status, GroupBuyingCampaign.Status.PAYMENT_PENDING)

        # Even if seller later raises catalog product price, p1's OrderItem retains ₹2800.00 group price!
        self.product.price = Decimal("5000.00")
        self.product.save(update_fields=["price"])
        item1 = p1.order.seller_orders.first().items.first()
        self.assertEqual(item1.unit_price, Decimal("2800.00"))

        # Customer 2 completes payment -> 2 of 2 paid -> campaign becomes SUCCESSFUL!
        self.client.force_login(self.c2)
        self.client.post(
            reverse("groupbuy:pay_participation", args=[p2.id]),
            self._shipping_payload(self.c2),
        )
        p2.refresh_from_db()
        campaign.refresh_from_db()
        self.assertEqual(p2.status, GroupBuyingParticipation.Status.PAID)
        self.assertEqual(campaign.status, GroupBuyingCampaign.Status.SUCCESSFUL)

        # Verify stock deducted atomically (10 - 1 - 2 = 7) and Order/SellerOrder/Ledger records exist
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 7)
        self.assertEqual(
            InventoryTransaction.objects.filter(
                product=self.product, reason=InventoryTransaction.Reason.SALE
            ).count(),
            2,
        )
        self.assertEqual(
            SellerLedgerEntry.objects.filter(
                seller=self.seller, entry_type=SellerLedgerEntry.EntryType.SALE_CREDIT
            ).count(),
            2,
        )

    def test_campaign_expiry_payment_window_failure_and_cancellation(self):
        # 1. Campaign ends below min_participants -> EXPIRED
        expired_camp = self._create_campaign(min_participants=2, max_participants=4)
        GroupBuyService.join_campaign(self.c1, expired_camp.id, quantity=1)
        GroupBuyingCampaign.objects.filter(pk=expired_camp.pk).update(
            end_at=timezone.now() - timedelta(minutes=5)
        )
        expired_camp = GroupBuyService.evaluate_campaign_timers(expired_camp)
        self.assertEqual(expired_camp.status, GroupBuyingCampaign.Status.EXPIRED)
        p_exp = expired_camp.participations.get(customer=self.c1)
        self.assertEqual(p_exp.status, GroupBuyingParticipation.Status.CANCELLED)

        # 2. Target reached, only 1 of 2 pays before payment_deadline_at -> FAILED + auto-refund/restock!
        fail_camp = self._create_campaign(
            title="Window Fail Deal", min_participants=2, max_participants=3
        )
        p_paid = GroupBuyService.join_campaign(self.c1, fail_camp.id, quantity=1)
        p_unpaid = GroupBuyService.join_campaign(self.c2, fail_camp.id, quantity=1)
        _, order_paid = GroupBuyService.complete_participation_payment(
            self.c1, p_paid.id, self._shipping_payload(self.c1)
        )
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 9)

        # Fast-forward payment deadline past now -> triggers timer failure cleanup
        GroupBuyingCampaign.objects.filter(pk=fail_camp.pk).update(
            payment_deadline_at=timezone.now() - timedelta(minutes=1)
        )
        fail_camp = GroupBuyService.evaluate_campaign_timers(fail_camp)
        p_paid.refresh_from_db()
        p_unpaid.refresh_from_db()
        order_paid.refresh_from_db()
        self.product.refresh_from_db()

        self.assertEqual(fail_camp.status, GroupBuyingCampaign.Status.FAILED)
        self.assertEqual(p_unpaid.status, GroupBuyingParticipation.Status.PAYMENT_EXPIRED)
        self.assertEqual(p_paid.status, GroupBuyingParticipation.Status.REFUNDED)
        self.assertEqual(order_paid.order_status, Order.OrderStatus.CANCELLED)
        self.assertEqual(order_paid.payment_status, Order.PaymentStatus.REFUNDED)
        self.assertEqual(self.product.stock, 10)  # Restocked cleanly!
        self.assertTrue(RefundRecord.objects.filter(order=order_paid).exists())
        self.assertTrue(
            SellerLedgerEntry.objects.filter(
                seller=self.seller,
                seller_order=order_paid.seller_orders.first(),
                entry_type=SellerLedgerEntry.EntryType.REFUND_DEBIT,
            ).exists()
        )

        # 3. Unpaid Razorpay checkout does NOT mark participation PAID, and admin cancel logs AuditLog
        rzp_camp = self._create_campaign(title="Admin Cancel Deal", min_participants=2)
        p_rzp = GroupBuyService.join_campaign(self.c1, rzp_camp.id, quantity=1)
        GroupBuyService.join_campaign(self.c2, rzp_camp.id, quantity=1)
        _, rzp_order = GroupBuyService.complete_participation_payment(
            self.c1,
            p_rzp.id,
            self._shipping_payload(self.c1, payment_method=Order.PaymentMethod.RAZORPAY),
            payment_method=Order.PaymentMethod.RAZORPAY,
        )
        p_rzp.refresh_from_db()
        self.assertEqual(p_rzp.status, GroupBuyingParticipation.Status.PAYMENT_INVITED)
        self.assertEqual(rzp_order.payment_status, Order.PaymentStatus.INITIATED)

        # Other seller cannot view or cancel this seller's campaign
        self.client.force_login(self.other_seller_user)
        self.assertEqual(
            self.client.get(reverse("groupbuy:seller_campaign_detail", args=[rzp_camp.id])).status_code,
            404,
        )

        # Admin cancels campaign & logs AdminAuditLog
        self.client.force_login(self.admin)
        self.client.post(
            reverse("groupbuy:admin_campaign_cancel", args=[rzp_camp.id]),
            {"reason": "Suspicious pricing"},
        )
        rzp_camp.refresh_from_db()
        self.assertEqual(rzp_camp.status, GroupBuyingCampaign.Status.CANCELLED)
        self.assertTrue(AdminAuditLog.objects.filter(action="GROUPBUY_ADMIN_CANCEL").exists())

    def test_groupbuy_pages_render_cleanly(self):
        campaign = self._create_campaign(title="Render Check Deal")
        self.client.force_login(self.c1)
        self.assertEqual(self.client.get(reverse("groupbuy:campaign_list")).status_code, 200)
        self.assertEqual(
            self.client.get(reverse("groupbuy:campaign_detail", args=[campaign.slug])).status_code,
            200,
        )
        self.assertEqual(self.client.get(reverse("groupbuy:my_campaigns")).status_code, 200)

        self.client.force_login(self.seller_user)
        self.assertEqual(self.client.get(reverse("groupbuy:seller_campaign_list")).status_code, 200)
        prefill_res = self.client.get(
            f"{reverse('groupbuy:seller_campaign_create')}?product={self.product.id}"
        )
        self.assertEqual(prefill_res.status_code, 200)
        self.assertContains(prefill_res, str(self.product.price))
        self.assertEqual(
            self.client.get(reverse("groupbuy:seller_campaign_detail", args=[campaign.id])).status_code,
            200,
        )

        # Active campaign surfaces on product detail & homepage
        pd_res = self.client.get(reverse("catalog:product_detail", args=[self.product.slug]))
        self.assertContains(pd_res, "Join Group Deal")
        self.assertContains(pd_res, str(campaign.group_price))

        home_res = self.client.get(reverse("core:home"))
        self.assertContains(home_res, campaign.title)

        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("groupbuy:admin_campaign_list")).status_code, 200)
