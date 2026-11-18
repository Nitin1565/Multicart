"""Forms for Product CRUD, Variants, Category management, and Customer Reviews."""
from decimal import Decimal
import json
from django import forms
from apps.accounts.forms import BootstrapFormMixin
from apps.catalog.models import Category, Product, ProductImage, ProductVariant, Review


class SellerProductForm(BootstrapFormMixin, forms.ModelForm):
    """Form used by an approved seller to create or update their own product."""

    specifications_text = forms.CharField(
        required=False,
        label="Product Specifications (One 'Key: Value' per line)",
        widget=forms.Textarea(
            attrs={
                "rows": 3,
                "placeholder": "Brand: Keychron\nConnectivity: Wireless / USB-C\nWarranty: 1 Year",
            }
        ),
        help_text="Used for side-by-side product comparison and specification tables.",
    )

    class Meta:
        model = Product
        fields = (
            "category",
            "name",
            "sku",
            "description",
            "price",
            "stock",
            "low_stock_threshold",
            "image",
            "is_active",
        )
        widgets = {
            "description": forms.Textarea(attrs={"rows": 4}),
            "price": forms.NumberInput(attrs={"step": "0.01", "min": "0.01"}),
            "stock": forms.NumberInput(attrs={"min": "0"}),
            "low_stock_threshold": forms.NumberInput(attrs={"min": "0"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].queryset = Category.objects.filter(is_active=True).order_by("name")
        self.fields["low_stock_threshold"].required = False
        if self.instance and self.instance.pk and isinstance(self.instance.specifications, dict):
            lines = [f"{k}: {v}" for k, v in self.instance.specifications.items()]
            self.fields["specifications_text"].initial = "\n".join(lines)

    def clean_price(self):
        price = self.cleaned_data.get("price")
        if price is None or price <= Decimal("0.00"):
            raise forms.ValidationError("Product price must be greater than ₹0.00.")
        return price

    def clean_stock(self):
        stock = self.cleaned_data.get("stock")
        if stock is None or stock < 0:
            raise forms.ValidationError("Stock quantity cannot be negative.")
        return stock

    def clean_low_stock_threshold(self):
        val = self.cleaned_data.get("low_stock_threshold")
        return 5 if val is None else val

    def clean_specifications_text(self):
        raw = (self.cleaned_data.get("specifications_text") or "").strip()
        if not raw:
            return {}
        if raw.startswith("{"):
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    return {str(k).strip(): str(v).strip() for k, v in parsed.items() if str(k).strip()}
            except json.JSONDecodeError:
                pass
        specs = {}
        for line in raw.splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                if k.strip():
                    specs[k.strip()] = v.strip()
        return specs

    def save(self, commit=True):
        instance = super().save(commit=False)
        specs = self.cleaned_data.get("specifications_text")
        if isinstance(specs, dict):
            instance.specifications = specs
        if commit:
            instance.save()
        return instance


class ProductVariantForm(BootstrapFormMixin, forms.ModelForm):
    """Form for sellers to add configurable variants to a product."""

    attributes_text = forms.CharField(
        required=False,
        label="Variant Attributes (e.g. Color: Black, Size: Large)",
        widget=forms.TextInput(attrs={"placeholder": "Color: Matte Black, Size: TKL"}),
    )

    class Meta:
        model = ProductVariant
        fields = ("name", "sku", "price_override", "stock", "image", "is_active")
        widgets = {
            "price_override": forms.NumberInput(attrs={"step": "0.01", "min": "0.01"}),
            "stock": forms.NumberInput(attrs={"min": "0"}),
        }

    def clean_attributes_text(self):
        raw = (self.cleaned_data.get("attributes_text") or "").strip()
        attrs = {}
        for part in raw.split(","):
            if ":" in part:
                k, v = part.split(":", 1)
                if k.strip():
                    attrs[k.strip()] = v.strip()
        return attrs

    def save(self, commit=True):
        instance = super().save(commit=False)
        instance.attributes = self.cleaned_data.get("attributes_text") or {}
        if commit:
            instance.save()
        return instance


class ProductImageForm(BootstrapFormMixin, forms.ModelForm):
    """Form to upload an additional gallery image for a seller's product."""

    class Meta:
        model = ProductImage
        fields = ("image", "alt_text", "sort_order")


class ReviewForm(BootstrapFormMixin, forms.ModelForm):
    """Customer product review form with optional image attachment."""

    RATING_CHOICES = [
        (5, "5 Stars — Excellent"),
        (4, "4 Stars — Very Good"),
        (3, "3 Stars — Good"),
        (2, "2 Stars — Fair"),
        (1, "1 Star — Poor"),
    ]
    rating = forms.TypedChoiceField(
        choices=RATING_CHOICES,
        coerce=int,
        widget=forms.Select(attrs={"class": "form-select"}),
        label="Rating",
    )

    class Meta:
        model = Review
        fields = ("rating", "comment", "image")
        widgets = {
            "comment": forms.Textarea(
                attrs={
                    "rows": 3,
                    "placeholder": "Share your experience with this product and seller...",
                }
            )
        }


class CategoryForm(BootstrapFormMixin, forms.ModelForm):
    """Form for administrators to create or edit product categories."""

    class Meta:
        model = Category
        fields = ("name", "parent", "description", "is_active")
        widgets = {
            "description": forms.Textarea(attrs={"rows": 2}),
        }
