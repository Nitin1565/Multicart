"""
Milestone 5 — Order Management, Ownership Isolation, Status Transitions & Single-Restock Tests.
Verifies:
- Customer A cannot view or cancel Customer B's order
- Seller A sees ONLY Seller A's child order and cannot view or transition Seller B's child order
- Valid status transitions (NEW -> ACCEPTED -> PROCESSING -> SHIPPED -> DELIVERED)
- Invalid status transitions rejected
- Parent Order status aggregation (PLACED -> PARTIALLY_FULFILLED -> COMPLETED / CANCELLED)
- Single-restock guarantee (cancelling/restocking never double-increments Product.stock)
"""
from decimal import Decimal
from django.test import TestCase
from django.urls import reverse
from apps.accounts.models import SellerProfile, User
from apps.cart.services import CartService
from apps.catalog.models import Category, Product
from apps.orders.models import Order, SellerOrder
from apps.orders.services import CheckoutService, OrderStatusError, OrderStatusService
from apps.shipping.models import Shipment


class Milestone5OrderManagementTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name="Devices")

        self.user_seller_a = User.objects.create_user(
            username="seller_a_ord",
            email="sa_ord@multicart.test",
            password="SellerPass123!",
            role=User.Role.SELLER,
        )
        self.seller_a = SellerProfile.objects.create(
            user=self.user_seller_a,
            store_name="Alpha Peripherals",
            phone="9800000011",
            approval_status=SellerProfile.ApprovalStatus.APPROVED,
        )

        self.user_seller_b = User.objects.create_user(
            username="seller_b_ord",
            email="sb_ord@multicart.test",
            password="SellerPass123!",
            role=User.Role.SELLER,
        )
        self.seller_b = SellerProfile.objects.create(
            user=self.user_seller_b,
            store_name="Beta Displays",
            phone="9800000022",
            approval_status=SellerProfile.ApprovalStatus.APPROVED,
        )

        self.prod_a = Product.objects.create(
            seller=self.seller_a,
            category=self.category,
            name="Alpha Keyboard",
            description="Keyboard",
            price=Decimal("2000.00"),
            stock=10,
            is_active=True,
        )
        self.prod_b = Product.objects.create(
            seller=self.seller_b,
            category=self.category,
            name="Beta Monitor",
            description="Monitor",
            price=Decimal("8000.00"),
            stock=5,
            is_active=True,
        )

        self.customer_a = User.objects.create_user(
            username="customer_a_ord",
            email="custa@multicart.test",
            password="CustomerPass123!",
            role=User.Role.CUSTOMER,
        )
        self.customer_b = User.objects.create_user(
            username="customer_b_ord",
            email="custb@multicart.test",
            password="CustomerPass123!",
            role=User.Role.CUSTOMER,
        )

        self.address = {
            "full_name": "Customer A",
            "email": "custa@multicart.test",
            "phone": "9111111111",
            "address_line1": "100 Park Street",
            "address_line2": "",
            "city": "Kolkata",
            "state": "West Bengal",
            "postal_code": "700016",
            "country": "India",
        }

        CartService.add_product(self.customer_a, self.prod_a.id, quantity=2)
        CartService.add_product(self.customer_a, self.prod_b.id, quantity=1)
        self.order = CheckoutService.execute_checkout(
            customer=self.customer_a,
            address_data=self.address,
            payment_method=Order.PaymentMethod.COD,
            idempotency_key="m5-order-001",
        )
        self.so_a = SellerOrder.objects.get(order=self.order, seller=self.seller_a)
        self.so_b = SellerOrder.objects.get(order=self.order, seller=self.seller_b)

    def test_cross_customer_order_access_is_denied(self):
        self.client.force_login(self.customer_b)
        detail_resp = self.client.get(
            reverse("orders:customer_order_detail", args=[self.order.order_number])
        )
        self.assertEqual(detail_resp.status_code, 404)

        with self.assertRaises(OrderStatusError):
            OrderStatusService.cancel_seller_order_by_customer(
                customer=self.customer_b,
                seller_order_id=self.so_a.id,
            )

    def test_seller_isolation_seller_a_cannot_see_or_update_seller_b_order(self):
        self.client.force_login(self.user_seller_a)
        list_resp = self.client.get(reverse("orders:seller_order_list"))
        self.assertEqual(list_resp.status_code, 200)
        self.assertContains(list_resp, self.so_a.seller_order_number)
        self.assertNotContains(list_resp, self.so_b.seller_order_number)

        # Direct URL access to Seller B's sub-order returns 404
        detail_resp = self.client.get(
            reverse("orders:seller_order_detail", args=[self.so_b.seller_order_number])
        )
        self.assertEqual(detail_resp.status_code, 404)

        # Attempting service-level update on Seller B's order raises OrderStatusError
        with self.assertRaises(OrderStatusError):
            OrderStatusService.update_status_by_seller(
                seller_profile=self.seller_a,
                seller_order_id=self.so_b.id,
                new_status=SellerOrder.Status.ACCEPTED,
            )

    def test_valid_status_transitions_and_parent_status_aggregation(self):
        # Seller A transitions NEW -> ACCEPTED -> PROCESSING -> SHIPPED -> DELIVERED
        OrderStatusService.update_status_by_seller(
            self.seller_a, self.so_a.id, SellerOrder.Status.ACCEPTED
        )
        OrderStatusService.update_status_by_seller(
            self.seller_a, self.so_a.id, SellerOrder.Status.PROCESSING
        )
        OrderStatusService.update_status_by_seller(
            self.seller_a,
            self.so_a.id,
            SellerOrder.Status.SHIPPED,
            carrier_name="BlueDart",
            tracking_number="BD123456IN",
        )

        self.order.refresh_from_db()
        # Seller A is SHIPPED while Seller B is still NEW -> parent is PARTIALLY_FULFILLED
        self.assertEqual(self.order.order_status, Order.OrderStatus.PARTIALLY_FULFILLED)

        shipment_a = Shipment.objects.get(seller_order=self.so_a)
        self.assertEqual(shipment_a.carrier_name, "BlueDart")
        self.assertEqual(shipment_a.tracking_number, "BD123456IN")
        self.assertEqual(shipment_a.status, Shipment.Status.SHIPPED)
        self.assertIsNotNone(shipment_a.shipped_at)

        OrderStatusService.update_status_by_seller(
            self.seller_a, self.so_a.id, SellerOrder.Status.DELIVERED
        )
        self.order.refresh_from_db()
        self.assertEqual(self.order.order_status, Order.OrderStatus.PARTIALLY_FULFILLED)

        # Now Seller B completes fulfillment
        OrderStatusService.update_status_by_seller(
            self.seller_b, self.so_b.id, SellerOrder.Status.ACCEPTED
        )
        OrderStatusService.update_status_by_seller(
            self.seller_b, self.so_b.id, SellerOrder.Status.PROCESSING
        )
        OrderStatusService.update_status_by_seller(
            self.seller_b,
            self.so_b.id,
            SellerOrder.Status.SHIPPED,
            carrier_name="Delhivery",
            tracking_number="DLV98765IN",
        )
        OrderStatusService.update_status_by_seller(
            self.seller_b, self.so_b.id, SellerOrder.Status.DELIVERED
        )

        self.order.refresh_from_db()
        self.assertEqual(self.order.order_status, Order.OrderStatus.COMPLETED)
        self.assertEqual(self.order.payment_status, Order.PaymentStatus.SUCCESS)

    def test_invalid_status_transitions_rejected(self):
        # Cannot jump directly from NEW to DELIVERED
        with self.assertRaises(OrderStatusError):
            OrderStatusService.update_status_by_seller(
                self.seller_a, self.so_a.id, SellerOrder.Status.DELIVERED
            )

        # Cannot mark SHIPPED without a tracking number
        OrderStatusService.update_status_by_seller(
            self.seller_a, self.so_a.id, SellerOrder.Status.ACCEPTED
        )
        OrderStatusService.update_status_by_seller(
            self.seller_a, self.so_a.id, SellerOrder.Status.PROCESSING
        )
        with self.assertRaises(OrderStatusError):
            OrderStatusService.update_status_by_seller(
                self.seller_a, self.so_a.id, SellerOrder.Status.SHIPPED, tracking_number=""
            )

    def test_cancellation_restores_stock_once_and_never_double_increments(self):
        # Initial stock of prod_a was 10; checkout deducted 2 -> now 8
        self.prod_a.refresh_from_db()
        self.assertEqual(self.prod_a.stock, 8)

        # Customer cancels SellerOrder A while status is NEW
        OrderStatusService.cancel_seller_order_by_customer(
            customer=self.customer_a,
            seller_order_id=self.so_a.id,
            reason="Ordered wrong switch type",
        )

        self.prod_a.refresh_from_db()
        self.so_a.refresh_from_db()
        self.assertEqual(self.prod_a.stock, 10)
        self.assertTrue(self.so_a.is_restocked)
        self.assertEqual(self.so_a.status, SellerOrder.Status.CANCELLED)

        # Attempting to cancel again raises OrderStatusError and does NOT increment stock again
        with self.assertRaises(OrderStatusError):
            OrderStatusService.cancel_seller_order_by_customer(
                customer=self.customer_a,
                seller_order_id=self.so_a.id,
            )

        # Even calling internal _restore_stock_once directly is a no-op
        restocked_again = OrderStatusService._restore_stock_once(self.so_a)
        self.assertFalse(restocked_again)
        self.prod_a.refresh_from_db()
        self.assertEqual(self.prod_a.stock, 10)

        # If Seller B also rejects their sub-order, parent Order becomes CANCELLED
        OrderStatusService.update_status_by_seller(
            self.seller_b,
            self.so_b.id,
            SellerOrder.Status.REJECTED,
            reason="Out of packaging material",
        )
        self.order.refresh_from_db()
        self.prod_b.refresh_from_db()
        self.assertEqual(self.order.order_status, Order.OrderStatus.CANCELLED)
        self.assertEqual(self.prod_b.stock, 5)
