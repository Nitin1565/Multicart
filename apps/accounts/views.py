"""Views for authentication, customer profile, and seller onboarding."""
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from apps.accounts.forms import (
    CustomerProfileForm,
    CustomerRegistrationForm,
    EmailOrUsernameLoginForm,
    SellerProfileUpdateForm,
    SellerRegistrationForm,
)
from apps.accounts.models import SellerProfile
from apps.core.permissions import seller_required


def register_customer_view(request):
    """Register a new customer account."""
    if request.user.is_authenticated:
        return redirect("core:home")

    if request.method == "POST":
        form = CustomerRegistrationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(
                request,
                f"Welcome to MultiCart, {user.full_name}! Your customer account is ready.",
            )
            return redirect("core:home")
    else:
        form = CustomerRegistrationForm()

    return render(request, "accounts/register_customer.html", {"form": form})


def register_seller_view(request):
    """Register a new seller account and create a PENDING SellerProfile."""
    if request.user.is_authenticated:
        if request.user.is_seller:
            return redirect("accounts:seller_onboarding")
        return redirect("core:home")

    if request.method == "POST":
        form = SellerRegistrationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(
                request,
                f"Seller application submitted for '{user.seller_profile.store_name}'! "
                "An administrator will review and approve your store shortly.",
            )
            return redirect("accounts:seller_onboarding")
    else:
        form = SellerRegistrationForm()

    return render(request, "accounts/register_seller.html", {"form": form})


def login_view(request):
    """Authenticate a Customer, Seller, or Administrator and redirect appropriately."""
    if request.user.is_authenticated:
        return _redirect_by_role(request.user)

    next_url = request.GET.get("next") or request.POST.get("next") or ""

    if request.method == "POST":
        form = EmailOrUsernameLoginForm(request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            login(request, user)
            messages.success(request, f"Welcome back, {user.full_name}!")
            if next_url and url_has_allowed_host_and_scheme(
                url=next_url,
                allowed_hosts={request.get_host()},
                require_https=request.is_secure(),
            ):
                return redirect(next_url)
            return _redirect_by_role(user)
    else:
        form = EmailOrUsernameLoginForm(request)

    return render(request, "accounts/login.html", {"form": form, "next": next_url})


def _redirect_by_role(user):
    """Redirect authenticated user to their primary workspace."""
    if user.is_platform_admin:
        return redirect("dashboard:admin_overview")
    if user.is_seller:
        if user.is_approved_seller:
            return redirect("dashboard:seller_overview")
        return redirect("accounts:seller_onboarding")
    return redirect("core:home")


def logout_view(request):
    """Log out the current user."""
    if request.method == "POST" or request.method == "GET":
        if request.user.is_authenticated:
            logout(request)
            messages.info(request, "You have been signed out safely.")
    return redirect("core:home")


@login_required
def profile_view(request):
    """Customer/User profile and default shipping address management."""
    if request.method == "POST":
        form = CustomerProfileForm(request.POST, instance=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, "Your profile and shipping address have been updated.")
            return redirect("accounts:profile")
    else:
        form = CustomerProfileForm(instance=request.user)

    return render(request, "accounts/profile.html", {"form": form})


@seller_required
def seller_onboarding_view(request):
    """
    Seller store profile and onboarding status view.
    Allows sellers to inspect their approval status (PENDING / APPROVED / REJECTED / SUSPENDED)
    and update their store details.
    """
    seller_profile, _ = SellerProfile.objects.get_or_create(
        user=request.user,
        defaults={
            "store_name": f"{request.user.username}'s Store",
            "phone": request.user.phone or "0000000000",
        },
    )

    if request.method == "POST":
        form = SellerProfileUpdateForm(request.POST, instance=seller_profile)
        if form.is_valid():
            form.save()
            messages.success(request, "Store profile updated successfully.")
            return redirect("accounts:seller_onboarding")
    else:
        form = SellerProfileUpdateForm(instance=seller_profile)

    return render(
        request,
        "accounts/seller_onboarding.html",
        {
            "seller_profile": seller_profile,
            "form": form,
        },
    )
