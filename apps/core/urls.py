"""URL configuration for Core app (Homepage, Notifications, Support Tickets)."""
from django.urls import path
from apps.core import views

app_name = "core"

urlpatterns = [
    path("", views.home_view, name="home"),
    path("notifications/", views.notification_list_view, name="notifications"),
    path(
        "notifications/<int:notification_id>/read/",
        views.notification_mark_read_view,
        name="notification_mark_read",
    ),
    path(
        "notifications/read-all/",
        views.notification_mark_all_read_view,
        name="notification_mark_all_read",
    ),
    path("support/tickets/", views.support_ticket_list_view, name="support_ticket_list"),
    path(
        "support/tickets/create/",
        views.support_ticket_create_view,
        name="support_ticket_create",
    ),
    path(
        "support/tickets/<str:ticket_number>/",
        views.support_ticket_detail_view,
        name="support_ticket_detail",
    ),
]
