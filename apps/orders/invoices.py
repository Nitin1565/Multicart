"""PDF Invoice and Seller Packing Slip generator powered by ReportLab."""
import io
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from apps.orders.models import Order, SellerOrder


def build_customer_invoice_pdf(order: Order) -> bytes:
    """Generate a downloadable PDF Invoice for a customer's Parent Order."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=16 * mm,
        leftMargin=16 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=f"Invoice-{order.order_number}",
    )
    styles = getSampleStyleSheet()
    elements = []

    elements.append(Paragraph("<b>MultiCart Marketplace — Tax / Order Invoice</b>", styles["Title"]))
    elements.append(Spacer(1, 6))

    invoice_num = f"INV-{order.order_number}"
    meta_data = [
        ["Invoice Number:", invoice_num, "Parent Order #:", order.order_number],
        ["Order Date:", order.created_at.strftime("%Y-%m-%d %H:%M"), "Payment Method:", order.get_payment_method_display()],
        ["Payment Status:", order.get_payment_status_display(), "Order Status:", order.get_order_status_display()],
        ["Customer:", order.shipping_full_name, "Phone / Email:", f"{order.shipping_phone} / {order.shipping_email}"],
    ]
    meta_table = Table(meta_data, colWidths=[34 * mm, 55 * mm, 32 * mm, 57 * mm])
    meta_table.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F5F4F0")),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    elements.append(meta_table)
    elements.append(Spacer(1, 8))
    elements.append(
        Paragraph(
            f"<b>Shipping Destination:</b> {order.formatted_shipping_address}",
            styles["Normal"],
        )
    )
    elements.append(Spacer(1, 10))

    # Line items grouped by seller
    rows = [["Seller Store", "Product / Variant", "SKU", "Qty", "Unit Price", "Line Total"]]
    for so in order.seller_orders.select_related("seller").prefetch_related("items").all():
        for item in so.items.all():
            pname = item.product_name_snapshot
            if item.variant_name_snapshot:
                pname = f"{pname} ({item.variant_name_snapshot})"
            rows.append(
                [
                    so.seller.store_name[:22],
                    pname[:34],
                    item.product_sku_snapshot[:16],
                    str(item.quantity),
                    f"INR {item.unit_price:.2f}",
                    f"INR {item.line_total:.2f}",
                ]
            )

    item_table = Table(rows, colWidths=[34 * mm, 54 * mm, 28 * mm, 12 * mm, 24 * mm, 26 * mm])
    item_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#24324A")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("ALIGN", (3, 0), (5, -1), "RIGHT"),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    elements.append(item_table)
    elements.append(Spacer(1, 10))

    summary_rows = [
        ["Items Subtotal:", f"INR {order.subtotal:.2f}"],
        ["Shipping Total:", f"INR {order.shipping_total:.2f}"],
        ["Configured Tax:", f"INR {order.tax_total:.2f}"],
        [
            f"Coupon Discount ({order.coupon_code_snapshot or 'None'}):",
            f"-INR {order.discount_total:.2f}",
        ],
        ["Grand Total:", f"INR {order.grand_total:.2f}"],
    ]
    sum_table = Table(summary_rows, colWidths=[130 * mm, 48 * mm])
    sum_table.setStyle(
        TableStyle(
            [
                ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9.5),
                ("LINEABOVE", (0, -1), (-1, -1), 1, colors.HexColor("#24324A")),
                ("PADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    elements.append(sum_table)
    doc.build(elements)
    return buffer.getvalue()


def build_seller_packing_slip_pdf(seller_order: SellerOrder) -> bytes:
    """Generate a downloadable PDF Packing Slip for a seller's independent sub-order."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=16 * mm,
        leftMargin=16 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=f"PackingSlip-{seller_order.seller_order_number}",
    )
    styles = getSampleStyleSheet()
    elements = []

    elements.append(
        Paragraph(
            f"<b>{seller_order.seller.store_name} — Seller Packing Slip</b>",
            styles["Title"],
        )
    )
    elements.append(Spacer(1, 6))

    parent = seller_order.order
    info_rows = [
        ["Seller Sub-Order #:", seller_order.seller_order_number, "Parent Order #:", parent.order_number],
        ["Fulfillment Status:", seller_order.get_status_display(), "Date:", seller_order.created_at.strftime("%Y-%m-%d")],
        ["Ship To:", parent.shipping_full_name, "Contact Phone:", parent.shipping_phone],
    ]
    info_table = Table(info_rows, colWidths=[36 * mm, 56 * mm, 32 * mm, 54 * mm])
    info_table.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F5F4F0")),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    elements.append(info_table)
    elements.append(Spacer(1, 8))
    elements.append(Paragraph(f"<b>Delivery Address:</b> {parent.formatted_shipping_address}", styles["Normal"]))
    elements.append(Spacer(1, 10))

    rows = [["SKU", "Product / Variant", "Qty", "Unit Price", "Line Total"]]
    for item in seller_order.items.all():
        pname = item.product_name_snapshot
        if item.variant_name_snapshot:
            pname = f"{pname} ({item.variant_name_snapshot})"
        rows.append(
            [
                item.product_sku_snapshot[:20],
                pname[:42],
                str(item.quantity),
                f"INR {item.unit_price:.2f}",
                f"INR {item.line_total:.2f}",
            ]
        )

    item_table = Table(rows, colWidths=[34 * mm, 76 * mm, 14 * mm, 26 * mm, 28 * mm])
    item_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#24324A")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("ALIGN", (2, 0), (4, -1), "RIGHT"),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    elements.append(item_table)
    elements.append(Spacer(1, 10))
    elements.append(
        Paragraph(
            f"<b>Sub-Order Total:</b> INR {seller_order.subtotal:.2f} | "
            f"<b>Discount:</b> INR {seller_order.discount_amount:.2f} | "
            f"<b>Commission ({seller_order.commission_rate}%):</b> INR {seller_order.commission_amount:.2f} | "
            f"<b>Net Seller Earnings:</b> INR {seller_order.seller_net_amount:.2f}",
            styles["Normal"],
        )
    )

    doc.build(elements)
    return buffer.getvalue()
