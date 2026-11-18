"""Root URL configuration for MultiCart."""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

admin.site.site_header = "MultiCart Marketplace Administration"
admin.site.site_title = "MultiCart Admin"
admin.site.index_title = "Platform Administration"

urlpatterns = [
    path("django-admin/", admin.site.urls),
    path("", include("apps.core.urls", namespace="core")),
    path("accounts/", include("apps.accounts.urls", namespace="accounts")),
    path("catalog/", include("apps.catalog.urls", namespace="catalog")),
    path("cart/", include("apps.cart.urls", namespace="cart")),
    path("orders/", include("apps.orders.urls", namespace="orders")),
    path("payments/", include("apps.payments.urls", namespace="payments")),
    path("shipping/", include("apps.shipping.urls", namespace="shipping")),
    path("dashboard/", include("apps.dashboard.urls", namespace="dashboard")),
    path("group-buy/", include("apps.groupbuy.urls", namespace="groupbuy")),
    path("circular/", include("apps.circular.urls", namespace="circular")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += static(settings.STATIC_URL, document_root=settings.BASE_DIR / "static")
