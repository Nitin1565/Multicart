"""Forms for Circular Commerce Trade-In, Inspection/Offer, and Refurbished Product Listing."""
from django import forms
from apps.accounts.forms import BootstrapFormMixin
from apps.catalog.models import Category, Product
from apps.circular.models import TradeInRequest


class TradeInRequestForm(BootstrapFormMixin, forms.ModelForm):
    """Customer form to submit a used device for rule-based valuation & inspection."""

    photo_1 = forms.ImageField(required=False, label="Device Photograph 1 (Optional)")
    photo_2 = forms.ImageField(required=False, label="Device Photograph 2 (Optional)")

    class Meta:
        model = TradeInRequest
        fields = (
            "category",
            "brand",
            "model_name",
            "age_months",
            "base_reference_value",
            "declared_condition",
            "condition_description",
            "declared_defects",
        )
        labels = {
            "base_reference_value": "Original / Current Market Retail Value (₹)",
            "age_months": "Approximate Device Age (Months)",
            "declared_defects": "Known Defects (comma-separated, leave blank if none)",
        }
        widgets = {
            "condition_description": forms.Textarea(
                attrs={"rows": 3, "placeholder": "Describe cosmetic wear, battery health, included accessories..."}
            ),
            "declared_defects": forms.Textarea(
                attrs={"rows": 2, "placeholder": "e.g. minor screen scratch, weak battery (or leave empty)"}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].queryset = Category.objects.filter(is_active=True).order_by("name")


class SellerInspectionOfferForm(BootstrapFormMixin, forms.Form):
    """Authorized refurbisher form recording physical inspection findings and a final offer."""

    verified_condition = forms.ChoiceField(
        choices=TradeInRequest.ConditionGrade.choices,
        label="Verified Physical Condition Grade",
    )
    functional_check_passed = forms.BooleanField(
        required=False,
        initial=True,
        label="Device passes functional power/hardware diagnostics",
    )
    findings = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 3, "placeholder": "Document diagnostic test checks and physical findings..."}),
        label="Inspection Findings",
    )
    evidence_image = forms.ImageField(required=False, label="Inspection Evidence Photo (Optional)")
    offer_amount = forms.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=1,
        label="Final Seller Credit Offer (₹)",
    )
    adjustment_explanation = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 2, "placeholder": "Explain why offer matches or adjusts from estimated range..."}),
        label="Valuation Adjustment Explanation",
    )
    validity_days = forms.IntegerField(
        min_value=1,
        max_value=30,
        initial=7,
        label="Offer Validity (Days)",
    )


class RefurbishedProductForm(BootstrapFormMixin, forms.ModelForm):
    """Authorized refurbisher form to list a certified refurbished or used product."""

    class Meta:
        model = Product
        fields = (
            "category",
            "name",
            "original_model",
            "condition",
            "refurbished_grade",
            "warranty_months",
            "is_return_eligible",
            "price",
            "stock",
            "description",
            "inspection_summary",
            "image",
        )
        labels = {
            "name": "Refurbished Product Title",
            "price": "Refurbished Selling Price (₹)",
            "warranty_months": "Warranty Duration (Months)",
            "is_return_eligible": "Eligible for Standard Marketplace Returns",
        }
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
            "inspection_summary": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].queryset = Category.objects.filter(is_active=True).order_by("name")
        self.fields["condition"].choices = [
            (Product.Condition.REFURBISHED, "Certified Refurbished"),
            (Product.Condition.USED, "Pre-Owned / Used"),
        ]
        self.fields["condition"].initial = Product.Condition.REFURBISHED
