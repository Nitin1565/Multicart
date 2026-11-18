"""
Views for public marketplace catalog browsing, advanced search, product comparison,
wishlist, seller storefront, verified customer reviews, and seller-isolated product,
variant, and inventory ledger management.
"""
from decimal import Decimal, InvalidOperation
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Avg, Count, Q
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST
from apps.accounts.models import SellerProfile
from apps.cart.services import CartError, CartService
from apps.catalog.forms import (
    ProductImageForm,
    ProductVariantForm,
    ReviewForm,
    SellerProductForm,
)
from apps.catalog.models import (
    Category,
    InventoryTransaction,
    Product,
    ProductImage,
    ProductVariant,
    Review,
    WishlistItem,
)
from apps.catalog.services import (
    ComparisonError,
    ComparisonService,
    InventoryError,
    InventoryService,
    WishlistService,
)
from apps.core.models import Notification
from apps.core.permissions import approved_seller_required, customer_required
from apps.core.services import NotificationService


def _base_public_products_queryset():
    """Return queryset of active, moderated products from approved sellers in active categories."""
    return Product.objects.filter(
        is_active=True,
        is_approved_by_admin=True,
        seller__approval_status=SellerProfile.ApprovalStatus.APPROVED,
        category__is_active=True,
    ).select_related("seller", "category")


def product_list_view(request):
    """
    Public Marketplace Product Listing with keyword search, category filter,
    seller filter, price range filter, minimum rating filter, in-stock filter,
    database-annotated popularity/rating sorting, and query-preserving pagination.
    """
    products_qs = _base_public_products_queryset().annotate(
        avg_rating_val=Coalesce(
            Avg("reviews__rating", filter=Q(reviews__is_approved=True)),
            0.0,
        ),
        sales_count=Count("order_items"),
    )

    query = request.GET.get("q", "").strip()
    category_slug = request.GET.get("category", "").strip()
    seller_slug = request.GET.get("seller", "").strip()
    min_price = request.GET.get("min_price", "").strip()
    max_price = request.GET.get("max_price", "").strip()
    min_rating = request.GET.get("min_rating", "").strip()
    in_stock_only = request.GET.get("in_stock") == "1"
    condition_filter = request.GET.get("condition", "").upper().strip()
    sort_by = request.GET.get("sort", "newest").strip()

    selected_category = None
    selected_seller = None

    if query:
        products_qs = products_qs.filter(
            Q(name__icontains=query)
            | Q(description__icontains=query)
            | Q(sku__icontains=query)
            | Q(seller__store_name__icontains=query)
            | Q(category__name__icontains=query)
        )

    if category_slug:
        selected_category = Category.objects.filter(slug=category_slug, is_active=True).first()
        if selected_category:
            products_qs = products_qs.filter(
                Q(category=selected_category) | Q(category__parent=selected_category)
            )

    if seller_slug:
        selected_seller = SellerProfile.objects.filter(
            slug=seller_slug,
            approval_status=SellerProfile.ApprovalStatus.APPROVED,
        ).first()
        if selected_seller:
            products_qs = products_qs.filter(seller=selected_seller)

    if min_price:
        try:
            products_qs = products_qs.filter(price__gte=Decimal(min_price))
        except (InvalidOperation, ValueError):
            pass

    if max_price:
        try:
            products_qs = products_qs.filter(price__lte=Decimal(max_price))
        except (InvalidOperation, ValueError):
            pass

    if min_rating:
        try:
            rating_val = float(min_rating)
            if 1.0 <= rating_val <= 5.0:
                products_qs = products_qs.filter(avg_rating_val__gte=rating_val)
        except ValueError:
            pass

    if in_stock_only:
        products_qs = products_qs.filter(
            Q(stock__gt=0) | Q(variants__is_active=True, variants__stock__gt=0)
        ).distinct()

    if condition_filter in Product.Condition.values:
        products_qs = products_qs.filter(condition=condition_filter)

    sort_map = {
        "newest": "-created_at",
        "price_asc": "price",
        "price_desc": "-price",
        "name_asc": "name",
        "rating": "-avg_rating_val",
        "popularity": "-sales_count",
    }
    products_qs = products_qs.order_by(sort_map.get(sort_by, "-created_at"), "-created_at")

    paginator = Paginator(products_qs, 12)
    page_obj = paginator.get_page(request.GET.get("page"))

    # Preserve query params for pagination
    query_params = request.GET.copy()
    query_params.pop("page", None)
    base_querystring = query_params.urlencode()

    categories = Category.objects.filter(is_active=True).order_by("name")
    sellers = SellerProfile.objects.filter(
        approval_status=SellerProfile.ApprovalStatus.APPROVED
    ).order_by("store_name")

    return render(
        request,
        "catalog/product_list.html",
        {
            "page_obj": page_obj,
            "categories": categories,
            "sellers": sellers,
            "selected_category": selected_category,
            "selected_seller": selected_seller,
            "query": query,
            "min_price": min_price,
            "max_price": max_price,
            "min_rating": min_rating,
            "in_stock_only": in_stock_only,
            "condition_filter": condition_filter,
            "condition_choices": Product.Condition.choices,
            "sort_by": sort_by,
            "base_querystring": base_querystring,
        },
    )


def category_detail_view(request, slug: str):
    """Category page displaying all active products in that category."""
    category = get_object_or_404(Category, slug=slug, is_active=True)
    products_qs = _base_public_products_queryset().filter(
        Q(category=category) | Q(category__parent=category)
    )
    paginator = Paginator(products_qs, 12)
    page_obj = paginator.get_page(request.GET.get("page"))

    return render(
        request,
        "catalog/category_detail.html",
        {
            "category": category,
            "page_obj": page_obj,
        },
    )


def seller_storefront_view(request, slug: str):
    """Public storefront page for an approved seller."""
    seller = get_object_or_404(
        SellerProfile,
        slug=slug,
        approval_status=SellerProfile.ApprovalStatus.APPROVED,
    )
    products_qs = _base_public_products_queryset().filter(seller=seller)
    paginator = Paginator(products_qs, 12)
    page_obj = paginator.get_page(request.GET.get("page"))

    return render(
        request,
        "catalog/seller_storefront.html",
        {
            "seller": seller,
            "page_obj": page_obj,
        },
    )


def product_detail_view(request, slug: str):
    """Public product detail page with variants, gallery, seller card, stock state, and reviews."""
    product = get_object_or_404(
        _base_public_products_queryset(),
        slug=slug,
    )
    variants = list(product.variants.filter(is_active=True))
    gallery_images = product.gallery_images.all()
    reviews = product.reviews.filter(is_approved=True).select_related("customer").all()
    related_products = (
        _base_public_products_queryset()
        .filter(category=product.category)
        .exclude(pk=product.pk)[:4]
    )

    user_review = None
    in_wishlist = False
    has_verified_purchase = False
    if request.user.is_authenticated:
        user_review = Review.objects.filter(customer=request.user, product=product).first()
        in_wishlist = WishlistItem.objects.filter(
            customer=request.user, product=product
        ).exists()
        from apps.orders.models import OrderItem

        has_verified_purchase = OrderItem.objects.filter(
            seller_order__order__customer=request.user,
            product=product,
            seller_order__status__in=["DELIVERED", "COMPLETED"],
        ).exists()

    review_form = ReviewForm(instance=user_review)
    compare_ids = ComparisonService.get_ids(request.session)

    active_group_campaign = None
    try:
        from apps.groupbuy.services import GroupBuyService

        cand = product.group_campaigns.filter(
            status__in=["SCHEDULED", "ACTIVE", "PAYMENT_PENDING"]
        ).order_by("-created_at").first()
        if cand:
            cand = GroupBuyService.evaluate_campaign_timers(cand)
            if cand.status in {"ACTIVE", "PAYMENT_PENDING"}:
                active_group_campaign = cand
    except Exception:
        pass

    return render(
        request,
        "catalog/product_detail.html",
        {
            "product": product,
            "variants": variants,
            "gallery_images": gallery_images,
            "reviews": reviews,
            "related_products": related_products,
            "review_form": review_form,
            "user_review": user_review,
            "in_wishlist": in_wishlist,
            "in_compare": product.id in compare_ids,
            "has_verified_purchase": has_verified_purchase,
            "active_group_campaign": active_group_campaign,
        },
    )


@login_required
@require_POST
def submit_review_view(request, slug: str):
    """
    Create or update a customer review on a product.
    Strictly computes `is_verified_purchase` server-side from completed/delivered orders.
    Never trusts any client-submitted `is_verified_purchase` flag.
    """
    product = get_object_or_404(_base_public_products_queryset(), slug=slug)
    existing_review = Review.objects.filter(customer=request.user, product=product).first()
    form = ReviewForm(request.POST, request.FILES, instance=existing_review)

    if form.is_valid():
        review = form.save(commit=False)
        review.customer = request.user
        review.product = product

        is_verified = False
        try:
            from apps.orders.models import OrderItem

            is_verified = OrderItem.objects.filter(
                seller_order__order__customer=request.user,
                product=product,
                seller_order__status__in=["DELIVERED", "COMPLETED"],
            ).exists()
        except Exception:
            pass

        review.is_verified_purchase = is_verified
        review.save()

        if existing_review is None:
            NotificationService.notify(
                recipient=product.seller.user,
                category=Notification.Category.REVIEW,
                title=f"New Review on {product.name}",
                message=f"{request.user.full_name} rated '{product.name}' {review.rating}/5 stars.",
                target_url=reverse("catalog:product_detail", args=[product.slug]),
            )

        messages.success(request, "Thank you! Your product review has been saved.")
    else:
        messages.error(request, "Please provide a valid rating (1–5), comment, and valid image.")

    return redirect("catalog:product_detail", slug=product.slug)


@login_required
@require_POST
def report_review_view(request, review_id: int):
    """Flag an inappropriate product review for administrator moderation."""
    review = get_object_or_404(Review, pk=review_id)
    reason = request.POST.get("reason", "").strip() or "Reported by user for moderation review."
    review.is_reported = True
    review.report_reason = reason[:255]
    review.save(update_fields=["is_reported", "report_reason", "updated_at"])
    messages.info(request, "Review has been reported to marketplace moderators.")
    return redirect("catalog:product_detail", slug=review.product.slug)


@approved_seller_required
@require_POST
def seller_reply_review_view(request, review_id: int):
    """Allow the owning seller to post a public response on a product review."""
    seller = request.user.seller_profile
    review = get_object_or_404(Review, pk=review_id, product__seller=seller)
    reply_text = request.POST.get("seller_response", "").strip()
    if not reply_text:
        messages.error(request, "Please enter a response message.")
        return redirect("catalog:product_detail", slug=review.product.slug)

    review.seller_response = reply_text[:1000]
    review.seller_responded_at = timezone.now()
    review.save(update_fields=["seller_response", "seller_responded_at", "updated_at"])
    messages.success(request, "Your seller response has been published.")
    return redirect("catalog:product_detail", slug=review.product.slug)


# ==============================================================================
# Product Comparison Views (Up to 4 Products Side-by-Side)
# ==============================================================================


def compare_view(request):
    """Display side-by-side product comparison matrix with highlighted spec differences."""
    matrix = ComparisonService.build_comparison_matrix(request.session)
    return render(request, "catalog/compare.html", {"matrix": matrix})


@require_POST
def compare_add_view(request, product_id: int):
    """Add a product to the session comparison list (max 4)."""
    try:
        ComparisonService.add_product(request.session, product_id)
        messages.success(request, "Product added to side-by-side comparison.")
    except ComparisonError as exc:
        messages.warning(request, str(exc))

    next_url = request.POST.get("next") or request.META.get("HTTP_REFERER") or "catalog:compare"
    return redirect(next_url)


@require_POST
def compare_remove_view(request, product_id: int):
    """Remove a product from the comparison list."""
    ComparisonService.remove_product(request.session, product_id)
    messages.info(request, "Product removed from comparison.")
    return redirect("catalog:compare")


@require_POST
def compare_clear_view(request):
    """Clear all products from the comparison list."""
    ComparisonService.clear(request.session)
    messages.info(request, "Comparison list cleared.")
    return redirect("catalog:compare")


# ==============================================================================
# Wishlist Views
# ==============================================================================


@customer_required
def wishlist_view(request):
    """Display the authenticated customer's saved wishlist items grouped/filterable by list_name."""
    list_filter = request.GET.get("list", "").strip()
    items_qs = WishlistItem.objects.filter(customer=request.user).select_related(
        "product", "product__seller", "product__category"
    )
    list_names = list(
        items_qs.values_list("list_name", flat=True).distinct().order_by("list_name")
    )
    if list_filter:
        items_qs = items_qs.filter(list_name=list_filter)

    return render(
        request,
        "catalog/wishlist.html",
        {
            "wishlist_items": items_qs,
            "list_names": list_names,
            "list_filter": list_filter,
        },
    )


@customer_required
@require_POST
def wishlist_toggle_view(request, product_id: int):
    """Add or remove a product from the customer's wishlist."""
    product = get_object_or_404(Product, pk=product_id)
    list_name = request.POST.get("list_name", "Saved Items").strip() or "Saved Items"
    added, _ = WishlistService.toggle_product(request.user, product, list_name=list_name)
    if added:
        messages.success(request, f"Saved '{product.name}' to your wishlist ({list_name}).")
    else:
        messages.info(request, f"Removed '{product.name}' from your wishlist.")

    next_url = request.POST.get("next") or request.META.get("HTTP_REFERER") or "catalog:wishlist"
    return redirect(next_url)


@customer_required
@require_POST
def wishlist_move_to_cart_view(request, item_id: int):
    """Move a saved wishlist item into the customer's shopping cart."""
    wishlist_item = get_object_or_404(
        WishlistItem.objects.select_related("product"),
        pk=item_id,
        customer=request.user,
    )
    try:
        CartService.add_product(request.user, product_id=wishlist_item.product_id, quantity=1)
        wishlist_item.delete()
        messages.success(
            request,
            f"Moved '{wishlist_item.product.name}' from your wishlist to your cart.",
        )
        return redirect("cart:cart_detail")
    except CartError as exc:
        messages.error(request, str(exc))
        return redirect("catalog:wishlist")


# ==============================================================================
# Seller-Owned Product, Variant & Inventory Ledger Views (Strictly Isolated)
# ==============================================================================


@approved_seller_required
def seller_product_list_view(request):
    """List only the logged-in seller's own products."""
    seller = request.user.seller_profile
    products_qs = (
        Product.objects.filter(seller=seller)
        .select_related("category")
        .prefetch_related("variants")
        .order_by("-created_at")
    )
    q = request.GET.get("q", "").strip()
    if q:
        products_qs = products_qs.filter(Q(name__icontains=q) | Q(sku__icontains=q))

    return render(
        request,
        "seller/product_list.html",
        {
            "products": products_qs,
            "seller": seller,
            "q": q,
        },
    )


@approved_seller_required
def seller_product_create_view(request):
    """Allow an approved seller to create a new product and record initial inventory ledger entry."""
    seller = request.user.seller_profile
    if request.method == "POST":
        form = SellerProductForm(request.POST, request.FILES)
        if form.is_valid():
            product = form.save(commit=False)
            product.seller = seller
            product.save()
            if product.stock > 0:
                InventoryService.record_ledger_only(
                    product=product,
                    quantity_change=product.stock,
                    stock_after=product.stock,
                    reason=InventoryTransaction.Reason.INITIAL,
                    actor=request.user,
                    note="Initial stock on product creation",
                )
            messages.success(
                request,
                f"Product '{product.name}' created and listed under {seller.store_name}.",
            )
            return redirect("catalog:seller_product_list")
    else:
        form = SellerProductForm()

    return render(
        request,
        "seller/product_form.html",
        {
            "form": form,
            "is_edit": False,
            "seller": seller,
        },
    )


@approved_seller_required
def seller_product_edit_view(request, product_id: int):
    """
    Allow an approved seller to edit ONLY their own product, gallery, and variants.
    Triggers wishlist price-drop / restock notifications and inventory ledger logs.
    """
    seller = request.user.seller_profile
    product = get_object_or_404(Product, pk=product_id, seller=seller)
    gallery_form = ProductImageForm()
    variant_form = ProductVariantForm()

    if request.method == "POST":
        if "upload_gallery" in request.POST:
            gallery_form = ProductImageForm(request.POST, request.FILES)
            if gallery_form.is_valid():
                gallery_img = gallery_form.save(commit=False)
                gallery_img.product = product
                gallery_img.save()
                messages.success(request, "Gallery image uploaded.")
                return redirect("catalog:seller_product_edit", product_id=product.id)
            form = SellerProductForm(instance=product)
        elif "add_variant" in request.POST:
            variant_form = ProductVariantForm(request.POST, request.FILES)
            if variant_form.is_valid():
                variant = variant_form.save(commit=False)
                variant.product = product
                variant.save()
                if variant.stock > 0:
                    InventoryService.record_ledger_only(
                        product=product,
                        variant=variant,
                        quantity_change=variant.stock,
                        stock_after=variant.stock,
                        reason=InventoryTransaction.Reason.INITIAL,
                        actor=request.user,
                        note=f"Initial stock for variant '{variant.name}'",
                    )
                messages.success(request, f"Variant '{variant.name}' added.")
                return redirect("catalog:seller_product_edit", product_id=product.id)
            form = SellerProductForm(instance=product)
        else:
            old_price = product.price
            old_stock = product.stock
            form = SellerProductForm(request.POST, request.FILES, instance=product)
            if form.is_valid():
                updated = form.save()
                if updated.price < old_price:
                    NotificationService.notify_price_drop(updated, old_price, updated.price)
                if updated.stock != old_stock:
                    diff = updated.stock - old_stock
                    InventoryService.record_ledger_only(
                        product=updated,
                        quantity_change=diff,
                        stock_after=updated.stock,
                        reason=(
                            InventoryTransaction.Reason.RESTOCK
                            if diff > 0
                            else InventoryTransaction.Reason.MANUAL_ADJUSTMENT
                        ),
                        actor=request.user,
                        note="Stock updated via product edit form",
                    )
                    NotificationService.notify_restock(updated, old_stock, updated.stock)
                messages.success(request, f"Product '{product.name}' updated successfully.")
                return redirect("catalog:seller_product_list")
    else:
        form = SellerProductForm(instance=product)

    return render(
        request,
        "seller/product_form.html",
        {
            "form": form,
            "gallery_form": gallery_form,
            "variant_form": variant_form,
            "product": product,
            "variants": product.variants.all(),
            "is_edit": True,
            "seller": seller,
        },
    )


@approved_seller_required
@require_POST
def seller_variant_toggle_view(request, variant_id: int):
    """Toggle a variant active/inactive for the owning seller."""
    seller = request.user.seller_profile
    variant = get_object_or_404(ProductVariant, pk=variant_id, product__seller=seller)
    variant.is_active = not variant.is_active
    variant.save(update_fields=["is_active", "updated_at"])
    messages.info(
        request,
        f"Variant '{variant.name}' is now {'active' if variant.is_active else 'inactive'}.",
    )
    return redirect("catalog:seller_product_edit", product_id=variant.product_id)


@approved_seller_required
@require_POST
def seller_product_toggle_active_view(request, product_id: int):
    """Toggle product active/inactive status (soft deactivation)."""
    seller = request.user.seller_profile
    product = get_object_or_404(Product, pk=product_id, seller=seller)
    product.is_active = not product.is_active
    product.save(update_fields=["is_active", "updated_at"])
    state_label = "activated" if product.is_active else "deactivated (hidden from storefront)"
    messages.info(request, f"Product '{product.name}' has been {state_label}.")
    return redirect("catalog:seller_product_list")


@approved_seller_required
@require_POST
def seller_product_stock_update_view(request, product_id: int):
    """Update product inventory quantity for the owning seller and log ledger entry."""
    seller = request.user.seller_profile
    product = get_object_or_404(Product, pk=product_id, seller=seller)
    try:
        new_stock = int(request.POST.get("stock", "-1"))
        if new_stock < 0:
            raise ValueError
    except ValueError:
        messages.error(request, "Stock quantity must be a non-negative integer.")
        return redirect("catalog:seller_product_list")

    old_stock = product.stock
    diff = new_stock - old_stock
    product.stock = new_stock
    product.save(update_fields=["stock", "updated_at"])

    if diff != 0:
        InventoryService.record_ledger_only(
            product=product,
            quantity_change=diff,
            stock_after=new_stock,
            reason=(
                InventoryTransaction.Reason.RESTOCK
                if diff > 0
                else InventoryTransaction.Reason.MANUAL_ADJUSTMENT
            ),
            actor=request.user,
            note="Quick stock update from catalog table",
        )
        NotificationService.notify_restock(product, old_stock, new_stock)

    messages.success(request, f"Inventory for '{product.name}' updated to {product.stock} units.")
    return redirect("catalog:seller_product_list")


@approved_seller_required
@require_POST
def seller_gallery_image_delete_view(request, image_id: int):
    """Delete an additional gallery image owned by the current seller."""
    seller = request.user.seller_profile
    gallery_image = get_object_or_404(ProductImage, pk=image_id, product__seller=seller)
    product_id = gallery_image.product_id
    gallery_image.delete()
    messages.info(request, "Gallery image removed.")
    return redirect("catalog:seller_product_edit", product_id=product_id)


@approved_seller_required
def seller_inventory_ledger_view(request):
    """Low-stock, out-of-stock, manual adjustment, and immutable InventoryTransaction ledger."""
    seller = request.user.seller_profile
    products = list(
        Product.objects.filter(seller=seller).prefetch_related("variants").order_by("stock", "name")
    )
    low_stock_products = [p for p in products if 0 < p.total_available_stock <= p.low_stock_threshold]
    out_of_stock_products = [p for p in products if p.total_available_stock == 0]
    movements = (
        InventoryTransaction.objects.filter(product__seller=seller)
        .select_related("product", "variant", "actor")
        .order_by("-created_at", "-id")[:100]
    )

    return render(
        request,
        "seller/inventory_ledger.html",
        {
            "seller": seller,
            "products": products,
            "low_stock_products": low_stock_products,
            "out_of_stock_products": out_of_stock_products,
            "movements": movements,
            "reason_choices": [
                (InventoryTransaction.Reason.RESTOCK, "Restock Addition"),
                (InventoryTransaction.Reason.DAMAGE, "Damaged / Write-off (Negative)"),
                (InventoryTransaction.Reason.MANUAL_ADJUSTMENT, "Manual Stock Correction"),
            ],
        },
    )


@approved_seller_required
@require_POST
def seller_inventory_adjust_view(request):
    """Record a manual inventory adjustment (+/-) for a seller-owned product or variant."""
    seller = request.user.seller_profile
    product_id = request.POST.get("product_id")
    variant_id = request.POST.get("variant_id") or None
    reason = request.POST.get("reason", InventoryTransaction.Reason.RESTOCK)
    note = request.POST.get("note", "").strip()

    product = get_object_or_404(Product, pk=product_id, seller=seller)
    variant = None
    if variant_id:
        variant = get_object_or_404(ProductVariant, pk=variant_id, product=product)

    try:
        qty_change = int(request.POST.get("quantity_change", "0"))
        if reason == InventoryTransaction.Reason.DAMAGE and qty_change > 0:
            qty_change = -qty_change
        InventoryService.adjust_stock(
            product=product,
            variant=variant,
            quantity_change=qty_change,
            reason=reason,
            actor=request.user,
            note=note or "Seller inventory ledger adjustment",
        )
        messages.success(
            request,
            f"Inventory adjusted by {qty_change:+d} unit(s) for '{product.name}'.",
        )
    except (ValueError, InventoryError) as exc:
        messages.error(request, str(exc))

    return redirect("catalog:seller_inventory_ledger")
