# MultiCart — Multi-Vendor E-Commerce Marketplace

MultiCart is a production-grade Multi-Vendor E-Commerce Marketplace built with **Django 5.2 LTS**, **SQLite (`db.sqlite3`)**, and **Bootstrap 5**.

## Core Value Proposition
- **Multiple Independent Sellers**: Sellers register, undergo administrator approval, and manage their own storefront, product catalog, inventory, and fulfillment.
- **Unified Mixed-Vendor Cart**: Customers add products from multiple independent sellers into a single shopping cart.
- **Atomic Order Splitting Engine**: One customer checkout automatically creates **1 Parent `Order`** and **N Child `SellerOrder` records** (one per distinct seller) inside a single `transaction.atomic()` block with server-side price/stock validation and idempotency protection.

## Quick Setup
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
python manage.py migrate
python manage.py runserver
```
