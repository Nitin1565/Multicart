"""
Views for public marketplace catalog browsing, seller storefront,
customer reviews, and seller-isolated product CRUD.
"""
from decimal import Decimal, InvalidOperation
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from apps.accounts.models import SellerProfile
from apps.catalog.forms import ProductImageForm, ReviewForm, SellerProductForm
from apps.catalog.models import Category, Product, ProductImage, Review
from apps.core.permissions import approved_seller_required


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
    seller filter, price range filter, in-stock filter, and sorting.
    """
    products_qs = _base_public_products_queryset()

    query = request.GET.get("q", "").strip()
    category_slug = request.GET.get("category", "").strip()
    seller_slug = request.GET.get("seller", "").strip()
    min_price = request.GET.get("min_price", "").strip()
    max_price = request.GET.get("max_price", "").strip()
    in_stock_only = request.GET.get("in_stock") == "1"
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

    if in_stock_only:
        products_qs = products_qs.filter(stock__gt=0)

    sort_map = {
        "newest": "-created_at",
        "price_asc": "price",
        "price_desc": "-price",
        "name_asc": "name",
    }
    products_qs = products_qs.order_by(sort_map.get(sort_by, "-created_at"))

    paginator = Paginator(products_qs, 12)
    page_obj = paginator.get_page(request.GET.get("page"))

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
            "in_stock_only": in_stock_only,
            "sort_by": sort_by,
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
    """Public product detail page with gallery, seller card, stock state, and reviews."""
    product = get_object_or_404(
        _base_public_products_queryset(),
        slug=slug,
    )
    gallery_images = product.gallery_images.all()
    reviews = product.reviews.select_related("customer").all()
    related_products = (
        _base_public_products_queryset()
        .filter(category=product.category)
        .exclude(pk=product.pk)[:4]
    )

    user_review = None
    if request.user.is_authenticated:
        user_review = reviews.filter(customer=request.user).first()

    review_form = ReviewForm(instance=user_review)

    return render(
        request,
        "catalog/product_detail.html",
        {
            "product": product,
            "gallery_images": gallery_images,
            "reviews": reviews,
            "related_products": related_products,
            "review_form": review_form,
            "user_review": user_review,
        },
    )


@login_required
@require_POST
def submit_review_view(request, slug: str):
    """Create or update a customer review on a product."""
    product = get_object_or_404(_base_public_products_queryset(), slug=slug)
    existing_review = Review.objects.filter(customer=request.user, product=product).first()
    form = ReviewForm(request.POST, instance=existing_review)

    if form.is_valid():
        review = form.save(commit=False)
        review.customer = request.user
        review.product = product

        # Check if customer has purchased this product in any non-cancelled order
        is_verified = False
        try:
            from apps.orders.models import OrderItem

            is_verified = OrderItem.objects.filter(
                seller_order__order__customer=request.user,
                product=product,
            ).exclude(seller_order__status__in=["CANCELLED", "REJECTED"]).exists()
        except Exception:
            pass

        review.is_verified_purchase = is_verified
        review.save()
        messages.success(request, "Thank you! Your product review has been saved.")
    else:
        messages.error(request, "Please provide a valid rating (1–5) and review comment.")

    return redirect("catalog:product_detail", slug=product.slug)


# ==============================================================================
# Seller-Owned Product CRUD Views (Strictly Isolated by request.user.seller_profile)
# ==============================================================================


@approved_seller_required
def seller_product_list_view(request):
    """List only the logged-in seller's own products."""
    seller = request.user.seller_profile
    products_qs = (
        Product.objects.filter(seller=seller)
        .select_related("category")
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
    """Allow an approved seller to create a new product under their own SellerProfile."""
    seller = request.user.seller_profile
    if request.method == "POST":
        form = SellerProductForm(request.POST, request.FILES)
        if form.is_valid():
            product = form.save(commit=False)
            product.seller = seller
            product.save()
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
    Allow an approved seller to edit ONLY their own product.
    Enforces ownership via queryset filter (seller=request.user.seller_profile).
    """
    seller = request.user.seller_profile
    product = get_object_or_404(Product, pk=product_id, seller=seller)
    gallery_form = ProductImageForm()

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
        else:
            form = SellerProductForm(request.POST, request.FILES, instance=product)
            if form.is_valid():
                form.save()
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
            "product": product,
            "is_edit": True,
            "seller": seller,
        },
    )


@approved_seller_required
@require_POST
def seller_product_toggle_active_view(request, product_id: int):
    """
    Toggle product active/inactive status (soft deactivation).
    Never deletes products referenced by historical orders.
    """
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
    """Update product inventory quantity for the owning seller."""
    seller = request.user.seller_profile
    product = get_object_or_404(Product, pk=product_id, seller=seller)
    try:
        new_stock = int(request.POST.get("stock", "-1"))
        if new_stock < 0:
            raise ValueError
    except ValueError:
        messages.error(request, "Stock quantity must be a non-negative integer.")
        return redirect("catalog:seller_product_list")

    product.stock = new_stock
    product.save(update_fields=["stock", "updated_at"])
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
