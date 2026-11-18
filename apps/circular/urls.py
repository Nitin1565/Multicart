"""URL routes for Circular Commerce (Trade-In, Refurbished Catalog & Credit Wallet)."""
from django.urls import path
from apps.circular import views

app_name = "circular"

urlpatterns = [
    # Public & Customer Circular Commerce
    path("", views.circular_landing_view, name="landing"),
    path("refurbished/", views.refurbished_catalog_view, name="refurbished_catalog"),
    path("trade-in/submit/", views.trade_in_create_view, name="trade_in_create"),
    path("trade-in/my-requests/", views.my_trade_ins_view, name="my_trade_ins"),
    path(
        "trade-in/<str:request_number>/",
        views.trade_in_detail_view,
        name="trade_in_detail",
    ),
    path(
        "trade-in/<str:request_number>/respond/",
        views.respond_offer_view,
        name="respond_offer",
    ),
    path(
        "trade-in/<str:request_number>/dispute/",
        views.raise_dispute_view,
        name="raise_dispute",
    ),
    path("wallet/", views.credit_wallet_view, name="credit_wallet"),
    # Authorized Refurbisher Seller Workspace
    path("seller/requests/", views.seller_trade_in_list_view, name="seller_trade_in_list"),
    path(
        "seller/requests/<int:trade_in_id>/claim/",
        views.seller_claim_trade_in_view,
        name="seller_claim_trade_in",
    ),
    path(
        "seller/requests/<str:request_number>/inspect/",
        views.seller_inspect_trade_in_view,
        name="seller_inspect_trade_in",
    ),
    path(
        "seller/requests/<str:request_number>/handover/",
        views.seller_confirm_handover_view,
        name="seller_confirm_handover",
    ),
    path(
        "seller/refurbished/create/",
        views.seller_create_refurbished_view,
        name="seller_create_refurbished",
    ),
    # Admin Circular Governance
    path("admin/requests/", views.admin_trade_in_list_view, name="admin_trade_in_list"),
    path(
        "admin/refurbishers/<int:seller_id>/toggle/",
        views.admin_toggle_refurbisher_view,
        name="admin_toggle_refurbisher",
    ),
    path(
        "admin/requests/<int:trade_in_id>/resolve/",
        views.admin_resolve_dispute_view,
        name="admin_resolve_dispute",
    ),
    path("admin/credits/", views.admin_credit_ledger_view, name="admin_credit_ledger"),
]
