"""
Smart Coupons - an AI decision engine that picks the *right* reward for each
customer instead of handing out a random/generic coupon to everyone.

Instead of "10% OFF FOR ALL", the engine looks at what this specific
customer's order history actually looks like and picks whichever reward is
most likely to (a) actually change their behaviour and (b) cost the
restaurant the least while doing it:

  - A customer who reliably spends a lot (e.g. usually ~Rs 800) is already
    a big spender - a straight discount rewards and reinforces that habit.
  - A customer who orders often but never adds a sweet/extra is nudged with
    a free item instead of cash off - it upsells a category they're missing,
    rather than discounting food they were going to buy anyway.
  - A customer who hasn't been back in a while gets a "win-back" offer.
  - A brand new customer with no history yet gets a small welcome nudge
    instead of nothing, or instead of a needlessly large discount.

NOTE (honesty about the "AI"): there's no historical "which coupon actually
worked" outcome data available in this demo (that would require running the
same customer through A/B'd offers over months and recording repeat visits),
so this is a transparent, weighted **rule-based decision engine** rather than
a supervised model trained on labelled outcomes - the same approach real
restaurant-tech coupon engines use under the hood. Every decision returns its
`reason` so the logic is never a black box - see `_reason_for_stats` below.
"""

from datetime import datetime

# ---------------------------------------------------------------------------
# Tunable thresholds - the "policy" the AI engine reasons over
# ---------------------------------------------------------------------------

HIGH_SPEND_AVG = 700          # avg order value that counts as a "big spender"
HIGH_SPEND_MIN_ORDERS = 3     # ...seen consistently across at least this many past orders
FREQUENT_MIN_ORDERS = 2       # "regular" customer - enough orders to have a pattern
LOW_TREAT_ATTACH_RATE = 0.3   # below this fraction of orders containing a treat -> nudge them
LAPSED_DAYS = 21              # no order in this many days -> win-back offer
NEW_CUSTOMER_BIG_CART = 350   # first order this big or more -> encourage them to complete it
GENERIC_BIG_CART = 500        # no phone given at all, but cart itself is large

PERCENT_HIGH = 15             # discount % for loyal big spenders
PERCENT_WINBACK = 20          # discount % to win back a lapsed customer
PERCENT_WELCOME = 10          # discount % for a promising first-time/no-history order
PERCENT_GENERIC = 8           # small discount when we have zero customer signal at all

# The "free treat" reward references a real, inexpensive menu item so the
# coupon can actually be redeemed against something on the menu.
TREAT_ITEM_NAME = "French Fries"
TREAT_ITEM_PRICE = 70


def _pct_discount_coupon(percent, current_total, title, reason, segment):
    savings = round(current_total * percent / 100, 2)
    return {
        "available": True,
        "couponType": "PERCENT_OFF",
        "title": title,
        "description": f"{percent}% off this order",
        "value": percent,
        "estimatedSavings": savings,
        "reason": reason,
        "segment": segment,
    }


def _free_item_coupon(title, reason, segment):
    return {
        "available": True,
        "couponType": "FREE_ITEM",
        "title": title,
        "description": f"A free {TREAT_ITEM_NAME} with this order",
        "value": TREAT_ITEM_NAME,
        "estimatedSavings": TREAT_ITEM_PRICE,
        "reason": reason,
        "segment": segment,
    }


def _no_coupon(reason, segment):
    return {
        "available": False,
        "couponType": "NONE",
        "title": "No coupon this time",
        "description": None,
        "value": None,
        "estimatedSavings": 0,
        "reason": reason,
        "segment": segment,
    }


def decide_coupon(current_total, stats, global_avg_order_value=None):
    """
    Decide which coupon (if any) this order should get.

    current_total: the Rupee total of the order currently being placed.
    stats: dict from database.get_customer_stats(phone), or None if no phone
           was given / this is genuinely the first order the system has ever
           seen for that phone:
             {
               "orderCount": int,           # past orders (not counting this one)
               "avgSpend": float | None,
               "lastOrderDate": "YYYY-MM-DD HH:MM:SS" | None,
               "treatAttachRate": float,    # 0..1, share of past orders with a treat item
             }
    global_avg_order_value: restaurant-wide average order value, used as a
           reasonable baseline when we have no history for this customer.
    """
    order_count = (stats or {}).get("orderCount", 0) or 0
    avg_spend = (stats or {}).get("avgSpend")
    last_order_date = (stats or {}).get("lastOrderDate")
    treat_attach_rate = (stats or {}).get("treatAttachRate")

    # --- No phone at all: zero customer signal, decide on cart size alone ---
    if stats is None:
        if current_total >= GENERIC_BIG_CART:
            return _pct_discount_coupon(
                PERCENT_GENERIC,
                current_total,
                "Thanks for the big order!",
                f"Order total (Rs {current_total:.0f}) is well above typical, "
                "but no phone number was given so there's no order history to "
                "personalise against - a small blanket discount is the safest reward.",
                "anonymous-large-order",
            )
        return _no_coupon(
            "No phone number was provided, so there's no purchase history to "
            "personalise a reward from. Add a phone number at checkout to start "
            "earning Smart Coupons.",
            "anonymous",
        )

    # --- Lapsed customer: hasn't ordered in a while, win them back ---
    if order_count >= 1 and last_order_date:
        try:
            last_dt = datetime.strptime(last_order_date, "%Y-%m-%d %H:%M:%S")
            days_since = (datetime.now() - last_dt).days
        except ValueError:
            days_since = None
        if days_since is not None and days_since >= LAPSED_DAYS:
            return _pct_discount_coupon(
                PERCENT_WINBACK,
                current_total,
                "Welcome back!",
                f"It's been {days_since} days since their last order (vs the "
                f"{LAPSED_DAYS}-day lapsed threshold) - a stronger win-back "
                "discount is worth more than a small one to bring a lapsed "
                "customer back into the habit of ordering.",
                "lapsed",
            )

    # --- Loyal big spender: reward + reinforce the existing habit ---
    if order_count >= HIGH_SPEND_MIN_ORDERS and avg_spend is not None and avg_spend >= HIGH_SPEND_AVG:
        return _pct_discount_coupon(
            PERCENT_HIGH,
            current_total,
            "You're one of our top regulars!",
            f"Across {order_count} past orders they average Rs {avg_spend:.0f} "
            f"per visit (>= Rs {HIGH_SPEND_AVG} threshold) - already a high-value "
            "regular, so a straight discount rewards and reinforces that spend "
            "level rather than risking it on an untested offer.",
            "loyal-big-spender",
        )

    # --- Frequent customer who rarely adds a treat: upsell nudge, not cash off ---
    if (
        order_count >= FREQUENT_MIN_ORDERS
        and treat_attach_rate is not None
        and treat_attach_rate < LOW_TREAT_ATTACH_RATE
    ):
        return _free_item_coupon(
            "A little something extra, on us",
            f"Across {order_count} past orders only {treat_attach_rate * 100:.0f}% "
            f"included a treat item (below the {LOW_TREAT_ATTACH_RATE * 100:.0f}% "
            "attach-rate threshold) - a free treat introduces a category they "
            "rarely try, which is more effective than discounting food they "
            "were already going to order anyway.",
            "treat-upsell",
        )

    # --- New / thin history, but a promising order size: small welcome nudge ---
    if order_count == 0:
        threshold = global_avg_order_value or NEW_CUSTOMER_BIG_CART
        if current_total >= max(threshold, NEW_CUSTOMER_BIG_CART * 0.6):
            return _pct_discount_coupon(
                PERCENT_WELCOME,
                current_total,
                "Welcome to Dinely!",
                "This is their first tracked order and it's already a solid "
                f"size (Rs {current_total:.0f}) - a modest welcome discount "
                "makes a good first impression without over-discounting an "
                "unproven customer relationship.",
                "welcome",
            )
        return _no_coupon(
            "This is their first tracked order and it's a small one - not "
            "enough signal yet to justify a reward. Order a couple more times "
            "to start unlocking Smart Coupons.",
            "new-customer",
        )

    # --- Default: some history, but doesn't clear any reward bar yet ---
    return _no_coupon(
        f"Across {order_count} past order(s), spending and treat-ordering "
        "patterns don't yet clear any reward threshold - keep ordering to "
        "unlock a loyalty discount or a free treat.",
        "regular-no-trigger",
    )
