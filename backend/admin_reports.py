"""
Admin Analytics exports - CSV (orders) and PDF (full analytics report).

Kept as its own module, same as invoice.py handles the customer-facing PDF,
so app.py's routes stay thin and this logic is easy to find/test on its own.
"""

import io
import csv

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer

import database

_FOREST = colors.HexColor("#1E3A2C")
_GOLD = colors.HexColor("#C8962E")
_MUTED = colors.HexColor("#6E6455")
_PAPER_ALT = colors.HexColor("#F7F1E3")


def generate_orders_csv(start_date=None, end_date=None):
    """Returns a StringIO of a CSV export of orders, optionally scoped to a
    date range - one row per order (items are summarised into one cell
    rather than exploded into separate rows, so it stays one-row-per-order
    for easy spreadsheet use)."""
    orders = database.get_orders_for_export(start_date, end_date)

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "Order ID", "Date", "Type", "Status", "Total (INR)", "Customer Phone",
        "Payment Method", "Payment Status", "Assigned Staff", "Items",
    ])
    for o in orders:
        writer.writerow([
            o["orderId"], o["orderDate"], o["orderType"], o["status"], o["total"],
            o["customerPhone"], o["paymentMethod"], o["paymentStatus"],
            o["assignedStaff"], o["items"],
        ])
    buf.seek(0)
    return buf


def _table_style(header_bg=_FOREST):
    return TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), header_bg),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, _PAPER_ALT]),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#D8CFB8")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
    ])


def generate_analytics_pdf(start_date=None, end_date=None):
    """Returns a BytesIO of a one-shot PDF snapshot of the Admin Analytics
    dashboard: revenue totals, top/bottom sellers, peak hour, staff
    performance, and table utilization - all for the same window the admin
    was looking at when they clicked Export."""
    summary = database.get_analytics_summary(start_date, end_date)
    staff_perf = database.get_staff_performance(start_date, end_date)
    table_util = database.get_table_utilization(start_date, end_date)

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        title="Dinely - Analytics Report",
        author="Dinely Admin",
        pagesize=A4,
        leftMargin=15 * mm,
        rightMargin=15 * mm,
        topMargin=15 * mm,
        bottomMargin=15 * mm,
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("RepTitle", parent=styles["Title"], textColor=_FOREST, fontSize=18, leading=22)
    section_style = ParagraphStyle("RepSection", parent=styles["Heading2"], textColor=_FOREST, fontSize=12, spaceBefore=10, spaceAfter=4)
    muted_style = ParagraphStyle("RepMuted", parent=styles["Normal"], textColor=_MUTED, fontSize=9, leading=13)
    body_style = ParagraphStyle("RepBody", parent=styles["Normal"], fontSize=9, leading=13)

    story = [Paragraph("The Spice House &mdash; Analytics Report", title_style)]

    date_range = summary["dateRange"]
    if date_range["isCustom"]:
        range_note = f"Custom range: {date_range['start']} to {date_range['end']}"
    else:
        range_note = "Default view: last 14 days (daily) / 8 weeks (weekly) / 6 months (monthly)"
    story.append(Paragraph(range_note, muted_style))
    story.append(Spacer(1, 4 * mm))

    # --- Headline totals ---------------------------------------------------
    totals = summary["totals"]
    totals_table = Table(
        [
            ["Total Revenue", "Total Orders", "Avg Order Value", "Peak Hour"],
            [
                f"Rs {totals['totalRevenue']:,.2f}",
                f"{totals['totalOrders']:,}",
                f"Rs {totals['averageOrderValue']:,.2f}",
                summary.get("peakHourLabel") or "-",
            ],
        ],
        colWidths=[43 * mm] * 4,
    )
    totals_table.setStyle(_table_style())
    story.append(totals_table)
    story.append(Spacer(1, 6 * mm))

    # --- Most / least ordered ------------------------------------------
    story.append(Paragraph("Most &amp; Least Ordered Items", section_style))
    ranking_table = Table(
        [["Most Ordered", "Qty", "Least Ordered", "Qty"]] + [
            [
                summary["mostOrdered"][i]["name"] if i < len(summary["mostOrdered"]) else "",
                summary["mostOrdered"][i]["quantity"] if i < len(summary["mostOrdered"]) else "",
                summary["leastOrdered"][i]["name"] if i < len(summary["leastOrdered"]) else "",
                summary["leastOrdered"][i]["quantity"] if i < len(summary["leastOrdered"]) else "",
            ]
            for i in range(max(len(summary["mostOrdered"]), len(summary["leastOrdered"])))
        ],
        colWidths=[55 * mm, 20 * mm, 55 * mm, 20 * mm],
    )
    ranking_table.setStyle(_table_style())
    story.append(ranking_table)
    story.append(Spacer(1, 6 * mm))

    # --- Staff performance ---------------------------------------------
    story.append(Paragraph("Staff Performance", section_style))
    if staff_perf["staff"]:
        rows = [["Name", "Role", "Orders Handled", "Revenue Generated", "Avg Order Value"]]
        for s in staff_perf["staff"]:
            rows.append([s["name"], s["role"], str(s["ordersHandled"]), f"Rs {s['revenueGenerated']:,.2f}", f"Rs {s['avgOrderValue']:,.2f}"])
        staff_table = Table(rows, colWidths=[38 * mm, 32 * mm, 30 * mm, 34 * mm, 34 * mm])
        staff_table.setStyle(_table_style())
        story.append(staff_table)
        story.append(Paragraph(
            f"Unassigned orders in this window: {staff_perf['unassigned']['orders']} "
            f"(Rs {staff_perf['unassigned']['revenue']:,.2f}) - only orders assigned to a "
            f"staff member via the Orders tab count toward the figures above.",
            muted_style,
        ))
    else:
        story.append(Paragraph("No staff on the roster yet.", body_style))
    story.append(Spacer(1, 6 * mm))

    # --- Table utilization ------------------------------------------------
    story.append(Paragraph("Table Utilization", section_style))
    story.append(Paragraph(table_util["operatingHoursNote"], muted_style))
    story.append(Spacer(1, 2 * mm))
    if table_util["tables"]:
        rows = [["Table", "Section", "Capacity", "Reservations", "Avg Party", "Utilization"]]
        for t in table_util["tables"]:
            rows.append([t["label"], t["section"], str(t["capacity"]), str(t["reservationCount"]), str(t["avgPartySize"]), f"{t['utilizationPct']}%"])
        util_table = Table(rows, colWidths=[26 * mm, 30 * mm, 24 * mm, 30 * mm, 26 * mm, 26 * mm])
        util_table.setStyle(_table_style())
        story.append(util_table)
    else:
        story.append(Paragraph("No tables configured.", body_style))

    doc.build(story)
    buf.seek(0)
    return buf
