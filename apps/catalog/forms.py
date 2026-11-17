"""Forms for Product CRUD, Category management, and Customer Reviews."""
from decimal import Decimal
from django import forms
from apps.accounts.forms import BootstrapFormMixin
from apps.catalog.models import Category, Product, ProductImage, Review


class SellerProductForm(BootstrapFormMixin, forms.ModelForm):
    """Form used by an approved seller to create or update their own product."""

    class Meta:
        model = Product
        fields = (
            "category",
            "name",
            "sku",
            "description",
            "price",
            "stock",
            "image",
            "is_active",
        )
        widgets = {
            "description": forms.Textarea(attrs={"rows": 4}),
            "price": forms.NumberInput(attrs={"step": "0.01", "min": "0.01"}),
            "stock": forms.NumberInput(attrs={"min": "0"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].queryset = Category.objects.filter(is_active=True).order_by("name")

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


class ProductImageForm(BootstrapFormMixin, forms.ModelForm):
    """Form to upload an additional gallery image for a seller's product."""

    class Meta:
        model = ProductImage
        fields = ("image", "alt_text", "sort_order")


class ReviewForm(BootstrapFormMixin, forms.ModelForm):
    """Customer product review form."""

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
        fields = ("rating", "comment")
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
