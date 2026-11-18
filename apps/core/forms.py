"""Forms for Customer Support Tickets and Replies."""
from django import forms
from apps.accounts.forms import BootstrapFormMixin
from apps.core.models import SupportTicket, TicketMessage


class SupportTicketForm(BootstrapFormMixin, forms.ModelForm):
    """Form for customers to submit a support ticket or order dispute."""

    class Meta:
        model = SupportTicket
        fields = ("category", "subject", "order", "seller_order", "description", "attachment")
        widgets = {
            "description": forms.Textarea(
                attrs={
                    "rows": 4,
                    "placeholder": "Describe your issue or dispute clearly...",
                }
            ),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user is not None:
            from apps.orders.models import Order, SellerOrder

            self.fields["order"].queryset = Order.objects.filter(customer=user).order_by("-created_at")
            self.fields["seller_order"].queryset = SellerOrder.objects.filter(
                order__customer=user
            ).select_related("seller").order_by("-created_at")
            self.fields["order"].required = False
            self.fields["seller_order"].required = False


class TicketMessageForm(BootstrapFormMixin, forms.ModelForm):
    """Form for posting a reply message inside an existing SupportTicket."""

    class Meta:
        model = TicketMessage
        fields = ("message", "attachment")
        widgets = {
            "message": forms.Textarea(
                attrs={"rows": 3, "placeholder": "Write your reply..."}
            )
        }
