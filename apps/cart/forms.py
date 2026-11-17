"""Forms for Checkout address snapshot and payment selection."""
from django import forms
from django.conf import settings
from apps.accounts.forms import BootstrapFormMixin


class CheckoutAddressForm(BootstrapFormMixin, forms.Form):
    """
    Server-validated form for capturing the shipping address snapshot
    and payment method during unified multi-vendor checkout.
    """

    PAYMENT_CHOICES = [
        ("RAZORPAY", "Razorpay Online Payment — UPI ID, Scan QR Code, Cards & NetBanking"),
        ("COD", "Cash on Delivery (COD) — Pay when your order arrives"),
        ("DEMO_ONLINE", "Instant Online Payment (Simulated Demo Gateway)"),
    ]

    full_name = forms.CharField(max_length=150, required=True, label="Recipient Full Name")
    email = forms.EmailField(required=True, label="Order Confirmation Email")
    phone = forms.CharField(max_length=20, required=True, label="Contact Phone Number")
    address_line1 = forms.CharField(
        max_length=255,
        required=True,
        label="Street Address / Flat / Building",
    )
    address_line2 = forms.CharField(
        max_length=255,
        required=False,
        label="Landmark / Area (Optional)",
    )
    city = forms.CharField(max_length=100, required=True, label="City")
    state = forms.CharField(max_length=100, required=True, label="State / Province")
    postal_code = forms.CharField(max_length=20, required=True, label="PIN / Postal Code")
    country = forms.CharField(max_length=100, required=True, initial="India", label="Country")
    order_notes = forms.CharField(
        required=False,
        label="Delivery Instructions (Optional)",
        widget=forms.Textarea(attrs={"rows": 2}),
    )
    payment_method = forms.ChoiceField(
        choices=PAYMENT_CHOICES,
        initial="COD",
        widget=forms.RadioSelect(attrs={"class": "form-check-input"}),
        label="Select Payment Method",
    )
    idempotency_key = forms.CharField(
        max_length=64,
        required=True,
        widget=forms.HiddenInput(),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["payment_method"].choices = list(self.PAYMENT_CHOICES)
        self.fields["payment_method"].widget.attrs["class"] = "form-check-input"
