"""Views for payment verification and Razorpay Test Mode (UPI ID, QR, Cards) checkout."""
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
    """Render Razorpay Payment Gateway page with UPI QR, UPI ID (VPA), and Razorpay Modal."""
    order = get_object_or_404(Order, order_number=order_number, customer=request.user)
    payment = Payment.objects.filter(order=order).first()
    if not payment:
        payment = PaymentService.create_payment_for_order(order)

    if payment.status == Payment.Status.SUCCESS:
        messages.info(request, f"Payment for Order {order.order_number} is already completed.")
        return redirect("orders:order_confirmation", order_number=order.order_number)

    razorpay_key_id = getattr(settings, "RAZORPAY_KEY_ID", "")
    live_razorpay_ready = bool(
        razorpay_key_id
        and getattr(settings, "RAZORPAY_KEY_SECRET", "")
        and payment.provider_order_id
        and not payment.provider_order_id.startswith("order_test_")
    )
    upi_qr_data = PaymentService.generate_upi_qr_data_uri(order, payment)

    return render(
        request,
        "payments/razorpay_checkout.html",
        {
            "order": order,
            "payment": payment,
            "razorpay_key_id": razorpay_key_id,
            "live_razorpay_ready": live_razorpay_ready,
            "amount_paise": int(order.grand_total * 100),
            "upi_qr_data": upi_qr_data,
        },
    )


@customer_required
@require_POST
def razorpay_upi_submit_view(request, order_number: str):
    """Handle UPI ID (VPA) or UPI QR payment submission and verify server-side."""
    order = get_object_or_404(Order, order_number=order_number, customer=request.user)
    channel = request.POST.get("payment_channel", "").strip().upper()
    upi_id = request.POST.get("upi_id", "").strip()
    utr_number = request.POST.get("utr_number", "").strip()

    try:
        PaymentService.process_upi_or_qr_payment(
            order=order,
            payment_channel=channel,
            upi_id=upi_id,
            utr_number=utr_number,
        )
        messages.success(
            request,
            f"Razorpay UPI payment verified successfully for Order {order.order_number}!",
        )
        return redirect("orders:order_confirmation", order_number=order.order_number)
    except PaymentVerificationError as exc:
        messages.error(request, str(exc))
        return redirect("payments:razorpay_pay", order_number=order.order_number)


@customer_required
@require_POST
def razorpay_verify_view(request, order_number: str):
    """Server-side verification endpoint for Razorpay Checkout JS callback."""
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


@customer_required
@require_POST
def razorpay_simulate_failure_view(request, order_number: str):
    """Mark payment attempt as FAILED for failure/retry testing."""
    order = get_object_or_404(Order, order_number=order_number, customer=request.user)
    reason = request.POST.get("reason", "").strip()
    try:
        PaymentService.fail_razorpay_payment(order=order, reason=reason)
        messages.warning(
            request,
            f"Payment for Order {order.order_number} was cancelled/marked FAILED. You can retry payment anytime.",
        )
    except PaymentVerificationError as exc:
        messages.error(request, str(exc))
    return redirect("orders:customer_order_detail", order_number=order.order_number)
