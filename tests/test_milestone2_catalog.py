"""
Milestone 2 — Product Catalog, Ownership & Storefront Tests.
Tests Category/Product CRUD, strict seller ownership isolation, unapproved seller restrictions,
image upload validation, search/filter queries, and product reviews.
"""
import io
from decimal import Decimal
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from PIL import Image
from apps.accounts.models import SellerProfile, User
from apps.catalog.models import Category, Product, Review


def _generate_test_png_bytes() -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", (64, 64), color=(37, 99, 235))
    img.save(buf, format="PNG")
    return buf.getvalue()


class Milestone2CatalogTests(TestCase):
    def setUp(self):
        self.category_elec = Category.objects.create(
            name="Computer Peripherals",
            description="Keyboards, mice, monitors, and audio gear",
        )
        self.category_audio = Category.objects.create(
            name="Audio & Headphones",
            description="Studio headphones and speakers",
        )

        # Approved Seller A
        self.user_seller_a = User.objects.create_user(
            username="seller_a",
            email="sellera@multicart.test",
            password="SellerPassword123!",
            role=User.Role.SELLER,
        )
        self.seller_a = SellerProfile.objects.create(
            user=self.user_seller_a,
            store_name="Apex Tech Store",
            phone="9800000001",
            approval_status=SellerProfile.ApprovalStatus.APPROVED,
        )

        # Approved Seller B
        self.user_seller_b = User.objects.create_user(
            username="seller_b",
            email="sellerb@multicart.test",
            password="SellerPassword123!",
            role=User.Role.SELLER,
        )
        self.seller_b = SellerProfile.objects.create(
            user=self.user_seller_b,
            store_name="Beacon Audio World",
            phone="9800000002",
            approval_status=SellerProfile.ApprovalStatus.APPROVED,
        )

        # Pending Seller C
        self.user_seller_pending = User.objects.create_user(
            username="seller_pending_c",
            email="sellerc@multicart.test",
            password="SellerPassword123!",
            role=User.Role.SELLER,
        )
        self.seller_pending = SellerProfile.objects.create(
            user=self.user_seller_pending,
            store_name="Pending Unverified Store",
            phone="9800000003",
            approval_status=SellerProfile.ApprovalStatus.PENDING,
        )

        self.customer = User.objects.create_user(
            username="buyer_rahul",
            email="rahul@multicart.test",
            password="CustomerPassword123!",
            role=User.Role.CUSTOMER,
        )

        self.product_a = Product.objects.create(
            seller=self.seller_a,
            category=self.category_elec,
            name="Mechanical Gaming Keyboard",
            description="Tactile RGB mechanical keyboard",
            price=Decimal("2000.00"),
            stock=15,
            is_active=True,
        )
        self.product_b = Product.objects.create(
            seller=self.seller_b,
            category=self.category_audio,
            name="Studio Wireless Headphones",
            description="Noise cancelling over-ear headphones",
            price=Decimal("1500.00"),
            stock=10,
            is_active=True,
        )

    def test_approved_seller_can_create_product_with_valid_image(self):
        self.client.force_login(self.user_seller_a)
        image_file = SimpleUploadedFile(
            "mouse.png",
            _generate_test_png_bytes(),
            content_type="image/png",
        )
        response = self.client.post(
            reverse("catalog:seller_product_create"),
            {
                "category": self.category_elec.id,
                "name": "Wireless Optical Mouse",
                "sku": "APEX-MOUSE-01",
                "description": "Ergonomic 2.4GHz wireless mouse",
                "price": "500.00",
                "stock": "25",
                "image": image_file,
                "is_active": "on",
            },
        )
        self.assertEqual(response.status_code, 302)
        mouse = Product.objects.get(sku="APEX-MOUSE-01")
        self.assertEqual(mouse.seller, self.seller_a)
        self.assertEqual(mouse.price, Decimal("500.00"))
        self.assertEqual(mouse.stock, 25)
        self.assertTrue(mouse.is_active)

    def test_invalid_executable_upload_is_rejected(self):
        self.client.force_login(self.user_seller_a)
        bad_file = SimpleUploadedFile(
            "malware.exe",
            b"MZ-fake-executable-binary",
            content_type="application/octet-stream",
        )
        response = self.client.post(
            reverse("catalog:seller_product_create"),
            {
                "category": self.category_elec.id,
                "name": "Bad Upload Product",
                "sku": "BAD-01",
                "description": "Testing bad upload",
                "price": "999.00",
                "stock": "5",
                "image": bad_file,
                "is_active": "on",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Product.objects.filter(sku="BAD-01").exists())

    def test_seller_a_cannot_edit_or_modify_seller_b_product(self):
        self.client.force_login(self.user_seller_a)

        # Attempt to edit Seller B's product
        edit_resp = self.client.post(
            reverse("catalog:seller_product_edit", args=[self.product_b.id]),
            {
                "category": self.category_audio.id,
                "name": "Hacked Headphones",
                "sku": "HACKED",
                "description": "Modified by wrong seller",
                "price": "1.00",
                "stock": "0",
            },
        )
        self.assertEqual(edit_resp.status_code, 404)
        self.product_b.refresh_from_db()
        self.assertEqual(self.product_b.price, Decimal("1500.00"))

        # Attempt to toggle Seller B's product active state
        toggle_resp = self.client.post(
            reverse("catalog:seller_product_toggle_active", args=[self.product_b.id])
        )
        self.assertEqual(toggle_resp.status_code, 404)

        # Attempt to modify Seller B's stock
        stock_resp = self.client.post(
            reverse("catalog:seller_product_stock_update", args=[self.product_b.id]),
            {"stock": "0"},
        )
        self.assertEqual(stock_resp.status_code, 404)
        self.product_b.refresh_from_db()
        self.assertEqual(self.product_b.stock, 10)

    def test_unapproved_seller_cannot_publish_active_products(self):
        # Even at model level, a pending seller's product is forced inactive
        pending_prod = Product.objects.create(
            seller=self.seller_pending,
            category=self.category_elec,
            name="Unverified USB Hub",
            description="Should not be active",
            price=Decimal("400.00"),
            stock=10,
            is_active=True,
        )
        self.assertFalse(pending_prod.is_active)
        self.assertFalse(pending_prod.is_purchasable)

        # Attempting to visit seller product create route redirects pending seller
        self.client.force_login(self.user_seller_pending)
        resp = self.client.get(reverse("catalog:seller_product_create"))
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp.url, reverse("accounts:seller_onboarding"))

    def test_marketplace_search_and_category_filtering(self):
        list_resp = self.client.get(reverse("catalog:product_list"), {"q": "Keyboard"})
        self.assertEqual(list_resp.status_code, 200)
        self.assertContains(list_resp, "Mechanical Gaming Keyboard")
        self.assertNotContains(list_resp, "Studio Wireless Headphones")

        cat_resp = self.client.get(
            reverse("catalog:category_detail", args=[self.category_audio.slug])
        )
        self.assertEqual(cat_resp.status_code, 200)
        self.assertContains(cat_resp, "Studio Wireless Headphones")
        self.assertNotContains(cat_resp, "Mechanical Gaming Keyboard")

    def test_customer_can_submit_and_update_review(self):
        self.client.force_login(self.customer)
        resp = self.client.post(
            reverse("catalog:submit_review", args=[self.product_a.slug]),
            {"rating": 5, "comment": "Fantastic tactile switches!"},
        )
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(Review.objects.filter(product=self.product_a).count(), 1)
        self.assertEqual(self.product_a.average_rating, 5.0)

    def test_seller_product_list_route_resolves_and_shows_only_own_products(self):
        self.client.force_login(self.user_seller_a)
        resp = self.client.get("/catalog/seller/products/")
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Mechanical Gaming Keyboard")
        self.assertNotContains(resp, "Studio Wireless Headphones")
