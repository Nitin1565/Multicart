"""Global template context processor for MultiCart."""
from django.conf import settings
from django.db.utils import OperationalError, ProgrammingError


def marketplace_context(request):
    """Provide global navigation categories, cart item count, and platform settings."""
    context = {
        "currency_symbol": getattr(settings, "CURRENCY_SYMBOL", "₹"),
        "currency_code": getattr(settings, "CURRENCY_CODE", "INR"),
        "platform_settings": None,
        "nav_categories": [],
        "cart_item_count": 0,
    }

    try:
        from apps.core.models import PlatformSetting

        context["platform_settings"] = PlatformSetting.get_solo()
    except (OperationalError, ProgrammingError, Exception):
        pass

    try:
        from apps.catalog.models import Category

        context["nav_categories"] = list(
            Category.objects.filter(is_active=True, parent__isnull=True).order_by("name")[:8]
        )
    except (OperationalError, ProgrammingError, ImportError, Exception):
        pass

    if getattr(request, "user", None) and request.user.is_authenticated:
        try:
            from apps.cart.models import Cart

            cart = Cart.objects.filter(customer=request.user).first()
            if cart:
                context["cart_item_count"] = sum(
                    item.quantity for item in cart.items.select_related("product")
                )
        except (OperationalError, ProgrammingError, ImportError, Exception):
            pass

    return context
