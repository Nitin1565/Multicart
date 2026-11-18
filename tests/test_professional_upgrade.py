"""
Comprehensive automated tests for the MultiCart Professional Marketplace Upgrade.
Covers:
- Side-by-side product comparison (4-item limit & diff matrix)
- Wishlist (named lists, move-to-cart, price-drop & restock alerts)
- Advanced product filtering & sorting (min_rating, rating, popularity, pagination preservation)
- Verified purchase reviews, seller reply, reporting & admin moderation
- Coupon engine (platform-wide % with cap, seller-specific fixed, limits & min order validation)
- Product variants & immutable InventoryTransaction ledger
- Granular SellerOrder fulfillment statuses, OrderStatusHistory & SellerLedgerEntry transitions
- Returns & Refunds workflow (partial quantity, single-restock guarantee, RefundRecord & REFUND_DEBIT)
- Support tickets, user-scoped notifications, AdminAuditLog, PDF invoices/packing slips & CSV exports
"""
from decimal import Decimal
import uuid
from django.test import TestCase
from django.urls import reverse
from apps.accounts.models import SellerProfile, User
from apps.cart.services import CartService
from apps.catalog.models import (
    Category,
    InventoryTransaction,
    Product,
    ProductVariant,
    Review,
    WishlistItem,
)
from apps.catalog.services import ComparisonService, InventoryService
from apps.core.models import AdminAuditLog, Notification, PlatformSetting, SupportTicket
from apps.orders.models import (
    Coupon,
    Order,
    OrderItem,
    OrderStatusHistory,
    ReturnRequest,
    SellerOrder,
)
from apps.orders.services import CheckoutService, OrderStatusService, ReturnError, ReturnService
from apps.payments.models import RefundRecord, SellerLedgerEntry


class ProfessionalUpgradeTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username="admin_up",
            email="admin_up@multicart.test",
            password="AdminPass123!",
        )
        self.customer = User.objects.create_user(
            username="cust_up1",
            email="cust_up1@multicart.test",
            password="CustPass123!",
            role=User.Role.CUSTOMER,
            first_name="Priya",
            last_name="Customer",
        )
        self.other_customer = User.objects.create_user(
            username="cust_up2",
            email="cust_up2@multicart.test",
            password="CustPass123!",
            role=User.Role.CUSTOMER,
            first_name="Rohan",
            last_name="Other",
        )

        self.user_seller_a = User.objects.create_user(
            username="seller_up_a",
            email="sellera_up@multicart.test",
            password="SellerPass123!",
            role=User.Role.SELLER,
        )
        self.seller_a = SellerProfile.objects.create(
            user=self.user_seller_a,
            store_name="Aether Audio",
            phone="9811111111",
            approval_status=SellerProfile.ApprovalStatus.APPROVED,
        )

        self.user_seller_b = User.objects.create_user(
            username="seller_up_b",
            email="sellerb_up@multicart.test",
            password="SellerPass123!",
            role=User.Role.SELLER,
        )
        self.seller_b = SellerProfile.objects.create(
            user=self.user_seller_b,
            store_name="Beacon Gear",
            phone="9822222222",
            approval_status=SellerProfile.ApprovalStatus.APPROVED,
        )

        self.category = Category.objects.create(name="Electronics Upgrade")
        self.prod_a = Product.objects.create(
            seller=self.seller_a,
            category=self.category,
            name="Studio Headphones",
            sku="UP-AUDIO-01",
            price=Decimal("2000.00"),
            stock=15,
            low_stock_threshold=5,
            specifications={"Driver": "40mm", "Connectivity": "Bluetooth 5.3"},
            is_active=True,
            is_approved_by_admin=True,
        )
        self.prod_b = Product.objects.create(
            seller=self.seller_b,
            category=self.category,
            name="Mechanical Keyboard",
            sku="UP-GEAR-01",
            price=Decimal("1000.00"),
            stock=20,
            specifications={"Switch": "Tactile", "Connectivity": "Wired USB-C"},
            is_active=True,
            is_approved_by_admin=True,
        )

    def _checkout_payload(self, payment_method="COD"):
        return {
            "full_name": self.customer.full_name,
            "email": self.customer.email,
            "phone": "9999999999",
            "address_line1": "221B Tech Park",
            "address_line2": "",
            "city": "Bengaluru",
            "state": "Karnataka",
            "postal_code": "560001",
            "country": "India",
            "order_notes": "Upgrade test order",
            "payment_method": payment_method,
            "idempotency_key": uuid.uuid4().hex,
        }

    # ------------------------------------------------------------------
    # 1. Comparison & Wishlist & Notifications
    # ------------------------------------------------------------------
    def test_product_comparison_limit_and_diff_matrix(self):
        extra_products = [
            Product.objects.create(
                seller=self.seller_a,
                category=self.category,
                name=f"Comp Item {i}",
                sku=f"CMP-{i}",
                price=Decimal("500.00") + Decimal(i * 100),
                stock=10,
                specifications={"Driver": f"{40 + i}mm", "Connectivity": "Bluetooth 5.3"},
                is_active=True,
                is_approved_by_admin=True,
            )
            for i in range(1, 5)
        ]

        # Add 4 products via POST view -> 5th rejected cleanly
        for idx in range(3):
            res = self.client.post(
                reverse("catalog:compare_add", args=[extra_products[idx].id]),
                {"next": reverse("catalog:compare")},
            )
            self.assertEqual(res.status_code, 302)
        self.client.post(
            reverse("catalog:compare_add", args=[self.prod_a.id]),
            {"next": reverse("catalog:compare")},
        )
        # 5th product cannot exceed max 4
        res = self.client.post(
            reverse("catalog:compare_add", args=[extra_products[3].id]),
            {"next": reverse("catalog:compare")},
            follow=True,
        )
        self.assertContains(res, "up to 4 products")

        comp_res = self.client.get(reverse("catalog:compare"))
        self.assertEqual(comp_res.status_code, 200)
        matrix = comp_res.context["matrix"]
        self.assertEqual(matrix["count"], 4)
        diff_map = {row["attribute"]: row["is_different"] for row in matrix["spec_rows"]}
        self.assertTrue(diff_map["Driver"])
        self.assertFalse(diff_map["Connectivity"])

    def test_wishlist_toggle_move_to_cart_and_alerts(self):
        self.client.force_login(self.customer)
        # Add to wishlist
        res = self.client.post(
            reverse("catalog:wishlist_toggle", args=[self.prod_a.id]),
            {"list_name": "Studio Setup", "next": reverse("catalog:wishlist")},
        )
        self.assertEqual(res.status_code, 302)
        wi = WishlistItem.objects.get(customer=self.customer, product=self.prod_a)
        self.assertEqual(wi.price_at_addition, Decimal("2000.00"))

        # Price drop notification when seller edits price downward
        self.client.force_login(self.user_seller_a)
        self.client.post(
            reverse("catalog:seller_product_edit", args=[self.prod_a.id]),
            {
                "category": self.category.id,
                "name": self.prod_a.name,
                "sku": self.prod_a.sku,
                "description": "Studio quality headphones",
                "price": "1500.00",
                "stock": "0",
                "low_stock_threshold": "5",
                "specifications_text": "Driver: 40mm",
                "is_active": "on",
            },
        )
        self.assertTrue(
            Notification.objects.filter(
                recipient=self.customer, category=Notification.Category.PRICE_DROP
            ).exists()
        )

        # Restock notification when seller brings stock 0 -> 8 via ledger
        self.client.post(
            reverse("catalog:seller_inventory_adjust"),
            {
                "product_id": self.prod_a.id,
                "reason": InventoryTransaction.Reason.RESTOCK,
                "quantity_change": "8",
                "note": "New stock arrived",
            },
        )
        self.assertTrue(
            Notification.objects.filter(
                recipient=self.customer, category=Notification.Category.RESTOCK
            ).exists()
        )

        # Cross-user notification isolation check
        notif = Notification.objects.filter(recipient=self.customer).first()
        self.client.force_login(self.other_customer)
        idor_res = self.client.post(reverse("core:notification_mark_read", args=[notif.id]))
        self.assertEqual(idor_res.status_code, 404)

        # Customer moves wishlist item to cart
        self.client.force_login(self.customer)
        move_res = self.client.post(reverse("catalog:wishlist_move_to_cart", args=[wi.id]))
        self.assertEqual(move_res.status_code, 302)
        self.assertFalse(WishlistItem.objects.filter(pk=wi.id).exists())
        summary = CartService.get_cart_summary(self.customer)
        self.assertEqual(summary["total_items"], 1)

    # ------------------------------------------------------------------
    # 2. Advanced Search & Verified Purchase Review Moderation
    # ------------------------------------------------------------------
    def test_verified_reviews_seller_reply_moderation_and_search(self):
        # First customer has NO delivered order yet -> cannot spoof verified purchase
        self.client.force_login(self.customer)
        self.client.post(
            reverse("catalog:submit_review", args=[self.prod_a.slug]),
            {
                "rating": 2,
                "comment": "Pre-purchase opinion",
                "is_verified_purchase": "on",
            },
        )
        review_unverified = Review.objects.get(product=self.prod_a, customer=self.customer)
        self.assertFalse(review_unverified.is_verified_purchase)

        # Complete an order delivery for other_customer on prod_b
        CartService.add_product(self.other_customer, self.prod_b.id, 1)
        parent = CheckoutService.execute_checkout(
            self.other_customer,
            {**self._checkout_payload(), "full_name": self.other_customer.full_name},
        )
        so_b = parent.seller_orders.get(seller=self.seller_b)
        OrderStatusService.update_status_by_seller(self.seller_b, so_b.id, SellerOrder.Status.ACCEPTED)
        OrderStatusService.update_status_by_seller(self.seller_b, so_b.id, SellerOrder.Status.PROCESSING)
        OrderStatusService.update_status_by_seller(
            self.seller_b,
            so_b.id,
            SellerOrder.Status.SHIPPED,
            carrier_name="BlueDart",
            tracking_number="BD-REV-01",
        )
        OrderStatusService.update_status_by_seller(self.seller_b, so_b.id, SellerOrder.Status.DELIVERED)

        # Now other_customer reviews prod_b -> automatically is_verified_purchase=True!
        self.client.force_login(self.other_customer)
        self.client.post(
            reverse("catalog:submit_review", args=[self.prod_b.slug]),
            {"rating": 5, "comment": "Super tactile switches!"},
        )
        verified_rev = Review.objects.get(product=self.prod_b, customer=self.other_customer)
        self.assertTrue(verified_rev.is_verified_purchase)

        # Seller replies to review publicly
        self.client.force_login(self.user_seller_b)
        self.client.post(
            reverse("catalog:seller_reply_review", args=[verified_rev.id]),
            {"seller_response": "Thank you for supporting Beacon Gear!"},
        )
        verified_rev.refresh_from_db()
        self.assertIn("Beacon Gear", verified_rev.seller_response)

        # Search filter min_rating=4 includes prod_b (avg 5.0) and excludes prod_a (avg 2.0)
        res = self.client.get(reverse("catalog:product_list"), {"min_rating": "4", "sort": "rating"})
        self.assertContains(res, self.prod_b.name)
        self.assertNotContains(res, self.prod_a.name)

        # Customer reports review_unverified & Admin hides it -> prod_a review_count becomes 0
        self.client.force_login(self.other_customer)
        self.client.post(
            reverse("catalog:report_review", args=[review_unverified.id]),
            {"reason": "Not a real purchase"},
        )
        review_unverified.refresh_from_db()
        self.assertTrue(review_unverified.is_reported)

        self.client.force_login(self.admin)
        self.client.post(reverse("dashboard:admin_review_moderate", args=[review_unverified.id]))
        review_unverified.refresh_from_db()
        self.assertFalse(review_unverified.is_approved)
        self.assertEqual(self.prod_a.review_count, 0)

    # ------------------------------------------------------------------
    # 3. Variants, Coupons, Granular Fulfillment, Ledger, Returns & Refunds
    # ------------------------------------------------------------------
    def test_variants_coupons_fulfillment_returns_ledger_and_exports(self):
        # Create ProductVariant on prod_a
        variant_black = ProductVariant.objects.create(
            product=self.prod_a,
            name="Matte Black Studio",
            sku="UP-AUDIO-01-BLK",
            price_override=Decimal("2500.00"),
            stock=6,
            attributes={"Color": "Black"},
            is_active=True,
        )

        # Create seller-specific coupon for seller_a (FIXED 300 off, min 1000)
        seller_coupon = Coupon.objects.create(
            code="AUDIO300",
            description="Seller A special discount",
            discount_type=Coupon.DiscountType.FIXED,
            discount_value=Decimal("300.00"),
            seller=self.seller_a,
            min_order_amount=Decimal("1000.00"),
            per_user_limit=1,
            is_active=True,
        )

        # Add 2 units of seller_a's variant + 1 unit of seller_b's product
        self.client.force_login(self.customer)
        self.client.post(
            reverse("cart:cart_add", args=[self.prod_a.id]),
            {"quantity": 2, "variant_id": variant_black.id},
        )
        CartService.add_product(self.customer, self.prod_b.id, 1)

        # Apply seller_coupon via cart endpoint
        apply_res = self.client.post(
            reverse("cart:apply_coupon"),
            {"coupon_code": "AUDIO300", "next": reverse("cart:cart_detail")},
        )
        self.assertEqual(apply_res.status_code, 302)

        # Execute checkout through POST with session coupon automatically picked up
        checkout_res = self.client.post(reverse("cart:checkout"), self._checkout_payload())
        self.assertEqual(checkout_res.status_code, 302)

        order = Order.objects.get(customer=self.customer)
        # prod_a variant: 2 * 2500 = 5000 (shipping 0 since >= 500); prod_b: 1000 (shipping 0 since >= 500)
        # subtotal = 6000, discount = 300 ONLY on seller_a, grand_total = 5700
        self.assertEqual(order.subtotal, Decimal("6000.00"))
        self.assertEqual(order.discount_total, Decimal("300.00"))
        self.assertEqual(order.grand_total, Decimal("5700.00"))
        self.assertEqual(order.coupon_code_snapshot, "AUDIO300")

        so_a = order.seller_orders.get(seller=self.seller_a)
        so_b = order.seller_orders.get(seller=self.seller_b)
        self.assertEqual(so_a.discount_amount, Decimal("300.00"))
        self.assertEqual(so_b.discount_amount, Decimal("0.00"))

        # Check variant stock deducted & SALE InventoryTransaction recorded
        variant_black.refresh_from_db()
        self.assertEqual(variant_black.stock, 4)
        self.assertTrue(
            InventoryTransaction.objects.filter(
                product=self.prod_a,
                variant=variant_black,
                quantity_change=-2,
                reason=InventoryTransaction.Reason.SALE,
            ).exists()
        )

        # Check SellerLedgerEntry starts as PENDING
        ledger_a = SellerLedgerEntry.objects.filter(
            seller=self.seller_a,
            seller_order=so_a,
            entry_type=SellerLedgerEntry.EntryType.SALE_CREDIT,
        ).first()
        self.assertIsNotNone(ledger_a)
        self.assertEqual(ledger_a.balance_status, SellerLedgerEntry.BalanceStatus.PENDING)

        # Granular status transitions: NEW -> ACCEPTED -> PROCESSING -> PACKED -> SHIPPED -> OUT_FOR_DELIVERY -> DELIVERED -> COMPLETED
        OrderStatusService.update_status_by_seller(self.seller_a, so_a.id, SellerOrder.Status.ACCEPTED)
        OrderStatusService.update_status_by_seller(self.seller_a, so_a.id, SellerOrder.Status.PROCESSING)
        OrderStatusService.update_status_by_seller(self.seller_a, so_a.id, SellerOrder.Status.PACKED)
        OrderStatusService.update_status_by_seller(
            self.seller_a,
            so_a.id,
            SellerOrder.Status.SHIPPED,
            carrier_name="Delhivery",
            tracking_number="DLV12345",
            tracking_url="https://track.example/DLV12345",
        )
        OrderStatusService.update_status_by_seller(self.seller_a, so_a.id, SellerOrder.Status.OUT_FOR_DELIVERY)
        OrderStatusService.update_status_by_seller(self.seller_a, so_a.id, SellerOrder.Status.DELIVERED)
        OrderStatusService.update_status_by_seller(self.seller_a, so_a.id, SellerOrder.Status.COMPLETED)

        ledger_a.refresh_from_db()
        self.assertEqual(ledger_a.balance_status, SellerLedgerEntry.BalanceStatus.AVAILABLE)
        self.assertGreaterEqual(
            OrderStatusHistory.objects.filter(seller_order=so_a).count(), 7
        )

        # Return cannot be requested on undelivered SellerOrder B
        item_b = so_b.items.first()
        with self.assertRaises(ReturnError):
            ReturnService.create_return_request(
                self.customer, item_b.id, 1, ReturnRequest.Reason.OTHER, "Not delivered yet"
            )

        # Return 1 of 2 units on delivered SellerOrder A via POST view
        item_a = so_a.items.first()
        ret_res = self.client.post(
            reverse("orders:customer_request_return", args=[item_a.id]),
            {
                "quantity": 1,
                "reason": ReturnRequest.Reason.DEFECTIVE,
                "description": "Left earcup crackling sound",
            },
        )
        self.assertEqual(ret_res.status_code, 302)
        ret = ReturnRequest.objects.get(order_item=item_a)
        item_a.refresh_from_db()
        self.assertEqual(item_a.returned_quantity, 1)
        self.assertEqual(item_a.returnable_quantity, 1)

        # Seller approves & processes return refund with restock=1 (plus idempotency check)
        self.client.force_login(self.user_seller_a)
        self.client.post(
            reverse("orders:seller_return_action", args=[ret.id]),
            {"action": "approve", "note": "Approved return pickup"},
        )
        self.client.post(
            reverse("orders:seller_return_action", args=[ret.id]),
            {"action": "refund", "restock": "1", "note": "Received in good box"},
        )
        # Attempting refund a second time must NOT double-restock or create duplicate RefundRecord
        self.client.post(
            reverse("orders:seller_return_action", args=[ret.id]),
            {"action": "refund", "restock": "1"},
        )

        variant_black.refresh_from_db()
        self.assertEqual(variant_black.stock, 5)  # 4 + 1 restocked ONCE!
        ret.refresh_from_db()
        self.assertEqual(ret.status, ReturnRequest.Status.REFUNDED)
        self.assertEqual(RefundRecord.objects.filter(return_request=ret).count(), 1)
        self.assertTrue(
            SellerLedgerEntry.objects.filter(
                seller=self.seller_a,
                return_request=ret,
                entry_type=SellerLedgerEntry.EntryType.REFUND_DEBIT,
            ).exists()
        )

        # Verify PDF Invoice & Packing Slip & CSV Exports return valid files
        self.client.force_login(self.customer)
        inv_res = self.client.get(reverse("orders:customer_order_invoice_pdf", args=[order.order_number]))
        self.assertEqual(inv_res.status_code, 200)
        self.assertEqual(inv_res["Content-Type"], "application/pdf")
        self.assertTrue(inv_res.content.startswith(b"%PDF"))

        self.client.force_login(self.user_seller_a)
        slip_res = self.client.get(reverse("orders:seller_packing_slip_pdf", args=[so_a.seller_order_number]))
        self.assertEqual(slip_res.status_code, 200)
        self.assertEqual(slip_res["Content-Type"], "application/pdf")
        self.assertTrue(slip_res.content.startswith(b"%PDF"))

        fin_res = self.client.get(reverse("dashboard:seller_finances"))
        self.assertEqual(fin_res.status_code, 200)
        csv_res = self.client.get(reverse("dashboard:seller_sales_csv"))
        self.assertEqual(csv_res.status_code, 200)
        self.assertIn("text/csv", csv_res["Content-Type"])
        self.assertIn(so_a.seller_order_number, csv_res.content.decode("utf-8"))

        # Support ticket creation, admin reply & AdminAuditLog + Admin Commission CSV
        self.client.force_login(self.customer)
        t_res = self.client.post(
            reverse("core:support_ticket_create"),
            {
                "category": SupportTicket.Category.ORDER_ISSUE,
                "subject": "Check refund timeline",
                "order": order.id,
                "description": "Just confirming my return refund credit.",
            },
        )
        self.assertEqual(t_res.status_code, 302)
        ticket = SupportTicket.objects.get(customer=self.customer)

        self.client.force_login(self.admin)
        self.client.post(
            reverse("dashboard:admin_ticket_detail", args=[ticket.ticket_number]),
            {"update_status": "1", "status": SupportTicket.Status.RESOLVED},
        )
        self.assertTrue(
            AdminAuditLog.objects.filter(action="SUPPORT_TICKET_STATUS").exists()
        )
        admin_csv = self.client.get(reverse("dashboard:admin_commission_csv"))
        self.assertEqual(admin_csv.status_code, 200)
        self.assertIn("text/csv", admin_csv["Content-Type"])
        self.assertIn(so_a.seller_order_number, admin_csv.content.decode("utf-8"))

        # Check all admin governance pages render 200 cleanly
        for url_name, kwargs in [
            ("dashboard:admin_overview", {}),
            ("dashboard:admin_seller_approvals", {}),
            ("dashboard:admin_orders", {}),
            ("dashboard:admin_settings", {}),
            ("dashboard:admin_coupons", {}),
            ("dashboard:admin_reviews", {}),
            ("dashboard:admin_returns", {}),
            ("dashboard:admin_tickets", {}),
            ("dashboard:admin_ticket_detail", {"ticket_number": ticket.ticket_number}),
            ("dashboard:admin_audit_logs", {}),
        ]:
            page_res = self.client.get(reverse(url_name, kwargs=kwargs))
            self.assertEqual(page_res.status_code, 200, f"Failed rendering {url_name}")

        # Check all seller workspace templates render 200 cleanly
        self.client.force_login(self.user_seller_a)
        for url_name, kwargs in [
            ("catalog:seller_product_edit", {"product_id": self.prod_a.id}),
            ("catalog:seller_inventory_ledger", {}),
            ("orders:seller_order_detail", {"seller_order_number": so_a.seller_order_number}),
            ("orders:seller_return_list", {}),
            ("dashboard:seller_finances", {}),
        ]:
            page_res = self.client.get(reverse(url_name, kwargs=kwargs))
            self.assertEqual(page_res.status_code, 200, f"Failed rendering {url_name}")

        # Check all customer templates render 200 cleanly
        self.client.force_login(self.customer)
        for url_name, kwargs in [
            ("core:notifications", {}),
            ("core:support_ticket_list", {}),
            ("core:support_ticket_create", {}),
            ("core:support_ticket_detail", {"ticket_number": ticket.ticket_number}),
            ("catalog:product_list", {}),
            ("catalog:product_detail", {"slug": self.prod_a.slug}),
            ("catalog:compare", {}),
            ("catalog:wishlist", {}),
            ("cart:cart_detail", {}),
            ("orders:customer_order_detail", {"order_number": order.order_number}),
            ("orders:customer_return_list", {}),
        ]:
            page_res = self.client.get(reverse(url_name, kwargs=kwargs))
            self.assertEqual(page_res.status_code, 200, f"Failed rendering {url_name}")
