"""
Milestone 6 — Administration, Commission Calculations, and Payment Verification Tests.
Verifies:
- CommissionService math and historical commission rate snapshots
- Payment record creation for COD, DEMO_ONLINE, and RAZORPAY
- Server-side HMAC-SHA256 signature verification and tamper rejection
- Custom Admin Dashboard KPIs, product moderation, and commission configuration
"""
from decimal import Decimal
import hashlib
import hmac
from django.test import TestCase, override_settings
from django.urls import reverse
from apps.accounts.models import SellerProfile, User
from apps.cart.services import CartService
from apps.catalog.models import Category, Product
from apps.core.models import PlatformSetting
from apps.orders.models import Order
from apps.orders.services import CheckoutService, CommissionService
from apps.payments.models import Payment
from apps.payments.services import PaymentService, PaymentVerificationError


class Milestone6AdminAndPaymentTests(TestCase):
    def setUp(self):
        self.admin_user = User.objects.create_superuser(
            username="admin_m6",
            email="admin_m6@multicart.test",
            password="AdminPassword123!",
            role=User.Role.ADMIN,
        )
        self.category = Category.objects.create(name="Smart Tech")

        self.user_seller = User.objects.create_user(
            username="seller_m6",
            email="seller_m6@multicart.test",
            password="SellerPassword123!",
            role=User.Role.SELLER,
        )
        self.seller = SellerProfile.objects.create(
            user=self.user_seller,
            store_name="Omega Electronics",
            phone="9800000099",
            approval_status=SellerProfile.ApprovalStatus.APPROVED,
        )

        self.product = Product.objects.create(
            seller=self.seller,
            category=self.category,
            name="Omega SSD 1TB",
            description="High speed NVMe SSD",
            price=Decimal("4000.00"),
            stock=10,
            is_active=True,
        )

        self.customer = User.objects.create_user(
            username="customer_m6",
            email="customer_m6@multicart.test",
            password="CustomerPassword123!",
            role=User.Role.CUSTOMER,
        )

        self.address = {
            "full_name": "Karan Singh",
            "email": "customer_m6@multicart.test",
            "phone": "9811112222",
            "address_line1": "Sector 18",
            "address_line2": "",
            "city": "Noida",
            "state": "Uttar Pradesh",
            "postal_code": "201301",
            "country": "India",
        }

    def test_commission_math_and_admin_rate_update(self):
        res_10 = CommissionService.calculate_commission(Decimal("2500.00"), Decimal("10.00"))
        self.assertEqual(res_10["commission_amount"], Decimal("250.00"))
        self.assertEqual(res_10["seller_net_amount"], Decimal("2250.00"))

        res_12_5 = CommissionService.calculate_commission(Decimal("2000.00"), Decimal("12.50"))
        self.assertEqual(res_12_5["commission_amount"], Decimal("250.00"))
        self.assertEqual(res_12_5["seller_net_amount"], Decimal("1750.00"))

        # Admin updates commission rate to 15.00% via custom admin dashboard
        self.client.force_login(self.admin_user)
        resp = self.client.post(
            reverse("dashboard:admin_settings"),
            {
                "commission_percent": "15.00",
                "default_shipping_fee": "0.00",
                "free_shipping_threshold": "500.00",
            },
        )
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(PlatformSetting.get_solo().commission_percent, Decimal("15.00"))

        # Checkout uses new 15% commission rate
        CartService.add_product(self.customer, self.product.id, quantity=1)
        order = CheckoutService.execute_checkout(
            customer=self.customer,
            address_data=self.address,
            payment_method=Order.PaymentMethod.COD,
            idempotency_key="m6-comm-15",
        )
        so = order.seller_orders.first()
        self.assertEqual(so.commission_rate, Decimal("15.00"))
        self.assertEqual(so.commission_amount, Decimal("600.00"))
        self.assertEqual(so.seller_net_amount, Decimal("3400.00"))

    def test_cod_and_demo_online_payment_records(self):
        CartService.add_product(self.customer, self.product.id, quantity=1)
        cod_order = CheckoutService.execute_checkout(
            customer=self.customer,
            address_data=self.address,
            payment_method=Order.PaymentMethod.COD,
            idempotency_key="m6-cod-001",
        )
        cod_payment = Payment.objects.get(order=cod_order)
        self.assertEqual(cod_payment.provider, Payment.Provider.COD)
        self.assertEqual(cod_payment.status, Payment.Status.PENDING)
        self.assertEqual(cod_payment.amount, Decimal("4000.00"))

        CartService.add_product(self.customer, self.product.id, quantity=1)
        demo_order = CheckoutService.execute_checkout(
            customer=self.customer,
            address_data=self.address,
            payment_method=Order.PaymentMethod.DEMO_ONLINE,
            idempotency_key="m6-demo-001",
        )
        demo_payment = Payment.objects.get(order=demo_order)
        self.assertEqual(demo_payment.provider, Payment.Provider.DEMO)
        self.assertEqual(demo_payment.status, Payment.Status.SUCCESS)
        self.assertEqual(demo_order.payment_status, Order.PaymentStatus.SUCCESS)

    @override_settings(RAZORPAY_KEY_ID="rzp_test_123", RAZORPAY_KEY_SECRET="secret_xyz")
    def test_razorpay_signature_verification_and_tamper_rejection(self):
        CartService.add_product(self.customer, self.product.id, quantity=1)
        rzp_order = CheckoutService.execute_checkout(
            customer=self.customer,
            address_data=self.address,
            payment_method=Order.PaymentMethod.RAZORPAY,
            idempotency_key="m6-rzp-001",
        )
        payment = Payment.objects.get(order=rzp_order)
        self.assertEqual(payment.status, Payment.Status.INITIATED)
        self.assertEqual(rzp_order.order_status, Order.OrderStatus.PENDING_PAYMENT)

        # 1. Tampered signature is rejected and persists FAILED state
        with self.assertRaises(PaymentVerificationError):
            PaymentService.verify_razorpay_payment(
                order=rzp_order,
                razorpay_order_id=payment.provider_order_id,
                razorpay_payment_id="pay_fake123",
                razorpay_signature="invalid_forged_signature",
            )
        rzp_order.refresh_from_db()
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.FAILED)
        self.assertEqual(rzp_order.payment_status, Order.PaymentStatus.FAILED)

        # 2. Valid HMAC-SHA256 signature succeeds
        valid_pay_id = "pay_verified999"
        payload = f"{payment.provider_order_id}|{valid_pay_id}".encode("utf-8")
        valid_sig = hmac.new(
            b"secret_xyz", payload, hashlib.sha256
        ).hexdigest()

        verified_payment = PaymentService.verify_razorpay_payment(
            order=rzp_order,
            razorpay_order_id=payment.provider_order_id,
            razorpay_payment_id=valid_pay_id,
            razorpay_signature=valid_sig,
        )
        rzp_order.refresh_from_db()
        self.assertEqual(verified_payment.status, Payment.Status.SUCCESS)
        self.assertEqual(rzp_order.payment_status, Order.PaymentStatus.SUCCESS)
        self.assertEqual(rzp_order.order_status, Order.OrderStatus.PLACED)

    def test_admin_product_moderation_hides_and_restores_product(self):
        self.client.force_login(self.admin_user)
        # Hide product (follow redirect so flash message is consumed on admin page)
        self.client.post(
            reverse("dashboard:admin_product_moderate", args=[self.product.id]),
            follow=True,
        )
        self.product.refresh_from_db()
        self.assertFalse(self.product.is_approved_by_admin)
        self.assertFalse(self.product.is_purchasable)

        # Public listing should not show moderated product
        public_resp = self.client.get(reverse("catalog:product_list"))
        self.assertEqual(public_resp.context["page_obj"].paginator.count, 0)
        self.assertNotContains(public_resp, "Omega SSD 1TB")

        # Restore product
        self.client.post(
            reverse("dashboard:admin_product_moderate", args=[self.product.id]),
            follow=True,
        )
        self.product.refresh_from_db()
        self.assertTrue(self.product.is_approved_by_admin)
        public_resp_restored = self.client.get(reverse("catalog:product_list"))
        self.assertEqual(public_resp_restored.context["page_obj"].paginator.count, 1)
        self.assertContains(public_resp_restored, "Omega SSD 1TB")

    def test_razorpay_upi_qr_and_upi_id_payment_flows(self):
        # Checkout with RAZORPAY option (available even without live Razorpay API keys)
        self.client.force_login(self.customer)
        CartService.add_product(self.customer, self.product.id, quantity=1)
        checkout_get = self.client.get(reverse("cart:checkout"))
        self.assertEqual(checkout_get.status_code, 200)
        self.assertContains(checkout_get, "UPI ID")
        self.assertContains(checkout_get, "QR Code")
        idem_key = self.client.session["checkout_idempotency_key"]

        checkout_post = self.client.post(
            reverse("cart:checkout"),
            {
                **self.address,
                "payment_method": "RAZORPAY",
                "idempotency_key": idem_key,
            },
        )
        order = Order.objects.get(customer=self.customer, idempotency_key=idem_key)
        self.assertRedirects(
            checkout_post,
            reverse("payments:razorpay_pay", args=[order.order_number]),
        )

        # Payment page generates QR data URI and NPCI upi://pay link
        pay_page = self.client.get(
            reverse("payments:razorpay_pay", args=[order.order_number])
        )
        self.assertEqual(pay_page.status_code, 200)
        self.assertContains(pay_page, "data:image/png;base64,")
        self.assertContains(pay_page, "upi://pay?")
        self.assertContains(pay_page, "multicart.rzp@icici")

        # Invalid UPI ID is rejected and payment stays PENDING_PAYMENT
        bad_upi_resp = self.client.post(
            reverse("payments:razorpay_upi_submit", args=[order.order_number]),
            {"payment_channel": "UPI_ID", "upi_id": "invalid-vpa-no-at-sign"},
            follow=True,
        )
        self.assertEqual(bad_upi_resp.status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.payment_status, Order.PaymentStatus.PENDING)
        self.assertEqual(order.order_status, Order.OrderStatus.PENDING_PAYMENT)

        # Valid UPI ID succeeds and verifies HMAC-SHA256 signature server-side
        good_upi_resp = self.client.post(
            reverse("payments:razorpay_upi_submit", args=[order.order_number]),
            {"payment_channel": "UPI_ID", "upi_id": "priya@okicici"},
        )
        self.assertRedirects(
            good_upi_resp,
            reverse("orders:order_confirmation", args=[order.order_number]),
        )
        order.refresh_from_db()
        payment = Payment.objects.get(order=order)
        self.assertEqual(payment.status, Payment.Status.SUCCESS)
        self.assertIn("priya@okicici", payment.notes)
        self.assertEqual(order.payment_status, Order.PaymentStatus.SUCCESS)
        self.assertEqual(order.order_status, Order.OrderStatus.PLACED)

    def test_razorpay_qr_confirmation_and_failure_retry(self):
        CartService.add_product(self.customer, self.product.id, quantity=1)
        order = CheckoutService.execute_checkout(
            customer=self.customer,
            address_data=self.address,
            payment_method=Order.PaymentMethod.RAZORPAY,
            idempotency_key="m6-qr-retry-001",
        )
        self.client.force_login(self.customer)

        # Simulate payment failure first
        fail_resp = self.client.post(
            reverse("payments:razorpay_fail", args=[order.order_number]),
            {"reason": "UPI app timed out"},
        )
        self.assertRedirects(
            fail_resp,
            reverse("orders:customer_order_detail", args=[order.order_number]),
        )
        order.refresh_from_db()
        self.assertEqual(order.payment_status, Order.PaymentStatus.FAILED)

        # Retry and confirm via UPI QR with UTR number
        qr_resp = self.client.post(
            reverse("payments:razorpay_upi_submit", args=[order.order_number]),
            {"payment_channel": "UPI_QR", "utr_number": "432198765432"},
        )
        self.assertRedirects(
            qr_resp,
            reverse("orders:order_confirmation", args=[order.order_number]),
        )
        order.refresh_from_db()
        payment = Payment.objects.get(order=order)
        self.assertEqual(payment.status, Payment.Status.SUCCESS)
        self.assertIn("432198765432", payment.notes)
        self.assertEqual(order.payment_status, Order.PaymentStatus.SUCCESS)
        self.assertEqual(order.order_status, Order.OrderStatus.PLACED)
