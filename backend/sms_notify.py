"""
SMS notifications for order status changes (Twilio).

Follows the same lazy-client, fail-soft pattern as payment_gateway.py and
invoice.py's SMTP integration: the rest of the site keeps working even if
Twilio isn't configured, and callers are expected to swallow errors from
here rather than fail the request that triggered the notification (a
customer's order status update should never fail just because an SMS
couldn't be sent).

Get free trial credentials at: https://www.twilio.com/try-twilio
"""

import os

TWILIO_ACCOUNT_SID = os.environ.get("TWILIO_ACCOUNT_SID")
TWILIO_AUTH_TOKEN = os.environ.get("TWILIO_AUTH_TOKEN")
TWILIO_FROM_NUMBER = os.environ.get("TWILIO_FROM_NUMBER")

_client = None

STATUS_MESSAGES = {
    "Preparing": "Your order {order_id} is now being prepared. 🍳",
    "Ready": {
        "Dine-in": "Your order {order_id} is ready to be served!",
        "Takeaway": "Your order {order_id} is ready for pickup!",
        "Delivery": "Your order {order_id} is out for delivery!",
    },
    "Completed": {
        "Dine-in": "Your order {order_id} has been served. Enjoy your meal!",
        "Takeaway": "Your order {order_id} has been picked up. Enjoy!",
        "Delivery": "Your order {order_id} has been delivered. Enjoy!",
    },
    "Cancelled": "Your order {order_id} has been cancelled. Please contact us if you have questions.",
}


def is_configured():
    return bool(TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN and TWILIO_FROM_NUMBER)


def _get_client():
    global _client
    if not is_configured():
        raise RuntimeError(
            "SMS notifications aren't configured. Add TWILIO_ACCOUNT_SID, "
            "TWILIO_AUTH_TOKEN and TWILIO_FROM_NUMBER to backend/.env "
            "(see .env.example) - until then, live tracking still works, "
            "just without text messages."
        )
    if _client is None:
        try:
            from twilio.rest import Client
        except ImportError as e:
            raise RuntimeError(
                "The 'twilio' package isn't installed. Run: "
                "pip install -r requirements.txt"
            ) from e
        _client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)
    return _client


def _message_for(status, order_type, order_id):
    template = STATUS_MESSAGES.get(status)
    if template is None:
        return None
    if isinstance(template, dict):
        template = template.get(order_type, template.get("Takeaway"))
    return template.format(order_id=order_id)


def send_status_update(phone, order_id, status, order_type):
    """
    Best-effort SMS on a status change. Returns True if sent, False if
    skipped (not configured, or this status has no message). Raises only on
    a genuine Twilio API error - callers should still wrap this in a
    try/except so a flaky SMS provider never breaks order status updates.
    """
    if not phone or not is_configured():
        return False
    body = _message_for(status, order_type, order_id)
    if not body:
        return False

    client = _get_client()
    to_number = phone if phone.startswith("+") else f"+91{phone}"  # assume Indian numbers, same as the rest of the app
    client.messages.create(body=body, from_=TWILIO_FROM_NUMBER, to=to_number)
    return True
