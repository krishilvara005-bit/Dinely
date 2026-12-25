"""
SQLite database layer for Dinely backend.
Plain sqlite3 is used on purpose (no ORM) to keep the project easy to read
and easy to run with zero extra setup.
"""

import sqlite3
import json
import time
import os
import hashlib
from collections import defaultdict
from contextlib import contextmanager
from datetime import datetime, timedelta

from seed_data import MENU_ITEMS, RESTAURANT_TABLES
import smart_coupons

# Menu items treated as a "treat/extra" for Smart Coupons' treat-attach-rate
# signal (see smart_coupons.py). Matched by name against order_items.name.
TREAT_ITEM_NAMES = {"French Fries"}

DB_PATH = os.path.join(os.path.dirname(__file__), "restaurant.db")


@contextmanager
def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db():
    """Create tables if they don't exist yet and seed the menu."""
    with get_connection() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS menu_items (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                price REAL NOT NULL,
                description TEXT,
                category TEXT,
                tags TEXT,           -- JSON-encoded list, e.g. ["Veg"]
                image_url TEXT,
                calories INTEGER,    -- Nutrition Facts panel (per serving)
                protein_g REAL,
                carbs_g REAL,
                fat_g REAL,
                sugar_g REAL,
                sodium_mg REAL
            );

            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_number TEXT UNIQUE NOT NULL,
                created_at TEXT NOT NULL,
                total REAL NOT NULL,
                customer_phone TEXT,
                coupon_type TEXT,
                coupon_title TEXT,
                coupon_description TEXT,
                coupon_value TEXT,
                coupon_savings REAL,
                coupon_reason TEXT,
                coupon_segment TEXT
            );

            CREATE TABLE IF NOT EXISTS order_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id INTEGER NOT NULL REFERENCES orders(id),
                menu_item_id INTEGER,
                name TEXT NOT NULL,
                price REAL NOT NULL,
                quantity INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS restaurant_tables (
                id INTEGER PRIMARY KEY,
                label TEXT NOT NULL,
                section TEXT NOT NULL,
                capacity INTEGER NOT NULL,
                shape TEXT NOT NULL DEFAULT 'round',
                pos_x REAL NOT NULL,
                pos_y REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS reservations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                reservation_number TEXT UNIQUE NOT NULL,
                table_id INTEGER NOT NULL REFERENCES restaurant_tables(id),
                guest_name TEXT NOT NULL,
                guest_phone TEXT,
                guests INTEGER NOT NULL,
                reservation_date TEXT NOT NULL,
                reservation_time TEXT NOT NULL,
                created_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'confirmed'
            );

            CREATE TABLE IF NOT EXISTS staff (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                role TEXT NOT NULL,
                phone TEXT,
                email TEXT,
                shift TEXT NOT NULL DEFAULT 'Morning',
                status TEXT NOT NULL DEFAULT 'Active',
                joined_date TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS inventory (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                item_name TEXT NOT NULL,
                category TEXT,
                quantity REAL NOT NULL DEFAULT 0,
                unit TEXT NOT NULL DEFAULT 'kg',
                reorder_level REAL NOT NULL DEFAULT 0,
                last_restocked TEXT
            );

            CREATE TABLE IF NOT EXISTS customers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                phone TEXT UNIQUE NOT NULL,
                email TEXT,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )

        # Migration: older restaurant.db files were created before Smart
        # Coupons existed, so `orders` won't have these columns yet.
        # CREATE TABLE IF NOT EXISTS above is a no-op on an existing table,
        # so add any missing columns here instead.
        existing_columns = {row["name"] for row in conn.execute("PRAGMA table_info(orders)")}
        for column, ddl_type in [
            ("customer_phone", "TEXT"),
            ("coupon_type", "TEXT"),
            ("coupon_title", "TEXT"),
            ("coupon_description", "TEXT"),
            ("coupon_value", "TEXT"),
            ("coupon_savings", "REAL"),
            ("coupon_reason", "TEXT"),
            ("coupon_segment", "TEXT"),
            ("status", "TEXT"),
            ("order_type", "TEXT"),
            ("delivery_address", "TEXT"),
            ("payment_method", "TEXT"),
            ("payment_status", "TEXT"),
            ("razorpay_order_id", "TEXT"),
            ("razorpay_payment_id", "TEXT"),
            ("customer_id", "INTEGER"),
            ("status_updated_at", "TEXT"),
            ("assigned_staff_id", "INTEGER"),
        ]:
            if column not in existing_columns:
                conn.execute(f"ALTER TABLE orders ADD COLUMN {column} {ddl_type}")

        # Orders placed before the "status" column existed are treated as
        # already fulfilled, since the old flow had no order-management step.
        conn.execute("UPDATE orders SET status = 'Completed' WHERE status IS NULL")

        # Live Order Tracking: orders placed before status_updated_at existed
        # have no timestamp for their current status - fall back to when the
        # order itself was created, so the delivery-map simulation (which
        # measures "how long has this order been in its current status") has
        # something sane to work with instead of a NULL.
        conn.execute(
            "UPDATE orders SET status_updated_at = created_at WHERE status_updated_at IS NULL"
        )

        # Online Ordering: orders placed before order_type/payment_method
        # existed were all counter/takeaway orders with no delivery option.
        conn.execute("UPDATE orders SET order_type = 'Takeaway' WHERE order_type IS NULL")
        conn.execute("UPDATE orders SET payment_method = 'Cash on Delivery' WHERE payment_method IS NULL")

        # Payment Gateway: orders placed before Razorpay was wired up never
        # went through it, so there's nothing to reconcile - treat them as
        # "Not Required" rather than guessing they were paid online.
        conn.execute("UPDATE orders SET payment_status = 'Not Required' WHERE payment_status IS NULL")

        # Migration: older restaurant.db files were created before the Food
        # Nutrition Panel existed, so `menu_items` won't have these columns.
        existing_menu_columns = {row["name"] for row in conn.execute("PRAGMA table_info(menu_items)")}
        for column, ddl_type in [
            ("calories", "INTEGER"),
            ("protein_g", "REAL"),
            ("carbs_g", "REAL"),
            ("fat_g", "REAL"),
            ("sugar_g", "REAL"),
            ("sodium_mg", "REAL"),
        ]:
            if column not in existing_menu_columns:
                conn.execute(f"ALTER TABLE menu_items ADD COLUMN {column} {ddl_type}")

        # Seed the menu only if it's empty, so re-runs don't duplicate rows.
        count = conn.execute("SELECT COUNT(*) AS c FROM menu_items").fetchone()["c"]
        if count == 0:
            conn.executemany(
                """
                INSERT INTO menu_items
                    (id, name, price, description, category, tags, image_url,
                     calories, protein_g, carbs_g, fat_g, sugar_g, sodium_mg)
                VALUES
                    (:id, :name, :price, :description, :category, :tags, :image_url,
                     :calories, :protein_g, :carbs_g, :fat_g, :sugar_g, :sodium_mg)
                """,
                [
                    {**item, "tags": json.dumps(item["tags"])}
                    for item in MENU_ITEMS
                ],
            )
        else:
            # Backfill nutrition data for rows created before this column
            # existed (e.g. an older restaurant.db carried over from before
            # the Food Nutrition Panel feature). Never overwrites a value
            # that's already set, so any future manual edits are preserved.
            conn.executemany(
                """
                UPDATE menu_items
                SET calories = :calories, protein_g = :protein_g, carbs_g = :carbs_g,
                    fat_g = :fat_g, sugar_g = :sugar_g, sodium_mg = :sodium_mg
                WHERE id = :id AND calories IS NULL
                """,
                MENU_ITEMS,
            )

        # Seed the restaurant floor plan only if it's empty.
        table_count = conn.execute("SELECT COUNT(*) AS c FROM restaurant_tables").fetchone()["c"]
        if table_count == 0:
            conn.executemany(
                """
                INSERT INTO restaurant_tables (id, label, section, capacity, shape, pos_x, pos_y)
                VALUES (:id, :label, :section, :capacity, :shape, :pos_x, :pos_y)
                """,
                RESTAURANT_TABLES,
            )

        # Seed a starter staff roster only if it's empty.
        staff_count = conn.execute("SELECT COUNT(*) AS c FROM staff").fetchone()["c"]
        if staff_count == 0:
            today = time.strftime("%Y-%m-%d")
            conn.executemany(
                """
                INSERT INTO staff (name, role, phone, email, shift, status, joined_date)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    ("Rohan Mehta", "Head Chef", "9820011223", "rohan.mehta@spicehouse.example", "Morning", "Active", today),
                    ("Priya Nair", "Sous Chef", "9820011224", "priya.nair@spicehouse.example", "Morning", "Active", today),
                    ("Aman Verma", "Waiter", "9820011225", "aman.verma@spicehouse.example", "Evening", "Active", today),
                    ("Sana Sheikh", "Cashier", "9820011226", "sana.sheikh@spicehouse.example", "Morning", "Active", today),
                    ("Karan Joshi", "Delivery", "9820011227", "karan.joshi@spicehouse.example", "Evening", "On Leave", today),
                ],
            )

        # Seed a starter inventory list only if it's empty.
        inventory_count = conn.execute("SELECT COUNT(*) AS c FROM inventory").fetchone()["c"]
        if inventory_count == 0:
            today = time.strftime("%Y-%m-%d")
            conn.executemany(
                """
                INSERT INTO inventory (item_name, category, quantity, unit, reorder_level, last_restocked)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                [
                    ("Paneer", "Dairy", 18, "kg", 10, today),
                    ("Basmati Rice", "Grains", 45, "kg", 20, today),
                    ("Tomatoes", "Vegetables", 12, "kg", 15, today),
                    ("Onions", "Vegetables", 30, "kg", 15, today),
                    ("Cooking Oil", "Pantry", 25, "l", 10, today),
                    ("Wheat Flour", "Grains", 40, "kg", 20, today),
                    ("Mixed Spices", "Pantry", 8, "kg", 5, today),
                    ("Cheese", "Dairy", 6, "kg", 8, today),
                ],
            )


def _row_to_menu_item(row):
    return {
        "id": row["id"],
        "name": row["name"],
        "price": row["price"],
        "description": row["description"],
        "category": row["category"],
        "tags": json.loads(row["tags"]) if row["tags"] else [],
        "imageUrl": row["image_url"],
        "nutrition": {
            "calories": row["calories"],
            "protein": row["protein_g"],
            "carbs": row["carbs_g"],
            "fat": row["fat_g"],
            "sugar": row["sugar_g"],
            "sodium": row["sodium_mg"],
        },
    }


def get_all_menu_items():
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM menu_items ORDER BY id").fetchall()
        return [_row_to_menu_item(r) for r in rows]


def get_menu_items_by_ids(ids):
    if not ids:
        return {}
    with get_connection() as conn:
        placeholders = ",".join("?" for _ in ids)
        rows = conn.execute(
            f"SELECT * FROM menu_items WHERE id IN ({placeholders})", list(ids)
        ).fetchall()
        return {r["id"]: _row_to_menu_item(r) for r in rows}


ORDER_TYPES = {"Dine-in", "Takeaway", "Delivery"}
PAYMENT_METHODS = {"Cash on Delivery", "UPI", "Card"}

# Rough kitchen + (if applicable) delivery time estimate shown to the
# customer on the confirmation / tracking page. Deliberately simple - this
# is a demo estimate, not a routing calculation.
ESTIMATED_MINUTES = {"Dine-in": 20, "Takeaway": 25, "Delivery": 45}

# ---------------------------------------------------------------------------
# Live Order Tracking - simulated delivery rider location
# ---------------------------------------------------------------------------
# There's no real rider hardware/GPS feed in this demo project, and geocoding
# a free-text delivery address would need a paid Maps API key. So instead:
# each order gets a deterministic (same order -> same result every time),
# realistic-looking drop-off point a couple of km from the restaurant, and
# the "rider" is animated moving from the restaurant to that point once the
# order status is "Ready" (i.e. out for delivery), based on how long it's
# been in that status vs. the delivery leg of the ETA. It's a believable
# demo of what a live tracking map looks like - not a real GPS integration.
RESTAURANT_LOCATION = {"lat": 22.3072, "lng": 73.1812}  # Vadodara, Gujarat
_DELIVERY_LEG_MINUTES = 20  # portion of the 45-min Delivery ETA spent "on the road"


def _simulated_dropoff_location(order_number):
    """Deterministic pseudo-random point within ~3km of the restaurant,
    seeded from the order number so it's stable across requests."""
    import math
    digest = hashlib.sha256(order_number.encode()).hexdigest()
    angle = (int(digest[:8], 16) % 360) * (3.14159265 / 180)
    distance_km = 1.0 + (int(digest[8:16], 16) % 200) / 100.0  # 1.0 - 3.0 km
    # ~111km per degree of latitude; longitude degrees shrink with latitude
    # (cos of Vadodara's ~22.3deg latitude is roughly 0.93).
    return {
        "lat": RESTAURANT_LOCATION["lat"] + distance_km / 111.0 * math.sin(angle),
        "lng": RESTAURANT_LOCATION["lng"] + distance_km / (111.0 * 0.93) * math.cos(angle),
    }


def get_delivery_tracking(order_row):
    """Returns the live-map payload for a Delivery order, or None for other
    order types. `rider` is None until the order is "Ready" (out for
    delivery); once Completed, the rider is shown having arrived."""
    if (order_row["order_type"] or "Takeaway") != "Delivery":
        return None

    dropoff = _simulated_dropoff_location(order_row["order_number"])
    status = order_row["status"] or "Pending"

    rider = None
    if status == "Ready":
        try:
            since = datetime.strptime(order_row["status_updated_at"], "%Y-%m-%d %H:%M:%S")
            elapsed_minutes = (datetime.now() - since).total_seconds() / 60.0
        except (TypeError, ValueError):
            elapsed_minutes = 0
        progress = max(0.0, min(1.0, elapsed_minutes / _DELIVERY_LEG_MINUTES))
        rider = {
            "lat": RESTAURANT_LOCATION["lat"] + (dropoff["lat"] - RESTAURANT_LOCATION["lat"]) * progress,
            "lng": RESTAURANT_LOCATION["lng"] + (dropoff["lng"] - RESTAURANT_LOCATION["lng"]) * progress,
        }
    elif status == "Completed":
        rider = dict(dropoff)

    return {
        "restaurant": dict(RESTAURANT_LOCATION),
        "dropoff": dropoff,
        "rider": rider,
        "simulated": True,
    }


def create_order(cart_items, customer_phone=None, order_type=None,
                  delivery_address=None, payment_method=None, customer_id=None):
    """
    cart_items: list of {"id": <menu_item_id>, "quantity": <int>}
    customer_phone: optional phone number the customer typed in at checkout.
      Purely used to recognise repeat customers for Smart Coupons - it's
      never required to place an order.
    order_type: "Dine-in" | "Takeaway" | "Delivery" (defaults to "Takeaway").
    delivery_address: required by the caller (app.py validates this) when
      order_type is "Delivery"; ignored/blanked out otherwise.
    payment_method: "Cash on Delivery" | "UPI" | "Card" (defaults to
      "Cash on Delivery"). "UPI"/"Card" mean the customer is expected to
      pay online via the Razorpay checkout the API layer opens right after
      this call - this function just records the method and marks payment
      as "Pending" until app.py's verify endpoint confirms it as "Paid".
    Prices are always looked up server-side from the DB - the client is
    never trusted for the price.
    Returns the created order as a dict, including the Smart Coupon (if any)
    that was decided for it.
    """
    order_type = order_type if order_type in ORDER_TYPES else "Takeaway"
    payment_method = payment_method if payment_method in PAYMENT_METHODS else "Cash on Delivery"
    delivery_address = (delivery_address or "").strip() if order_type == "Delivery" else None
    payment_status = "Not Required" if payment_method == "Cash on Delivery" else "Pending"
    menu_by_id = get_menu_items_by_ids([item["id"] for item in cart_items])

    order_lines = []
    total = 0.0
    for item in cart_items:
        menu_item = menu_by_id.get(item["id"])
        if not menu_item:
            continue
        quantity = max(1, int(item.get("quantity", 1)))
        line_total = menu_item["price"] * quantity
        total += line_total
        order_lines.append(
            {
                "menu_item_id": menu_item["id"],
                "name": menu_item["name"],
                "price": menu_item["price"],
                "quantity": quantity,
            }
        )

    if not order_lines:
        return None

    customer_phone = (customer_phone or "").strip() or None

    order_number = f"TSH-{int(time.time() * 1000)}"
    created_at = time.strftime("%Y-%m-%d %H:%M:%S")

    # --- Smart Coupons: decide the reward BEFORE inserting this order, so
    # the decision is based on history up to (not including) this visit.
    # `stats` is None only when no phone was given at all (zero signal);
    # a phone with no past orders yet is a distinct "new customer" case
    # (orderCount: 0), so it's never conflated with the anonymous case. ---
    if customer_phone:
        stats = get_customer_stats(customer_phone) or {
            "orderCount": 0, "avgSpend": None, "lastOrderDate": None, "treatAttachRate": 0.0,
        }
    else:
        stats = None
    global_avg = get_overall_avg_order_value()
    coupon = smart_coupons.decide_coupon(total, stats, global_avg)

    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO orders (
                order_number, created_at, total, customer_phone,
                coupon_type, coupon_title, coupon_description, coupon_value,
                coupon_savings, coupon_reason, coupon_segment,
                status, order_type, delivery_address, payment_method, payment_status,
                customer_id, status_updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                order_number, created_at, total, customer_phone,
                coupon["couponType"], coupon["title"], coupon["description"],
                str(coupon["value"]) if coupon["value"] is not None else None,
                coupon["estimatedSavings"], coupon["reason"], coupon["segment"],
                "Pending", order_type, delivery_address, payment_method, payment_status,
                customer_id, created_at,
            ),
        )
        order_id = cursor.lastrowid
        conn.executemany(
            """
            INSERT INTO order_items (order_id, menu_item_id, name, price, quantity)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                (order_id, l["menu_item_id"], l["name"], l["price"], l["quantity"])
                for l in order_lines
            ],
        )

    return get_order(order_number)


# ---------------------------------------------------------------------------
# Payment Gateway (Razorpay) - linking a Razorpay order/payment to ours
# ---------------------------------------------------------------------------

def set_razorpay_order(order_number, razorpay_order_id):
    """Called right after app.py opens a Razorpay Order for this order, so
    the payment can be verified/reconciled against the right row later."""
    with get_connection() as conn:
        conn.execute(
            "UPDATE orders SET razorpay_order_id = ? WHERE order_number = ?",
            (razorpay_order_id, order_number),
        )
    return get_order(order_number)


def mark_payment_paid(order_number, razorpay_payment_id):
    with get_connection() as conn:
        conn.execute(
            "UPDATE orders SET payment_status = 'Paid', razorpay_payment_id = ? "
            "WHERE order_number = ?",
            (razorpay_payment_id, order_number),
        )
    return get_order(order_number)


def mark_payment_failed(order_number):
    with get_connection() as conn:
        conn.execute(
            "UPDATE orders SET payment_status = 'Failed' WHERE order_number = ?",
            (order_number,),
        )
    return get_order(order_number)


def reset_payment_pending(order_number):
    """Used when the customer retries payment after a failure/abandoned
    checkout - clears the old Razorpay order so a fresh one can be linked."""
    with get_connection() as conn:
        conn.execute(
            "UPDATE orders SET payment_status = 'Pending', razorpay_order_id = NULL "
            "WHERE order_number = ?",
            (order_number,),
        )
    return get_order(order_number)


def get_order(order_number):
    with get_connection() as conn:
        order_row = conn.execute(
            "SELECT * FROM orders WHERE order_number = ?", (order_number,)
        ).fetchone()
        if not order_row:
            return None
        item_rows = conn.execute(
            "SELECT * FROM order_items WHERE order_id = ?", (order_row["id"],)
        ).fetchall()

        order_type = order_row["order_type"] or "Takeaway"
        return {
            "orderId": order_row["order_number"],
            "orderDate": order_row["created_at"],
            "totalBill": order_row["total"],
            "status": order_row["status"] or "Pending",
            "statusUpdatedAt": order_row["status_updated_at"] or order_row["created_at"],
            "orderType": order_type,
            "deliveryAddress": order_row["delivery_address"],
            "paymentMethod": order_row["payment_method"] or "Cash on Delivery",
            "paymentStatus": order_row["payment_status"] or "Not Required",
            "razorpayOrderId": order_row["razorpay_order_id"],
            "customerId": order_row["customer_id"],
            "estimatedMinutes": ESTIMATED_MINUTES.get(order_type, 25),
            "delivery": get_delivery_tracking(order_row),
            "items": [
                {
                    "id": r["menu_item_id"],
                    "name": r["name"],
                    "price": r["price"],
                    "quantity": r["quantity"],
                }
                for r in item_rows
            ],
            "smartCoupon": {
                "available": bool(order_row["coupon_type"] and order_row["coupon_type"] != "NONE"),
                "couponType": order_row["coupon_type"],
                "title": order_row["coupon_title"],
                "description": order_row["coupon_description"],
                "value": order_row["coupon_value"],
                "estimatedSavings": order_row["coupon_savings"],
                "reason": order_row["coupon_reason"],
                "segment": order_row["coupon_segment"],
            },
        }


# ---------------------------------------------------------------------------
# Smart Coupons - customer history lookups
# ---------------------------------------------------------------------------

def get_customer_stats(phone, conn=None):
    """
    Aggregate a customer's order history by phone number, for the Smart
    Coupons engine. Returns None if this phone has no past orders at all
    (i.e. this would be their first tracked order).

    `conn`: optional existing connection to reuse (e.g. the demo seeder
    inserts many orders inside a single connection/transaction - looking up
    stats through a brand new connection wouldn't see those rows yet since
    they aren't committed). Defaults to opening its own connection, which is
    what the live request flow in create_order() wants.
    """
    phone = (phone or "").strip()
    if not phone:
        return None

    def _query(c):
        orders_rows = c.execute(
            "SELECT id, total, created_at FROM orders WHERE customer_phone = ? ORDER BY created_at",
            (phone,),
        ).fetchall()

        if not orders_rows:
            return None

        order_count = len(orders_rows)
        avg_spend = sum(r["total"] for r in orders_rows) / order_count
        last_order_date = orders_rows[-1]["created_at"]

        order_ids = [r["id"] for r in orders_rows]
        placeholders = ",".join("?" for _ in order_ids)
        item_rows = c.execute(
            f"SELECT order_id, name FROM order_items WHERE order_id IN ({placeholders})",
            order_ids,
        ).fetchall()

        orders_with_treat = {
            r["order_id"] for r in item_rows if r["name"] in TREAT_ITEM_NAMES
        }
        treat_attach_rate = len(orders_with_treat) / order_count

        return {
            "orderCount": order_count,
            "avgSpend": round(avg_spend, 2),
            "lastOrderDate": last_order_date,
            "treatAttachRate": round(treat_attach_rate, 3),
        }

    if conn is not None:
        return _query(conn)
    with get_connection() as c:
        return _query(c)


def get_overall_avg_order_value(conn=None):
    """Restaurant-wide average order value - used as a fallback baseline for
    Smart Coupons when a customer has no history of their own yet. Accepts
    an optional existing connection for the same reason as get_customer_stats."""
    def _query(c):
        row = c.execute("SELECT AVG(total) AS avg_total FROM orders").fetchone()
        return round(row["avg_total"], 2) if row and row["avg_total"] is not None else None

    if conn is not None:
        return _query(conn)
    with get_connection() as c:
        return _query(c)


def get_coupon_analytics():
    """Summary of Smart Coupons issued so far, for the admin dashboard."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT coupon_type, coupon_segment, COUNT(*) AS issued_count,
                   COALESCE(SUM(coupon_savings), 0) AS total_savings
            FROM orders
            WHERE coupon_type IS NOT NULL AND coupon_type != 'NONE'
            GROUP BY coupon_type, coupon_segment
            ORDER BY issued_count DESC
            """
        ).fetchall()

        breakdown = [
            {
                "couponType": r["coupon_type"],
                "segment": r["coupon_segment"],
                "issuedCount": r["issued_count"],
                "totalSavings": round(r["total_savings"], 2),
            }
            for r in rows
        ]

        totals_row = conn.execute(
            """
            SELECT
                COUNT(*) AS total_orders,
                SUM(CASE WHEN coupon_type IS NOT NULL AND coupon_type != 'NONE' THEN 1 ELSE 0 END) AS orders_with_coupon,
                COALESCE(SUM(coupon_savings), 0) AS total_savings
            FROM orders
            """
        ).fetchone()

        recent_rows = conn.execute(
            """
            SELECT order_number, created_at, total, coupon_type, coupon_title,
                   coupon_segment, coupon_savings
            FROM orders
            WHERE coupon_type IS NOT NULL AND coupon_type != 'NONE'
            ORDER BY created_at DESC
            LIMIT 10
            """
        ).fetchall()

        recent = [
            {
                "orderId": r["order_number"],
                "date": r["created_at"],
                "orderTotal": r["total"],
                "couponType": r["coupon_type"],
                "title": r["coupon_title"],
                "segment": r["coupon_segment"],
                "savings": r["coupon_savings"],
            }
            for r in recent_rows
        ]

        total_orders = totals_row["total_orders"] or 0
        orders_with_coupon = totals_row["orders_with_coupon"] or 0

        return {
            "totalOrders": total_orders,
            "ordersWithCoupon": orders_with_coupon,
            "couponRate": round(orders_with_coupon / total_orders, 3) if total_orders else 0,
            "totalSavingsGiven": round(totals_row["total_savings"], 2),
            "breakdown": breakdown,
            "recent": recent,
        }


# ---------------------------------------------------------------------------
# Analytics (admin dashboard)
# ---------------------------------------------------------------------------
#
# NOTE ON "CUSTOMER GROWTH": this project has no customer accounts / logins —
# orders are anonymous. There is nothing to count "customers" by, so as a
# stand-in we treat each order as one customer visit and track how the
# number of orders grows day over day. This is surfaced in the API/UI as a
# clearly-labelled proxy metric rather than pretending it's real customer
# data.

DATE_FMT = "%Y-%m-%d %H:%M:%S"


def _parse_ts(value):
    try:
        return datetime.strptime(value, DATE_FMT)
    except (ValueError, TypeError):
        return None


def _fetch_orders_with_items():
    """Returns (orders, items) as lists of sqlite3.Row for all orders."""
    with get_connection() as conn:
        orders = conn.execute(
            "SELECT id, order_number, created_at, total FROM orders ORDER BY created_at"
        ).fetchall()
        items = conn.execute(
            "SELECT order_id, menu_item_id, name, quantity FROM order_items"
        ).fetchall()
    return orders, items


def _parse_date(value):
    """Parses a 'YYYY-MM-DD' string into a date, or None if missing/invalid."""
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        return None


def get_analytics_summary(start_date=None, end_date=None):
    orders, items = _fetch_orders_with_items()

    start = _parse_date(start_date)
    end = _parse_date(end_date)
    custom_range = start is not None and end is not None and start <= end

    if custom_range:
        # Cap how wide a range can be requested at once so a typo'd year
        # (e.g. "2020") can't make the daily-revenue loop below iterate for
        # decades - the UI's date pickers won't offer more than this anyway.
        max_span_days = 366
        if (end - start).days > max_span_days:
            end = start + timedelta(days=max_span_days)

        order_id_to_items = defaultdict(list)
        for it in items:
            order_id_to_items[it["order_id"]].append(it)

        def in_range(o):
            ts = _parse_ts(o["created_at"])
            return ts is not None and start <= ts.date() <= end

        orders = [o for o in orders if in_range(o)]
        kept_ids = {o["id"] for o in orders}
        items = [it for it in items if it["order_id"] in kept_ids]

    total_orders = len(orders)
    total_revenue = sum(o["total"] for o in orders)
    average_order_value = (total_revenue / total_orders) if total_orders else 0.0

    all_menu_items = get_all_menu_items()
    total_menu_items = len(all_menu_items)

    today = datetime.now().date()

    # ---- Daily revenue: custom range if given, else last 14 days, zero-filled ----
    daily_totals = defaultdict(float)
    daily_order_counts = defaultdict(int)
    for o in orders:
        ts = _parse_ts(o["created_at"])
        if not ts:
            continue
        daily_totals[ts.date()] += o["total"]
        daily_order_counts[ts.date()] += 1

    daily_revenue = []
    customer_growth = []
    if custom_range:
        range_start, range_end = start, end
    else:
        range_start, range_end = today - timedelta(days=13), today
    # Start the running total from before the visible window so the
    # cumulative line reflects orders placed earlier too.
    cumulative_orders = sum(
        c for d, c in daily_order_counts.items() if d < range_start
    )

    day_count = (range_end - range_start).days + 1
    for i in range(day_count):
        day = range_start + timedelta(days=i)
        revenue = round(daily_totals.get(day, 0.0), 2)
        new_orders = daily_order_counts.get(day, 0)
        cumulative_orders += new_orders
        daily_revenue.append(
            {"date": day.isoformat(), "label": day.strftime("%b %d"), "revenue": revenue}
        )
        customer_growth.append(
            {
                "date": day.isoformat(),
                "label": day.strftime("%b %d"),
                "newOrders": new_orders,
                "cumulativeOrders": cumulative_orders,
            }
        )

    # ---- Weekly revenue: custom range if given, else last 8 ISO weeks (Mon-Sun), zero-filled ----
    def week_start(d):
        return d - timedelta(days=d.weekday())  # Monday of that week

    weekly_totals = defaultdict(float)
    weekly_order_counts = defaultdict(int)
    for o in orders:
        ts = _parse_ts(o["created_at"])
        if not ts:
            continue
        wk = week_start(ts.date())
        weekly_totals[wk] += o["total"]
        weekly_order_counts[wk] += 1

    weekly_revenue = []
    average_order_value_trend = []
    if custom_range:
        first_week, last_week = week_start(range_start), week_start(range_end)
        num_weeks = (last_week - first_week).days // 7 + 1
        week_iter = [first_week + timedelta(weeks=i) for i in range(num_weeks)]
    else:
        this_week_start = week_start(today)
        week_iter = [this_week_start - timedelta(weeks=i) for i in range(7, -1, -1)]

    for wk in week_iter:
        revenue = round(weekly_totals.get(wk, 0.0), 2)
        count = weekly_order_counts.get(wk, 0)
        aov = round(revenue / count, 2) if count else 0.0
        label = f"{wk.strftime('%b %d')}"
        weekly_revenue.append({"weekStart": wk.isoformat(), "label": label, "revenue": revenue})
        average_order_value_trend.append(
            {"weekStart": wk.isoformat(), "label": label, "averageOrderValue": aov, "orders": count}
        )

    # ---- Monthly revenue: custom range if given, else last 6 months, zero-filled ----
    monthly_totals = defaultdict(float)
    for o in orders:
        ts = _parse_ts(o["created_at"])
        if not ts:
            continue
        monthly_totals[(ts.year, ts.month)] += o["total"]

    monthly_revenue = []
    if custom_range:
        months = []
        yy, mm = range_start.year, range_start.month
        end_yy, end_mm = range_end.year, range_end.month
        while (yy, mm) <= (end_yy, end_mm):
            months.append((yy, mm))
            mm += 1
            if mm > 12:
                mm = 1
                yy += 1
    else:
        y, m = today.year, today.month
        months = []
        for i in range(5, -1, -1):
            mm = m - i
            yy = y
            while mm <= 0:
                mm += 12
                yy -= 1
            months.append((yy, mm))
    for (yy, mm) in months:
        revenue = round(monthly_totals.get((yy, mm), 0.0), 2)
        label = datetime(yy, mm, 1).strftime("%b %Y")
        monthly_revenue.append({"month": f"{yy:04d}-{mm:02d}", "label": label, "revenue": revenue})

    # ---- Most / least ordered food ----
    qty_by_item = defaultdict(int)
    for it in items:
        qty_by_item[it["name"]] += it["quantity"]

    # Include every current menu item, even ones never ordered (qty 0),
    # so "least ordered" is meaningful rather than just "smallest nonzero".
    for mi in all_menu_items:
        qty_by_item.setdefault(mi["name"], 0)

    ranked_desc = sorted(qty_by_item.items(), key=lambda kv: kv[1], reverse=True)
    ranked_asc = sorted(qty_by_item.items(), key=lambda kv: kv[1])
    most_ordered = [{"name": n, "quantity": q} for n, q in ranked_desc[:5]]
    least_ordered = [{"name": n, "quantity": q} for n, q in ranked_asc[:5]]

    # ---- Peak ordering time: orders by hour of day (0-23), zero-filled ----
    hour_counts = defaultdict(int)
    for o in orders:
        ts = _parse_ts(o["created_at"])
        if not ts:
            continue
        hour_counts[ts.hour] += 1

    def hour_label(h):
        suffix = "AM" if h < 12 else "PM"
        display = h % 12
        display = 12 if display == 0 else display
        return f"{display} {suffix}"

    peak_hours = [
        {"hour": h, "label": hour_label(h), "orders": hour_counts.get(h, 0)}
        for h in range(24)
    ]
    peak_hour_entry = (
        max(peak_hours, key=lambda x: x["orders"]) if any(p["orders"] for p in peak_hours) else None
    )

    return {
        "totals": {
            "totalRevenue": round(total_revenue, 2),
            "totalOrders": total_orders,
            "averageOrderValue": round(average_order_value, 2),
            "totalMenuItems": total_menu_items,
        },
        "dateRange": {
            "isCustom": custom_range,
            "start": range_start.isoformat() if custom_range else None,
            "end": range_end.isoformat() if custom_range else None,
        },
        "dailyRevenue": daily_revenue,
        "weeklyRevenue": weekly_revenue,
        "monthlyRevenue": monthly_revenue,
        "mostOrdered": most_ordered,
        "leastOrdered": least_ordered,
        "peakHours": peak_hours,
        "peakHourLabel": peak_hour_entry["label"] if peak_hour_entry else None,
        "customerGrowth": customer_growth,
        "averageOrderValueTrend": average_order_value_trend,
    }


# ---------------------------------------------------------------------------
# Staff performance & table utilization (Admin Analytics)
# ---------------------------------------------------------------------------
# Staff performance is computed only from orders a staff member has actually
# been assigned to (via assign_order_staff / the Orders tab's "Staff"
# column) - there's no fabricated/simulated data here, so an order with no
# assignment simply doesn't count toward anyone, and shows up in the
# "unassigned" bucket instead.


def assign_order_staff(order_number, staff_id):
    """staff_id may be None to unassign. Returns the updated order (public
    dict) or None if the order doesn't exist."""
    with get_connection() as conn:
        existing = conn.execute(
            "SELECT 1 FROM orders WHERE order_number = ?", (order_number,)
        ).fetchone()
        if not existing:
            return None
        conn.execute(
            "UPDATE orders SET assigned_staff_id = ? WHERE order_number = ?",
            (staff_id, order_number),
        )
    return get_order(order_number)


def get_staff_performance(start_date=None, end_date=None):
    start = _parse_date(start_date)
    end = _parse_date(end_date)

    query = """
        SELECT o.assigned_staff_id, o.total, o.created_at
        FROM orders o
        WHERE (o.status IS NULL OR o.status != 'Cancelled')
    """
    params = []
    if start and end:
        query += " AND date(o.created_at) BETWEEN ? AND ?"
        params += [start.isoformat(), end.isoformat()]

    with get_connection() as conn:
        rows = conn.execute(query, params).fetchall()
        staff_rows = conn.execute("SELECT * FROM staff ORDER BY name").fetchall()

    staff_by_id = {s["id"]: _row_to_staff(s) for s in staff_rows}
    stats = {sid: {"orders": 0, "revenue": 0.0} for sid in staff_by_id}
    unassigned = {"orders": 0, "revenue": 0.0}

    for r in rows:
        sid = r["assigned_staff_id"]
        if sid is not None and sid in stats:
            stats[sid]["orders"] += 1
            stats[sid]["revenue"] += r["total"]
        else:
            unassigned["orders"] += 1
            unassigned["revenue"] += r["total"]

    performance = []
    for sid, s in stats.items():
        avg = round(s["revenue"] / s["orders"], 2) if s["orders"] else 0.0
        performance.append({
            "staffId": sid,
            "name": staff_by_id[sid]["name"],
            "role": staff_by_id[sid]["role"],
            "status": staff_by_id[sid]["status"],
            "ordersHandled": s["orders"],
            "revenueGenerated": round(s["revenue"], 2),
            "avgOrderValue": avg,
        })
    performance.sort(key=lambda p: p["revenueGenerated"], reverse=True)

    return {
        "staff": performance,
        "unassigned": {
            "orders": unassigned["orders"],
            "revenue": round(unassigned["revenue"], 2),
        },
    }


def get_table_utilization(start_date=None, end_date=None):
    """Utilization = booked minutes / available minutes for each table over
    the window. Available minutes assumes the restaurant's posted hours,
    8:00 AM - 11:00 PM (matches the footer on every page), every day of the
    window; booked minutes = reservation count * the fixed 90-minute
    booking slot every reservation uses (see RESERVATION_DURATION_MINUTES).
    Cancelled reservations don't count as booked time."""
    start = _parse_date(start_date)
    end = _parse_date(end_date)
    if not (start and end):
        end = datetime.now().date()
        start = end - timedelta(days=29)  # default: trailing 30 days

    num_days = max(1, (end - start).days + 1)
    operating_minutes_per_day = (23 - 8) * 60  # 8:00 - 23:00
    available_minutes = operating_minutes_per_day * num_days

    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT res.table_id, res.guests, t.label, t.section, t.capacity
            FROM reservations res
            JOIN restaurant_tables t ON t.id = res.table_id
            WHERE res.status != 'cancelled'
              AND date(res.reservation_date) BETWEEN ? AND ?
            """,
            (start.isoformat(), end.isoformat()),
        ).fetchall()
        all_tables = conn.execute("SELECT * FROM restaurant_tables ORDER BY id").fetchall()

    by_table = {t["id"]: {"label": t["label"], "section": t["section"], "capacity": t["capacity"],
                           "reservations": 0, "totalGuests": 0} for t in all_tables}
    for r in rows:
        entry = by_table.setdefault(r["table_id"], {
            "label": r["label"], "section": r["section"], "capacity": r["capacity"],
            "reservations": 0, "totalGuests": 0,
        })
        entry["reservations"] += 1
        entry["totalGuests"] += r["guests"]

    tables = []
    for table_id, t in by_table.items():
        booked_minutes = t["reservations"] * RESERVATION_DURATION_MINUTES
        utilization_pct = round(min(100.0, booked_minutes / available_minutes * 100), 1) if available_minutes else 0.0
        avg_party = round(t["totalGuests"] / t["reservations"], 1) if t["reservations"] else 0.0
        tables.append({
            "tableId": table_id,
            "label": t["label"],
            "section": t["section"],
            "capacity": t["capacity"],
            "reservationCount": t["reservations"],
            "totalGuests": t["totalGuests"],
            "avgPartySize": avg_party,
            "utilizationPct": utilization_pct,
        })
    tables.sort(key=lambda x: x["utilizationPct"], reverse=True)

    return {
        "tables": tables,
        "windowStart": start.isoformat(),
        "windowEnd": end.isoformat(),
        "operatingHoursNote": "Assumes posted hours of 8:00 AM - 11:00 PM every day in the window; each reservation books a fixed 90-minute slot.",
    }


def get_daily_revenue_series():
    """
    Full, zero-filled, day-by-day revenue history from the first ever order
    up to today. This is the training set for the AI Sales Prediction
    module (ml_predictions.py) - unlike get_analytics_summary(), it isn't
    truncated to a fixed window, since the model needs as much history as
    is available.

    Returns a list of {"date": date, "revenue": float, "orders": int} dicts,
    sorted oldest -> newest. Empty list if there are no orders yet.
    """
    orders, _items = _fetch_orders_with_items()
    if not orders:
        return []

    daily_totals = defaultdict(float)
    daily_order_counts = defaultdict(int)
    min_date = None
    for o in orders:
        ts = _parse_ts(o["created_at"])
        if not ts:
            continue
        d = ts.date()
        daily_totals[d] += o["total"]
        daily_order_counts[d] += 1
        if min_date is None or d < min_date:
            min_date = d

    if min_date is None:
        return []

    today = datetime.now().date()
    series = []
    d = min_date
    while d <= today:
        series.append(
            {
                "date": d,
                "revenue": round(daily_totals.get(d, 0.0), 2),
                "orders": daily_order_counts.get(d, 0),
            }
        )
        d += timedelta(days=1)
    return series


# ---------------------------------------------------------------------------
# Table Reservation System
# ---------------------------------------------------------------------------
# Reservations are anonymous (no login), identified only by a generated
# reservation number. Each booking holds a table for a fixed duration so we
# can detect overlapping bookings on the same table.

RESERVATION_DURATION_MINUTES = 90


def _row_to_table(row):
    return {
        "id": row["id"],
        "label": row["label"],
        "section": row["section"],
        "capacity": row["capacity"],
        "shape": row["shape"],
        "posX": row["pos_x"],
        "posY": row["pos_y"],
    }


def get_all_tables():
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM restaurant_tables ORDER BY id").fetchall()
        return [_row_to_table(r) for r in rows]


def _slot_bounds(date_str, time_str, duration_minutes=RESERVATION_DURATION_MINUTES):
    start = datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")
    end = start + timedelta(minutes=duration_minutes)
    return start, end


def _reservations_on_date(conn, date_str, exclude_reservation_number=None):
    rows = conn.execute(
        """
        SELECT * FROM reservations
        WHERE reservation_date = ? AND status != 'cancelled'
        """,
        (date_str,),
    ).fetchall()
    if exclude_reservation_number:
        rows = [r for r in rows if r["reservation_number"] != exclude_reservation_number]
    return rows


# ---------------------------------------------------------------------------
# Table Availability Calendar (month heat-map + week time-slot grid)
# ---------------------------------------------------------------------------
# Both functions below are intentionally PII-free (no guest names/phones) so
# they can stay public, same as get_table_availability() - they're used by
# the customer-facing Reservation page's calendar and by the admin
# dashboard's calendar view of the same underlying data. Guest-level detail
# for a given day still only comes from get_all_reservations(), which stays
# behind admin auth.


def _reservation_time_slots():
    """HH:MM slots matching reservation.js's buildTimeOptions(): 8:00 AM to
    9:00 PM, every 30 minutes - kept in one place so the week-grid endpoint
    can't drift out of sync with what the booking form actually offers."""
    slots = []
    for hour in range(8, 22):
        for minute in (0, 30):
            if hour == 21 and minute == 30:
                continue
            slots.append(f"{hour:02d}:{minute:02d}")
    return slots


RESERVATION_TIME_SLOTS = _reservation_time_slots()


def _busy_level(pct):
    if pct >= 70:
        return "full"
    if pct >= 40:
        return "busy"
    if pct > 0:
        return "moderate"
    return "quiet"


def get_month_availability_summary(year, month):
    """Per-day booking load for the given month: reservation count and a
    booked-% heat-map bucket (quiet/moderate/busy/full), for the calendar's
    month view. The % is booked-minutes-across-all-tables vs. available
    minutes-across-all-tables for that day (same assumption as Table
    Utilization: 8 AM-11 PM, fixed 90-minute slot per reservation) - a
    useful "how full is this day" signal, not a literal seats-free count."""
    import calendar as _calendar_mod
    num_days = _calendar_mod.monthrange(year, month)[1]
    total_tables = len(get_all_tables())
    operating_minutes = (23 - 8) * 60  # 8:00 - 23:00
    available_minutes_per_day = operating_minutes * total_tables

    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT reservation_date, COUNT(*) AS cnt, SUM(guests) AS total_guests
            FROM reservations
            WHERE status != 'cancelled'
              AND reservation_date BETWEEN ? AND ?
            GROUP BY reservation_date
            """,
            (f"{year:04d}-{month:02d}-01", f"{year:04d}-{month:02d}-{num_days:02d}"),
        ).fetchall()
    by_date = {r["reservation_date"]: {"count": r["cnt"], "guests": r["total_guests"] or 0} for r in rows}

    days = []
    for d in range(1, num_days + 1):
        date_str = f"{year:04d}-{month:02d}-{d:02d}"
        info = by_date.get(date_str, {"count": 0, "guests": 0})
        booked_minutes = info["count"] * RESERVATION_DURATION_MINUTES
        pct = round(min(100.0, booked_minutes / available_minutes_per_day * 100), 1) if available_minutes_per_day else 0.0
        days.append({
            "date": date_str,
            "reservationCount": info["count"],
            "totalGuests": info["guests"],
            "bookedPct": pct,
            "busyLevel": _busy_level(pct),
        })

    return {"year": year, "month": month, "totalTables": total_tables, "days": days}


def get_week_availability_grid(anchor_date_str):
    """Given any date, finds the Mon-Sun week containing it and returns,
    for every day x time-slot combination, how many of the restaurant's
    tables are free - the same overlap check get_table_availability() does
    for one slot, computed for the whole week's grid at once so the week
    view doesn't need 7*27 separate requests."""
    anchor = _parse_date(anchor_date_str)
    if anchor is None:
        raise ValueError(f"Invalid date: {anchor_date_str}")
    monday = anchor - timedelta(days=anchor.weekday())

    total_tables = len(get_all_tables())

    week = []
    with get_connection() as conn:
        for i in range(7):
            day = monday + timedelta(days=i)
            date_str = day.isoformat()
            existing = _reservations_on_date(conn, date_str)
            existing_bounds = [_slot_bounds(r["reservation_date"], r["reservation_time"]) + (r["table_id"],) for r in existing]

            slots = []
            for slot_time in RESERVATION_TIME_SLOTS:
                s_start, s_end = _slot_bounds(date_str, slot_time)
                busy_ids = {
                    table_id for (r_start, r_end, table_id) in existing_bounds
                    if s_start < r_end and r_start < s_end
                }
                slots.append({
                    "time": slot_time,
                    "availableTables": total_tables - len(busy_ids),
                    "totalTables": total_tables,
                })
            week.append({"date": date_str, "weekday": day.strftime("%a"), "slots": slots})

    return {"weekStart": monday.isoformat(), "totalTables": total_tables, "days": week}


def get_table_availability(date_str, time_str, duration_minutes=RESERVATION_DURATION_MINUTES):
    """
    Returns every table with an `available` flag for the requested date/time
    slot, based on whether an existing (non-cancelled) reservation for that
    table overlaps the requested [start, end) window.
    """
    requested_start, requested_end = _slot_bounds(date_str, time_str, duration_minutes)

    with get_connection() as conn:
        existing = _reservations_on_date(conn, date_str)

    busy_table_ids = set()
    for r in existing:
        r_start, r_end = _slot_bounds(r["reservation_date"], r["reservation_time"])
        if requested_start < r_end and r_start < requested_end:
            busy_table_ids.add(r["table_id"])

    tables = get_all_tables()
    for t in tables:
        t["available"] = t["id"] not in busy_table_ids
    return tables


def create_reservation(table_id, date_str, time_str, guests, guest_name, guest_phone=None):
    """
    Validates the table exists, fits the party size, and is free for the
    requested slot, then books it. Returns the created reservation dict, or
    a dict with an "error" key describing why it failed.
    """
    guests = max(1, int(guests))

    with get_connection() as conn:
        table_row = conn.execute(
            "SELECT * FROM restaurant_tables WHERE id = ?", (table_id,)
        ).fetchone()
        if not table_row:
            return {"error": "That table does not exist."}

        table = _row_to_table(table_row)
        if guests > table["capacity"]:
            return {"error": f"Table {table['label']} seats up to {table['capacity']} guests."}

        try:
            requested_start, requested_end = _slot_bounds(date_str, time_str)
        except ValueError:
            return {"error": "Invalid date or time format."}

        existing = _reservations_on_date(conn, date_str)
        for r in existing:
            if r["table_id"] != table_id:
                continue
            r_start, r_end = _slot_bounds(r["reservation_date"], r["reservation_time"])
            if requested_start < r_end and r_start < requested_end:
                return {"error": f"Table {table['label']} is already booked around that time."}

        reservation_number = f"RES-{int(time.time() * 1000)}"
        created_at = time.strftime("%Y-%m-%d %H:%M:%S")

        conn.execute(
            """
            INSERT INTO reservations
                (reservation_number, table_id, guest_name, guest_phone, guests,
                 reservation_date, reservation_time, created_at, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'confirmed')
            """,
            (
                reservation_number,
                table_id,
                guest_name.strip(),
                (guest_phone or "").strip(),
                guests,
                date_str,
                time_str,
                created_at,
            ),
        )

    return get_reservation(reservation_number)


def _row_to_reservation(row):
    return {
        "reservationNumber": row["reservation_number"],
        "tableId": row["table_id"],
        "tableLabel": row["label"],
        "section": row["section"],
        "capacity": row["capacity"],
        "guestName": row["guest_name"],
        "guestPhone": row["guest_phone"],
        "guests": row["guests"],
        "date": row["reservation_date"],
        "time": row["reservation_time"],
        "createdAt": row["created_at"],
        "status": row["status"],
    }


def get_reservation(reservation_number):
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT res.*, t.label AS label, t.section AS section, t.capacity AS capacity
            FROM reservations res
            JOIN restaurant_tables t ON t.id = res.table_id
            WHERE res.reservation_number = ?
            """,
            (reservation_number,),
        ).fetchone()
        if not row:
            return None
        return _row_to_reservation(row)


def get_all_reservations():
    """Used by the admin dashboard - every reservation, soonest first."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT res.*, t.label AS label, t.section AS section, t.capacity AS capacity
            FROM reservations res
            JOIN restaurant_tables t ON t.id = res.table_id
            ORDER BY res.reservation_date ASC, res.reservation_time ASC
            """
        ).fetchall()
        return [_row_to_reservation(r) for r in rows]


# ---------------------------------------------------------------------------
# Admin Control Panel — Menu management (Add Food / Remove Food / Edit Price)
# ---------------------------------------------------------------------------

def add_menu_item(data):
    """Add a new dish. `data` uses the same camelCase-friendly keys the
    admin form sends; unspecified nutrition fields are simply left null."""
    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO menu_items
                (name, price, description, category, tags, image_url,
                 calories, protein_g, carbs_g, fat_g, sugar_g, sodium_mg)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data["name"].strip(),
                float(data["price"]),
                (data.get("description") or "").strip(),
                (data.get("category") or "Lunch").strip(),
                json.dumps(data.get("tags") or []),
                (data.get("imageUrl") or "").strip() or None,
                data.get("calories"),
                data.get("protein"),
                data.get("carbs"),
                data.get("fat"),
                data.get("sugar"),
                data.get("sodium"),
            ),
        )
        new_id = cursor.lastrowid
        row = conn.execute("SELECT * FROM menu_items WHERE id = ?", (new_id,)).fetchone()
        return _row_to_menu_item(row)


def update_menu_item(item_id, data):
    """Partial update of a dish - used for both 'Edit Price' (price only)
    and fuller edits. Only fields present in `data` are changed."""
    with get_connection() as conn:
        existing = conn.execute("SELECT * FROM menu_items WHERE id = ?", (item_id,)).fetchone()
        if not existing:
            return None

        columns = []
        values = []

        simple_fields = {
            "name": "name", "price": "price", "description": "description",
            "category": "category", "imageUrl": "image_url",
        }
        for key, column in simple_fields.items():
            if key in data and data[key] is not None:
                columns.append(f"{column} = ?")
                values.append(data[key])

        if "tags" in data and data["tags"] is not None:
            columns.append("tags = ?")
            values.append(json.dumps(data["tags"]))

        nutrition_fields = {
            "calories": "calories", "protein": "protein_g", "carbs": "carbs_g",
            "fat": "fat_g", "sugar": "sugar_g", "sodium": "sodium_mg",
        }
        for key, column in nutrition_fields.items():
            if key in data:
                columns.append(f"{column} = ?")
                values.append(data[key])

        if columns:
            values.append(item_id)
            conn.execute(f"UPDATE menu_items SET {', '.join(columns)} WHERE id = ?", values)

        row = conn.execute("SELECT * FROM menu_items WHERE id = ?", (item_id,)).fetchone()
        return _row_to_menu_item(row)


def delete_menu_item(item_id):
    """Remove a dish from the menu. Past orders keep their historical
    order_items rows (menu_item_id just won't resolve to a live item
    anymore), so old bills/analytics are unaffected."""
    with get_connection() as conn:
        existing = conn.execute("SELECT id FROM menu_items WHERE id = ?", (item_id,)).fetchone()
        if not existing:
            return False
        conn.execute("DELETE FROM menu_items WHERE id = ?", (item_id,))
        return True


# ---------------------------------------------------------------------------
# Admin Control Panel — Inventory
# ---------------------------------------------------------------------------

def _row_to_inventory(row):
    return {
        "id": row["id"],
        "itemName": row["item_name"],
        "category": row["category"],
        "quantity": row["quantity"],
        "unit": row["unit"],
        "reorderLevel": row["reorder_level"],
        "lastRestocked": row["last_restocked"],
        "lowStock": row["quantity"] <= row["reorder_level"],
    }


def get_all_inventory():
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM inventory ORDER BY item_name").fetchall()
        return [_row_to_inventory(r) for r in rows]


def add_inventory_item(data):
    today = time.strftime("%Y-%m-%d")
    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO inventory (item_name, category, quantity, unit, reorder_level, last_restocked)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                data["itemName"].strip(),
                (data.get("category") or "").strip() or None,
                float(data.get("quantity", 0)),
                (data.get("unit") or "kg").strip(),
                float(data.get("reorderLevel", 0)),
                today,
            ),
        )
        new_id = cursor.lastrowid
        row = conn.execute("SELECT * FROM inventory WHERE id = ?", (new_id,)).fetchone()
        return _row_to_inventory(row)


def update_inventory_item(item_id, data):
    today = time.strftime("%Y-%m-%d")
    with get_connection() as conn:
        existing = conn.execute("SELECT * FROM inventory WHERE id = ?", (item_id,)).fetchone()
        if not existing:
            return None

        columns, values = [], []
        simple_fields = {
            "itemName": "item_name", "category": "category",
            "quantity": "quantity", "unit": "unit", "reorderLevel": "reorder_level",
        }
        for key, column in simple_fields.items():
            if key in data and data[key] is not None:
                columns.append(f"{column} = ?")
                values.append(data[key])

        if "quantity" in data and data["quantity"] is not None:
            columns.append("last_restocked = ?")
            values.append(today)

        if columns:
            values.append(item_id)
            conn.execute(f"UPDATE inventory SET {', '.join(columns)} WHERE id = ?", values)

        row = conn.execute("SELECT * FROM inventory WHERE id = ?", (item_id,)).fetchone()
        return _row_to_inventory(row)


def delete_inventory_item(item_id):
    with get_connection() as conn:
        existing = conn.execute("SELECT id FROM inventory WHERE id = ?", (item_id,)).fetchone()
        if not existing:
            return False
        conn.execute("DELETE FROM inventory WHERE id = ?", (item_id,))
        return True


# ---------------------------------------------------------------------------
# Admin Control Panel — Staff
# ---------------------------------------------------------------------------

def _row_to_staff(row):
    return {
        "id": row["id"],
        "name": row["name"],
        "role": row["role"],
        "phone": row["phone"],
        "email": row["email"],
        "shift": row["shift"],
        "status": row["status"],
        "joinedDate": row["joined_date"],
    }


def get_all_staff():
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM staff ORDER BY name").fetchall()
        return [_row_to_staff(r) for r in rows]


def add_staff(data):
    today = time.strftime("%Y-%m-%d")
    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO staff (name, role, phone, email, shift, status, joined_date)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data["name"].strip(),
                data["role"].strip(),
                (data.get("phone") or "").strip() or None,
                (data.get("email") or "").strip() or None,
                (data.get("shift") or "Morning").strip(),
                (data.get("status") or "Active").strip(),
                today,
            ),
        )
        new_id = cursor.lastrowid
        row = conn.execute("SELECT * FROM staff WHERE id = ?", (new_id,)).fetchone()
        return _row_to_staff(row)


def update_staff(staff_id, data):
    with get_connection() as conn:
        existing = conn.execute("SELECT * FROM staff WHERE id = ?", (staff_id,)).fetchone()
        if not existing:
            return None

        columns, values = [], []
        simple_fields = {
            "name": "name", "role": "role", "phone": "phone", "email": "email",
            "shift": "shift", "status": "status",
        }
        for key, column in simple_fields.items():
            if key in data and data[key] is not None:
                columns.append(f"{column} = ?")
                values.append(data[key])

        if columns:
            values.append(staff_id)
            conn.execute(f"UPDATE staff SET {', '.join(columns)} WHERE id = ?", values)

        row = conn.execute("SELECT * FROM staff WHERE id = ?", (staff_id,)).fetchone()
        return _row_to_staff(row)


def delete_staff(staff_id):
    with get_connection() as conn:
        existing = conn.execute("SELECT id FROM staff WHERE id = ?", (staff_id,)).fetchone()
        if not existing:
            return False
        conn.execute("DELETE FROM staff WHERE id = ?", (staff_id,))
        return True


# ---------------------------------------------------------------------------
# Admin Control Panel — Orders (list + status updates)
# ---------------------------------------------------------------------------

def get_orders_for_export(start_date=None, end_date=None):
    """Every order (no row cap, unlike get_all_orders_admin), optionally
    scoped to a date range - used by the CSV export endpoint."""
    start = _parse_date(start_date)
    end = _parse_date(end_date)

    query = """
        SELECT o.*, s.name AS assigned_staff_name
        FROM orders o
        LEFT JOIN staff s ON s.id = o.assigned_staff_id
    """
    params = []
    if start and end:
        query += " WHERE date(o.created_at) BETWEEN ? AND ?"
        params += [start.isoformat(), end.isoformat()]
    query += " ORDER BY o.created_at DESC"

    with get_connection() as conn:
        order_rows = conn.execute(query, params).fetchall()
        if not order_rows:
            return []
        order_ids = [r["id"] for r in order_rows]
        placeholders = ",".join("?" for _ in order_ids)
        item_rows = conn.execute(
            f"SELECT * FROM order_items WHERE order_id IN ({placeholders})", order_ids
        ).fetchall()

    items_by_order = defaultdict(list)
    for r in item_rows:
        items_by_order[r["order_id"]].append(f"{r['name']} x{r['quantity']}")

    return [
        {
            "orderId": r["order_number"],
            "orderDate": r["created_at"],
            "orderType": r["order_type"] or "Takeaway",
            "status": r["status"] or "Completed",
            "total": r["total"],
            "customerPhone": r["customer_phone"] or "",
            "paymentMethod": r["payment_method"] or "Cash on Delivery",
            "paymentStatus": r["payment_status"] or "Not Required",
            "assignedStaff": r["assigned_staff_name"] or "",
            "items": "; ".join(items_by_order.get(r["id"], [])),
        }
        for r in order_rows
    ]


def get_all_orders_admin(limit=200):
    """Every order, most recent first, with item lines - for the admin
    Orders tab. Separate from get_order()/create_order() above, which stay
    focused on the single-order checkout/bill flow."""
    with get_connection() as conn:
        order_rows = conn.execute(
            """
            SELECT o.*, s.name AS assigned_staff_name
            FROM orders o
            LEFT JOIN staff s ON s.id = o.assigned_staff_id
            ORDER BY o.created_at DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        if not order_rows:
            return []

        order_ids = [r["id"] for r in order_rows]
        placeholders = ",".join("?" for _ in order_ids)
        item_rows = conn.execute(
            f"SELECT * FROM order_items WHERE order_id IN ({placeholders})", order_ids
        ).fetchall()

        items_by_order = defaultdict(list)
        for r in item_rows:
            items_by_order[r["order_id"]].append(
                {"name": r["name"], "price": r["price"], "quantity": r["quantity"]}
            )

        return [
            {
                "orderId": r["order_number"],
                "orderDate": r["created_at"],
                "total": r["total"],
                "customerPhone": r["customer_phone"],
                "status": r["status"] or "Completed",
                "orderType": r["order_type"] or "Takeaway",
                "deliveryAddress": r["delivery_address"],
                "paymentMethod": r["payment_method"] or "Cash on Delivery",
                "paymentStatus": r["payment_status"] or "Not Required",
                "couponType": r["coupon_type"],
                "assignedStaffId": r["assigned_staff_id"],
                "assignedStaffName": r["assigned_staff_name"],
                "items": items_by_order.get(r["id"], []),
                "itemCount": sum(i["quantity"] for i in items_by_order.get(r["id"], [])),
            }
            for r in order_rows
        ]


def get_order_customer_phone(order_number):
    """Admin-only lookup used solely to send SMS status updates. The phone
    number is deliberately left out of get_order()'s public dict (that
    endpoint has no auth - anyone with an order ID can fetch it), so
    call sites for this must already be behind @require_admin_auth."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT customer_phone FROM orders WHERE order_number = ?", (order_number,)
        ).fetchone()
        return row["customer_phone"] if row else None


ORDER_STATUSES = {"Pending", "Preparing", "Ready", "Completed", "Cancelled"}


def update_order_status(order_number, status):
    if status not in ORDER_STATUSES:
        return None
    with get_connection() as conn:
        existing = conn.execute(
            "SELECT id FROM orders WHERE order_number = ?", (order_number,)
        ).fetchone()
        if not existing:
            return None
        conn.execute(
            "UPDATE orders SET status = ?, status_updated_at = ? WHERE order_number = ?",
            (status, time.strftime("%Y-%m-%d %H:%M:%S"), order_number),
        )
    return get_order(order_number)


# ---------------------------------------------------------------------------
# Admin Control Panel — Customers (aggregated from order history)
# ---------------------------------------------------------------------------
# Note: this is a phone-number analytics rollup used by the admin dashboard,
# distinct from the `customers` table below (real login accounts). A signed
# up customer's phone number will show up here too once they've ordered.

def get_all_customers():
    """One row per phone number that has ever placed an order, aggregated
    from the orders table."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT customer_phone,
                   COUNT(*) AS order_count,
                   SUM(total) AS total_spent,
                   AVG(total) AS avg_spend,
                   MAX(created_at) AS last_order_date,
                   MIN(created_at) AS first_order_date
            FROM orders
            WHERE customer_phone IS NOT NULL AND customer_phone != ''
            GROUP BY customer_phone
            ORDER BY total_spent DESC
            """
        ).fetchall()

        customers = []
        for r in rows:
            order_count = r["order_count"]
            tier = "New"
            if order_count >= 8:
                tier = "VIP"
            elif order_count >= 3:
                tier = "Regular"
            customers.append({
                "phone": r["customer_phone"],
                "orderCount": order_count,
                "totalSpent": round(r["total_spent"], 2),
                "avgSpend": round(r["avg_spend"], 2),
                "lastOrderDate": r["last_order_date"],
                "firstOrderDate": r["first_order_date"],
                "tier": tier,
            })
        return customers


# ---------------------------------------------------------------------------
# Customer Login (real accounts: name/phone/password, separate from the
# phone-number analytics rollup above)
# ---------------------------------------------------------------------------

def _customer_row_to_dict(row):
    return {
        "id": row["id"],
        "name": row["name"],
        "phone": row["phone"],
        "email": row["email"],
        "createdAt": row["created_at"],
    }


def create_customer(name, phone, password_hash, email=None):
    """Creates a new customer account. Returns the customer dict, or None if
    that phone number is already registered (phone doubles as the username)."""
    with get_connection() as conn:
        existing = conn.execute(
            "SELECT id FROM customers WHERE phone = ?", (phone,)
        ).fetchone()
        if existing:
            return None
        created_at = time.strftime("%Y-%m-%d %H:%M:%S")
        cursor = conn.execute(
            "INSERT INTO customers (name, phone, email, password_hash, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (name, phone, email, password_hash, created_at),
        )
        customer_id = cursor.lastrowid
    return get_customer_by_id(customer_id)


def get_customer_by_phone(phone):
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM customers WHERE phone = ?", (phone,)
        ).fetchone()
    return row  # raw row (includes password_hash) so app.py can verify it


def get_customer_by_id(customer_id):
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM customers WHERE id = ?", (customer_id,)
        ).fetchone()
    return _customer_row_to_dict(row) if row else None


def get_orders_for_customer(customer_id):
    """Order history for a logged-in customer's "My Orders" view, newest
    first. Matches on customer_id (set at checkout time for whoever was
    logged in then) rather than phone, so it stays accurate even if the
    customer later changes the phone number they type at checkout."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT order_number FROM orders WHERE customer_id = ? "
            "ORDER BY created_at DESC",
            (customer_id,),
        ).fetchall()
    return [get_order(r["order_number"]) for r in rows]
