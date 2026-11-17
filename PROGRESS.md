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
