"""
Milestone 1 — Foundation & Authentication Tests.
Tests custom User model, roles, registration, login, seller onboarding,
admin approval workflow, and role-based access control.
"""
from decimal import Decimal
from django.test import TestCase
from django.urls import reverse
from apps.accounts.models import SellerProfile, User
from apps.core.models import PlatformSetting


class Milestone1FoundationTests(TestCase):
    def setUp(self):
        self.admin_user = User.objects.create_superuser(
            username="admin_root",
            email="admin@multicart.test",
            password="AdminPassword123!",
            role=User.Role.ADMIN,
        )
        self.customer_user = User.objects.create_user(
            username="customer_one",
            email="customer1@multicart.test",
            password="CustomerPassword123!",
            first_name="Aarav",
            last_name="Sharma",
            role=User.Role.CUSTOMER,
        )
        self.seller_user = User.objects.create_user(
            username="seller_pending",
            email="seller1@multicart.test",
            password="SellerPassword123!",
            first_name="Vikram",
            last_name="Patel",
            role=User.Role.SELLER,
        )
        self.seller_profile = SellerProfile.objects.create(
            user=self.seller_user,
            store_name="Vikram Electronics",
            phone="9876543210",
            description="Trusted electronics store",
            approval_status=SellerProfile.ApprovalStatus.PENDING,
        )

    def test_platform_setting_singleton(self):
        setting1 = PlatformSetting.get_solo()
        setting2 = PlatformSetting.get_solo()
        self.assertEqual(setting1.pk, 1)
        self.assertEqual(setting1.pk, setting2.pk)
        self.assertEqual(setting1.commission_percent, Decimal("10.00"))

    def test_customer_registration_and_login_by_email(self):
        response = self.client.post(
            reverse("accounts:register_customer"),
            {
                "username": "priya_cust",
                "first_name": "Priya",
                "last_name": "Verma",
                "email": "priya@multicart.test",
                "phone": "9123456780",
                "password1": "StrongPass123!",
                "password2": "StrongPass123!",
            },
        )
        self.assertEqual(response.status_code, 302)
        user = User.objects.get(username="priya_cust")
        self.assertTrue(user.is_customer)
        self.assertFalse(user.is_seller)

        self.client.logout()
        login_resp = self.client.post(
            reverse("accounts:login"),
            {
                "identifier": "priya@multicart.test",
                "password": "StrongPass123!",
            },
        )
        self.assertEqual(login_resp.status_code, 302)

    def test_seller_registration_creates_pending_seller_profile(self):
        response = self.client.post(
            reverse("accounts:register_seller"),
            {
                "username": "nova_seller",
                "first_name": "Rohan",
                "last_name": "Mehta",
                "email": "rohan@novastore.test",
                "phone": "9988776655",
                "store_name": "Nova Gadgets Hub",
                "description": "High-end computer peripherals",
                "business_address": "12 MG Road, Bengaluru",
                "gst_number": "29ABCDE1234F1Z5",
                "password1": "SellerPass123!",
                "password2": "SellerPass123!",
            },
        )
        self.assertEqual(response.status_code, 302)
        seller_user = User.objects.get(username="nova_seller")
        self.assertTrue(seller_user.is_seller)
        self.assertFalse(seller_user.is_approved_seller)
        self.assertEqual(
            seller_user.seller_profile.approval_status,
            SellerProfile.ApprovalStatus.PENDING,
        )
        self.assertEqual(seller_user.seller_profile.slug, "nova-gadgets-hub")

    def test_anonymous_visitor_redirected_from_protected_pages(self):
        protected_urls = [
            reverse("accounts:profile"),
            reverse("dashboard:customer_overview"),
            reverse("dashboard:seller_overview"),
            reverse("dashboard:admin_overview"),
        ]
        for url in protected_urls:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 302)
            self.assertIn("/accounts/login/", resp.url)

    def test_customer_cannot_access_seller_or_admin_pages(self):
        self.client.force_login(self.customer_user)
        seller_resp = self.client.get(reverse("dashboard:seller_overview"))
        self.assertEqual(seller_resp.status_code, 403)

        admin_resp = self.client.get(reverse("dashboard:admin_overview"))
        self.assertEqual(admin_resp.status_code, 403)

    def test_pending_seller_redirected_until_admin_approves(self):
        self.client.force_login(self.seller_user)
        resp = self.client.get(reverse("dashboard:seller_overview"))
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp.url, reverse("accounts:seller_onboarding"))

        # Now Admin approves the seller
        self.client.force_login(self.admin_user)
        approve_resp = self.client.post(
            reverse("dashboard:admin_seller_action", args=[self.seller_profile.id]),
            {"action": "approve"},
        )
        self.assertEqual(approve_resp.status_code, 302)
        self.seller_profile.refresh_from_db()
        self.assertTrue(self.seller_profile.is_approved)

        # Approved seller can now access seller dashboard
        self.client.force_login(self.seller_user)
        seller_dash_resp = self.client.get(reverse("dashboard:seller_overview"))
        self.assertEqual(seller_dash_resp.status_code, 200)
        self.assertContains(seller_dash_resp, "Vikram Electronics")
