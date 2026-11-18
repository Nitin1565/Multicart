"""Catalog services: Inventory ledger movements, Product comparison, and Wishlist."""
from decimal import Decimal
from django.db import transaction
from django.db.models import F
from apps.accounts.models import SellerProfile
from apps.catalog.models import InventoryTransaction, Product, ProductVariant, WishlistItem
from apps.core.services import NotificationService


class InventoryError(Exception):
    """Raised when an inventory movement would result in invalid negative stock."""


class InventoryService:
    """Manages stock adjustments while maintaining an immutable InventoryTransaction ledger."""

    @classmethod
    @transaction.atomic
    def adjust_stock(
        cls,
        product: Product,
        quantity_change: int,
        reason: str,
        actor=None,
        variant: ProductVariant | None = None,
        note: str = "",
        reference_order: str = "",
    ) -> InventoryTransaction:
        """
        Safely adjust stock on a Product or ProductVariant and create an InventoryTransaction record.
        Uses conditional SQL update for negative changes to prevent negative stock.
        """
        if quantity_change == 0:
            raise InventoryError("Quantity change must be non-zero.")

        if variant is not None:
            old_stock = variant.stock
            if quantity_change < 0:
                needed = abs(quantity_change)
                updated = ProductVariant.objects.filter(
                    pk=variant.pk, stock__gte=needed
                ).update(stock=F("stock") - needed)
                if updated != 1:
                    raise InventoryError(
                        f"Insufficient stock for variant '{variant.name}' of '{product.name}'."
                    )
            else:
                ProductVariant.objects.filter(pk=variant.pk).update(
                    stock=F("stock") + quantity_change
                )
            variant.refresh_from_db()
            new_stock = variant.stock
        else:
            old_stock = product.stock
            if quantity_change < 0:
                needed = abs(quantity_change)
                updated = Product.objects.filter(
                    pk=product.pk, stock__gte=needed
                ).update(stock=F("stock") - needed)
                if updated != 1:
                    raise InventoryError(f"Insufficient stock for '{product.name}'.")
            else:
                Product.objects.filter(pk=product.pk).update(
                    stock=F("stock") + quantity_change
                )
            product.refresh_from_db()
            new_stock = product.stock
            NotificationService.notify_restock(product, old_stock, new_stock)

        return InventoryTransaction.objects.create(
            product=product,
            variant=variant,
            quantity_change=quantity_change,
            stock_after=new_stock,
            reason=reason,
            note=note[:255],
            reference_order=reference_order[:64],
            actor=actor if (actor and getattr(actor, "is_authenticated", False)) else None,
        )

    @staticmethod
    def record_ledger_only(
        product: Product,
        quantity_change: int,
        stock_after: int,
        reason: str,
        actor=None,
        variant: ProductVariant | None = None,
        note: str = "",
        reference_order: str = "",
    ) -> InventoryTransaction:
        """Create an InventoryTransaction record after an already-applied atomic stock update."""
        return InventoryTransaction.objects.create(
            product=product,
            variant=variant,
            quantity_change=quantity_change,
            stock_after=stock_after,
            reason=reason,
            note=note[:255],
            reference_order=reference_order[:64],
            actor=actor if (actor and getattr(actor, "is_authenticated", False)) else None,
        )


class ComparisonError(Exception):
    """Raised when comparison limits or product eligibility are violated."""


class ComparisonService:
    """Session-backed side-by-side product comparison service (max 4 products)."""

    SESSION_KEY = "compare_product_ids"
    MAX_ITEMS = 4

    @classmethod
    def get_ids(cls, session) -> list[int]:
        raw = session.get(cls.SESSION_KEY, [])
        return [int(pid) for pid in raw if str(pid).isdigit()][: cls.MAX_ITEMS]

    @classmethod
    def add_product(cls, session, product_id: int) -> list[int]:
        ids = cls.get_ids(session)
        if product_id in ids:
            return ids
        if len(ids) >= cls.MAX_ITEMS:
            raise ComparisonError(
                f"You can compare up to {cls.MAX_ITEMS} products side by side. "
                "Remove one product before adding another."
            )
        product = Product.objects.filter(
            pk=product_id,
            is_active=True,
            is_approved_by_admin=True,
            seller__approval_status=SellerProfile.ApprovalStatus.APPROVED,
        ).first()
        if not product:
            raise ComparisonError("Selected product is unavailable for comparison.")
        ids.append(product.id)
        session[cls.SESSION_KEY] = ids
        session.modified = True
        return ids

    @classmethod
    def remove_product(cls, session, product_id: int) -> list[int]:
        ids = [pid for pid in cls.get_ids(session) if pid != product_id]
        session[cls.SESSION_KEY] = ids
        session.modified = True
        return ids

    @classmethod
    def clear(cls, session):
        session[cls.SESSION_KEY] = []
        session.modified = True

    @classmethod
    def build_comparison_matrix(cls, session) -> dict:
        ids = cls.get_ids(session)
        products_by_id = {
            p.id: p
            for p in Product.objects.filter(
                id__in=ids,
                is_active=True,
                is_approved_by_admin=True,
                seller__approval_status=SellerProfile.ApprovalStatus.APPROVED,
            ).select_related("seller", "category")
        }
        products = [products_by_id[pid] for pid in ids if pid in products_by_id]

        # Sync session if any unavailable product was dropped
        valid_ids = [p.id for p in products]
        if valid_ids != ids:
            session[cls.SESSION_KEY] = valid_ids
            session.modified = True

        all_spec_keys: list[str] = []
        seen_keys: set[str] = set()
        for prod in products:
            if isinstance(prod.specifications, dict):
                for k in prod.specifications.keys():
                    if k not in seen_keys:
                        seen_keys.add(k)
                        all_spec_keys.append(k)

        spec_rows = []
        for key in all_spec_keys:
            values = []
            for prod in products:
                val = (
                    prod.specifications.get(key, "—")
                    if isinstance(prod.specifications, dict)
                    else "—"
                )
                values.append(str(val) if val not in (None, "") else "—")
            unique_vals = set(values)
            spec_rows.append(
                {
                    "attribute": key,
                    "values": values,
                    "is_different": len(unique_vals) > 1 and len(products) > 1,
                }
            )

        return {
            "products": products,
            "spec_rows": spec_rows,
            "count": len(products),
            "max_items": cls.MAX_ITEMS,
        }


class WishlistService:
    """Manages customer wishlists with duplicate prevention and move-to-cart."""

    @staticmethod
    def toggle_product(customer, product: Product, list_name: str = "Saved Items") -> tuple[bool, WishlistItem | None]:
        existing = WishlistItem.objects.filter(customer=customer, product=product).first()
        if existing:
            existing.delete()
            return False, None
        item = WishlistItem.objects.create(
            customer=customer,
            product=product,
            list_name=list_name[:80] or "Saved Items",
            price_at_addition=product.price,
        )
        return True, item
