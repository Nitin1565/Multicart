"""
Role-based access control (RBAC) decorators and CBV mixins for MultiCart.
Enforces strict server-side authorization for Customer, Seller, Approved Seller, and Admin views.
"""
from functools import wraps
from django.contrib import messages
from django.contrib.auth.mixins import AccessMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect


def customer_required(view_func):
    """Allow authenticated users (primarily customers) to access customer routes."""

    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        if not request.user.is_authenticated:
            messages.info(request, "Please sign in to continue.")
            return redirect(f"/accounts/login/?next={request.path}")
        return view_func(request, *args, **kwargs)

    return _wrapped_view


def seller_required(view_func):
    """Allow only users with SELLER role (any approval status) to access seller onboarding/status pages."""

    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        if not request.user.is_authenticated:
            messages.info(request, "Please sign in to your seller account.")
            return redirect(f"/accounts/login/?next={request.path}")
        if not request.user.is_seller:
            raise PermissionDenied("Only registered seller accounts can access this page.")
        return view_func(request, *args, **kwargs)

    return _wrapped_view


def approved_seller_required(view_func):
    """
    Allow only users with SELLER role whose SellerProfile is APPROVED.
    Pending, Rejected, or Suspended sellers are redirected to their onboarding status page
    with an explicit message or denied on POST actions.
    """

    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        if not request.user.is_authenticated:
            messages.info(request, "Please sign in to your seller account.")
            return redirect(f"/accounts/login/?next={request.path}")
        if not request.user.is_seller:
            raise PermissionDenied("Only seller accounts can access the seller workspace.")
        if not request.user.is_approved_seller:
            messages.warning(
                request,
                "Your seller store is currently awaiting administrator approval or is not active. "
                "You will be able to publish products and fulfill orders once approved.",
            )
            return redirect("accounts:seller_onboarding")
        return view_func(request, *args, **kwargs)

    return _wrapped_view


def admin_required(view_func):
    """Allow only platform administrators (role == ADMIN or is_superuser / is_staff)."""

    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        if not request.user.is_authenticated:
            messages.info(request, "Please sign in with an administrator account.")
            return redirect(f"/accounts/login/?next={request.path}")
        if not request.user.is_platform_admin:
            raise PermissionDenied("Administrator privileges are required to access this area.")
        return view_func(request, *args, **kwargs)

    return _wrapped_view


def authorized_refurbisher_required(view_func):
    """Allow only APPROVED sellers authorized by admin for Circular Commerce inspection & refurbishing."""

    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        if not request.user.is_authenticated:
            messages.info(request, "Please sign in to your refurbisher seller account.")
            return redirect(f"/accounts/login/?next={request.path}")
        if not request.user.is_seller:
            raise PermissionDenied("Only seller accounts can access circular commerce tools.")
        if not request.user.is_approved_seller:
            messages.warning(
                request,
                "Your seller store must be approved before accessing refurbisher tools.",
            )
            return redirect("accounts:seller_onboarding")
        if not request.user.is_refurbisher:
            raise PermissionDenied(
                "Administrator authorization as a Certified Refurbisher is required."
            )
        return view_func(request, *args, **kwargs)

    return _wrapped_view


class SellerRequiredMixin(AccessMixin):
    """CBV mixin requiring a seller account."""

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if not request.user.is_seller:
            raise PermissionDenied("Seller account required.")
        return super().dispatch(request, *args, **kwargs)


class ApprovedSellerRequiredMixin(AccessMixin):
    """CBV mixin requiring an approved seller account."""

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if not request.user.is_seller:
            raise PermissionDenied("Seller account required.")
        if not request.user.is_approved_seller:
            messages.warning(
                request,
                "Your seller profile must be approved by an administrator before performing this action.",
            )
            return redirect("accounts:seller_onboarding")
        return super().dispatch(request, *args, **kwargs)


class AdminRequiredMixin(AccessMixin):
    """CBV mixin requiring platform admin privileges."""

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if not request.user.is_platform_admin:
            raise PermissionDenied("Administrator privileges required.")
        return super().dispatch(request, *args, **kwargs)
