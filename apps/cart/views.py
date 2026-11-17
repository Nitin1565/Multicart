"""Views for MultiCart mixed-vendor Shopping Cart and Checkout preparation."""
import uuid
from django.contrib import messages
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST
from apps.cart.forms import CheckoutAddressForm
from apps.cart.services import CartError, CartService
from apps.core.permissions import customer_required


@customer_required
def cart_detail_view(request):
    """Display the customer's cart grouped visually by seller with live server-computed totals."""
    summary = CartService.get_cart_summary(request.user)
    return render(request, "cart/cart_detail.html", {"summary": summary})


@customer_required
@require_POST
def cart_add_view(request, product_id: int):
    """Add a product to the authenticated customer's cart."""
    try:
        quantity = int(request.POST.get("quantity", "1"))
    except ValueError:
        quantity = 1

    try:
        item = CartService.add_product(request.user, product_id=product_id, quantity=quantity)
        messages.success(
            request,
            f"Added '{item.product.name}' (Sold by {item.product.seller.store_name}) to your cart.",
        )
    except CartError as exc:
        messages.error(request, str(exc))

    next_url = request.POST.get("next") or "cart:cart_detail"
    return redirect(next_url)


@customer_required
@require_POST
def cart_update_view(request, item_id: int):
    """Update the quantity of a CartItem in the customer's cart."""
    try:
        quantity = int(request.POST.get("quantity", "1"))
    except ValueError:
        messages.error(request, "Please enter a valid integer quantity.")
        return redirect("cart:cart_detail")

    try:
        updated_item = CartService.update_item_quantity(
            request.user, item_id=item_id, quantity=quantity
        )
        if updated_item is None:
            messages.info(request, "Item removed from your cart.")
        else:
            messages.success(
                request,
                f"Updated '{updated_item.product.name}' quantity to {updated_item.quantity}.",
            )
    except CartError as exc:
        messages.error(request, str(exc))

    return redirect("cart:cart_detail")


@customer_required
@require_POST
def cart_remove_view(request, item_id: int):
    """Remove a line item from the customer's cart."""
    try:
        product_name = CartService.remove_item(request.user, item_id=item_id)
        messages.info(request, f"Removed '{product_name}' from your cart.")
    except CartError as exc:
        messages.error(request, str(exc))

    return redirect("cart:cart_detail")


@customer_required
def checkout_view(request):
    """
    Unified Multi-Vendor Checkout Page.
    Displays seller-grouped items, server-calculated totals, and address snapshot form.
    On POST, delegates order creation to CheckoutService.
    """
    summary = CartService.get_cart_summary(request.user)
    if summary["is_empty"]:
        messages.warning(request, "Your shopping cart is empty. Add products before checking out.")
        return redirect("catalog:product_list")

    if summary["has_validation_errors"]:
        for err in summary["validation_errors"]:
            messages.error(request, err)
        return redirect("cart:cart_detail")

    if request.method == "POST":
        form = CheckoutAddressForm(request.POST)
        if form.is_valid():
            from apps.orders.services import CheckoutError, CheckoutService

            try:
                order = CheckoutService.execute_checkout(
                    customer=request.user,
                    address_data=form.cleaned_data,
                    payment_method=form.cleaned_data["payment_method"],
                    idempotency_key=form.cleaned_data["idempotency_key"],
                )
                request.session.pop("checkout_idempotency_key", None)
                if order.payment_method == "RAZORPAY" and order.payment_status != "SUCCESS":
                    return redirect("payments:razorpay_pay", order_number=order.order_number)
                messages.success(
                    request,
                    f"Order {order.order_number} placed successfully! Split into "
                    f"{order.seller_orders.count()} independent seller order(s).",
                )
                return redirect("orders:order_confirmation", order_number=order.order_number)
            except CheckoutError as exc:
                messages.error(request, str(exc))
                return redirect("cart:cart_detail")
    else:
        idem_key = request.session.get("checkout_idempotency_key")
        if not idem_key:
            idem_key = uuid.uuid4().hex
            request.session["checkout_idempotency_key"] = idem_key

        initial_data = {
            "full_name": request.user.full_name,
            "email": request.user.email,
            "phone": request.user.phone,
            "address_line1": request.user.address_line1,
            "address_line2": request.user.address_line2,
            "city": request.user.city,
            "state": request.user.state,
            "postal_code": request.user.postal_code,
            "country": request.user.country or "India",
            "payment_method": "COD",
            "idempotency_key": idem_key,
        }
        form = CheckoutAddressForm(initial=initial_data)

    return render(
        request,
        "cart/checkout.html",
        {
            "summary": summary,
            "form": form,
        },
    )
