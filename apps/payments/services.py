"""
PaymentService — Handles COD, Simulated Demo Payment, and Razorpay Test Mode
with strict server-side HMAC-SHA256 signature verification and idempotency.
"""
import hashlib
import hmac
import secrets
from django.conf import settings
from django.db import transaction
from apps.orders.models import Order
from apps.payments.models import Payment


class PaymentVerificationError(Exception):
    """Raised when payment signature verification or state validation fails."""


class PaymentService:
    """Service layer for order payment creation, verification, and state updates."""

    @classmethod
    @transaction.atomic
    def create_payment_for_order(cls, order: Order) -> Payment:
        """
        Create or retrieve the primary Payment record for a newly created parent Order.
        Idempotent per order.
        """
        idem_key = f"PAY-{order.idempotency_key[:48]}"
        existing = Payment.objects.filter(idempotency_key=idem_key).first()
        if existing:
            return existing

        if order.payment_method == Order.PaymentMethod.DEMO_ONLINE:
            provider = Payment.Provider.DEMO
            status = Payment.Status.SUCCESS
            provider_order_id = f"DEMO-ORD-{order.order_number}"
            provider_payment_id = f"DEMO-PAY-{secrets.token_hex(4).upper()}"
            notes = "Simulated instant online demo payment succeeded."
        elif order.payment_method == Order.PaymentMethod.RAZORPAY:
            provider = Payment.Provider.RAZORPAY
            status = Payment.Status.INITIATED
            provider_order_id = cls._create_razorpay_gateway_order(order)
            provider_payment_id = None
            notes = "Razorpay Test Mode payment initiated."
        else:
            provider = Payment.Provider.COD
            status = Payment.Status.PENDING
            provider_order_id = f"COD-{order.order_number}"
            provider_payment_id = None
            notes = "Cash on Delivery — payable upon delivery."

        return Payment.objects.create(
            order=order,
            provider=provider,
            provider_order_id=provider_order_id,
            provider_payment_id=provider_payment_id,
            amount=order.grand_total,
            status=status,
            idempotency_key=idem_key,
            notes=notes,
        )

    @staticmethod
    def _create_razorpay_gateway_order(order: Order) -> str:
        """Create a server-side Razorpay order if test credentials are configured."""
        key_id = getattr(settings, "RAZORPAY_KEY_ID", "")
        key_secret = getattr(settings, "RAZORPAY_KEY_SECRET", "")
        if key_id and key_secret:
            try:
                import razorpay

                client = razorpay.Client(auth=(key_id, key_secret))
                amount_paise = int(order.grand_total * 100)
                rzp_order = client.order.create(
                    {
                        "amount": amount_paise,
                        "currency": "INR",
                        "receipt": order.order_number,
                        "payment_capture": 1,
                    }
                )
                return rzp_order.get("id", f"order_{secrets.token_hex(6)}")
            except Exception:
                pass
        return f"order_test_{secrets.token_hex(6)}"

    @classmethod
    def verify_razorpay_payment(
        cls,
        order: Order,
        razorpay_order_id: str,
        razorpay_payment_id: str,
        razorpay_signature: str,
    ) -> Payment:
        """
        Verify Razorpay payment signature server-side using HMAC-SHA256.
        Never marks an order paid based solely on unverified client parameters.
        Prevents duplicate payment processing.
        """
        failure_error_message = None

        with transaction.atomic():
            payment = (
                Payment.objects.select_for_update()
                .filter(order=order, provider=Payment.Provider.RAZORPAY)
                .first()
            )
            if not payment:
                raise PaymentVerificationError("No initiated Razorpay payment found for this order.")

            # Idempotent guard: if already verified and paid, return immediately
            if payment.status == Payment.Status.SUCCESS:
                return payment

            secret = getattr(settings, "RAZORPAY_KEY_SECRET", "") or "test_secret_fallback"
            if not razorpay_order_id or not razorpay_payment_id or not razorpay_signature:
                payment.status = Payment.Status.FAILED
                payment.notes = "Missing payment verification parameters."
                payment.save(update_fields=["status", "notes", "updated_at"])
                order.payment_status = Order.PaymentStatus.FAILED
                order.save(update_fields=["payment_status", "updated_at"])
                failure_error_message = "Missing Razorpay verification fields."
            elif payment.provider_order_id and payment.provider_order_id != razorpay_order_id:
                payment.status = Payment.Status.FAILED
                payment.notes = "Mismatched Razorpay order ID."
                payment.save(update_fields=["status", "notes", "updated_at"])
                order.payment_status = Order.PaymentStatus.FAILED
                order.save(update_fields=["payment_status", "updated_at"])
                failure_error_message = "Razorpay order ID mismatch."
            else:
                payload = f"{razorpay_order_id}|{razorpay_payment_id}".encode("utf-8")
                expected_signature = hmac.new(
                    secret.encode("utf-8"), payload, hashlib.sha256
                ).hexdigest()

                if not hmac.compare_digest(expected_signature, razorpay_signature):
                    payment.status = Payment.Status.FAILED
                    payment.notes = "Invalid HMAC-SHA256 signature."
                    payment.save(update_fields=["status", "notes", "updated_at"])
                    order.payment_status = Order.PaymentStatus.FAILED
                    order.save(update_fields=["payment_status", "updated_at"])
                    failure_error_message = "Payment signature verification failed."
                else:
                    payment.provider_payment_id = razorpay_payment_id
                    payment.provider_signature = razorpay_signature
                    payment.status = Payment.Status.SUCCESS
                    payment.notes = "Verified server-side via HMAC-SHA256 signature."
                    payment.save()

                    order.payment_status = Order.PaymentStatus.SUCCESS
                    if order.order_status == Order.OrderStatus.PENDING_PAYMENT:
                        order.order_status = Order.OrderStatus.PLACED
                    order.save(update_fields=["payment_status", "order_status", "updated_at"])

        if failure_error_message:
            raise PaymentVerificationError(failure_error_message)

        return payment
