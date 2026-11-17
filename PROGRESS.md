# MultiCart — Implementation Progress Log

## Milestone 0 — Workspace Audit (Completed)
- Audited workspace `d:\Sem 7\MultiKart`.
- Configured SQLite (`db.sqlite3`) as the primary database engine with WAL journal mode and 20s busy timeout, while preserving modular settings for future PostgreSQL migration.
- Designed custom `User` model (`apps.accounts.models.User`), `SellerProfile`, and full multi-vendor order splitting schema.

## Milestone 1 — Foundation (Completed)
- Initialized Git repository, `.venv`, `requirements.txt`, `.env.example`, `.gitignore`, and `pytest.ini`.
- Scaffolded Django 5.2 LTS project (`config`) and 8 modular apps (`core`, `accounts`, `catalog`, `cart`, `orders`, `payments`, `shipping`, `dashboard`).
- Implemented `PlatformSetting` singleton (`apps.core`), Custom `User` model with `CUSTOMER`, `SELLER`, `ADMIN` roles (`apps.accounts`), and `SellerProfile` with `PENDING`, `APPROVED`, `REJECTED`, `SUSPENDED` approval workflow.
- Implemented Role-Based Access Control decorators & mixins (`customer_required`, `seller_required`, `approved_seller_required`, `admin_required`).
- Built Customer Registration, Seller Registration/Onboarding, Login (by username or email), Logout, Profile/Address management, and Admin Seller Approval Queue.
- Verified initial migrations, `manage.py check`, and Milestone 1 automated test suite (`tests/test_milestone1_foundation.py`).

## Milestone 2 — Product Catalog (Completed)
- Implemented `Category`, `Product`, `ProductImage`, and `Review` models in `apps.catalog` with `models.PROTECT` on `seller` and `category`, database indexes, and `UniqueConstraint` on `(customer, product)` reviews.
- Implemented server-side image upload validation (`validate_product_image`) verifying file extension, size limit (5 MB), and Pillow image integrity.
- Built Seller Product CRUD (`/catalog/seller/products/`) with strict seller ownership isolation (`seller=request.user.seller_profile`), soft deactivation, gallery image upload, and inline stock updates.
- Built Public Marketplace listing (`/catalog/products/`), Search & Multi-Faceted Filtering, Category Detail, Seller Storefront (`/catalog/seller/<slug>/`), Product Detail (`/catalog/product/<slug>/`), and Verified Customer Reviews.

## Milestone 3 — Shopping Cart & Checkout Prep (Completed)
- Implemented `Cart` and `CartItem` models in `apps.cart` with `UniqueConstraint(fields=['cart', 'product'])`.
- Implemented `CartService` supporting adding products, updating quantities, removing items, validating live stock/active/seller approval status, grouping items by seller, and calculating `Decimal` seller subtotals and parent grand total.
- Built Seller-Grouped Shopping Cart UI (`/cart/`) and Unified Multi-Vendor Checkout Address & Review Page (`/cart/checkout/`) with server-generated idempotency keys.
- Verified Milestone 3 automated tests (`tests/test_milestone3_cart.py`).

## Milestone 4 — Multi-Vendor Order Splitting Engine (Completed)
- Implemented `Order`, `SellerOrder`, and `OrderItem` models in `apps.orders` with `UniqueConstraint(fields=['order', 'seller'])`, `PROTECT` foreign keys, and immutable shipping address and item price/name snapshots.
- Implemented `CommissionService` and `CheckoutService` executing inside `transaction.atomic()` with `select_for_update()` and atomic conditional `F('stock')` deduction (`Product.objects.filter(pk=..., stock__gte=qty).update(stock=F('stock') - qty)`).
- Implemented idempotency protection via `Order.idempotency_key` to prevent duplicate checkouts.
- Verified Milestone 4 automated tests (`tests/test_milestone4_order_splitting.py`), including the 3-seller split test (`₹12,000` -> `₹2,500` + `₹1,500` + `₹8,000`), insufficient stock rollback, snapshot preservation, and idempotency check.

## Milestone 5 — Order Management & Fulfillment (Completed)
- Implemented `Shipment` model in `apps.shipping` linked `1:1` to `SellerOrder`.
- Implemented `OrderStatusService` enforcing valid seller status transitions (`NEW -> ACCEPTED/REJECTED`, `ACCEPTED -> PROCESSING/CANCELLED`, `PROCESSING -> SHIPPED`, `SHIPPED -> DELIVERED`), customer cancellation (`NEW/ACCEPTED -> CANCELLED`), single-restock guarantee (`is_restocked=True`), and parent `Order.order_status` aggregation.
- Built Customer Order Confirmation, Order History, and Parent Order Detail pages (`/orders/<order_number>/`).
- Built Seller Incoming Order Queue (`/orders/seller/orders/`) and Seller Sub-Order Fulfillment Detail (`/orders/seller/orders/<seller_order_number>/`) with strict seller ownership isolation.
- Verified Milestone 5 automated tests (`tests/test_milestone5_order_management.py`).

## Milestone 6 — Administration, Commissions & Payments (Completed)
- Implemented `Payment` model in `apps.payments` and `PaymentService` supporting Cash on Delivery (`COD`), Instant Demo Online Payment (`DEMO_ONLINE`), and Razorpay Test Mode (`RAZORPAY`) with server-side HMAC-SHA256 signature verification and idempotency guards.
- Upgraded Custom Platform Admin Dashboard (`/dashboard/admin/`) with GMV, Commission Revenue, and Seller Net Payout KPIs, Chart.js analytics, Seller Approval Queue, Product Moderation, Category Management, Order/Payment Monitoring, and Commission Settings.
- Upgraded Seller Dashboard (`/dashboard/seller/`) with Chart.js Revenue/Commission/Net Earnings analytics and Order Status distribution charts.
- Verified Milestone 6 automated tests (`tests/test_milestone6_admin_payments.py`).

## Milestone 7 — Testing, Seed Data, Polish & Final Delivery (Completed)
- Created `seed_multicart` management command (`apps/core/management/commands/seed_multicart.py`) seeding Admin, 3 Approved Sellers (`Seller A`, `Seller B`, `Seller C`), 1 Pending Seller, 2 Customers, 5 Categories, 12 Products with Pillow-generated images, verified reviews, and the exact `₹12,000` 3-seller split demonstration order.
- Added End-to-End integration and seed verification tests (`tests/test_milestone7_e2e_and_seed.py`).
- Completed comprehensive `README.md` with ER diagram, SQLite concurrency documentation, setup guide, and 5-minute viva demonstration walkthrough.
- All 33 automated tests across all 7 milestones passing with 0 system check issues.
