"""
Optional: populate the database with realistic-looking historical orders so
the Admin Analytics Dashboard has something to show right after a fresh
clone (a brand-new restaurant obviously has no order history yet).

This is purely a demo-data helper — it does NOT run automatically. Run it
by hand whenever you want sample data:

    cd backend
    python seed_demo_orders.py            # adds ~70 days of demo orders
    python seed_demo_orders.py --reset     # wipes existing orders first

It writes directly to the orders / order_items tables (bypassing the normal
/api/orders flow) so it can backdate `created_at` to realistic historical
timestamps and vary order volume by day and hour.
"""

import argparse
import random
import time
from datetime import datetime, timedelta

import database
import smart_coupons
from seed_data import MENU_ITEMS

DAYS_OF_HISTORY = 70

# A pool of repeat "regulars" (phone -> spending personality) so Smart
# Coupons has real repeat-customer history to reason over in the demo data.
# Everyone else is a one-off anonymous order (no phone), same as a real
# walk-in who skips the optional phone field.
DEMO_REGULARS = [
    {"phone": "9820011111", "min_items": 3, "max_items": 4, "qty_weights": [2, 3, 4]},  # big spender
    {"phone": "9820022222", "min_items": 3, "max_items": 4, "qty_weights": [2, 3, 3]},  # big spender
    {"phone": "9820033333", "min_items": 1, "max_items": 2, "qty_weights": [3, 1, 1]},  # frequent, light orders
    {"phone": "9820044444", "min_items": 1, "max_items": 2, "qty_weights": [3, 1, 1]},  # frequent, light orders
]
CHANCE_ORDER_IS_A_REGULAR = 0.35

# Roughly models a real restaurant's rush: quiet mornings, a lunch peak,
# a bigger dinner peak, and a late-night trickle.
HOUR_WEIGHTS = {
    7: 1, 8: 2, 9: 2, 10: 2,
    11: 4, 12: 9, 13: 8, 14: 4,
    15: 2, 16: 2, 17: 4, 18: 6,
    19: 10, 20: 9, 21: 6, 22: 3, 23: 1,
}


def random_hour():
    hours = list(HOUR_WEIGHTS.keys())
    weights = list(HOUR_WEIGHTS.values())
    return random.choices(hours, weights=weights, k=1)[0]


def random_order_items(profile=None):
    """Pick a handful of distinct menu items with quantities for one order.
    `profile`: an optional entry from DEMO_REGULARS that biases the order
    size, so "big spender" regulars actually look like big spenders."""
    if profile:
        item_count = random.randint(profile["min_items"], profile["max_items"])
        qty_weights = profile["qty_weights"]
    else:
        item_count = random.choices([1, 2, 3, 4], weights=[3, 4, 2, 1], k=1)[0]
        qty_weights = [6, 3, 1]

    chosen = random.sample(MENU_ITEMS, k=item_count)
    lines = []
    for item in chosen:
        qty = random.choices([1, 2, 3], weights=qty_weights, k=1)[0]
        lines.append(
            {
                "menu_item_id": item["id"],
                "name": item["name"],
                "price": item["price"],
                "quantity": qty,
            }
        )
    return lines


def insert_order(conn, created_at, lines, customer_phone=None):
    total = sum(l["price"] * l["quantity"] for l in lines)
    order_number = f"TSH-DEMO-{created_at.strftime('%Y%m%d%H%M%S')}-{random.randint(100, 999)}"

    # Run the real Smart Coupons engine against this "customer"'s history so
    # far, exactly like the live /api/orders flow does. Pass `conn` through
    # so these lookups see rows already inserted earlier in this same
    # seeding run/transaction (a fresh connection wouldn't, since none of
    # this is committed until `seed()`'s `with` block exits).
    stats = database.get_customer_stats(customer_phone, conn=conn) if customer_phone else None
    if customer_phone and stats is None:
        stats = {"orderCount": 0, "avgSpend": None, "lastOrderDate": None, "treatAttachRate": 0.0}
    global_avg = database.get_overall_avg_order_value(conn=conn)
    coupon = smart_coupons.decide_coupon(total, stats, global_avg)

    cursor = conn.execute(
        """
        INSERT INTO orders (
            order_number, created_at, total, customer_phone,
            coupon_type, coupon_title, coupon_description, coupon_value,
            coupon_savings, coupon_reason, coupon_segment
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            order_number, created_at.strftime(database.DATE_FMT), total, customer_phone,
            coupon["couponType"], coupon["title"], coupon["description"],
            str(coupon["value"]) if coupon["value"] is not None else None,
            coupon["estimatedSavings"], coupon["reason"], coupon["segment"],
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
            for l in lines
        ],
    )


def seed(reset=False):
    database.init_db()

    with database.get_connection() as conn:
        if reset:
            conn.execute("DELETE FROM order_items")
            conn.execute("DELETE FROM orders")
            print("Cleared existing orders.")

        today = datetime.now().date()
        total_orders = 0

        for day_offset in range(DAYS_OF_HISTORY, -1, -1):
            day = today - timedelta(days=day_offset)
            # Slight upward trend over time (more recent days busier) plus
            # weekend bump, so charts show a believable growth curve.
            trend = 1 + (DAYS_OF_HISTORY - day_offset) / DAYS_OF_HISTORY  # 1.0 -> 2.0
            weekend_bump = 1.4 if day.weekday() >= 5 else 1.0
            base_orders_today = random.randint(4, 9)
            orders_today = max(1, round(base_orders_today * trend * weekend_bump))

            for _ in range(orders_today):
                hour = random_hour()
                minute = random.randint(0, 59)
                second = random.randint(0, 59)
                created_at = datetime(day.year, day.month, day.day, hour, minute, second)

                profile = None
                phone = None
                if random.random() < CHANCE_ORDER_IS_A_REGULAR:
                    profile = random.choice(DEMO_REGULARS)
                    phone = profile["phone"]

                lines = random_order_items(profile)
                insert_order(conn, created_at, lines, customer_phone=phone)
                total_orders += 1

        print(f"Inserted {total_orders} demo orders across {DAYS_OF_HISTORY + 1} days.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed demo order history for the analytics dashboard.")
    parser.add_argument("--reset", action="store_true", help="Delete existing orders first.")
    args = parser.parse_args()
    seed(reset=args.reset)
