"""
Milestone 3 — Multi-Vendor Shopping Cart & Checkout Prep Tests.
Tests persistent customer cart, UniqueConstraint(cart, product), stock/active/approval
validation, 3-seller mixed-vendor cart grouping, and dynamic price re-calculation.
"""
from decimal import Decimal
from django.test import TestCase
from django.urls import reverse
from apps.accounts.models import SellerProfile, User
from apps.cart.models import CartItem
from apps.cart.services import CartError, CartService
from apps.catalog.models import Category, Product


class Milestone3CartTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name="Electronics & Accessories")

        # Seller A, B, C (Approved)
        self.seller_a = self._create_seller("seller_a_u", "Seller A Store", approved=True)
        self.seller_b = self._create_seller("seller_b_u", "Seller B Store", approved=True)
        self.seller_c = self._create_seller("seller_c_u", "Seller C Store", approved=True)
        self.seller_pending = self._create_seller("seller_p_u", "Pending Seller", approved=False)

        # Products matching the Master Prompt demonstration scenario:
        # Keyboard — Seller A — ₹2,000
        # Mouse — Seller A — ₹500
        # Headphones — Seller B — ₹1,500
        # Monitor — Seller C — ₹8,000
        self.keyboard = Product.objects.create(
            seller=self.seller_a,
            category=self.category,
            name="Mechanical Keyboard",
            description="Seller A Keyboard",
            price=Decimal("2000.00"),
            stock=5,
            is_active=True,
        )
        self.mouse = Product.objects.create(
            seller=self.seller_a,
            category=self.category,
            name="Wireless Mouse",
            description="Seller A Mouse",
            price=Decimal("500.00"),
            stock=10,
            is_active=True,
        )
        self.headphones = Product.objects.create(
            seller=self.seller_b,
            category=self.category,
            name="Studio Headphones",
            description="Seller B Headphones",
            price=Decimal("1500.00"),
            stock=8,
            is_active=True,
        )
        self.monitor = Product.objects.create(
            seller=self.seller_c,
            category=self.category,
            name="4K Ultra Monitor",
            description="Seller C Monitor",
            price=Decimal("8000.00"),
            stock=3,
            is_active=True,
        )
        self.inactive_product = Product.objects.create(
            seller=self.seller_a,
            category=self.category,
            name="Discontinued Cable",
            description="Inactive item",
            price=Decimal("199.00"),
            stock=10,
            is_active=False,
        )

        self.customer = User.objects.create_user(
            username="cust_ananya",
            email="ananya@multicart.test",
            password="CustomerPass123!",
            role=User.Role.CUSTOMER,
        )
        self.other_customer = User.objects.create_user(
            username="cust_rohit",
            email="rohit@multicart.test",
            password="CustomerPass123!",
            role=User.Role.CUSTOMER,
        )

    def _create_seller(self, username: str, store_name: str, approved: bool) -> SellerProfile:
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
            approval_status=(
                SellerProfile.ApprovalStatus.APPROVED
                if approved
                else SellerProfile.ApprovalStatus.PENDING
            ),
        )

    def test_adding_same_product_twice_updates_single_cart_item(self):
        CartService.add_product(self.customer, self.keyboard.id, quantity=1)
        CartService.add_product(self.customer, self.keyboard.id, quantity=2)

        items = CartItem.objects.filter(cart__customer=self.customer)
        self.assertEqual(items.count(), 1)
        self.assertEqual(items.first().quantity, 3)

    def test_cannot_add_inactive_product_or_exceed_stock(self):
        with self.assertRaises(CartError):
            CartService.add_product(self.customer, self.inactive_product.id, quantity=1)

        with self.assertRaises(CartError):
            CartService.add_product(self.customer, self.keyboard.id, quantity=0)

        with self.assertRaises(CartError):
            CartService.add_product(self.customer, self.keyboard.id, quantity=99)

    def test_mixed_vendor_cart_grouping_and_totals(self):
        CartService.add_product(self.customer, self.keyboard.id, quantity=1)
        CartService.add_product(self.customer, self.mouse.id, quantity=1)
        CartService.add_product(self.customer, self.headphones.id, quantity=1)
        CartService.add_product(self.customer, self.monitor.id, quantity=1)

        summary = CartService.get_cart_summary(self.customer)
        self.assertEqual(summary["seller_count"], 3)
        self.assertEqual(summary["total_items"], 4)
        self.assertEqual(summary["subtotal"], Decimal("12000.00"))
        self.assertEqual(summary["grand_total"], Decimal("12000.00"))

        group_subtotals = {
            g["seller"].store_name: g["subtotal"] for g in summary["seller_groups"]
        }
        self.assertEqual(group_subtotals["Seller A Store"], Decimal("2500.00"))
        self.assertEqual(group_subtotals["Seller B Store"], Decimal("1500.00"))
        self.assertEqual(group_subtotals["Seller C Store"], Decimal("8000.00"))

    def test_price_change_between_add_to_cart_and_checkout_is_reflected(self):
        CartService.add_product(self.customer, self.mouse.id, quantity=2)
        summary_before = CartService.get_cart_summary(self.customer)
        self.assertEqual(summary_before["grand_total"], Decimal("1000.00"))

        # Seller updates price in database from 500 to 650
        self.mouse.price = Decimal("650.00")
        self.mouse.save()

        summary_after = CartService.get_cart_summary(self.customer)
        self.assertEqual(summary_after["grand_total"], Decimal("1300.00"))

    def test_customer_cannot_modify_another_customers_cart_item(self):
        item = CartService.add_product(self.customer, self.keyboard.id, quantity=1)
        with self.assertRaises(CartError):
            CartService.remove_item(self.other_customer, item.id)
        self.assertTrue(CartItem.objects.filter(pk=item.id).exists())

    def test_cart_and_checkout_views_render_seller_groups(self):
        self.client.force_login(self.customer)
        self.client.post(reverse("cart:cart_add", args=[self.keyboard.id]), {"quantity": 1})
        self.client.post(reverse("cart:cart_add", args=[self.headphones.id]), {"quantity": 1})

        cart_resp = self.client.get(reverse("cart:cart_detail"))
        self.assertEqual(cart_resp.status_code, 200)
        self.assertContains(cart_resp, "Seller A Store")
        self.assertContains(cart_resp, "Seller B Store")
        self.assertContains(cart_resp, "3500.00")

        checkout_resp = self.client.get(reverse("cart:checkout"))
        self.assertEqual(checkout_resp.status_code, 200)
        self.assertContains(checkout_resp, "Unified Multi-Vendor Checkout")
        self.assertContains(checkout_resp, "3500.00")
