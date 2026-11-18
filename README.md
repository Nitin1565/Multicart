# MultiCart — Multi-Vendor E-Commerce Marketplace

**MultiCart** is a complete, production-structured Multi-Vendor E-Commerce Marketplace built with **Django 5.2 LTS**, **SQLite (`db.sqlite3`)**, **Bootstrap 5**, and **Chart.js**.

It enables multiple independent sellers to register, undergo administrator verification, and manage their own product catalogs and fulfillment queues, while customers shop across all sellers in a **single mixed-vendor cart** and complete **one unified checkout** that automatically splits into separate seller-specific child orders.

---

## 1. Key Capabilities

### Multi-Vendor Order Splitting Engine (Core Feature)
When a customer purchases items from multiple independent sellers in a single cart:
- **Keyboard** — Seller A — `₹2,000.00`
- **Mouse** — Seller A — `₹500.00`
- **Headphones** — Seller B — `₹1,500.00`
- **Monitor** — Seller C — `₹8,000.00`

One unified checkout atomically generates:
- **1 Parent `Order`**: `₹12,000.00` (owned by the Customer, storing the immutable shipping address snapshot and overall payment/order state)
- **3 Child `SellerOrder` Records**:
  - **Seller A (`Apex Peripherals`)**: `₹2,500.00` (2 `OrderItem` rows; `₹250.00` commission; `₹2,250.00` net seller earnings)
  - **Seller B (`SonicWave Audio`)**: `₹1,500.00` (1 `OrderItem` row; `₹150.00` commission; `₹1,350.00` net seller earnings)
  - **Seller C (`VisionPro Displays`)**: `₹8,000.00` (1 `OrderItem` row; `₹800.00` commission; `₹7,200.00` net seller earnings)

### Professional Marketplace Capabilities
- **Customer Experience**: Side-by-side product comparison (`max 4`, spec diff matrix), named Wishlists with price-drop and restock alerts, advanced filtering (`min_rating`, rating & popularity sorting), server-verified purchase reviews with optional images/seller replies/reporting, platform & seller-scoped Coupons, in-app Notification Center, Support Tickets & Disputes thread, Partial/Item-Level Return Requests, and downloadable **PDF Invoices** (`reportlab`).
- **Seller Workspace**: Product Variants (`ProductVariant` with SKU/price/stock overrides), immutable `InventoryTransaction` stock ledger & low-stock alerts, 8-step fulfillment status workflow (`NEW -> ACCEPTED -> PROCESSING -> PACKED -> SHIPPED -> OUT_FOR_DELIVERY -> DELIVERED -> COMPLETED`), `OrderStatusHistory` timeline, downloadable **PDF Packing Slips**, Return Request approvals & single-restock refund processing, double-entry-style `SellerLedgerEntry` (`PENDING` vs `AVAILABLE` balances), date-filtered Finances & Analytics with Chart.js, and CSV sales export.
- **Administrator Governance Console**: Marketplace KPIs & refunds tracking, per-seller `commission_rate_override`, promotional Coupon management, Review moderation queue, Return dispute overrides, Support Ticket desk, configurable `tax_percent` & `return_window_days`, Commission CSV export, and immutable `AdminAuditLog` change tracking.

### Signature Differentiators (Group Buying & Circular Commerce)
- **Community Group Buying (`apps.groupbuy`)**: Sellers create time-boxed collective deals (`GroupBuyingCampaign`) with minimum/maximum participants, stock limits, and discounted `group_price`. Customers join (`COMMITTED`), leave before target lock (`LEFT`), share deal URLs, and only convert into confirmed `Order`/`SellerOrder`/`OrderItem` rows (`status=PAID`) once verified payment completes within the post-target `PAYMENT_PENDING` window. Unpaid/expired windows automatically close (`FAILED`/`EXPIRED`) and restock/refund any prior paid orders honestly.
- **Circular Commerce — Trade-In & Refurbished Catalog (`apps.circular`)**: Customers submit used devices (`TradeInRequest` + `TradeInImage`) for deterministic `ValuationEngine` estimates. Admin-authorized refurbishers (`SellerProfile.is_authorized_refurbisher`) accept assignments, record `TradeInInspection` evidence, and issue time-bound `TradeInOffer` proposals. Upon customer acceptance (`OFFER_ACCEPTED`), a `PENDING` ledger credit waits until physical handover completes (`COMPLETED`), releasing spendable credit in the append-only `MarketplaceCreditTransaction` ledger and allowing sellers to publish `REFURBISHED` / `USED` listings searchable via `condition` filters.

---

## 2. Technology Stack

| Layer | Technology | Purpose |
| :--- | :--- | :--- |
| **Backend Framework** | Python 3.12+ / Django 5.2 LTS | Server-rendered MVT, ORM, Auth, CSRF, Forms |
| **Database** | SQLite (`db.sqlite3`) | Local relational database with WAL mode & 20s busy timeout |
| **Frontend UI** | Django Templates + Bootstrap 5.3.3 + Vanilla JS | Premium Claymorphism UI across marketplace, seller, and admin consoles |
| **Analytics & Documents** | Chart.js 4.4.3 & ReportLab 5+ | Sales/commission charts, PDF Invoices, and Seller Packing Slips |
| **Image Handling** | Pillow | Server-side image upload validation & card assets |
| **Payments** | COD + Simulated Online + Razorpay (UPI ID, QR & Test Mode) | Multi-mode payment handling with NPCI `upi://pay` QR (`qrcode`) & HMAC-SHA256 verification |
| **Testing** | `pytest` + `pytest-django` | Automated milestone & upgrade integration tests |

---

## 3. Entity-Relationship (ER) Diagram

```mermaid
erDiagram
    User ||--o| SellerProfile : "owns (1:1)"
    User ||--o| Cart : "has active (1:1)"
    User ||--o{ Order : "places (1:N)"
    User ||--o{ WishlistItem : "saves (1:N)"
    User ||--o{ Notification : "receives (1:N)"
    User ||--o{ SupportTicket : "opens (1:N)"
    SellerProfile ||--o{ Product : "lists (1:N)"
    SellerProfile ||--o{ SellerOrder : "fulfills (1:N)"
    SellerProfile ||--o{ Coupon : "scopes (1:N)"
    SellerProfile ||--o{ SellerLedgerEntry : "earns/debits (1:N)"
    Category ||--o{ Product : "categorizes (1:N)"
    Product ||--o{ ProductVariant : "offers (1:N)"
    Product ||--o{ InventoryTransaction : "audits (1:N)"
    Product ||--o{ Review : "receives (1:N)"
    Order ||--o{ SellerOrder : "splits into (1:N)"
    Order ||--o{ Payment : "paid via (1:N)"
    SellerOrder ||--o{ OrderItem : "contains (1:N)"
    SellerOrder ||--o{ OrderStatusHistory : "logs (1:N)"
    SellerOrder ||--o{ ReturnRequest : "receives (1:N)"
    SellerOrder ||--o| Shipment : "shipped via (1:1)"
    ReturnRequest ||--o| RefundRecord : "settles via (1:1)"
    SellerProfile ||--o{ GroupBuyingCampaign : "runs (1:N)"
    Product ||--o{ GroupBuyingCampaign : "discounted in (1:N)"
    GroupBuyingCampaign ||--o{ GroupBuyingParticipation : "gathers (1:N)"
    GroupBuyingParticipation |o--o| Order : "confirms into"
    User ||--o{ TradeInRequest : "submits (1:N)"
    TradeInRequest ||--o| TradeInInspection : "verified via (1:1)"
    TradeInRequest ||--o| TradeInOffer : "priced via (1:1)"
    TradeInRequest ||--o{ MarketplaceCreditTransaction : "issues (1:N)"
    TradeInRequest |o--o| Product : "refurbished into"
```

### Signature Workflow Diagrams

#### Group Buying Campaign State Machine
```mermaid
flowchart LR
    DRAFT --> SCHEDULED --> ACTIVE
    DRAFT --> ACTIVE
    ACTIVE -->|"min_participants reached"| TARGET_REACHED --> PAYMENT_PENDING
    ACTIVE -->|"end_at reached below target"| EXPIRED
    PAYMENT_PENDING -->|"paid_count >= min_participants"| SUCCESSFUL
    PAYMENT_PENDING -->|"deadline expires below paid target"| FAILED
    DRAFT --> CANCELLED
    ACTIVE --> CANCELLED
    PAYMENT_PENDING --> CANCELLED
```

#### Circular Commerce Trade-In & Refurbishment Flow
```mermaid
flowchart LR
    SUBMITTED -->|"Authorized Refurbisher claims"| UNDER_INSPECTION
    UNDER_INSPECTION -->|"Inspection + Final Offer"| OFFER_MADE
    OFFER_MADE -->|"Accepted -> PENDING Ledger"| OFFER_ACCEPTED
    OFFER_MADE -->|"Declined / Timed Out"| OFFER_REJECTED["OFFER_REJECTED / OFFER_EXPIRED"]
    OFFER_ACCEPTED -->|"Handover Confirmed -> AVAILABLE Credit"| COMPLETED
    COMPLETED -->|"Optional Link"| REFURB["Certified Refurbished Product Listing"]
```

---

## 4. Database & Concurrency Architecture (SQLite + Future PostgreSQL Portability)

1. **Default SQLite Storage (`db.sqlite3`)**:
   - Configured in `config/settings.py` using `django.db.backends.sqlite3` at `BASE_DIR / "db.sqlite3"`.
   - `apps/core/apps.py` automatically enables `PRAGMA journal_mode=WAL;`, `PRAGMA foreign_keys=ON;`, and `PRAGMA busy_timeout=20000;` on every connection.
2. **Inventory Validation & Concurrency Safety**:
   - SQLite uses database-level write locks inside transactions rather than PostgreSQL's row-level `SELECT ... FOR UPDATE` locks.
   - To guarantee stock never becomes negative under concurrent requests on **both SQLite and PostgreSQL**, `CheckoutService.execute_checkout` runs inside `transaction.atomic()`, calls `Product.objects.select_for_update().order_by("id")`, **and** performs an atomic conditional SQL update:
     ```python
     updated_rows = Product.objects.filter(
         pk=product.pk,
         is_active=True,
         stock__gte=qty,
     ).update(stock=F("stock") - qty)
     if updated_rows != 1:
         raise CheckoutError(...)
     ```
   - If any item in a multi-seller cart fails validation or atomic stock deduction, `CheckoutError` rolls back the **entire** transaction so no partial parent or child orders ever remain.
3. **Duplicate Checkout Prevention (Idempotency)**:
   - Every checkout session generates a unique `idempotency_key` enforced by a `UniqueConstraint` on `Order.idempotency_key` and paired with frontend button locking (`data-prevent-double-submit`).
4. **Single-Restock Guarantee**:
   - `SellerOrder.is_restocked` ensures that cancelling or rejecting a child order restores its `OrderItem` quantities to `Product.stock` **at most once**.
5. **Modular PostgreSQL Migration Path**:
   - `config/settings.py` reads `DB_ENGINE` from `.env`. While `django.db.backends.sqlite3` is the default, switching `DB_ENGINE=django.db.backends.postgresql` and supplying `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, and `DB_PORT` migrates the project to PostgreSQL with zero code changes.

---

## 5. Setup & Installation Instructions (From Clean Environment)

### Step 1: Create and Activate Virtual Environment
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### Step 2: Install Dependencies
```powershell
pip install -r requirements.txt
```

### Step 3: Configure Environment Variables
```powershell
Copy-Item .env.example .env
```

### Step 4: Run Database Migrations
```powershell
python manage.py migrate
```

### Step 5: Seed Demonstration Data
```powershell
python manage.py seed_multicart
```

### Step 6: Run Development Server
```powershell
python manage.py runserver
```
Open `http://127.0.0.1:8000/` in your browser.

---

## 6. Seeded Demonstration Accounts

| Role | Username | Email | Password | Notes |
| :--- | :--- | :--- | :--- | :--- |
| **Platform Admin** | `admin` | `admin@multicart.demo` | `AdminPass123!` | Full access to `/dashboard/admin/` & `/django-admin/` |
| **Seller A (Approved)** | `seller_a` | `sellera@multicart.demo` | `SellerPass123!` | **Seller A — Apex Peripherals** (Keyboard ₹2,000, Mouse ₹500, etc.) |
| **Seller B (Approved)** | `seller_b` | `sellerb@multicart.demo` | `SellerPass123!` | **Seller B — SonicWave Audio** (Headphones ₹1,500, Mic, Soundbar, etc.) |
| **Seller C (Approved)** | `seller_c` | `sellerc@multicart.demo` | `SellerPass123!` | **Seller C — VisionPro Displays** (4K Monitor ₹8,000, Ultrawide, etc.) |
| **Pending Seller** | `seller_pending` | `pending@multicart.demo` | `SellerPass123!` | **Nova Smart Home (Pending)** — awaits Admin approval |
| **Customer 1** | `customer_demo` | `customer@multicart.demo` | `CustomerPass123!` | Has 1 completed ₹12,000 split order + pre-loaded 3-seller cart |
| **Customer 2** | `customer_two` | `customer2@multicart.demo` | `CustomerPass123!` | Has a pre-loaded ₹12,000 3-seller cart ready for live checkout |

---

## 7. 5-Minute Project Demonstration Walkthrough (Viva Script)

1. **Admin Seller Governance (`/dashboard/admin/`)**:
   - Sign in as `admin` / `AdminPass123!`.
   - Show the Custom Admin Dashboard with Marketplace GMV, Platform Commission Earned, Net Seller Payouts, and Chart.js analytics.
   - Open **Seller Queue** (`/dashboard/admin/sellers/`) and approve `Nova Smart Home (Pending)`, or inspect the 3 approved sellers (`Seller A`, `Seller B`, `Seller C`).
2. **Mixed-Vendor Shopping Cart (`/cart/`)**:
   - Sign in as `customer_demo` / `CustomerPass123!`.
   - Open the **Cart** (`/cart/`), which is pre-loaded with:
     - `Mechanical Keyboard` (`₹2,000`) + `Wireless Mouse` (`₹500`) from **Seller A — Apex Peripherals** (Subtotal: `₹2,500`)
     - `Headphones` (`₹1,500`) from **Seller B — SonicWave Audio** (Subtotal: `₹1,500`)
     - `Monitor` (`₹8,000`) from **Seller C — VisionPro Displays** (Subtotal: `₹8,000`)
   - Point out that items are grouped visually by seller while retaining one combined **Parent Order Total of `₹12,000.00`**.
3. **Unified Checkout & Atomic Order Splitting (`/cart/checkout/`)**:
   - Click **Proceed to Unified Checkout**, choose **Cash on Delivery (COD)** or **Instant Online Payment (Demo)**, and click **Place Order (₹12,000.00)**.
   - On the **Order Confirmation** page, show the newly created **1 Parent Order** (`₹12,000.00`) and its **3 Child `SellerOrder` records** (`₹2,500.00`, `₹1,500.00`, `₹8,000.00`).
4. **Strict Seller Isolation & Fulfillment (`/dashboard/seller/`)**:
   - Sign in as `seller_a` / `SellerPass123!`.
   - Navigate to **Incoming Orders** (`/orders/seller/orders/`).
   - Show that Seller A sees **only Seller A's `₹2,500.00` child order** (and never sees Seller B's or Seller C's items).
   - Open the child order, transition status from `NEW` &rarr; `ACCEPTED` &rarr; `PROCESSING` &rarr; `SHIPPED` (entering a carrier and tracking number), and show the `10%` commission (`₹250.00`) and net payout (`₹2,250.00`).
5. **Customer Parent Order Tracking & Admin Verification**:
   - Log back in as `customer_demo` and open **My Orders** (`/orders/my-orders/`) to show the parent order status automatically updated to **`PARTIALLY_FULFILLED`** with Seller A's live tracking number.

---

## 8. Running the Automated Test Suite

Execute the full automated test suite (`tests/test_milestone*.py`, `tests/test_professional_upgrade.py`, `tests/test_signature_group_buying.py`, and `tests/test_signature_circular_commerce.py`) using `pytest`:

```powershell
.\.venv\Scripts\pytest.exe -v
```
Or via Django's test runner:
```powershell
.\.venv\Scripts\python.exe manage.py test tests
```

---

## 9. Signature Modules: Migration Summary, Known Limitations & Demo Guide

### Migration Summary (Signature Features)
- `core.0003_alter_notification_category` (`GROUP_BUY`, `TRADE_IN`, `CREDIT` notification categories)
- `groupbuy.0001_initial` (`GroupBuyingCampaign`, `GroupBuyingParticipation`, unique customer-per-campaign constraint & indexes)
- `accounts.0003_sellerprofile_is_authorized_refurbisher`
- `catalog.0003_product_condition_product_inspection_summary_and_more` (`condition`, `refurbished_grade`, `original_model`, `inspection_summary`, `warranty_months`, `is_return_eligible`)
- `circular.0001_initial` (`ValuationRule`, `TradeInRequest`, `TradeInImage`, `TradeInInspection`, `TradeInOffer`, `MarketplaceCreditTransaction`)

### Known Limitations
1. **SQLite Concurrency & Write Locking**: SQLite serializes writes at the database level rather than providing PostgreSQL row locks (`SELECT ... FOR UPDATE`). New signature services avoid `select_for_update()` and use `@transaction.atomic` combined with conditional SQL `UPDATE` guards (`stock__gte=qty`, conditional `.update(status=...) == 1`) so inventory cannot go negative and offers cannot be double-accepted.
2. **Lazy Timer Evaluation (No External Celery Beat Worker)**: Group buying start/end and payment-window expirations are evaluated idempotently on access/action via `GroupBuyService.evaluate_campaign_timers()` so no Redis/Celery daemon is required for local SQLite runs.
3. **Marketplace Credit MVP & Gateway Refunds**: Trade-in payouts operate via an append-only `MarketplaceCreditTransaction` ledger rather than external bank disbursement APIs. Razorpay refunds recorded during group-buy failures only mark `PROCESSED` if live Razorpay credentials return an API refund ID; otherwise `RefundRecord.status` honestly stays `PENDING` (`RAZORPAY_API`).

### Signature Features Demonstration Steps
1. **Group Buying (`/group-buy/`)**:
   - Approved Seller visits `/group-buy/seller/campaigns/create/`, creates a campaign on an active product (`group_price < reference_price`), and shares `/group-buy/campaigns/<slug>/`.
   - Two+ customers commit via **Join Collective Deal**; once `min_participants` is reached, campaign enters `PAYMENT_PENDING` and notifies invitees to check out via `/group-buy/participations/<id>/pay/`. Confirmed payments create standard Parent `Order` + Child `SellerOrder` + `OrderItem` (snapshotting `group_price`) and transition campaign to `SUCCESSFUL` once minimum paid count confirms.
2. **Circular Commerce (`/circular/`)**:
   - Admin authorizes an approved seller as a Refurbisher on `/dashboard/admin/sellers/` (**Authorize Refurbisher**).
   - Customer submits a used device at `/circular/trade-in/submit/` to receive a deterministic valuation range.
   - Authorized Refurbisher claims it under `/circular/seller/requests/`, submits inspection findings and a final offer, and once customer accepts, confirms physical handover to credit customer's immutable wallet (`/circular/wallet/`). Refurbisher can then list the acquired device as `Certified Refurbished` at `/circular/seller/refurbished/create/`, filterable under `?condition=REFURBISHED` on `/catalog/products/`.
