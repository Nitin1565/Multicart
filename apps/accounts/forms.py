"""Forms for customer/seller registration, login, and profile management."""
from django import forms
from django.contrib.auth import authenticate
from django.contrib.auth.forms import UserCreationForm
from django.db import transaction
from apps.accounts.models import SellerProfile, User


class BootstrapFormMixin:
    """Apply Bootstrap 5 form-control / form-select classes to form fields."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field_name, field in self.fields.items():
            widget = field.widget
            if isinstance(widget, forms.CheckboxInput):
                widget.attrs.setdefault("class", "form-check-input")
            elif isinstance(widget, forms.Select):
                widget.attrs.setdefault("class", "form-select")
            else:
                existing = widget.attrs.get("class", "")
                widget.attrs["class"] = f"{existing} form-control".strip()


class CustomerRegistrationForm(BootstrapFormMixin, UserCreationForm):
    """Registration form for a new Customer account."""

    first_name = forms.CharField(max_length=150, required=True, label="First Name")
    last_name = forms.CharField(max_length=150, required=True, label="Last Name")
    email = forms.EmailField(required=True, label="Email Address")
    phone = forms.CharField(max_length=20, required=True, label="Phone Number")

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "first_name", "last_name", "email", "phone")

    def clean_email(self):
        email = self.cleaned_data.get("email", "").lower().strip()
        if User.objects.filter(email=email).exists():
            raise forms.ValidationError("A user with this email address already exists.")
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data["email"]
        user.first_name = self.cleaned_data["first_name"]
        user.last_name = self.cleaned_data["last_name"]
        user.phone = self.cleaned_data["phone"]
        user.role = User.Role.CUSTOMER
        if commit:
            user.save()
        return user


class SellerRegistrationForm(BootstrapFormMixin, UserCreationForm):
    """
    Registration & onboarding form for a new Seller.
    Atomically creates both User (role=SELLER) and SellerProfile (approval_status=PENDING).
    """

    first_name = forms.CharField(max_length=150, required=True, label="Owner First Name")
    last_name = forms.CharField(max_length=150, required=True, label="Owner Last Name")
    email = forms.EmailField(required=True, label="Business Email")
    phone = forms.CharField(max_length=20, required=True, label="Business Phone")
    store_name = forms.CharField(max_length=150, required=True, label="Store / Brand Name")
    description = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 3}),
        required=True,
        label="Store Description",
    )
    business_address = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 2}),
        required=True,
        label="Business Address",
    )
    gst_number = forms.CharField(
        max_length=30,
        required=False,
        label="GSTIN (Optional)",
    )

    class Meta(UserCreationForm.Meta):
        model = User
        fields = (
            "username",
            "first_name",
            "last_name",
            "email",
            "phone",
            "store_name",
            "description",
            "business_address",
            "gst_number",
        )

    def clean_email(self):
        email = self.cleaned_data.get("email", "").lower().strip()
        if User.objects.filter(email=email).exists():
            raise forms.ValidationError("An account with this email address already exists.")
        return email

    def clean_store_name(self):
        store_name = self.cleaned_data.get("store_name", "").strip()
        if SellerProfile.objects.filter(store_name__iexact=store_name).exists():
            raise forms.ValidationError("This store name is already registered on MultiCart.")
        return store_name

    @transaction.atomic
    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data["email"]
        user.first_name = self.cleaned_data["first_name"]
        user.last_name = self.cleaned_data["last_name"]
        user.phone = self.cleaned_data["phone"]
        user.role = User.Role.SELLER
        if commit:
            user.save()
            SellerProfile.objects.create(
                user=user,
                store_name=self.cleaned_data["store_name"],
                description=self.cleaned_data["description"],
                phone=self.cleaned_data["phone"],
                business_address=self.cleaned_data["business_address"],
                gst_number=self.cleaned_data.get("gst_number", ""),
                approval_status=SellerProfile.ApprovalStatus.PENDING,
            )
        return user


class EmailOrUsernameLoginForm(BootstrapFormMixin, forms.Form):
    """Authentication form allowing login via username or email."""

    identifier = forms.CharField(
        max_length=150,
        label="Username or Email",
        widget=forms.TextInput(attrs={"placeholder": "Enter username or email", "autofocus": True}),
    )
    password = forms.CharField(
        label="Password",
        widget=forms.PasswordInput(attrs={"placeholder": "Enter password"}),
    )

    def __init__(self, request=None, *args, **kwargs):
        self.request = request
        self.user_cache = None
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned_data = super().clean()
        identifier = cleaned_data.get("identifier", "").strip()
        password = cleaned_data.get("password")

        if identifier and password:
            username = identifier
            if "@" in identifier:
                matched_user = User.objects.filter(email__iexact=identifier).first()
                if matched_user:
                    username = matched_user.username

            self.user_cache = authenticate(self.request, username=username, password=password)
            if self.user_cache is None:
                raise forms.ValidationError(
                    "Invalid username/email or password. Please check your credentials."
                )
            if not self.user_cache.is_active:
                raise forms.ValidationError("This account has been deactivated.")
        return cleaned_data

    def get_user(self):
        return self.user_cache


class CustomerProfileForm(BootstrapFormMixin, forms.ModelForm):
    """Form for updating user profile details and default shipping address."""

    class Meta:
        model = User
        fields = (
            "first_name",
            "last_name",
            "email",
            "phone",
            "address_line1",
            "address_line2",
            "city",
            "state",
            "postal_code",
            "country",
        )

    def clean_email(self):
        email = self.cleaned_data.get("email", "").lower().strip()
        if User.objects.filter(email=email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Another user is already using this email address.")
        return email


class SellerProfileUpdateForm(BootstrapFormMixin, forms.ModelForm):
    """Form for sellers to update their public storefront information."""

    class Meta:
        model = SellerProfile
        fields = (
            "store_name",
            "description",
            "phone",
            "business_address",
            "gst_number",
        )
        widgets = {
            "description": forms.Textarea(attrs={"rows": 4}),
            "business_address": forms.Textarea(attrs={"rows": 3}),
        }

    def clean_store_name(self):
        store_name = self.cleaned_data.get("store_name", "").strip()
        if (
            SellerProfile.objects.filter(store_name__iexact=store_name)
            .exclude(pk=self.instance.pk)
            .exists()
        ):
            raise forms.ValidationError("Another seller is already using this store name.")
        return store_name
