"""Views for payment verification and Razorpay Test Mode checkout."""
from django.conf import settings
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from apps.core.permissions import customer_required
from apps.orders.models import Order
from apps.payments.models import Payment
from apps.payments.services import PaymentService, PaymentVerificationError


@customer_required
def razorpay_pay_view(request, order_number: str):
    """Render Razorpay Test Mode payment page for an order."""
    order = get_object_or_404(Order, order_number=order_number, customer=request.user)
    payment = Payment.objects.filter(order=order).first()
    if not payment:
        payment = PaymentService.create_payment_for_order(order)

    return render(
        request,
        "payments/razorpay_checkout.html",
        {
            "order": order,
            "payment": payment,
            "razorpay_key_id": getattr(settings, "RAZORPAY_KEY_ID", ""),
            "amount_paise": int(order.grand_total * 100),
        },
    )


@customer_required
@require_POST
def razorpay_verify_view(request, order_number: str):
    """Server-side verification endpoint for Razorpay callback."""
    order = get_object_or_404(Order, order_number=order_number, customer=request.user)
    rzp_order_id = request.POST.get("razorpay_order_id", "").strip()
    rzp_payment_id = request.POST.get("razorpay_payment_id", "").strip()
    rzp_signature = request.POST.get("razorpay_signature", "").strip()

    try:
        PaymentService.verify_razorpay_payment(
            order=order,
            razorpay_order_id=rzp_order_id,
            razorpay_payment_id=rzp_payment_id,
            razorpay_signature=rzp_signature,
        )
        messages.success(
            request,
            f"Payment verified successfully for Order {order.order_number}!",
        )
        return redirect("orders:order_confirmation", order_number=order.order_number)
    except PaymentVerificationError as exc:
        messages.error(request, f"Payment verification failed: {exc}")
        return redirect("orders:customer_order_detail", order_number=order.order_number)
