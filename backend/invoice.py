"""
Digital Bill / GST Invoice generation for Dinely.

Builds a GST-style PDF invoice for a completed order (itemized lines, a
CGST/SGST breakdown, the Smart Coupon discount if one applied, and a
"scan to pay" UPI QR code), and can email that PDF to a customer.

Restaurant identity, GST and UPI details are read from environment
variables (see backend/.env.example) so a real deployment can swap them
without touching code - the same lazy-config pattern chatbot.py uses for
GEMINI_API_KEY. Nothing here is hard-coded secrets.
"""

import os
import io
import smtplib
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email import encoders

import qrcode
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_RIGHT
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image

import database

# ---------------------------------------------------------------------------
# Restaurant / GST / payment identity - override via backend/.env
# ---------------------------------------------------------------------------
RESTAURANT_NAME = os.environ.get("RESTAURANT_NAME", "Dinely")
RESTAURANT_ADDRESS = os.environ.get(
    "RESTAURANT_ADDRESS", "12 Ellora Park, Vadodara, Gujarat 390023, India"
)
RESTAURANT_PHONE = os.environ.get("RESTAURANT_PHONE", "+91 98765 43210")
RESTAURANT_GSTIN = os.environ.get("RESTAURANT_GSTIN", "24AAAAA0000A1Z5")
UPI_VPA = os.environ.get("UPI_VPA", "dinely@upi")

# Standard GST split for standalone (non-ITC) restaurants: 5% total.
CGST_RATE = 2.5
SGST_RATE = 2.5

# Brand colours (kept in sync with frontend/style.css design tokens)
_FOREST = colors.HexColor("#1E3A2C")
_GOLD = colors.HexColor("#C8962E")
_MUTED = colors.HexColor("#6E6455")
_PAPER_ALT = colors.HexColor("#F7F1E3")

SMTP_HOST = os.environ.get("SMTP_HOST")
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587"))
SMTP_USER = os.environ.get("SMTP_USER")
SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD")
SMTP_FROM = os.environ.get("SMTP_FROM") or SMTP_USER


# ---------------------------------------------------------------------------
# GST / totals breakdown
# ---------------------------------------------------------------------------

def compute_bill_breakdown(order):
    """
    order: a dict as returned by database.get_order().

    Menu prices are GST-inclusive (what the customer sees), so the taxable
    value and CGST/SGST are backed out of the payable amount rather than
    added on top of it.

    Only a PERCENT_OFF Smart Coupon is treated as a real monetary
    deduction here - a FREE_ITEM coupon is surfaced as a note instead,
    since the free item itself isn't added as an order line by
    database.create_order().
    """
    subtotal = round(order["totalBill"], 2)
    coupon = order.get("smartCoupon") or {}

    discount = 0.0
    discount_label = None
    free_item_note = None
    if coupon.get("available") and coupon.get("couponType") == "PERCENT_OFF":
        discount = round(coupon.get("estimatedSavings") or 0.0, 2)
        discount_label = f"{coupon['title']} ({coupon['value']}% off)"
    elif coupon.get("available") and coupon.get("couponType") == "FREE_ITEM":
        free_item_note = (
            f"Free {coupon['value']} included with this order "
            f"(Smart Coupon: {coupon['title']})"
        )

    net_payable = round(subtotal - discount, 2)
    taxable_value = round(net_payable / (1 + (CGST_RATE + SGST_RATE) / 100), 2)
    cgst = round(taxable_value * CGST_RATE / 100, 2)
    # SGST absorbs the rounding remainder so the three lines foot exactly
    # to net_payable.
    sgst = round(net_payable - taxable_value - cgst, 2)

    return {
        "subtotal": subtotal,
        "discount": discount,
        "discountLabel": discount_label,
        "freeItemNote": free_item_note,
        "taxableValue": taxable_value,
        "cgstRate": CGST_RATE,
        "cgst": cgst,
        "sgstRate": SGST_RATE,
        "sgst": sgst,
        "netPayable": net_payable,
    }


# ---------------------------------------------------------------------------
# QR code
# ---------------------------------------------------------------------------

def _build_upi_qr(order, breakdown):
    """A 'scan to pay' UPI QR code encoding the restaurant's VPA and the
    order's net payable amount."""
    upi_uri = (
        f"upi://pay?pa={UPI_VPA}"
        f"&pn={RESTAURANT_NAME.replace(' ', '%20')}"
        f"&am={breakdown['netPayable']:.2f}"
        f"&cu=INR"
        f"&tn=Invoice%20{order['orderId']}"
    )
    qr = qrcode.QRCode(border=2, box_size=8)
    qr.add_data(upi_uri)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#1E3A2C", back_color="white")

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf


# ---------------------------------------------------------------------------
# PDF generation
# ---------------------------------------------------------------------------

def generate_invoice_pdf(order_number):
    """Returns a BytesIO of the invoice PDF, or None if the order doesn't
    exist."""
    order = database.get_order(order_number)
    if not order:
        return None

    breakdown = compute_bill_breakdown(order)
    qr_buf = _build_upi_qr(order, breakdown)

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        title=f"Invoice {order['orderId']}",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "RestTitle", parent=styles["Title"], textColor=_FOREST,
        fontSize=20, leading=24, spaceAfter=0,
    )
    small_muted = ParagraphStyle(
        "SmallMuted", parent=styles["Normal"], textColor=_MUTED,
        fontSize=9, leading=13,
    )
    invoice_label = ParagraphStyle(
        "InvLabel", parent=styles["Normal"], alignment=TA_RIGHT,
        textColor=_FOREST, fontSize=13, fontName="Helvetica-Bold",
    )
    invoice_meta = ParagraphStyle(
        "InvMeta", parent=styles["Normal"], alignment=TA_RIGHT,
        textColor=_MUTED, fontSize=9, leading=13,
    )

    story = []

    # --- Header: restaurant name / "TAX INVOICE" -------------------------
    header_table = Table(
        [[Paragraph(RESTAURANT_NAME, title_style), Paragraph("TAX INVOICE", invoice_label)]],
        colWidths=[100 * mm, 72 * mm],
    )
    header_table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story.append(header_table)
    story.append(Spacer(1, 3 * mm))

    # --- Meta row: address/GSTIN vs invoice no/date -----------------------
    meta_table = Table(
        [[
            Paragraph(
                f"{RESTAURANT_ADDRESS}<br/>Phone: {RESTAURANT_PHONE}<br/>GSTIN: {RESTAURANT_GSTIN}",
                small_muted,
            ),
            Paragraph(
                f"Invoice No: {order['orderId']}<br/>Date: {order['orderDate']}",
                invoice_meta,
            ),
        ]],
        colWidths=[100 * mm, 72 * mm],
    )
    story.append(meta_table)
    story.append(Spacer(1, 8 * mm))

    # --- Line items ---------------------------------------------------
    rows = [["#", "Item", "Qty", "Rate (Rs.)", "Amount (Rs.)"]]
    for i, item in enumerate(order["items"], start=1):
        amount = item["price"] * item["quantity"]
        rows.append([
            str(i), item["name"], str(item["quantity"]),
            f"{item['price']:.2f}", f"{amount:.2f}",
        ])

    items_table = Table(rows, colWidths=[10 * mm, 82 * mm, 18 * mm, 30 * mm, 32 * mm], repeatRows=1)
    items_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), _FOREST),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9.5),
        ("ALIGN", (2, 0), (-1, -1), "RIGHT"),
        ("ALIGN", (0, 0), (0, -1), "CENTER"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, _PAPER_ALT]),
        ("LINEBELOW", (0, 0), (-1, 0), 0.5, _FOREST),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (1, 0), (1, -1), 8),
    ]))
    story.append(items_table)
    story.append(Spacer(1, 6 * mm))

    # --- Totals / GST breakdown -----------------------------------------
    totals_rows = [["Subtotal", f"Rs. {breakdown['subtotal']:.2f}"]]
    if breakdown["discount"]:
        totals_rows.append([f"Discount - {breakdown['discountLabel']}", f"- Rs. {breakdown['discount']:.2f}"])
    totals_rows.append(["Taxable Value", f"Rs. {breakdown['taxableValue']:.2f}"])
    totals_rows.append([f"CGST @ {breakdown['cgstRate']}%", f"Rs. {breakdown['cgst']:.2f}"])
    totals_rows.append([f"SGST @ {breakdown['sgstRate']}%", f"Rs. {breakdown['sgst']:.2f}"])
    totals_rows.append(["Grand Total", f"Rs. {breakdown['netPayable']:.2f}"])

    totals_table = Table(totals_rows, colWidths=[100 * mm, 42 * mm], hAlign="RIGHT")
    totals_table.setStyle(TableStyle([
        ("FONTSIZE", (0, 0), (-1, -1), 9.5),
        ("ALIGN", (1, 0), (1, -1), "RIGHT"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("TEXTCOLOR", (0, 0), (-1, -2), _MUTED),
        ("LINEABOVE", (0, -1), (-1, -1), 1, _FOREST),
        ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, -1), (-1, -1), 12),
        ("TEXTCOLOR", (0, -1), (-1, -1), _FOREST),
        ("TOPPADDING", (0, -1), (-1, -1), 8),
    ]))
    story.append(totals_table)

    if breakdown["freeItemNote"]:
        story.append(Spacer(1, 4 * mm))
        story.append(Paragraph(f"<i>{breakdown['freeItemNote']}</i>", small_muted))

    story.append(Spacer(1, 10 * mm))

    # --- QR code + footer -------------------------------------------------
    qr_image = Image(qr_buf, width=28 * mm, height=28 * mm)
    footer_note = Paragraph(
        "Scan to pay via UPI<br/><b>Thank you for dining with us!</b><br/>"
        "This is a computer-generated invoice and does not require a signature.",
        small_muted,
    )
    footer_table = Table([[qr_image, footer_note]], colWidths=[32 * mm, 110 * mm])
    footer_table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
    story.append(footer_table)

    doc.build(story)
    buf.seek(0)
    return buf


# ---------------------------------------------------------------------------
# Email delivery
# ---------------------------------------------------------------------------

def send_invoice_email(order_number, to_email):
    """
    Emails the PDF invoice for `order_number` to `to_email`.

    Raises RuntimeError if SMTP isn't configured (mirrors chatbot.py's
    lazy-config-check pattern for GEMINI_API_KEY, so the app can still boot
    and serve the rest of the site without a mail server set up), and
    ValueError if the order doesn't exist.
    """
    if not SMTP_HOST or not SMTP_USER or not SMTP_PASSWORD:
        raise RuntimeError(
            "Email isn't configured. Add SMTP_HOST, SMTP_USER and "
            "SMTP_PASSWORD to backend/.env (see .env.example)."
        )

    order = database.get_order(order_number)
    if not order:
        raise ValueError("Order not found.")

    pdf_buf = generate_invoice_pdf(order_number)

    msg = MIMEMultipart()
    msg["Subject"] = f"Your invoice from {RESTAURANT_NAME} - Order {order['orderId']}"
    msg["From"] = SMTP_FROM
    msg["To"] = to_email
    msg.attach(MIMEText(
        f"Hi,\n\nThanks for dining with {RESTAURANT_NAME}! "
        f"Your invoice for order {order['orderId']} is attached.\n\n"
        f"See you again soon!",
        "plain",
    ))

    attachment = MIMEBase("application", "pdf")
    attachment.set_payload(pdf_buf.read())
    encoders.encode_base64(attachment)
    attachment.add_header(
        "Content-Disposition", f"attachment; filename=invoice-{order['orderId']}.pdf"
    )
    msg.attach(attachment)

    with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
        server.starttls()
        server.login(SMTP_USER, SMTP_PASSWORD)
        server.send_message(msg)
