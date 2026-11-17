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
