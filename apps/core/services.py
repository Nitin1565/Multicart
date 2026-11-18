"""Core business services: In-app NotificationService and immutable AdminAuditLog Service."""
from decimal import Decimal
from django.urls import reverse
from apps.core.models import AdminAuditLog, Notification


class NotificationService:
    """Creates user-scoped notifications for marketplace events."""

    @staticmethod
    def notify(
        recipient,
        category: str,
        title: str,
        message: str,
        target_url: str = "",
    ) -> Notification | None:
        if not recipient or not getattr(recipient, "pk", None):
            return None
        return Notification.objects.create(
            recipient=recipient,
            category=category,
            title=title[:160],
            message=message[:600],
            target_url=target_url[:255],
        )

    @classmethod
    def notify_price_drop(cls, product, old_price: Decimal, new_price: Decimal):
        """Notify customers who wishlisted `product` with price-drop alerts enabled."""
        if new_price >= old_price:
            return
        from apps.catalog.models import WishlistItem

        items = WishlistItem.objects.filter(
            product=product,
            notify_on_price_drop=True,
        ).select_related("customer")
        url = reverse("catalog:product_detail", args=[product.slug])
        for wi in items:
            cls.notify(
                recipient=wi.customer,
                category=Notification.Category.PRICE_DROP,
                title=f"Price Drop: {product.name}",
                message=(
                    f"Good news! '{product.name}' dropped from ₹{old_price:.2f} "
                    f"to ₹{new_price:.2f}."
                ),
                target_url=url,
            )

    @classmethod
    def notify_restock(cls, product, old_stock: int, new_stock: int):
        """
        Notify wishlist subscribers when an out-of-stock product is restocked,
        and alert the seller if stock drops to or below their low-stock threshold.
        """
        from apps.catalog.models import WishlistItem

        if old_stock == 0 and new_stock > 0:
            items = WishlistItem.objects.filter(
                product=product,
                notify_on_restock=True,
            ).select_related("customer")
            url = reverse("catalog:product_detail", args=[product.slug])
            for wi in items:
                cls.notify(
                    recipient=wi.customer,
                    category=Notification.Category.RESTOCK,
                    title=f"Back in Stock: {product.name}",
                    message=f"'{product.name}' is back in stock ({new_stock} unit(s) available).",
                    target_url=url,
                )

        if 0 <= new_stock <= product.low_stock_threshold and new_stock < old_stock:
            cls.notify(
                recipient=product.seller.user,
                category=Notification.Category.LOW_STOCK,
                title=f"Low Stock Alert: {product.name}",
                message=(
                    f"Inventory for '{product.name}' (SKU: {product.sku}) is now {new_stock} unit(s), "
                    f"at or below your threshold of {product.low_stock_threshold}."
                ),
                target_url=reverse("catalog:seller_inventory_ledger"),
            )


class AuditService:
    """Records immutable administrative governance actions in AdminAuditLog."""

    @staticmethod
    def log(
        actor,
        action: str,
        target_obj=None,
        target_model: str = "",
        target_id: str = "",
        target_repr: str = "",
        before_state: dict | None = None,
        after_state: dict | None = None,
    ) -> AdminAuditLog:
        if target_obj is not None:
            target_model = target_model or target_obj.__class__.__name__
            target_id = target_id or str(getattr(target_obj, "pk", ""))
            target_repr = target_repr or str(target_obj)[:200]

        return AdminAuditLog.objects.create(
            actor=actor if (actor and getattr(actor, "is_authenticated", False)) else None,
            action=action[:80],
            target_model=target_model[:80],
            target_id=target_id[:64],
            target_repr=target_repr[:200],
            before_state=before_state or {},
            after_state=after_state or {},
        )
