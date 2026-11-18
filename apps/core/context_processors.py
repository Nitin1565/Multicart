"""Global template context processor for MultiCart."""
from django.conf import settings
from django.db.utils import OperationalError, ProgrammingError


def marketplace_context(request):
    """
    Provide global navigation categories, cart item count, wishlist count,
    comparison count, unread notification count, and platform settings.
    """
    context = {
        "currency_symbol": getattr(settings, "CURRENCY_SYMBOL", "₹"),
        "currency_code": getattr(settings, "CURRENCY_CODE", "INR"),
        "platform_settings": None,
        "nav_categories": [],
        "cart_item_count": 0,
        "wishlist_count": 0,
        "compare_count": 0,
        "unread_notification_count": 0,
        "customer_credit_balance": "0.00",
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

    if getattr(request, "session", None) is not None:
        try:
            compare_ids = request.session.get("compare_product_ids", [])
            context["compare_count"] = len(compare_ids)
        except Exception:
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

        try:
            from apps.catalog.models import WishlistItem

            context["wishlist_count"] = WishlistItem.objects.filter(
                customer=request.user
            ).count()
        except (OperationalError, ProgrammingError, ImportError, Exception):
            pass

        try:
            from apps.core.models import Notification

            context["unread_notification_count"] = Notification.objects.filter(
                recipient=request.user, is_read=False
            ).count()
        except (OperationalError, ProgrammingError, ImportError, Exception):
            pass

        try:
            from apps.circular.services import CreditService

            bal = CreditService.get_available_balance(request.user)
            context["customer_credit_balance"] = f"{bal:.2f}"
        except (OperationalError, ProgrammingError, ImportError, Exception):
            pass

    return context
