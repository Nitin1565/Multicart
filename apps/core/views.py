"""Core views for MultiCart public homepage and platform info."""
from django.db.utils import OperationalError, ProgrammingError
from django.shortcuts import render
from apps.accounts.models import SellerProfile


def home_view(request):
    """
    Public Marketplace Homepage.
    Displays featured categories, featured active products from approved sellers,
    and verified seller storefronts.
    """
    categories = []
    featured_products = []
    approved_sellers = []

    try:
        approved_sellers = list(
            SellerProfile.objects.filter(
                approval_status=SellerProfile.ApprovalStatus.APPROVED,
                user__is_active=True,
            ).select_related("user")[:6]
        )
    except (OperationalError, ProgrammingError):
        pass

    try:
        from apps.catalog.models import Category, Product

        categories = list(
            Category.objects.filter(is_active=True, parent__isnull=True).order_by("name")[:8]
        )
        featured_products = list(
            Product.objects.filter(
                is_active=True,
                seller__approval_status=SellerProfile.ApprovalStatus.APPROVED,
            )
            .select_related("seller", "category")
            .order_by("-created_at")[:8]
        )
    except (OperationalError, ProgrammingError, ImportError, Exception):
        pass

    context = {
        "categories": categories,
        "featured_products": featured_products,
        "approved_sellers": approved_sellers,
    }
    return render(request, "core/home.html", context)
