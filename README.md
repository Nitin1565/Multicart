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

Execute the automated test suite (`tests/test_milestone*.py` and `tests/test_professional_upgrade.py`) using `pytest`:

```powershell
.\.venv\Scripts\pytest.exe -v
```
Or via Django's test runner:
```powershell
.\.venv\Scripts\python.exe manage.py test tests
```
