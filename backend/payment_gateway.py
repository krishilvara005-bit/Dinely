"""
Payment Gateway integration (Razorpay).

Used for the "UPI" / "Card" checkout options - "Cash on Delivery" never
touches this module. Follows the same lazy-client, fail-soft pattern as
chatbot.py: the rest of the site keeps working even if no Razorpay keys
have been configured, and every route that calls in here is expected to
handle a RuntimeError by falling back to Cash on Delivery.

Test mode: Razorpay's test keys (prefixed "rzp_test_") never move real
money, so this can be wired up and demoed safely with a free Razorpay
account. See backend/.env.example for where to get them.
"""

import os

RAZORPAY_KEY_ID = os.environ.get("RAZORPAY_KEY_ID")
RAZORPAY_KEY_SECRET = os.environ.get("RAZORPAY_KEY_SECRET")

_client = None


def is_configured():
    return bool(RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET)


def _get_client():
    global _client
    if not is_configured():
        raise RuntimeError(
            "Online payment isn't configured yet. Add RAZORPAY_KEY_ID and "
            "RAZORPAY_KEY_SECRET to backend/.env (see .env.example) - "
            "until then, orders fall back to Cash on Delivery."
        )
    if _client is None:
        try:
            import razorpay
        except ImportError as e:
            raise RuntimeError(
                "The 'razorpay' package isn't installed. Run: "
                "pip install -r requirements.txt"
            ) from e
        _client = razorpay.Client(auth=(RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET))
    return _client


def create_payment_order(amount_rupees, receipt, notes=None):
    """
    Creates a Razorpay Order for the given amount (in rupees - converted to
    paise, the smallest currency unit Razorpay expects) and returns the
    fields the frontend needs to open Razorpay Checkout:
        {razorpayOrderId, amount, currency, keyId}
    `receipt` should be our own order_number, so it's easy to reconcile.
    """
    client = _get_client()
    amount_paise = round(amount_rupees * 100)
    rp_order = client.order.create({
        "amount": amount_paise,
        "currency": "INR",
        "receipt": receipt,
        "notes": notes or {},
        "payment_capture": 1,  # auto-capture on successful authorization
    })
    return {
        "razorpayOrderId": rp_order["id"],
        "amount": amount_paise,
        "currency": rp_order["currency"],
        "keyId": RAZORPAY_KEY_ID,
    }


def verify_payment_signature(razorpay_order_id, razorpay_payment_id, razorpay_signature):
    """
    Confirms a checkout callback genuinely came from Razorpay (and wasn't
    forged/tampered with client-side) by recomputing the HMAC-SHA256
    signature Razorpay's docs specify and comparing it to the one sent
    back. Returns True/False - never trust a payment as "Paid" without
    this passing.
    """
    if not is_configured():
        return False
    client = _get_client()
    try:
        client.utility.verify_payment_signature({
            "razorpay_order_id": razorpay_order_id,
            "razorpay_payment_id": razorpay_payment_id,
            "razorpay_signature": razorpay_signature,
        })
        return True
    except Exception:
        return False
