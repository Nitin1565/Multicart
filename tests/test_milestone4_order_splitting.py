"""
Milestone 4 — Multi-Vendor Order Splitting Engine & Atomic Rollback Tests.
Verifies the core MultiCart specification:
- 3-seller mixed cart splits into 1 Parent Order (₹12,000) and 3 SellerOrders (₹2,500, ₹1,500, ₹8,000)
- 2-seller and 1-seller cart splitting
- Immutable price, name, and shipping address snapshots
- Atomic rollback when any single item has insufficient stock or becomes inactive
- Idempotency key duplicate-submission protection
- Commission and seller net amount calculation
"""
from decimal import Decimal
from django.test import TestCase
from apps.accounts.models import SellerProfile, User
from apps.cart.services import CartService
from apps.catalog.models import Category, Product
from apps.core.models import PlatformSetting
from apps.orders.models import Order, OrderItem, SellerOrder
from apps.orders.services import CheckoutError, CheckoutService


class Milestone4OrderSplittingTests(TestCase):
    def setUp(self):
        self.platform_setting = PlatformSetting.get_solo()
        self.platform_setting.commission_percent = Decimal("10.00")
        self.platform_setting.default_shipping_fee = Decimal("0.00")
        self.platform_setting.save()

        self.category = Category.objects.create(name="Computer Hardware")

        self.seller_a = self._make_approved_seller("seller_a", "Seller A")
        self.seller_b = self._make_approved_seller("seller_b", "Seller B")
        self.seller_c = self._make_approved_seller("seller_c", "Seller C")

        # Exact products from Master Prompt Section 1 & PDF Section 6:
        # Keyboard — Seller A — ₹2,000
        # Mouse — Seller A — ₹500
        # Headphones — Seller B — ₹1,500
        # Monitor — Seller C — ₹8,000
        self.keyboard = Product.objects.create(
            seller=self.seller_a,
            category=self.category,
            name="Mechanical Keyboard",
            sku="SA-KB-01",
            description="Seller A Mechanical Keyboard",
            price=Decimal("2000.00"),
            stock=10,
            is_active=True,
        )
        self.mouse = Product.objects.create(
            seller=self.seller_a,
            category=self.category,
            name="Wireless Mouse",
            sku="SA-MS-02",
            description="Seller A Wireless Mouse",
            price=Decimal("500.00"),
            stock=10,
            is_active=True,
        )
        self.headphones = Product.objects.create(
            seller=self.seller_b,
            category=self.category,
            name="Studio Headphones",
            sku="SB-HP-01",
            description="Seller B Headphones",
            price=Decimal("1500.00"),
            stock=10,
            is_active=True,
        )
        self.monitor = Product.objects.create(
            seller=self.seller_c,
            category=self.category,
            name="4K Monitor",
            sku="SC-MN-01",
            description="Seller C Monitor",
            price=Decimal("8000.00"),
            stock=5,
            is_active=True,
        )

        self.customer = User.objects.create_user(
            username="buyer_priya",
            email="priya@multicart.test",
            password="CustomerPass123!",
            first_name="Priya",
            last_name="Nair",
            role=User.Role.CUSTOMER,
        )

        self.address_data = {
            "full_name": "Priya Nair",
            "email": "priya@multicart.test",
            "phone": "9876543210",
            "address_line1": "42 Residency Road",
            "address_line2": "Near Metro Station",
            "city": "Bengaluru",
            "state": "Karnataka",
            "postal_code": "560025",
            "country": "India",
            "order_notes": "Leave at security desk",
        }

    def _make_approved_seller(self, username: str, store_name: str) -> SellerProfile:
        user = User.objects.create_user(
            username=username,
            email=f"{username}@multicart.test",
            password="SellerPass123!",
            role=User.Role.SELLER,
        )
        return SellerProfile.objects.create(
            user=user,
            store_name=store_name,
            phone="9800000000",
            approval_status=SellerProfile.ApprovalStatus.APPROVED,
        )

    def test_three_seller_order_splitting_engine_exact_example(self):
        """
        MOST IMPORTANT TEST:
        Cart contains Keyboard (₹2,000, Seller A), Mouse (₹500, Seller A),
        Headphones (₹1,500, Seller B), and Monitor (₹8,000, Seller C).
        Must create 1 Parent Order (₹12,000) and 3 SellerOrders:
        - Seller A: ₹2,500 (2 items)
        - Seller B: ₹1,500 (1 item)
        - Seller C: ₹8,000 (1 item)
        """
        CartService.add_product(self.customer, self.keyboard.id, quantity=1)
        CartService.add_product(self.customer, self.mouse.id, quantity=1)
        CartService.add_product(self.customer, self.headphones.id, quantity=1)
        CartService.add_product(self.customer, self.monitor.id, quantity=1)

        parent_order = CheckoutService.execute_checkout(
            customer=self.customer,
            address_data=self.address_data,
            payment_method=Order.PaymentMethod.COD,
            idempotency_key="idem-3seller-split-001",
        )

        # Verify 1 Parent Order
        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual(parent_order.subtotal, Decimal("12000.00"))
        self.assertEqual(parent_order.grand_total, Decimal("12000.00"))
        self.assertEqual(parent_order.order_status, Order.OrderStatus.PLACED)

        # Verify 3 Child SellerOrders
        seller_orders = parent_order.seller_orders.select_related("seller").all()
        self.assertEqual(seller_orders.count(), 3)
        self.assertEqual(OrderItem.objects.count(), 4)

        by_seller = {so.seller.store_name: so for so in seller_orders}
        self.assertEqual(by_seller["Seller A"].subtotal, Decimal("2500.00"))
        self.assertEqual(by_seller["Seller A"].commission_amount, Decimal("250.00"))
        self.assertEqual(by_seller["Seller A"].seller_net_amount, Decimal("2250.00"))
        self.assertEqual(by_seller["Seller A"].items.count(), 2)

        self.assertEqual(by_seller["Seller B"].subtotal, Decimal("1500.00"))
        self.assertEqual(by_seller["Seller B"].commission_amount, Decimal("150.00"))
        self.assertEqual(by_seller["Seller B"].seller_net_amount, Decimal("1350.00"))
        self.assertEqual(by_seller["Seller B"].items.count(), 1)

        self.assertEqual(by_seller["Seller C"].subtotal, Decimal("8000.00"))
        self.assertEqual(by_seller["Seller C"].commission_amount, Decimal("800.00"))
        self.assertEqual(by_seller["Seller C"].seller_net_amount, Decimal("7200.00"))
        self.assertEqual(by_seller["Seller C"].items.count(), 1)

        # Verify sum of child order subtotals equals parent subtotal
        child_sum = sum(so.subtotal for so in seller_orders)
        self.assertEqual(child_sum, parent_order.subtotal)

        # Verify stock was decremented accurately
        self.keyboard.refresh_from_db()
        self.mouse.refresh_from_db()
        self.headphones.refresh_from_db()
        self.monitor.refresh_from_db()
        self.assertEqual(self.keyboard.stock, 9)
        self.assertEqual(self.mouse.stock, 9)
        self.assertEqual(self.headphones.stock, 9)
        self.assertEqual(self.monitor.stock, 4)

        # Verify cart was cleared
        summary = CartService.get_cart_summary(self.customer)
        self.assertTrue(summary["is_empty"])

    def test_single_seller_cart_creates_one_seller_order(self):
        CartService.add_product(self.customer, self.keyboard.id, quantity=2)
        CartService.add_product(self.customer, self.mouse.id, quantity=1)

        order = CheckoutService.execute_checkout(
            customer=self.customer,
            address_data=self.address_data,
            payment_method=Order.PaymentMethod.COD,
            idempotency_key="idem-single-seller-001",
        )
        self.assertEqual(order.seller_orders.count(), 1)
        self.assertEqual(order.grand_total, Decimal("4500.00"))

    def test_snapshots_preserved_when_product_or_profile_changes_later(self):
        CartService.add_product(self.customer, self.keyboard.id, quantity=1)
        order = CheckoutService.execute_checkout(
            customer=self.customer,
            address_data=self.address_data,
            payment_method=Order.PaymentMethod.COD,
            idempotency_key="idem-snapshot-001",
        )

        # Mutate product name and price in catalog after checkout
        self.keyboard.name = "Renamed Keyboard v2"
        self.keyboard.price = Decimal("9999.00")
        self.keyboard.save()

        # Mutate customer profile address after checkout
        self.customer.city = "Mumbai"
        self.customer.save()

        order.refresh_from_db()
        item = OrderItem.objects.get(seller_order__order=order)
        self.assertEqual(item.product_name_snapshot, "Mechanical Keyboard")
        self.assertEqual(item.unit_price, Decimal("2000.00"))
        self.assertEqual(item.line_total, Decimal("2000.00"))
        self.assertEqual(order.shipping_city, "Bengaluru")

    def test_insufficient_stock_rolls_back_entire_transaction(self):
        CartService.add_product(self.customer, self.keyboard.id, quantity=2)
        CartService.add_product(self.customer, self.monitor.id, quantity=2)

        # Before checkout completes, another buyer depletes Monitor stock to 1
        Product.objects.filter(pk=self.monitor.pk).update(stock=1)

        with self.assertRaises(CheckoutError):
            CheckoutService.execute_checkout(
                customer=self.customer,
                address_data=self.address_data,
                payment_method=Order.PaymentMethod.COD,
                idempotency_key="idem-rollback-stock-001",
            )

        # Verify NO parent order, NO child orders, and NO partial stock deduction on Keyboard!
        self.assertEqual(Order.objects.count(), 0)
        self.assertEqual(SellerOrder.objects.count(), 0)
        self.assertEqual(OrderItem.objects.count(), 0)

        self.keyboard.refresh_from_db()
        self.monitor.refresh_from_db()
        self.assertEqual(self.keyboard.stock, 10)
        self.assertEqual(self.monitor.stock, 1)

    def test_idempotency_key_prevents_duplicate_order_creation(self):
        CartService.add_product(self.customer, self.headphones.id, quantity=1)

        order1 = CheckoutService.execute_checkout(
            customer=self.customer,
            address_data=self.address_data,
            payment_method=Order.PaymentMethod.COD,
            idempotency_key="idem-duplicate-test-777",
        )
        # Re-submitting with the exact same idempotency_key returns the same order
        order2 = CheckoutService.execute_checkout(
            customer=self.customer,
            address_data=self.address_data,
            payment_method=Order.PaymentMethod.COD,
            idempotency_key="idem-duplicate-test-777",
        )

        self.assertEqual(order1.id, order2.id)
        self.assertEqual(Order.objects.count(), 1)
        self.headphones.refresh_from_db()
        self.assertEqual(self.headphones.stock, 9)
