"""Forms for Seller Group Buying Campaign setup and Customer Group Buy payment checkout."""
from decimal import Decimal
from django import forms
from django.utils import timezone
from apps.accounts.forms import BootstrapFormMixin
from apps.catalog.models import Product
from apps.groupbuy.models import GroupBuyingCampaign
from apps.orders.models import Order


class GroupBuyingCampaignForm(BootstrapFormMixin, forms.ModelForm):
    """Seller form to create or edit a GroupBuyingCampaign on one of their approved products."""

    start_at = forms.DateTimeField(
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}),
        input_formats=["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"],
    )
    end_at = forms.DateTimeField(
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}),
        input_formats=["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"],
    )

    class Meta:
        model = GroupBuyingCampaign
        fields = (
            "product",
            "title",
            "reference_price",
            "group_price",
            "min_participants",
            "max_participants",
            "campaign_stock_limit",
            "start_at",
            "end_at",
            "payment_window_hours",
            "description",
            "terms_and_conditions",
        )
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
            "terms_and_conditions": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, seller=None, **kwargs):
        super().__init__(*args, **kwargs)
        if seller is not None:
            self.fields["product"].queryset = Product.objects.filter(
                seller=seller,
                is_active=True,
                is_approved_by_admin=True,
            ).order_by("name")
        if not self.instance.pk:
            now = timezone.localtime()
            self.fields["start_at"].initial = now.strftime("%Y-%m-%dT%H:%M")

    def clean(self):
        cleaned = super().clean()
        product = cleaned.get("product")
        ref_price = cleaned.get("reference_price")
        grp_price = cleaned.get("group_price")
        min_p = cleaned.get("min_participants")
        max_p = cleaned.get("max_participants")
        stock_limit = cleaned.get("campaign_stock_limit")
        start_at = cleaned.get("start_at")
        end_at = cleaned.get("end_at")

        if ref_price is not None and grp_price is not None and grp_price >= ref_price:
            self.add_error("group_price", "Group price must be strictly lower than the reference price.")

        if product is not None:
            if ref_price is not None and ref_price > product.price:
                self.add_error(
                    "reference_price",
                    f"Reference price cannot exceed the product's catalog price (₹{product.price:.2f}).",
                )
            if grp_price is not None and grp_price >= product.price:
                self.add_error(
                    "group_price",
                    f"Group price must be lower than catalog price (₹{product.price:.2f}).",
                )
            if stock_limit is not None and stock_limit > product.stock:
                self.add_error(
                    "campaign_stock_limit",
                    f"Campaign stock limit cannot exceed available product stock ({product.stock} units).",
                )

        if min_p is not None and max_p is not None and max_p < min_p:
            self.add_error("max_participants", "Maximum participants must be >= minimum participants.")

        if min_p is not None and stock_limit is not None and stock_limit < min_p:
            self.add_error(
                "campaign_stock_limit",
                "Campaign stock limit must be at least equal to minimum participant target.",
            )

        if start_at is not None and end_at is not None and end_at <= start_at:
            self.add_error("end_at", "Campaign end date must be after the start date.")

        return cleaned


class GroupBuyPaymentForm(BootstrapFormMixin, forms.Form):
    """Shipping address & verified payment selection for an invited Group Buying participant."""

    GROUP_PAYMENT_CHOICES = (
        (Order.PaymentMethod.DEMO_ONLINE, "Instant Online Payment (Demo Verified)"),
        (Order.PaymentMethod.RAZORPAY, "Razorpay Online Payment (UPI ID / QR / Test Mode)"),
    )

    full_name = forms.CharField(max_length=150, label="Recipient Full Name")
    email = forms.EmailField(label="Contact Email")
    phone = forms.CharField(max_length=20, label="Phone Number")
    address_line1 = forms.CharField(max_length=255, label="Address Line 1")
    address_line2 = forms.CharField(max_length=255, required=False, label="Address Line 2")
    city = forms.CharField(max_length=100, label="City")
    state = forms.CharField(max_length=100, label="State")
    postal_code = forms.CharField(max_length=20, label="Postal / PIN Code")
    country = forms.CharField(max_length=100, initial="India", label="Country")
    order_notes = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"rows": 2, "placeholder": "Optional delivery instructions..."}),
        label="Order Notes",
    )
    payment_method = forms.ChoiceField(
        choices=GROUP_PAYMENT_CHOICES,
        widget=forms.RadioSelect,
        initial=Order.PaymentMethod.DEMO_ONLINE,
        label="Payment Method (Prepaid Required for Group Deals)",
    )
