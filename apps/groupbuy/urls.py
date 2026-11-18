"""URL routes for Community Group Buying."""
from django.urls import path
from apps.groupbuy import views

app_name = "groupbuy"

urlpatterns = [
    # Public & Customer Group Deals
    path("", views.campaign_list_view, name="campaign_list"),
    path("my-campaigns/", views.my_campaigns_view, name="my_campaigns"),
    path("campaigns/<slug:slug>/", views.campaign_detail_view, name="campaign_detail"),
    path("campaigns/<int:campaign_id>/join/", views.join_campaign_view, name="join_campaign"),
    path("campaigns/<int:campaign_id>/leave/", views.leave_campaign_view, name="leave_campaign"),
    path(
        "participations/<int:participation_id>/pay/",
        views.pay_participation_view,
        name="pay_participation",
    ),
    # Seller Management
    path("seller/campaigns/", views.seller_campaign_list_view, name="seller_campaign_list"),
    path(
        "seller/campaigns/create/",
        views.seller_campaign_create_view,
        name="seller_campaign_create",
    ),
    path(
        "seller/campaigns/<int:campaign_id>/",
        views.seller_campaign_detail_view,
        name="seller_campaign_detail",
    ),
    path(
        "seller/campaigns/<int:campaign_id>/activate/",
        views.seller_campaign_activate_view,
        name="seller_campaign_activate",
    ),
    path(
        "seller/campaigns/<int:campaign_id>/cancel/",
        views.seller_campaign_cancel_view,
        name="seller_campaign_cancel",
    ),
    # Admin Monitoring
    path("admin/campaigns/", views.admin_campaign_list_view, name="admin_campaign_list"),
    path(
        "admin/campaigns/<int:campaign_id>/cancel/",
        views.admin_campaign_cancel_view,
        name="admin_campaign_cancel",
    ),
]
