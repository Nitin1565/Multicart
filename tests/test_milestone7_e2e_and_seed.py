"""
Milestone 7 — End-to-End Integration Workflow & Seed Data Verification Tests.
Tests the complete browser/HTTP request cycle across Customer, Seller A/B/C, and Admin,
as well as the `seed_multicart` management command.
"""
from decimal import Decimal
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from apps.accounts.models import SellerProfile, User
from apps.catalog.models import Product
from apps.orders.models import Order, SellerOrder


class Milestone7EndToEndAndSeedTests(TestCase):
    def test_seed_command_and_full_http_end_to_end_marketplace_flow(self):
        # 1. Run seed_multicart command twice to verify idempotency
        call_command("seed_multicart")
        call_command("seed_multicart")

        self.assertGreaterEqual(
            SellerProfile.objects.filter(
                approval_status=SellerProfile.ApprovalStatus.APPROVED
            ).count(),
            3,
        )
        self.assertGreaterEqual(Product.objects.filter(is_active=True).count(), 12)

        # 2. Log in as customer_two (who has a pre-loaded 3-seller cart totaling ₹12,000)
        customer_two = User.objects.get(username="customer_two")
        self.client.force_login(customer_two)

        cart_resp = self.client.get(reverse("cart:cart_detail"))
        self.assertEqual(cart_resp.status_code, 200)
        self.assertContains(cart_resp, "Seller A — Apex Peripherals")
        self.assertContains(cart_resp, "Seller B — SonicWave Audio")
        self.assertContains(cart_resp, "Seller C — VisionPro Displays")
        self.assertContains(cart_resp, "12000.00")

        # 3. GET checkout page to obtain server-generated idempotency_key
        checkout_get = self.client.get(reverse("cart:checkout"))
        self.assertEqual(checkout_get.status_code, 200)
        idem_key = self.client.session["checkout_idempotency_key"]

        # 4. POST unified checkout
        checkout_post = self.client.post(
            reverse("cart:checkout"),
            {
                "full_name": "Aditya Verma",
                "email": "customer2@multicart.demo",
                "phone": "9820098200",
                "address_line1": "15 Marine Drive",
                "address_line2": "Nariman Point",
                "city": "Mumbai",
                "state": "Maharashtra",
                "postal_code": "400021",
                "country": "India",
                "order_notes": "Deliver during business hours",
                "payment_method": "DEMO_ONLINE",
                "idempotency_key": idem_key,
            },
            follow=True,
        )
        self.assertEqual(checkout_post.status_code, 200)

        order = Order.objects.get(customer=customer_two, idempotency_key=idem_key)
        self.assertEqual(order.grand_total, Decimal("12000.00"))
        self.assertEqual(order.seller_orders.count(), 3)

        # 5. Log in as Seller B and verify Seller B sees ONLY Seller B's child order (₹1,500)
        seller_b_user = User.objects.get(username="seller_b")
        self.client.force_login(seller_b_user)

        so_b = SellerOrder.objects.get(order=order, seller=seller_b_user.seller_profile)
        so_a = SellerOrder.objects.get(order=order, seller__user__username="seller_a")

        seller_list_resp = self.client.get(reverse("orders:seller_order_list"))
        self.assertContains(seller_list_resp, so_b.seller_order_number)
        self.assertNotContains(seller_list_resp, so_a.seller_order_number)

        # Seller B accepts, processes, and ships their sub-order via HTTP POST
        self.client.post(
            reverse("orders:seller_order_status_update", args=[so_b.id]),
            {"new_status": "ACCEPTED"},
        )
        self.client.post(
            reverse("orders:seller_order_status_update", args=[so_b.id]),
            {"new_status": "PROCESSING"},
        )
        self.client.post(
            reverse("orders:seller_order_status_update", args=[so_b.id]),
            {
                "new_status": "SHIPPED",
                "carrier_name": "Delhivery Air",
                "tracking_number": "DLV-778899-IN",
            },
        )
        so_b.refresh_from_db()
        order.refresh_from_db()
        self.assertEqual(so_b.status, SellerOrder.Status.SHIPPED)
        self.assertEqual(order.order_status, Order.OrderStatus.PARTIALLY_FULFILLED)

        # 6. Log in as Admin and verify Admin Dashboard & Order Monitoring views
        admin_user = User.objects.get(username="admin")
        self.client.force_login(admin_user)

        admin_dash = self.client.get(reverse("dashboard:admin_overview"))
        self.assertEqual(admin_dash.status_code, 200)
        self.assertContains(admin_dash, order.order_number)

        admin_orders = self.client.get(reverse("dashboard:admin_orders"))
        self.assertEqual(admin_orders.status_code, 200)
        self.assertContains(admin_orders, so_b.seller_order_number)
