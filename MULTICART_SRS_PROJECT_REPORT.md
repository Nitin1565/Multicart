# MultiCart — Multi-Vendor E-Commerce Marketplace

## Software Requirements Specification

**Course Code:** INT253  
**Course Name:** Web Development in Python Using Django  
**Student Names:** Nitin Kumar (Roll No: 36), Mohit Yadav (Roll No: 6), Rahul Ahmed (Roll No: 61)  
**Student Registration Numbers:** 12303802 (Nitin Kumar), 12303822 (Mohit Yadav), 12319556 (Rahul Ahmed)  

**Prepared for**  
**Continuous Assessment 3**  
**Spring 2025**  

---

## Table of Contents

- [Revision History](#revision-history)
- [1. Introduction](#1-introduction)
  - [1.1 Purpose](#11-purpose)
  - [1.2 Scope](#12-scope)
  - [1.3 Definitions, Acronyms, and Abbreviations](#13-definitions-acronyms-and-abbreviations)
  - [1.4 References](#14-references)
  - [1.5 Overview](#15-overview)
- [2. General Description](#2-general-description)
  - [2.1 Product Perspective](#21-product-perspective)
  - [2.2 Product Functions](#22-product-functions)
  - [2.3 User Characteristics](#23-user-characteristics)
  - [2.4 General Constraints](#24-general-constraints)
  - [2.5 Assumptions and Dependencies](#25-assumptions-and-dependencies)
- [3. Specific Requirements](#3-specific-requirements)
  - [3.1 External Interface Requirements](#31-external-interface-requirements)
    - [3.1.1 User Interfaces](#311-user-interfaces)
    - [3.1.2 Hardware Interfaces](#312-hardware-interfaces)
    - [3.1.3 Software Interfaces](#313-software-interfaces)
    - [3.1.4 Communications Interfaces](#314-communications-interfaces)
  - [3.2 Functional Requirements](#32-functional-requirements)
    - [3.2.1 Role-Based Authentication & Seller Onboarding](#321-role-based-authentication--seller-onboarding)
    - [3.2.2 Multi-Seller Product Catalog, Variants, Comparison & Wishlist](#322-multi-seller-product-catalog-variants-comparison--wishlist)
    - [3.2.3 Mixed-Vendor Shopping Cart & Coupon Engine](#323-mixed-vendor-shopping-cart--coupon-engine)
    - [3.2.4 Atomic Unified Checkout & Multi-Vendor Order Splitting](#324-atomic-unified-checkout--multi-vendor-order-splitting)
    - [3.2.5 Multi-Mode Payment Gateway (COD, Demo Online & Razorpay UPI ID / QR)](#325-multi-mode-payment-gateway-cod-demo-online--razorpay-upi-id--qr)
    - [3.2.6 Seller Fulfillment, Shipment Tracking, Returns & Financial Ledger](#326-seller-fulfillment-shipment-tracking-returns--financial-ledger)
    - [3.2.7 Community Group Buying Campaigns & Collective Orders](#327-community-group-buying-campaigns--collective-orders)
    - [3.2.8 Circular Commerce — Trade-In Valuation, Inspection, Credit Ledger & Refurbished Listings](#328-circular-commerce--trade-in-valuation-inspection-credit-ledger--refurbished-listings)
    - [3.2.9 Notification Center, Support Tickets & PDF/CSV Reporting](#329-notification-center-support-tickets--pdfcsv-reporting)
    - [3.2.10 Platform Administration, Governance & Immutable Audit Logging](#3210-platform-administration-governance--immutable-audit-logging)
  - [3.5 Non-Functional Requirements](#35-non-functional-requirements)
    - [3.5.1 Performance](#351-performance)
    - [3.5.2 Reliability](#352-reliability)
    - [3.5.3 Availability](#353-availability)
    - [3.5.4 Security](#354-security)
    - [3.5.5 Maintainability](#355-maintainability)
    - [3.5.6 Portability](#356-portability)
  - [3.7 Design Constraints](#37-design-constraints)
  - [3.9 Other Requirements](#39-other-requirements)
- [4. Analysis Models](#4-analysis-models)
  - [4.1 Data Flow Diagrams (DFD)](#41-data-flow-diagrams-dfd)
- [5. Github link](#5-github-link)
- [6. DEPLOYED LINK](#6-deployed-link)
- [7. CLIENT APPROVAL PROOF](#7-client-approval-proof)
- [8. CLIENT LOCATION PROOF](#8-client-location-proof)
- [9. TRANSACTION ID PROOF](#9-transaction-id-proof)
- [10. EMAIL ACKNOWLEDGEMENT](#10-email-acknowledgement)
- [11. GST No.](#11-gst-no)
- [A. Appendices](#a-appendices)
  - [A.1 Appendix 1 — Complete Django App & Data Model Architecture (10 Apps, 35 Models)](#a1-appendix-1--complete-django-app--data-model-architecture-10-apps-35-models)
  - [A.2 Appendix 2 — Automated Test Suite & Verification Matrix (47 Tests Across 10 Suites)](#a2-appendix-2--automated-test-suite--verification-matrix-47-tests-across-10-suites)

---

## Revision History

| Version | Date | Author(s) | Description of Changes |
| :--- | :--- | :--- | :--- |
| **1.0** | Spring 2025 | MultiCart Development Team | Initial SQLite-backed multi-vendor order-splitting specification, Razorpay UPI/QR integration, and Claymorphism UI baseline (36 baseline tests). |
| **1.5** | Nov 2026 | MultiCart Development Team | Professional Marketplace Upgrade: Product variants, comparison matrix, wishlists, verified reviews, coupons, returns/refunds, PDF invoices/packing slips, seller financial ledger, support tickets, and audit logs (`+4` integration tests). |
| **2.0** | Nov 2026 | MultiCart Development Team | Signature Differentiator Modules: **Community Group Buying** (`apps.groupbuy`, 9-state campaign lifecycle) and **Circular Commerce** (`apps.circular`, rule-based trade-in valuation, authorized refurbishers, immutable credit ledger, refurbished listings; `+7` tests, total `47` passing tests). |

---

## 1. Introduction

This Software Requirements Specification (SRS) defines the complete functional, external interface, non-functional, design, and analytical requirements for **MultiCart — Multi-Vendor E-Commerce Marketplace**, prepared in alignment with the IEEE Std 830-1998 structure for Software Requirements Specifications. It documents both the core multi-vendor marketplace foundation and its two signature differentiator modules: **Community Group Buying** and **Circular Commerce (Trade-In & Certified Refurbished Products)**.

### 1.1 Purpose

The purpose of this SRS is to establish an unambiguous, testable, and traceable specification of MultiCart's software behavior, data governance, payment processing, and concurrency guarantees.

The intended audiences of this document are:
1. **Academic Evaluators & Reviewers (Continuous Assessment 3)**: To assess architectural rigor, business-rule enforcement, security controls, and test traceability.
2. **Software Engineers & Maintainers**: To understand the 10-app Django MVT/Service architecture (`apps.core`, `apps.accounts`, `apps.catalog`, `apps.cart`, `apps.orders`, `apps.payments`, `apps.shipping`, `apps.dashboard`, `apps.groupbuy`, `apps.circular`).
3. **QA & Security Testers**: To verify all 47 automated test scenarios covering role isolation, atomic inventory deduction, payment signatures, refunds, and signature workflows.

### 1.2 Scope

1. **Software Product Identification**: **MultiCart** (`config` + `apps.*`), a server-rendered multi-vendor web marketplace backed by Django 5.2 LTS and local SQLite (`db.sqlite3`).
2. **In-Scope Capabilities (What MultiCart Does)**:
   - Supports three primary roles (`CUSTOMER`, `SELLER`, `ADMIN`) plus Admin-certified `Authorized Refurbisher` privileges for approved sellers.
   - Enables customers to add products (and configurable `ProductVariant` options) from multiple independent sellers into one unified cart (`Cart` / `CartItem`) and complete a single checkout (`Order`) that atomically splits fulfillment into isolated per-seller child orders (`SellerOrder`) with proportional platform commissions (`CommissionService`), coupons (`CouponService`), and shipping/tax calculations.
   - Provides multi-mode payment processing (`COD`, `DEMO_ONLINE`, and `RAZORPAY` test mode with NPCI `upi://pay` QR codes and HMAC-SHA256 verification).
   - Provides customer discovery tools: multi-facet search/sorting (price, category, seller, minimum rating, product condition `NEW`/`USED`/`REFURBISHED`), side-by-side product comparison (`max 4` items with spec difference highlighting), named wishlists with price-drop/restock alerts, verified purchase reviews, item-level return/refund requests, PDF tax invoices, notifications, and support tickets.
   - Provides Seller SaaS Workspaces: catalog & variant CRUD, immutable `InventoryTransaction` ledger & low-stock alerts, 8-stage `SellerOrder` fulfillment workflow, carrier tracking (`tracking_url`, `estimated_delivery_date`), PDF packing slips, double-entry `SellerLedgerEntry` balances (`PENDING` vs `AVAILABLE`), Chart.js analytics, and CSV exports.
   - Provides **Community Group Buying**: seller-launched time-bound collective deals where customers commit (`COMMITTED`), trigger `PAYMENT_PENDING` at target, complete verified online payments within a payment window, and convert into real `Order`/`SellerOrder` records at locked `group_price`.
   - Provides **Circular Commerce**: deterministic rule-based device trade-in valuations (`ValuationEngine`), authorized refurbisher inspection and time-bound credit offers, handover-gated release of append-only `MarketplaceCreditTransaction` balances, and warranty-backed `REFURBISHED` product listings.
3. **Out-of-Scope Boundaries (What MultiCart Will Not Do)**:
   - Will **not** include RAG pipelines, LLM chatbots, or AI-generated price valuations/recommendations.
   - Will **not** require PostgreSQL installation or external distributed task queues (Celery/Redis) for local operation; SQLite (`db.sqlite3`) is the mandatory default database.
   - Will **not** execute fake payment confirmations or external bank cash disbursements (trade-in payouts operate via the internal Marketplace Credit MVP ledger, and Razorpay refunds mark `PENDING` unless live gateway credentials process a real refund).

### 1.3 Definitions, Acronyms, and Abbreviations

| Term / Acronym | Definition |
| :--- | :--- |
| **SRS** | Software Requirements Specification |
| **MVT** | Model–View–Template architectural pattern used by Django |
| **ORM** | Object-Relational Mapping (Django ORM translating Python classes/queries to SQL) |
| **RBAC** | Role-Based Access Control (`CUSTOMER`, `SELLER`, `ADMIN`, `Authorized Refurbisher`) |
| **IDOR** | Insecure Direct Object Reference (mitigated via queryset ownership scoping returning HTTP `404`) |
| **GMV** | Gross Merchandise Value (total non-cancelled order subtotal volume) |
| **AOV** | Average Order Value (`gross_sales / valid_order_count`) |
| **COD** | Cash on Delivery |
| **UPI / VPA / UTR** | Unified Payments Interface / Virtual Payment Address (`user@bank`) / Unique Transaction Reference |
| **HMAC-SHA256** | Hash-based Message Authentication Code using SHA-256 for Razorpay signature verification |
| **WAL** | Write-Ahead Logging (`PRAGMA journal_mode=WAL`) enabled on SQLite connections |
| **SKU** | Stock Keeping Unit |
| **DFD** | Data Flow Diagram |
| **MVP** | Minimum Viable Product |

### 1.4 References

1. **IEEE Std 830-1998**: *IEEE Recommended Practice for Software Requirements Specifications*, IEEE Computer Society.
2. **Django 5.2 LTS Documentation**: Django Software Foundation, `https://docs.djangoproject.com/en/5.2/`.
3. **SQLite WAL & Transaction Documentation**: SQLite Consortium, `https://www.sqlite.org/wal.html`.
4. **Razorpay Payment Verification & UPI Standards**: Razorpay API Docs (`order.create`, HMAC-SHA256 signature verification) & NPCI `upi://pay` URI Specification.
5. **MultiCart Repository Documentation**: [README.md](README.md), [PROGRESS.md](PROGRESS.md), and [requirements.txt](requirements.txt) in project root `d:\Sem 7\MultiKart\`.

### 1.5 Overview

Section 2 presents the overall system perspective, high-level functions, user personas, platform constraints, and dependencies. Section 3 details external interfaces, structured functional requirements (with inputs, processing, outputs, and error handling), non-functional SLAs, and SQLite design constraints. Section 4 supplies Level 0, Level 1, and Level 2 Data Flow Diagrams traceable to Section 3 requirements. Sections 5–11 provide slots for repository, deployment, and client verification proofs, followed by Appendices A.1 and A.2 cataloging all 10 apps, 35 models, and 47 automated tests.

---

## 2. General Description

### 2.1 Product Perspective

MultiCart is a standalone, modular web marketplace application designed to solve a structural limitation of simple single-vendor e-commerce sites: handling **multi-seller shopping carts within one unified checkout** while enforcing **strict operational and financial separation between competing sellers**. Rather than duplicating checkout sessions per merchant, MultiCart creates a two-tier relational order hierarchy (**1 Parent `Order` &rarr; N Child `SellerOrder` records**), enabling independent tracking, partial cancellations, item-level returns, and seller-specific commission rates.

On top of this marketplace core, MultiCart integrates two signature modules that differentiate it from conventional multi-vendor stores:
1. **Community Group Buying (`apps.groupbuy`)**, allowing store owners to drive bulk demand at discounted collective prices while strictly distinguishing unpaid commitments from verified paid orders.
2. **Circular Commerce (`apps.circular`)**, closing the product lifecycle loop by allowing customers to trade in used electronics for verified inspection, earn immutable Marketplace Credit, and purchase graded refurbished products.

### 2.2 Product Functions

MultiCart organizes its functions across 10 cooperating Django apps:
- **User Identity & Seller Governance (`apps.accounts`)**: Custom email-unique user accounts, customer default shipping profiles, seller store onboarding (`PENDING`, `APPROVED`, `REJECTED`, `SUSPENDED`), per-seller commission overrides, and Authorized Refurbisher certification.
- **Catalog, Discovery & Inventory (`apps.catalog`)**: Multi-level categories, active/approved products with `NEW`/`USED`/`REFURBISHED` condition metadata, configurable `ProductVariant` options, side-by-side comparison (`ComparisonService`), named wishlists (`WishlistService`), verified purchase reviews with images/seller replies/reporting, and immutable `InventoryTransaction` audit logs.
- **Mixed-Vendor Cart (`apps.cart`)**: Persistent user cart grouped visually by seller, stock/variant validation, and server-side coupon evaluation (`CouponService`).
- **Order Splitting, Returns & Invoicing (`apps.orders`, `apps.shipping`)**: Atomic checkout splitting across sellers, 8-state child order progression, `OrderStatusHistory` timelines, `Shipment` carrier URLs/ETAs, partial item-level `ReturnRequest` workflows, single-restock guards, and ReportLab PDF invoices & packing slips.
- **Payments & Seller Financial Ledger (`apps.payments`)**: `COD`, `DEMO_ONLINE`, and `RAZORPAY` (UPI ID / NPCI QR / HMAC signature), `RefundRecord` audit trail, and double-entry `SellerLedgerEntry` (`PENDING` vs `AVAILABLE`).
- **Dashboards & Platform Operations (`apps.dashboard`, `apps.core`)**: Role-specific analytics powered by Chart.js, sales/commission CSV exports, user-scoped `Notification` center, `SupportTicket` dispute threads, configurable `PlatformSetting` (`commission_percent`, `tax_percent`, `return_window_days`), and read-only `AdminAuditLog`.
- **Signature Modules (`apps.groupbuy`, `apps.circular`)**: Collective group-buy campaigns, rule-based device trade-in valuation (`ValuationEngine`), refurbisher inspection/offers, handover-gated `MarketplaceCreditTransaction` wallet, and refurbished listings.

### 2.3 User Characteristics

| User Role | Technical Skill | Capabilities & Access Boundaries |
| :--- | :--- | :--- |
| **Guest / Public Shopper** | Basic web literacy | Browse marketplace, filter by category/seller/rating/condition (`NEW`/`USED`/`REFURBISHED`), view seller storefronts, inspect live Group Deals & Circular landing catalog, manage session-based 4-item Product Comparison. |
| **Registered Customer (`CUSTOMER`)** | Basic web literacy | Manage profile/shipping address, manage Wishlists, add mixed-seller cart items/variants, apply coupons, checkout once, pay via COD/Demo/Razorpay UPI/QR, download PDF invoices, submit verified reviews, request item returns, join/leave/pay Group Deals, submit Trade-Ins, manage Credit Wallet, open Support Tickets. |
| **Store Owner / Seller (`SELLER`)** | Moderate retail & dashboard literacy | Approved sellers access Seller Hub (`/dashboard/seller/`) with strict data isolation: manage catalog, variants, & stock ledger; process only their own `SellerOrder` queue & shipments; approve/refund store returns; download PDF packing slips; view Chart.js finances & CSV export; create and manage Group Buying campaigns. Pending/Suspended sellers are restricted to onboarding status view. |
| **Authorized Refurbisher (`SELLER` + `is_authorized_refurbisher=True`)** | Technical inspection & grading proficiency | Approved sellers explicitly granted refurbisher status by Admin can claim open `TradeInRequest` submissions, record physical inspection findings/evidence, submit time-bound offers, confirm physical handover to unlock customer credit, and publish `REFURBISHED`/`USED` catalog listings. |
| **Platform Administrator (`ADMIN` / Superuser)** | Administrative & governance proficiency | Full access to `/dashboard/admin/` and `/django-admin/`: approve/reject/suspend sellers, assign commission overrides, toggle refurbisher authorization, moderate products & reported reviews, create coupons, resolve return disputes & support tickets, monitor group deals & credit ledger, export commission CSVs, and inspect immutable `AdminAuditLog` records. |

### 2.4 General Constraints

1. **Database Engine Constraint**: Must run locally on **SQLite (`db.sqlite3`)** using Django's built-in `sqlite3` backend without requiring PostgreSQL installation, while keeping configuration modular for future PostgreSQL portability.
2. **Concurrency Limitation**: SQLite uses database-level write locking rather than PostgreSQL row-level `SELECT ... FOR UPDATE`. Atomic stock and state safety must therefore rely on `@transaction.atomic` combined with conditional SQL `UPDATE` filters.
3. **Frontend Stack Constraint**: Server-rendered **Django Templates + Bootstrap 5.3.3 + Vanilla JavaScript + Chart.js 4.4.3** using the centralized Claymorphism CSS design system (`static/css/multicart.css`). No React/Vue/Angular/Node build pipelines are permitted.
4. **No AI/LLM APIs**: No RAG, AI shopping assistants, chatbots, or AI-generated valuations; trade-in estimation must use deterministic configurable rules.
5. **Financial Honesty**: Never falsify payment gateway captures or bank/gateway refunds; group-buy commitments and uncollected trade-ins must remain distinct from settled orders and spendable credit.

### 2.5 Assumptions and Dependencies

- **Runtime Environment**: Python 3.12+ (verified on Python 3.14.6) inside `.venv` on Windows/Linux with dependencies from `requirements.txt` (`Django>=5.2,<5.3`, `python-dotenv`, `Pillow`, `qrcode`, `razorpay`, `reportlab`, `pytest`, `pytest-django`).
- **Browser Capabilities**: Users operate modern browsers supporting HTML5 validation, CSS Grid/Flexbox, Bootstrap 5 JS bundles, and JavaScript (for Chart.js analytics, variant selectors, and Razorpay modal flows). Server-side validation still enforces all rules if JS is bypassed.
- **External Gateway Credentials**: Razorpay Test Mode works offline with built-in test signature/UPI QR fallbacks; live gateway order creation and automated gateway refunds depend on valid `RAZORPAY_KEY_ID` and `RAZORPAY_KEY_SECRET` environment variables in `.env`.
- **Lazy Campaign Timers**: Because no Redis/Celery background worker is assumed, campaign start, expiry, and payment-window deadlines evaluate idempotently on access/action via `GroupBuyService.evaluate_campaign_timers()`.

---

## 3. Specific Requirements

### 3.1 External Interface Requirements

#### 3.1.1 User Interfaces
- Delivered across **71 HTML Django templates** styled with the **MultiCart Claymorphism Design System** ([static/css/multicart.css](static/css/multicart.css)): alabaster canvas (`#F5F4F0`), pure elevated card surfaces (`#FAFAF7`, `16px–24px` border radius, layered soft shadows), deep navy headers (`#24324A` / `#19263B`), pastel status badges (`.badge-status-*`), and inset inputs.
- Persistent responsive top navigation bar ([navbar.html](templates/includes/navbar.html)) with keyword search, Marketplace, Group Deals, Trade-In, Compare badge, Wishlist badge, Notification bell, Cart badge, and Role-based account menu.
- Dedicated SaaS workspace grids (`.mc-workspace-grid`) with sticky sidebars for Sellers ([seller_sidebar.html](templates/includes/seller_sidebar.html)) and Administrators ([admin_sidebar.html](templates/includes/admin_sidebar.html)).

#### 3.1.2 Hardware Interfaces
- Standard consumer x86/ARM server or workstation capable of running Python 3.12+ and local disk storage for `db.sqlite3` and uploaded product/review/trade-in media (`media/`).
- Client desktop or mobile devices with standard display (320px+ viewport) and optional camera/UPI app for scanning generated UPI QR codes.

#### 3.1.3 Software Interfaces
- **SQLite 3 Engine (`db.sqlite3`)**: Connected via `django.db.backends.sqlite3` with `timeout: 20` and connection signal pragmas (`PRAGMA journal_mode=WAL;`, `PRAGMA foreign_keys=ON;`, `PRAGMA busy_timeout=20000;`) in `apps/core/apps.py`.
- **ReportLab (`reportlab>=4.0`)**: Programmatic A4 PDF generation (`apps/orders/invoices.py`) returning `application/pdf` responses.
- **Pillow (`>=11.0`) & `qrcode` (`>=8.0`)**: Image upload format/dimension/size validation (`apps/core/validators.py`) and dynamic base64 PNG QR generation for UPI payments.
- **Razorpay Python SDK (`>=1.4.2`)**: Optional test/live order creation and payment refund API calls (`apps/payments/services.py`).
- **Chart.js 4.4.3**: Client-side canvas rendering for Seller daily/monthly revenue and Admin GMV/commission/status charts.

#### 3.1.4 Communications Interfaces
- Standard **HTTP/HTTPS** with Django CSRF middleware (`{% csrf_token %}` on all state-mutating `POST` requests) and session cookie authentication.
- **NPCI UPI Intent Protocol**: Generates compliant `upi://pay?pa=<VPA>&pn=<Merchant>&am=<GrandTotal>&cu=INR&tn=<OrderRef>&tr=<TxnRef>` URIs encoded in QR codes (`PaymentService.generate_upi_qr_data_uri`).
- **HMAC-SHA256 Verification**: Server-side constant-time `hmac.compare_digest` verification of `razorpay_order_id|razorpay_payment_id` signatures (`PaymentService.verify_razorpay_payment`).

---

### 3.2 Functional Requirements

#### 3.2.1 Role-Based Authentication & Seller Onboarding
- **3.2.1.1 Introduction**: Manages registration, sign-in, shipping profile persistence, and seller store verification (`apps.accounts`).
- **3.2.1.2 Inputs**: Customer registration form (`username`, `email`, `password`, name); Seller registration form (`store_name`, `phone`, `business_address`, `gst_number`, `description`); login credentials.
- **3.2.1.3 Processing**: Creates `User` (`role=CUSTOMER` or `SELLER`) and `SellerProfile` (`approval_status=PENDING`). Enforces RBAC decorators (`@customer_required`, `@seller_required`, `@approved_seller_required`, `@authorized_refurbisher_required`, `@admin_required`).
- **3.2.1.4 Outputs**: Authenticated user session; redirect to customer/seller/admin dashboard or onboarding status page (`/accounts/seller/onboarding/`).
- **3.2.1.5 Error Handling**: Duplicate email/username or mismatched passwords return inline form errors; unapproved/suspended sellers accessing seller tools are redirected with warning messages; unauthorized roles receive HTTP `403 Forbidden`.

#### 3.2.2 Multi-Seller Product Catalog, Variants, Comparison & Wishlist
- **3.2.2.1 Introduction**: Enables browsing, multi-criteria filtering, comparison, wishlist alerts, and product/variant management (`apps.catalog`).
- **3.2.2.2 Inputs**: Filter query params (`q`, `category`, `seller`, `min_price`, `max_price`, `min_rating`, `in_stock`, `condition`, `sort`, `page`); comparison product IDs (max 4); wishlist toggles & list names; review form (`rating`, `comment`, optional `image`); seller product & `ProductVariant` forms.
- **3.2.2.3 Processing**: Annotates public active/approved products from approved sellers (`avg_rating_val`, `sales_count`), preserves filter query strings across pagination (`base_querystring`), builds spec diff matrices (`ComparisonService`), evaluates verified purchase eligibility (`OrderItem` under `DELIVERED`/`COMPLETED` sub-orders), triggers `PRICE_DROP` / `RESTOCK` notifications on catalog updates, and logs stock movements in `InventoryTransaction`.
- **3.2.2.4 Outputs**: Rendered marketplace grids, product detail pages, side-by-side comparison tables (`/catalog/compare/`), wishlist cards (`/catalog/wishlist/`), and seller inventory ledger (`/catalog/seller/inventory/`).
- **3.2.2.5 Error Handling**: Adding a 5th item to compare raises `ComparisonError` with a user warning; invalid/oversized images fail validator checks; negative manual stock adjustments that drop below `0` raise `InventoryError`; other sellers' products return HTTP `404`.

#### 3.2.3 Mixed-Vendor Shopping Cart & Coupon Engine
- **3.2.3.1 Introduction**: Allows shoppers to combine products and variants across multiple sellers into one persistent cart with promo discount calculation (`apps.cart`, `apps.orders`).
- **3.2.3.2 Inputs**: `product_id`, optional `variant_id`, `quantity`, and optional `coupon_code` stored in session (`applied_coupon_code`).
- **3.2.3.3 Processing**: Groups `CartItem` rows by `product.seller`, validates stock availability on both `Product` and `ProductVariant`, computes per-seller subtotals, applies `CouponService` rules (active status, expiry dates, `first_order_only`, `min_order_amount`, `max_discount_amount`, global `usage_limit`, `per_user_limit`, and seller-scoped item filtering), shipping fees, and marketplace tax (`PlatformSetting.tax_percent`).
- **3.2.3.4 Outputs**: Grouped cart UI showing Seller Shipment 1..N previews, itemized discounts, shipping, tax, and combined grand total (`/cart/`).
- **3.2.3.5 Error Handling**: Quantity exceeding stock or deactivated items display per-line inventory error banners and disable the checkout CTA; invalid or ineligible coupons raise `CouponError`, clear invalid session codes, and show actionable error text.

#### 3.2.4 Atomic Unified Checkout & Multi-Vendor Order Splitting
- **3.2.4.1 Introduction**: Converts a mixed-seller cart into 1 Parent `Order` and $N$ independent Child `SellerOrder` records inside one atomic transaction (`CheckoutService.execute_checkout`).
- **3.2.4.2 Inputs**: Validated shipping address snapshot (`full_name`, `email`, `phone`, `address_line1..2`, `city`, `state`, `postal_code`, `country`, `order_notes`), `payment_method`, and hidden `idempotency_key`.
- **3.2.4.3 Processing**: Inside `@transaction.atomic`, checks idempotency (`Order.idempotency_key`), re-validates all items & coupon limits from DB, generates `Order`, creates one `SellerOrder` per seller with snapshotted `effective_commission_rate`, logs `OrderStatusHistory` (`NEW`) and `SellerLedgerEntry(SALE_CREDIT, PENDING)`, performs atomic conditional SQL stock deductions (`stock__gte=qty`), snapshots `OrderItem` names/SKUs/variant names/prices, creates `Shipment`, clears cart, and sends notifications.
- **3.2.4.4 Outputs**: Persistent Parent `Order` (`MC-...`), Child `SellerOrder`s (`...-S1`, `...-S2`, ...), order confirmation page (`/orders/confirmation/<order_number>/`), and customer/seller dashboards.
- **3.2.4.5 Error Handling**: Any stock conflict (`updated_rows != 1`) or validation failure raises `CheckoutError`, rolling back the **entire** transaction so no partial parent/child orders or partial stock deductions persist; duplicate POST with matching `idempotency_key` returns the existing `Order` safely without double charging or double stock deduction.

#### 3.2.5 Multi-Mode Payment Gateway (COD, Demo Online & Razorpay UPI ID / QR)
- **3.2.5.1 Introduction**: Processes checkout payments via `COD`, `DEMO_ONLINE`, and `RAZORPAY` (`apps.payments`).
- **3.2.5.2 Inputs**: Selected payment method at checkout; on Razorpay page (`/payments/razorpay/<order_number>/`): UPI VPA (`name@bank`), UPI QR scan UTR reference, Razorpay modal callback (`razorpay_order_id`, `razorpay_payment_id`, `razorpay_signature`), or failure simulation action.
- **3.2.5.3 Processing**: `PaymentService.create_payment_for_order` creates idempotent `Payment` records (`PAY-...`). `generate_upi_qr_data_uri` constructs NPCI QR PNG data URIs for exact server-side `order.grand_total`. `verify_razorpay_payment` computes HMAC-SHA256 digests using constant-time `hmac.compare_digest` before updating `Payment.status = SUCCESS` and `Order.payment_status = SUCCESS`.
- **3.2.5.4 Outputs**: Payment receipt confirmation, order payment status badge, and admin Payment Audit Log entry.
- **3.2.5.5 Error Handling**: Invalid UPI regex format, missing signature fields, order ID mismatches, or invalid HMAC digests raise `PaymentVerificationError`, mark payment `FAILED` without confirming payment, and keep retry flows open; duplicate verification returns idempotently.

#### 3.2.6 Seller Fulfillment, Shipment Tracking, Returns & Financial Ledger
- **3.2.6.1 Introduction**: Manages isolated per-seller order processing, customer cancellations, carrier tracking, partial returns, and ledger settlement (`apps.orders`, `apps.shipping`, `apps.payments`).
- **3.2.6.2 Inputs**: Seller status transition (`ACCEPTED`, `PROCESSING`, `PACKED`, `SHIPPED`, `OUT_FOR_DELIVERY`, `DELIVERED`, `COMPLETED`, `CANCELLED`, `REJECTED`), shipment tracking fields (`carrier_name`, `tracking_number`, `tracking_url`, `estimated_delivery_date`), customer cancellation reason, or customer `ReturnRequest` (`quantity`, `reason`, `description`, optional `image`).
- **3.2.6.3 Processing**: Validates legal transitions (`OrderStatusService.ALLOWED_SELLER_TRANSITIONS`), requires `tracking_number` for `SHIPPED`, records immutable `OrderStatusHistory`, settles `SellerLedgerEntry` from `PENDING` to `AVAILABLE` upon `DELIVERED`/`COMPLETED`, recalculates parent `Order.order_status` (`PLACED`, `PARTIALLY_FULFILLED`, `COMPLETED`, `CANCELLED`), enforces single restock via `SellerOrder.is_restocked`, and processes item returns (`ReturnService`) within `return_window_days` creating `RefundRecord`, optional single restock (`ReturnRequest.is_restocked`), and `REFUND_DEBIT` ledger entries.
- **3.2.6.4 Outputs**: Updated sub-order & shipment tracking timelines, immutable seller ledger balances, and customer refund statuses.
- **3.2.6.5 Error Handling**: Invalid status transitions raise `OrderStatusError`; customer returns on undelivered items or quantities exceeding `returnable_quantity` raise `ReturnError`; cross-seller or cross-customer access returns HTTP `404`.

#### 3.2.7 Community Group Buying Campaigns & Collective Orders
- **3.2.7.1 Introduction**: Enables sellers to offer discounted bulk pricing when a community participant threshold is met (`apps.groupbuy`).
- **3.2.7.2 Inputs**: Seller campaign form (`product`, `title`, `reference_price`, `group_price`, `min_participants`, `max_participants`, `campaign_stock_limit`, `start_at`, `end_at`, `payment_window_hours`, `description`, `terms_and_conditions`); customer join quantity (`>= 1`); payment checkout shipping & online payment selection (`DEMO_ONLINE` or `RAZORPAY`).
- **3.2.7.3 Processing**:
  1. Validates seller ownership, active/approved product status, `group_price < reference_price <= product.price`, `min_participants <= max_participants <= campaign_stock_limit <= product.stock`.
  2. Tracks commitments separately (`COMMITTED`) from confirmed orders (`PAID`). Customers may withdraw (`LEFT`) only while campaign is `ACTIVE`.
  3. Reached target transitions `ACTIVE -> TARGET_REACHED -> PAYMENT_PENDING`, opens `payment_deadline_at`, sets participations to `PAYMENT_INVITED`, and notifies customers.
  4. Verified payment (`DEMO_ONLINE` or HMAC-verified `RAZORPAY`) atomically decrements `Product.stock`, creates standard `Order` + `SellerOrder` + `OrderItem` at locked `committed_unit_price`, and marks participation `PAID`. Campaign transitions to `SUCCESSFUL` only once `paid_participants_count >= min_participants`.
  5. Expired/failed/cancelled campaigns clean up unpaid slots (`EXPIRED`/`PAYMENT_EXPIRED`/`CANCELLED`), restock paid orders once, post `REFUND_DEBIT` entries, and create honest `RefundRecord` entries.
- **3.2.7.4 Outputs**: Live progress bars, shareable campaign URL (`/group-buy/campaigns/<slug>/`), participant history (`/group-buy/my-campaigns/`), seller participant monitor, and admin campaign monitor.
- **3.2.7.5 Error Handling**: Duplicate active participation (`UniqueConstraint`), exceeding `max_participants` or `campaign_stock_limit`, seller self-joining, expired payment invitations, or leaving after `TARGET_REACHED` raise `GroupBuyError`; unauthorized access returns HTTP `403` or `404`.

#### 3.2.8 Circular Commerce — Trade-In Valuation, Inspection, Credit Ledger & Refurbished Listings
- **3.2.8.1 Introduction**: Supports device trade-ins, deterministic valuation, refurbisher inspection/offers, handover-gated marketplace credit, and refurbished product reselling (`apps.circular`, `apps.catalog`).
- **3.2.8.2 Inputs**: Customer trade-in form (`category`, `brand`, `model_name`, `age_months`, `base_reference_value`, `declared_condition`, `condition_description`, `declared_defects`, up to 2 photos); refurbisher inspection & offer form (`verified_condition`, `functional_check_passed`, `findings`, `evidence_image`, `offer_amount`, `adjustment_explanation`, `validity_days`); customer offer decision (`accept`/`reject`) or dispute reason; refurbisher product listing form.
- **3.2.8.3 Processing**: `ValuationEngine` computes non-binding `estimated_min_value..estimated_max_value` from category `ValuationRule` multipliers, age depreciation, and defect count. Only `is_authorized_refurbisher` sellers claim requests, inspect, and submit `TradeInOffer`. Customer offer acceptance inserts an immutable `PENDING` `MarketplaceCreditTransaction` (non-spendable). Handover confirmation (`confirm_handover_and_acquire`) transitions request to `COMPLETED` and appends an `AVAILABLE` `MarketplaceCreditTransaction`. `CreditService.spend_credit` and `reverse_credit_spend` record negative spends and positive reversals cleanly. Authorized refurbishers can publish `REFURBISHED`/`USED` products linked to completed acquisitions.
- **3.2.8.4 Outputs**: Trade-in status tracker (`/circular/trade-in/<request_number>/`), immutable Credit Wallet (`/circular/wallet/`), Refurbished Catalog (`/circular/refurbished/`), Marketplace `condition` filter, and Admin circular governance consoles.
- **3.2.8.5 Error Handling**: Non-authorized sellers receive HTTP `403`; expired offers persist `OFFER_EXPIRED` in a committed block before raising `CircularError`; duplicate acceptance fails conditional `UPDATE`; spending credit before handover or exceeding `available_balance` raises `CircularError`.

#### 3.2.9 Notification Center, Support Tickets & PDF/CSV Reporting
- **3.2.9.1 Introduction**: Provides real-time user event alerts, support/dispute messaging, and downloadable financial/fulfillment documents (`apps.core`, `apps.orders`, `apps.dashboard`).
- **3.2.9.2 Inputs**: Notification read/read-all POSTs; `SupportTicketForm` (`category`, `subject`, optional `order`/`seller_order`, `description`, optional `attachment`) and `TicketMessageForm`; PDF/CSV GET requests with optional date filters (`start_date`, `end_date`).
- **3.2.9.3 Processing**: Routes notifications strictly to owning recipients; validates ticket attachments (`JPG`/`JPEG`/`PNG`/`WEBP`/`PDF <= 5 MB`); renders PDFs via ReportLab (`build_customer_invoice_pdf`, `build_seller_packing_slip_pdf`); streams UTF-8 CSV sales & commission reports; aggregates seller Chart.js daily/monthly revenue series.
- **3.2.9.4 Outputs**: Notification feed (`/notifications/`), threaded support desk (`/support/tickets/`), `application/pdf` attachments, `text/csv` downloads, and Seller Finances workspace (`/dashboard/seller/finances/`).
- **3.2.9.5 Error Handling**: Cross-user notification/ticket/invoice/packing-slip requests return HTTP `404`; invalid file types or files > 5 MB fail form validation cleanly.

#### 3.2.10 Platform Administration, Governance & Immutable Audit Logging
- **3.2.10.1 Introduction**: Centralizes marketplace governance, risk controls, financial configuration, and immutable audit tracking (`apps.dashboard`, `apps.core`).
- **3.2.10.2 Inputs**: Seller approval/rejection/suspension actions, refurbisher authorization toggle, per-seller `commission_rate_override`, product/review moderation toggles, coupon creation, `PlatformSetting` form (`commission_percent`, `tax_percent`, `return_window_days`, shipping rules), dispute resolution decisions.
- **3.2.10.3 Processing**: Enforces `@admin_required`, updates target governance models, notifies affected customers/sellers, and records before/after JSON deltas inside `AdminAuditLog` via `AuditService.log`.
- **3.2.10.4 Outputs**: Admin analytics console (`/dashboard/admin/`), seller governance table, coupon/review/return/ticket/circular queues, and read-only Audit Log viewer (`/dashboard/admin/audit-logs/`).
- **3.2.10.5 Error Handling**: Out-of-range commission/tax/shipping values raise `ValueError` with flash error feedback; `AdminAuditLogAdmin` disables manual add/change/delete permissions in Django Admin; non-admin access raises HTTP `403`.

---

### 3.5 Non-Functional Requirements

#### 3.5.1 Performance
- Public catalog browsing, search filtering, and product detail views shall render within **< 500 ms** on local SQLite datasets using `select_related` / `prefetch_related` query optimization and indexed database columns (`slug`, `sku`, `status`, `condition`, `is_active`).
- SQLite `PRAGMA busy_timeout=20000` and WAL mode reduce write-lock contention for concurrent dashboard reads during active checkouts.

#### 3.5.2 Reliability
- Multi-seller checkouts, inventory updates, group-buy conversions, and return restocks execute inside `transaction.atomic()` so zero partial orders or negative stock states (`stock < 0`) can occur.
- `Order.idempotency_key`, `Payment.idempotency_key`, `GroupBuyingParticipation.idempotency_key`, and `MarketplaceCreditTransaction.idempotency_key` prevent duplicate financial mutations across retries.

#### 3.5.3 Availability
- Core marketplace discovery, checkout, timer evaluations (`GroupBuyService.evaluate_campaign_timers`), and PDF/CSV exports operate self-contained inside the Django process without dependency on external cron daemons, message brokers, or external AI endpoints.

#### 3.5.4 Security
- **Authentication & Authorization**: PBKDF2 password hashing (`AUTH_PASSWORD_VALIDATORS`), strict role decorators (`@admin_required`, `@approved_seller_required`, `@authorized_refurbisher_required`, `@customer_required`), and server-side ownership filters preventing IDOR across orders, returns, notifications, tickets, trade-ins, and group participations.
- **Input & Financial Tampering Prevention**: CSRF protection on all state-changing `POST` forms; unit prices, commissions, coupons, verified purchase flags, valuation ranges, and refunds are computed or verified strictly on the server—never trusted from client `POST` parameters.
- **File Upload Validation**: Extension, Pillow image integrity verification, and 5 MB max size checks on all user/seller image and ticket uploads (`apps/core/validators.py`).

#### 3.5.5 Maintainability
- Modular separation across 10 domain-focused Django apps (`apps.*`) keeping HTTP handling in `views.py`, business transactions in `services.py`, validation in `forms.py`, and persistence in `models.py`.
- Centralized theme variables (`--mc-*` custom properties in `static/css/multicart.css`) and reusable template partials (`templates/includes/`).

#### 3.5.6 Portability
- Developed cleanly on Python 3.12+ / Django 5.2 LTS and verified on Windows; uses `pathlib.Path` for OS-independent file paths and `.env` database configuration (`DB_ENGINE`) supporting seamless future migration from SQLite to PostgreSQL.

---

### 3.7 Design Constraints

1. **SQLite Concurrency Model**: Do not rely on `select_for_update()` alone for SQLite row locking; critical stock and state transitions must use guarded conditional SQL `UPDATE` checks (`filter(pk=..., stock__gte=qty).update(...) == 1`).
2. **Monetary Precision**: Every financial quantity (price, subtotal, commission, tax, discount, refund, credit balance) must use `DecimalField` (`ROUND_HALF_UP`), never floating-point arithmetic.
3. **Referential & Ledger Immutability**: Active commerce history uses `models.PROTECT` on `SellerProfile`/`Category`/`Product`/`Customer` links to orders and campaigns, snapshots product/price metadata onto `OrderItem`, and logs financial/stock movements in append-only tables (`InventoryTransaction`, `OrderStatusHistory`, `SellerLedgerEntry`, `MarketplaceCreditTransaction`, `RefundRecord`, `AdminAuditLog`).

---

### 3.9 Other Requirements

- **Database Hygiene**: The project retains user-created accounts without forcing seeded dummy customer/seller test accounts into `db.sqlite3` unless an operator explicitly invokes the optional `seed_multicart` management command.
- **Automated Regression Policy**: New features must pass alongside all milestone baseline tests with zero skipped assertions.

---

## 4. Analysis Models

### 4.1 Data Flow Diagrams (DFD)

#### 4.1.1 Level 0 — Context Diagram

```mermaid
flowchart LR
    Customer(("Customer"))
    Seller(("Seller / Authorized Refurbisher"))
    Admin(("Platform Admin"))
    Gateway(("Razorpay / UPI QR"))

    MC["MultiCart Marketplace System\n(Django 5.2 + SQLite db.sqlite3)"]

    Customer -->|"Browse, Cart, Coupons, Checkout,\nGroup Join, Trade-In Submit, Tickets"| MC
    MC -->|"Invoices (PDF), Order Tracking,\nNotifications, Credit Wallet"| Customer

    Seller -->|"Catalog, Variants, Stock, Tracking,\nGroup Deals, Inspections & Offers"| MC
    MC -->|"Child SellerOrders, Packing Slips,\nSales CSV, Ledger Analytics"| Seller

    Admin -->|"Seller/Refurbisher Approvals,\nOverrides, Moderation, Settings"| MC
    MC -->|"Platform KPIs, Commission CSV,\nDisputes & Audit Logs"| Admin

    MC <-->|"UPI URI / Order ID / HMAC Verify"| Gateway
```

*Text/Print Summary (Level 0)*: Customers, Sellers/Refurbishers, and Platform Administrators interact via HTTP/HTML/PDF/CSV interfaces with the central MultiCart system, which stores state in `db.sqlite3` and exchanges signed order/verification payloads with Razorpay/UPI channels.

---

#### 4.1.2 Level 1 — Core Multi-Vendor Checkout & Fulfillment DFD (Traceable to 3.2.2–3.2.6, 3.2.10)

```mermaid
flowchart TD
    C(("Customer")) -->|"1. Add Items / Apply Coupon"| P1["1.0 Cart & Coupon Validation\n(CartService / CouponService)"]
    P1 <--> D1[("D1: Cart, Product, Variant, Coupon")]
    C -->|"2. Unified Checkout + Idempotency Key"| P2["2.0 Atomic Order Splitting\n(CheckoutService)"]
    P2 <--> D2[("D2: Product Stock & InventoryTransaction")]
    P2 -->|"3. Create 1 Parent Order + N SellerOrders"| D3[("D3: Order, SellerOrder, OrderItem, Shipment")]
    P2 -->|"4. Record PENDING Earnings"| D4[("D4: SellerLedgerEntry")]
    P2 -->|"5. Initiate Payment"| P3["3.0 Payment & HMAC Verification\n(PaymentService)"]
    P3 <--> D5[("D5: Payment")]
    S(("Independent Seller")) -->|"6. View Isolated Sub-Orders & Ship"| P4["4.0 Seller Fulfillment & Returns\n(OrderStatusService / ReturnService)"]
    P4 <--> D3
    P4 -->|"7. Settle AVAILABLE Balance or REFUND_DEBIT"| D4
    P4 -->|"8. Create Refund & Restock Once"| D6[("D6: ReturnRequest & RefundRecord")]
    A(("Admin")) -->|"9. Governance & Overrides"| D7[("D7: PlatformSetting & AdminAuditLog")]
```

---

#### 4.1.3 Level 2 — Signature Modules DFD (Traceable to 3.2.7 & 3.2.8)

```mermaid
flowchart LR
    subgraph M1 ["Module 1: Community Group Buying (3.2.7)"]
        S1(("Seller")) -->|"Create Campaign"| GB1["Create & Validate\n(GroupBuyService)"]
        C1(("Customer")) -->|"Join / Leave"| GB2["Commit Participation\n(COMMITTED)"]
        GB2 -->|"min_participants met"| GB3["Open Payment Window\n(PAYMENT_PENDING)"]
        C1 -->|"Verified Pay"| GB4["Create Order + SellerOrder\n(PAID -> SUCCESSFUL)"]
        GB3 -->|"Deadline Missed / Cancelled"| GB5["Expire / Refund & Restock\n(FAILED / CANCELLED)"]
    end

    subgraph M2 ["Module 2: Circular Commerce (3.2.8)"]
        C2(("Customer")) -->|"Submit Device + Photos"| CC1["Rule-Based Estimate\n(ValuationEngine)"]
        S2(("Authorized Refurbisher")) -->|"Claim & Inspect"| CC2["Inspection + Time-Bound Offer\n(OFFER_MADE)"]
        C2 -->|"Accept Offer"| CC3["Log PENDING Credit\n(OFFER_ACCEPTED)"]
        S2 -->|"Confirm Handover"| CC4["Release AVAILABLE Credit\n(MarketplaceCreditTransaction)"]
        S2 -->|"List Acquired Device"| CC5["Publish REFURBISHED Product\n(Catalog + Condition Filter)"]
    end
```

---

## 5. Github link

> **GitHub Repository URL:** https://github.com/Nitin1565/Multicart  
> **Git Clone URL:** `https://github.com/Nitin1565/Multicart.git` (branch: `master`)

---

## 6. DEPLOYED LINK

> **Live Deployment URL:** `[Insert Cloud / Hosting Deployed Application URL Here, if applicable]`  
> *(Local execution URL: `http://127.0.0.1:8000/` via `python manage.py runserver`)*

---

## 7. CLIENT APPROVAL PROOF

> `[Attach / Paste Client Approval Letter, Signed Acceptance Screenshot, or Sponsor Confirmation Here]`

---

## 8. CLIENT LOCATION PROOF

> `[Attach / Paste Client Business Location Verification, Address Document, or Geotagged Proof Here]`

---

## 9. TRANSACTION ID PROOF

> `[Attach / Paste Verified Payment / Razorpay Test Transaction ID or Order Receipt Proof Screenshot Here]`

---

## 10. EMAIL ACKNOWLEDGEMENT

> `[Attach / Paste Official Email Acknowledgement Screenshot or Correspondence Confirmation Here]`

---

## 11. GST No.

> **GSTIN / Tax Registration Number:** `[Enter Client / Business GST Number Here, if applicable]`  
> *(Note: MultiCart already includes `SellerProfile.gst_number` field support in `apps/accounts/models.py` for seller storefronts.)*

---

## A. Appendices

### A.1 Appendix 1 — Complete Django App & Data Model Architecture (10 Apps, 35 Models)

| App (`apps.*`) | Database Models (Total: 35) | URL Prefix & Namespace | Primary Responsibilities |
| :--- | :--- | :--- | :--- |
| **`apps.core`** | `PlatformSetting`, `Notification`, `AdminAuditLog`, `SupportTicket`, `TicketMessage` | `/` (`core`) | Homepage, notification center, support tickets, singleton platform settings, immutable admin audit logs, RBAC decorators |
| **`apps.accounts`** | `User`, `SellerProfile` | `/accounts/` (`accounts`) | Custom user authentication, customer profile, seller onboarding (`is_authorized_refurbisher`, `commission_rate_override`) |
| **`apps.catalog`** | `Category`, `Product`, `ProductImage`, `ProductVariant`, `InventoryTransaction`, `WishlistItem`, `Review` | `/catalog/` (`catalog`) | Public marketplace, condition/rating/price filters, product comparison, wishlist alerts, variants, reviews, stock ledger |
| **`apps.cart`** | `Cart`, `CartItem` | `/cart/` (`cart`) | Seller-grouped mixed cart, variant quantities, coupon session management |
| **`apps.orders`** | `Coupon`, `Order`, `CouponUsage`, `SellerOrder`, `OrderItem`, `OrderStatusHistory`, `ReturnRequest` | `/orders/` (`orders`) | Atomic order splitting, fulfillment workflow, timelines, return requests, ReportLab PDF invoices & packing slips |
| **`apps.payments`** | `Payment`, `RefundRecord`, `SellerLedgerEntry` | `/payments/` (`payments`) | COD, Demo Online, Razorpay UPI ID / NPCI QR / HMAC verification, refund logs, seller double-entry ledger |
| **`apps.shipping`** | `Shipment` | `/shipping/` (`shipping`) | Per-seller carrier tracking numbers, tracking URLs, and estimated delivery dates |
| **`apps.dashboard`** | *(Uses cross-app aggregates; 0 models)* | `/dashboard/` (`dashboard`) | Customer, Seller, and Admin SaaS dashboards, Chart.js analytics, CSV exports, moderation & settings governance |
| **`apps.groupbuy`** | `GroupBuyingCampaign`, `GroupBuyingParticipation` | `/group-buy/` (`groupbuy`) | Collective group-buy deals, participant thresholds, payment invitations, and confirmed group order generation |
| **`apps.circular`** | `ValuationRule`, `TradeInRequest`, `TradeInImage`, `TradeInInspection`, `TradeInOffer`, `MarketplaceCreditTransaction` | `/circular/` (`circular`) | Rule-based trade-in estimates, authorized refurbisher inspections/offers, immutable credit wallet, refurbished listings |

**User Interface Coverage**: 71 Django HTML templates across `templates/` styled via `static/css/multicart.css` and `static/js/multicart.js`.

---

### A.2 Appendix 2 — Automated Test Suite & Verification Matrix (47 Tests Across 10 Suites)

Executed cleanly using `.\.venv\Scripts\pytest.exe -v` (`47 passed`, `0 failed`, `0 skipped`) alongside `manage.py check` (`0 issues`):

| Test Suite File | Passed Tests | Verified Scope & Requirements Traceability |
| :--- | :---: | :--- |
| `tests/test_milestone1_foundation.py` | 6 | Auth, RBAC permissions, seller approval workflow, homepage, SQLite setup |
| `tests/test_milestone2_catalog.py` | 7 | Categories, seller product isolation, search filters, storefronts, reviews |
| `tests/test_milestone3_cart.py` | 6 | Multi-seller cart grouping, quantity/stock enforcement, server-side subtotal integrity |
| `tests/test_milestone4_order_splitting.py` | 5 | Atomic 1-to-N order splitting, atomic rollback on stock conflicts, checkout idempotency |
| `tests/test_milestone5_order_management.py` | 5 | Cross-seller & cross-customer IDOR isolation, transitions, single-restock guarantee |
| `tests/test_milestone6_admin_payments.py` | 6 | Commissions, Razorpay UPI ID/QR, HMAC-SHA256 verification, admin analytics |
| `tests/test_milestone7_e2e_and_seed.py` | 1 | Full end-to-end ₹12,000 3-seller split demonstration flow |
| `tests/test_professional_upgrade.py` | 4 | Comparison limit/diff matrix, wishlist alerts, verified reviews, coupons, variants, returns, PDF/CSV, audit logs |
| `tests/test_signature_group_buying.py` | 4 | Group deal permissions, capacity, commitments vs paid separation, expiry/refunds, UI entry points |
| `tests/test_signature_circular_commerce.py` | 3 | Valuation rules, image checks, refurbisher auth, offer expiry, immutable credit wallet, refurbished condition filters |
| **Total Automated Suite** | **47** | **100% Passing** |
