"""
Management command `seed_multicart`:
Populates MultiCart with a complete, repeatable demonstration dataset:
- PlatformSetting (10.00% commission)
- 1 Admin user (`admin` / `AdminPass123!`)
- 3 Approved Sellers (`seller_a`, `seller_b`, `seller_c` / `SellerPass123!`)
- 1 Pending Seller (`seller_pending` / `SellerPass123!`)
- 2 Customers (`customer_demo`, `customer_two` / `CustomerPass123!`)
- 5 Categories & 12 Products with generated product images (including the exact
  Keyboard ₹2,000 + Mouse ₹500 + Headphones ₹1,500 + Monitor ₹8,000 demo scenario)
- 1 Completed/Split 3-Seller Parent Order (₹12,000 -> ₹2,500 + ₹1,500 + ₹8,000)
- 1 Pre-loaded 3-Seller Cart on `customer_two` ready for live 1-click checkout demo
"""
from decimal import Decimal
import io
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.db import transaction
from PIL import Image, ImageDraw
from apps.accounts.models import SellerProfile, User
from apps.cart.services import CartService
from apps.catalog.models import Category, Product, Review
from apps.core.models import PlatformSetting
from apps.orders.models import Order, SellerOrder
from apps.orders.services import CheckoutService, OrderStatusService


def _generate_card_image(title: str, bg_color: tuple[int, int, int]) -> ContentFile:
    """Create a clean 600x420 PNG product illustration using Pillow."""
    img = Image.new("RGB", (600, 420), color=bg_color)
    draw = ImageDraw.Draw(img)
    # Decorative frame
    draw.rectangle([24, 24, 576, 396], outline=(255, 255, 255), width=3)
    draw.text((48, 180), "MULTICART VERIFIED PRODUCT", fill=(219, 234, 254))
    draw.text((48, 215), title[:38], fill=(255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    safe_name = "".join(c if c.isalnum() else "_" for c in title.lower())[:30]
    return ContentFile(buf.getvalue(), name=f"{safe_name}.png")


class Command(BaseCommand):
    help = "Seed MultiCart with demo sellers, categories, 12 products, and multi-seller split orders."

    @transaction.atomic
    def handle(self, *args, **options):
        self.stdout.write(self.style.MIGRATE_HEADING("Seeding MultiCart demonstration dataset..."))

        # 1. Platform Settings
        setting = PlatformSetting.get_solo()
        setting.commission_percent = Decimal("10.00")
        setting.default_shipping_fee = Decimal("0.00")
        setting.free_shipping_threshold = Decimal("500.00")
        setting.save()

        # 2. Admin User
        admin_user, created = User.objects.get_or_create(
            username="admin",
            defaults={
                "email": "admin@multicart.demo",
                "first_name": "Platform",
                "last_name": "Administrator",
                "role": User.Role.ADMIN,
                "is_staff": True,
                "is_superuser": True,
            },
        )
        if created:
            admin_user.set_password("AdminPass123!")
            admin_user.save()

        # 3. Approved Sellers A, B, C + 1 Pending Seller
        sellers_spec = [
            (
                "seller_a",
                "sellera@multicart.demo",
                "Aarav",
                "Mehta",
                "Seller A — Apex Peripherals",
                "Premier mechanical keyboards, precision gaming mice, and high-speed storage.",
                SellerProfile.ApprovalStatus.APPROVED,
            ),
            (
                "seller_b",
                "sellerb@multicart.demo",
                "Divya",
                "Kapoor",
                "Seller B — SonicWave Audio",
                "Studio-grade headphones, microphones, and acoustic equipment.",
                SellerProfile.ApprovalStatus.APPROVED,
            ),
            (
                "seller_c",
                "sellerc@multicart.demo",
                "Rohan",
                "Deshmukh",
                "Seller C — VisionPro Displays",
                "Professional 4K UHD monitors, ultrawide displays, and streaming gear.",
                SellerProfile.ApprovalStatus.APPROVED,
            ),
            (
                "seller_pending",
                "pending@multicart.demo",
                "Nikhil",
                "Rao",
                "Nova Smart Home (Pending)",
                "Upcoming smart home automation store awaiting admin verification.",
                SellerProfile.ApprovalStatus.PENDING,
            ),
        ]

        sellers_map: dict[str, SellerProfile] = {}
        for uname, email, fname, lname, store_name, desc, status in sellers_spec:
            u, u_created = User.objects.get_or_create(
                username=uname,
                defaults={
                    "email": email,
                    "first_name": fname,
                    "last_name": lname,
                    "phone": "9876500001",
                    "role": User.Role.SELLER,
                },
            )
            if u_created:
                u.set_password("SellerPass123!")
                u.save()

            sp, _ = SellerProfile.objects.get_or_create(
                user=u,
                defaults={
                    "store_name": store_name,
                    "description": desc,
                    "phone": "9876500001",
                    "business_address": "Tech Park Phase 2, Bengaluru, Karnataka",
                    "gst_number": "29AABCU9603R1ZM",
                    "approval_status": status,
                },
            )
            if sp.approval_status != status:
                sp.approval_status = status
                sp.save()
            sellers_map[uname] = sp

        # 4. Customers
        customer_demo, c1_created = User.objects.get_or_create(
            username="customer_demo",
            defaults={
                "email": "customer@multicart.demo",
                "first_name": "Priya",
                "last_name": "Sharma",
                "phone": "9845012345",
                "role": User.Role.CUSTOMER,
                "address_line1": "742 Evergreen Terrace, Indiranagar",
                "address_line2": "100 Feet Road",
                "city": "Bengaluru",
                "state": "Karnataka",
                "postal_code": "560038",
                "country": "India",
            },
        )
        if c1_created:
            customer_demo.set_password("CustomerPass123!")
            customer_demo.save()

        customer_two, c2_created = User.objects.get_or_create(
            username="customer_two",
            defaults={
                "email": "customer2@multicart.demo",
                "first_name": "Aditya",
                "last_name": "Verma",
                "phone": "9820098200",
                "role": User.Role.CUSTOMER,
                "address_line1": "15 Marine Drive",
                "address_line2": "Nariman Point",
                "city": "Mumbai",
                "state": "Maharashtra",
                "postal_code": "400021",
                "country": "India",
            },
        )
        if c2_created:
            customer_two.set_password("CustomerPass123!")
            customer_two.save()

        # 5. Categories
        categories_spec = [
            ("Keyboards & Mice", "Mechanical keyboards, wireless mice, and desk accessories."),
            ("Headphones & Audio", "Studio headphones, earbuds, soundbars, and microphones."),
            ("Monitors & Displays", "4K UHD monitors, curved ultrawide displays, and mounts."),
            ("Storage & Components", "High-speed NVMe SSDs and workstation hardware."),
            ("Webcams & Streaming", "Full HD and 4K webcams and creator accessories."),
        ]
        cat_map: dict[str, Category] = {}
        for cname, cdesc in categories_spec:
            cat, _ = Category.objects.get_or_create(
                name=cname,
                defaults={"description": cdesc, "is_active": True},
            )
            cat_map[cname] = cat

        # 6. Products (12 Products across Seller A, Seller B, Seller C)
        products_spec = [
            # Exact 4 products from Master Prompt Section 1:
            (
                "seller_a",
                "Keyboards & Mice",
                "Mechanical Keyboard",
                "SA-KB-2000",
                "Tactile hot-swappable RGB mechanical keyboard with aircraft-grade aluminum frame.",
                Decimal("2000.00"),
                25,
                (30, 58, 138),
            ),
            (
                "seller_a",
                "Keyboards & Mice",
                "Wireless Mouse",
                "SA-MS-0500",
                "Ultra-lightweight dual-mode 2.4GHz and Bluetooth optical wireless mouse.",
                Decimal("500.00"),
                40,
                (37, 99, 235),
            ),
            (
                "seller_b",
                "Headphones & Audio",
                "Headphones",
                "SB-HP-1500",
                "Over-ear studio monitor headphones with active noise cancellation and 40h battery.",
                Decimal("1500.00"),
                20,
                (15, 118, 110),
            ),
            (
                "seller_c",
                "Monitors & Displays",
                "Monitor",
                "SC-MN-8000",
                "27-inch 4K UHD IPS professional display with 99% sRGB and USB-C power delivery.",
                Decimal("8000.00"),
                15,
                (67, 56, 202),
            ),
            # 8 Additional Marketplace Products:
            (
                "seller_a",
                "Keyboards & Mice",
                "Ergonomic Memory Foam Wrist Rest",
                "SA-WR-0750",
                "Cooling gel-infused memory foam wrist rest for full-size mechanical keyboards.",
                Decimal("750.00"),
                30,
                (30, 64, 175),
            ),
            (
                "seller_a",
                "Storage & Components",
                "Apex Pro 1TB NVMe Gen4 SSD",
                "SA-SSD-6500",
                "7000 MB/s read speed PCIe 4.0 M.2 NVMe solid state drive with graphene heatsink.",
                Decimal("6500.00"),
                15,
                (17, 24, 39),
            ),
            (
                "seller_b",
                "Headphones & Audio",
                "SonicWave USB-C Studio Condenser Mic",
                "SB-MIC-3200",
                "Cardioid condenser microphone with built-in pop filter and zero-latency monitoring.",
                Decimal("3200.00"),
                12,
                (13, 148, 136),
            ),
            (
                "seller_b",
                "Headphones & Audio",
                "AcousticBar 40W Desktop Soundbar",
                "SB-SB-2800",
                "Compact desktop soundbar with dual passive radiators and Bluetooth 5.3.",
                Decimal("2800.00"),
                18,
                (5, 150, 105),
            ),
            (
                "seller_b",
                "Headphones & Audio",
                "SonicBuds ANC True Wireless Earbuds",
                "SB-TWS-1999",
                "Low-latency wireless earbuds with transparency mode and wireless charging case.",
                Decimal("1999.00"),
                35,
                (4, 120, 87),
            ),
            (
                "seller_c",
                "Monitors & Displays",
                "VisionPro 34-inch Ultrawide WQHD Curved Display",
                "SC-UW-18500",
                "21:9 ultrawide 144Hz curved productivity and gaming monitor with PIP/PBP.",
                Decimal("18500.00"),
                8,
                (79, 70, 229),
            ),
            (
                "seller_c",
                "Monitors & Displays",
                "Heavy-Duty Dual Monitor Gas Spring Arm",
                "SC-ARM-2400",
                "Full-motion ergonomic desk mount supporting two 17 to 32 inch VESA displays.",
                Decimal("2400.00"),
                22,
                (55, 48, 163),
            ),
            (
                "seller_c",
                "Webcams & Streaming",
                "StreamCam 1080p 60FPS Auto-Focus Webcam",
                "SC-CAM-3500",
                "Full HD glass lens webcam with dual stereo mics and privacy shutter.",
                Decimal("3500.00"),
                14,
                (91, 33, 182),
            ),
        ]

        products_by_sku: dict[str, Product] = {}
        for seller_key, cat_name, pname, sku, pdesc, price, stock, color in products_spec:
            prod = Product.objects.filter(sku=sku).first()
            if not prod:
                prod = Product(
                    seller=sellers_map[seller_key],
                    category=cat_map[cat_name],
                    name=pname,
                    sku=sku,
                    description=pdesc,
                    price=price,
                    stock=stock,
                    is_active=True,
                    is_approved_by_admin=True,
                )
                prod.image.save(
                    f"{sku.lower()}.png",
                    _generate_card_image(f"{pname} - INR {price}", color),
                    save=False,
                )
                prod.save()
            products_by_sku[sku] = prod

        # 7. Create Demo Multi-Vendor Order for `customer_demo` if not already created
        if not Order.objects.filter(idempotency_key="seed-demo-3seller-order-001").exists():
            CartService.clear_cart(customer_demo)
            CartService.add_product(customer_demo, products_by_sku["SA-KB-2000"].id, quantity=1)
            CartService.add_product(customer_demo, products_by_sku["SA-MS-0500"].id, quantity=1)
            CartService.add_product(customer_demo, products_by_sku["SB-HP-1500"].id, quantity=1)
            CartService.add_product(customer_demo, products_by_sku["SC-MN-8000"].id, quantity=1)

            demo_order = CheckoutService.execute_checkout(
                customer=customer_demo,
                address_data={
                    "full_name": customer_demo.full_name,
                    "email": customer_demo.email,
                    "phone": customer_demo.phone,
                    "address_line1": customer_demo.address_line1,
                    "address_line2": customer_demo.address_line2,
                    "city": customer_demo.city,
                    "state": customer_demo.state,
                    "postal_code": customer_demo.postal_code,
                    "country": customer_demo.country,
                    "order_notes": "Demonstration 3-seller split order (₹12,000 total)",
                },
                payment_method=Order.PaymentMethod.COD,
                idempotency_key="seed-demo-3seller-order-001",
            )

            # Advance Seller A's sub-order to SHIPPED so PARTIALLY_FULFILLED is visible
            so_a = SellerOrder.objects.get(order=demo_order, seller=sellers_map["seller_a"])
            OrderStatusService.update_status_by_seller(
                sellers_map["seller_a"], so_a.id, SellerOrder.Status.ACCEPTED
            )
            OrderStatusService.update_status_by_seller(
                sellers_map["seller_a"], so_a.id, SellerOrder.Status.PROCESSING
            )
            OrderStatusService.update_status_by_seller(
                sellers_map["seller_a"],
                so_a.id,
                SellerOrder.Status.SHIPPED,
                carrier_name="BlueDart Express",
                tracking_number="BD-MULTICART-9001IN",
            )

        # 8. Pre-load `customer_demo` and `customer_two` carts with the 4-item, 3-seller combo
        # so logging in as `customer_demo` or `customer_two` shows a ready-to-checkout 3-seller cart!
        for cust in (customer_demo, customer_two):
            CartService.clear_cart(cust)
            CartService.add_product(cust, products_by_sku["SA-KB-2000"].id, quantity=1)
            CartService.add_product(cust, products_by_sku["SA-MS-0500"].id, quantity=1)
            CartService.add_product(cust, products_by_sku["SB-HP-1500"].id, quantity=1)
            CartService.add_product(cust, products_by_sku["SC-MN-8000"].id, quantity=1)

        # 9. Seed Verified Customer Reviews
        Review.objects.get_or_create(
            customer=customer_demo,
            product=products_by_sku["SA-KB-2000"],
            defaults={
                "rating": 5,
                "comment": "Crisp tactile switches and solid build quality from Seller A!",
                "is_verified_purchase": True,
            },
        )
        Review.objects.get_or_create(
            customer=customer_demo,
            product=products_by_sku["SB-HP-1500"],
            defaults={
                "rating": 5,
                "comment": "Incredible noise cancellation and fast fulfillment by Seller B.",
                "is_verified_purchase": True,
            },
        )
        Review.objects.get_or_create(
            customer=customer_demo,
            product=products_by_sku["SC-MN-8000"],
            defaults={
                "rating": 5,
                "comment": "Crystal clear 4K panel. MultiCart split my order across 3 sellers seamlessly!",
                "is_verified_purchase": True,
            },
        )

        self.stdout.write(
            self.style.SUCCESS(
                "Successfully seeded MultiCart! "
                "Demo credentials: admin / AdminPass123!, seller_a / SellerPass123!, customer_demo / CustomerPass123!"
            )
        )
