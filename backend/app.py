"""
Dinely - Flask backend.

Serves:
  - The REST API under /api/*
  - The static frontend (frontend/ folder) so the whole app runs from a
    single `python app.py` command.
"""

import os
import secrets
import time as time_module
from flask import Flask, request, jsonify, send_from_directory, send_file, Response
from flask_socketio import SocketIO, join_room
from functools import wraps
from dotenv import load_dotenv
from werkzeug.security import generate_password_hash, check_password_hash

load_dotenv()  # reads backend/.env into the environment

import database
import chatbot
import ml_predictions
import smart_coupons
import invoice
import payment_gateway
import sms_notify
import admin_reports

FRONTEND_DIR = os.path.join(os.path.dirname(__file__), "..", "frontend")

app = Flask(__name__, static_folder=FRONTEND_DIR, static_url_path="")

# ---------------------------------------------------------------------------
# Live Order Tracking - WebSocket push
# ---------------------------------------------------------------------------
# async_mode="threading" runs on the same plain Werkzeug dev server as the
# rest of the app (no eventlet/gevent dependency needed) - fine for this
# project's scale. Each customer's browser joins a room named after their
# own order number, so status updates are pushed only to whoever is
# watching that order; the admin dashboard joins a shared "admin_orders"
# room so its Orders tab can refresh live as any order changes.
socketio = SocketIO(app, cors_allowed_origins="*", async_mode="threading")
ADMIN_ORDERS_ROOM = "admin_orders"


@socketio.on("subscribe_order")
def handle_subscribe_order(data):
    order_id = (data or {}).get("orderId")
    if order_id:
        join_room(order_id)


@socketio.on("subscribe_admin_orders")
def handle_subscribe_admin_orders():
    join_room(ADMIN_ORDERS_ROOM)


def _broadcast_order_update(order):
    """Pushes the updated order to anyone tracking it, and pings the admin
    dashboard so its Orders tab can refresh. Never raises - a broadcast
    hiccup should never break the API call that triggered it."""
    if not order:
        return
    try:
        socketio.emit("order_status", order, room=order["orderId"])
        socketio.emit("order_status", order, room=ADMIN_ORDERS_ROOM)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Admin authentication (password-protected admin panel)
# ---------------------------------------------------------------------------
# Simple, self-contained session-token auth: no user accounts, just one
# shared admin password (set ADMIN_PASSWORD in backend/.env). On successful
# login the server hands back a random token that must be sent as the
# X-Admin-Token header on every /api/admin/* (and admin-only analytics)
# request. Tokens live in memory only, so restarting the server logs
# everyone out, and each token expires after a few hours regardless.

ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "spicehouse-admin")
ADMIN_TOKEN_TTL_SECONDS = 8 * 60 * 60  # 8 hours

_admin_sessions = {}  # token -> expiry epoch seconds


def _issue_admin_token():
    token = secrets.token_hex(24)
    _admin_sessions[token] = time_module.time() + ADMIN_TOKEN_TTL_SECONDS
    return token


def _is_valid_admin_token(token):
    if not token:
        return False
    expiry = _admin_sessions.get(token)
    if expiry is None:
        return False
    if expiry < time_module.time():
        _admin_sessions.pop(token, None)
        return False
    return True


def require_admin_auth(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        token = request.headers.get("X-Admin-Token")
        if not _is_valid_admin_token(token):
            return jsonify({"error": "Unauthorized. Please log in to the admin panel."}), 401
        return f(*args, **kwargs)
    return wrapper


# ---------------------------------------------------------------------------
# Customer Login (real accounts: sign up / log in with phone + password)
# ---------------------------------------------------------------------------
# Same lightweight session-token pattern as admin auth above, just keyed to
# a customer id instead of a single shared password. Tokens live in memory
# only (restarting the server logs everyone out) and expire after a while -
# fine for a demo project; a production app would use signed/persisted
# sessions instead.

CUSTOMER_TOKEN_TTL_SECONDS = 30 * 24 * 60 * 60  # 30 days

_customer_sessions = {}  # token -> {"customerId": int, "expiry": epoch seconds}


def _issue_customer_token(customer_id):
    token = secrets.token_hex(24)
    _customer_sessions[token] = {
        "customerId": customer_id,
        "expiry": time_module.time() + CUSTOMER_TOKEN_TTL_SECONDS,
    }
    return token


def _get_session_customer_id(token):
    if not token:
        return None
    session = _customer_sessions.get(token)
    if session is None:
        return None
    if session["expiry"] < time_module.time():
        _customer_sessions.pop(token, None)
        return None
    return session["customerId"]


def require_customer_auth(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        customer_id = _get_session_customer_id(request.headers.get("X-Customer-Token"))
        if not customer_id:
            return jsonify({"error": "Please log in to your account."}), 401
        return f(customer_id, *args, **kwargs)
    return wrapper


# ---------------------------------------------------------------------------
# Frontend routes (serve the existing HTML/CSS/JS as-is)
# ---------------------------------------------------------------------------

@app.route("/")
def serve_index():
    return send_from_directory(FRONTEND_DIR, "index.html")


@app.route("/<path:path>")
def serve_static(path):
    full_path = os.path.join(FRONTEND_DIR, path)
    if os.path.isfile(full_path):
        return send_from_directory(FRONTEND_DIR, path)
    # Fallback for any unknown path -> index.html (simple SPA-style fallback)
    return send_from_directory(FRONTEND_DIR, "index.html")


# ---------------------------------------------------------------------------
# API: Menu
# ---------------------------------------------------------------------------

@app.route("/api/menu", methods=["GET"])
def api_get_menu():
    return jsonify(database.get_all_menu_items())


# ---------------------------------------------------------------------------
# API: Admin login / logout
# ---------------------------------------------------------------------------

@app.route("/api/admin/login", methods=["POST"])
def api_admin_login():
    body = request.get_json(silent=True) or {}
    password = body.get("password") or ""
    if not secrets.compare_digest(password, ADMIN_PASSWORD):
        return jsonify({"error": "Incorrect password."}), 401
    token = _issue_admin_token()
    return jsonify({"token": token, "expiresIn": ADMIN_TOKEN_TTL_SECONDS})


@app.route("/api/admin/logout", methods=["POST"])
def api_admin_logout():
    token = request.headers.get("X-Admin-Token")
    _admin_sessions.pop(token, None)
    return jsonify({"loggedOut": True})


# ---------------------------------------------------------------------------
# API: Customer Login (sign up / log in / order history)
# ---------------------------------------------------------------------------

def _normalize_phone(raw):
    return "".join(ch for ch in (raw or "") if ch.isdigit())


@app.route("/api/customers/register", methods=["POST"])
def api_customer_register():
    body = request.get_json(silent=True) or {}
    name = (body.get("name") or "").strip()
    phone = _normalize_phone(body.get("phone"))
    email = (body.get("email") or "").strip() or None
    password = body.get("password") or ""

    if not name or not phone or not password:
        return jsonify({"error": "Name, phone and password are all required."}), 400
    if len(phone) < 10:
        return jsonify({"error": "Please enter a valid 10-digit phone number."}), 400
    if len(password) < 6:
        return jsonify({"error": "Password must be at least 6 characters."}), 400

    customer = database.create_customer(name, phone, generate_password_hash(password), email)
    if not customer:
        return jsonify({"error": "An account with this phone number already exists. Try logging in instead."}), 409

    token = _issue_customer_token(customer["id"])
    return jsonify({"token": token, "expiresIn": CUSTOMER_TOKEN_TTL_SECONDS, "customer": customer}), 201


@app.route("/api/customers/login", methods=["POST"])
def api_customer_login():
    body = request.get_json(silent=True) or {}
    phone = _normalize_phone(body.get("phone"))
    password = body.get("password") or ""

    row = database.get_customer_by_phone(phone) if phone else None
    if not row or not check_password_hash(row["password_hash"], password):
        return jsonify({"error": "Incorrect phone number or password."}), 401

    token = _issue_customer_token(row["id"])
    customer = database.get_customer_by_id(row["id"])
    return jsonify({"token": token, "expiresIn": CUSTOMER_TOKEN_TTL_SECONDS, "customer": customer})


@app.route("/api/customers/logout", methods=["POST"])
def api_customer_logout():
    token = request.headers.get("X-Customer-Token")
    _customer_sessions.pop(token, None)
    return jsonify({"loggedOut": True})


@app.route("/api/customers/me", methods=["GET"])
@require_customer_auth
def api_customer_me(customer_id):
    customer = database.get_customer_by_id(customer_id)
    if not customer:
        return jsonify({"error": "Account not found."}), 404
    return jsonify(customer)


@app.route("/api/customers/me/orders", methods=["GET"])
@require_customer_auth
def api_customer_my_orders(customer_id):
    return jsonify(database.get_orders_for_customer(customer_id))


# ---------------------------------------------------------------------------
# API: Orders
# ---------------------------------------------------------------------------

@app.route("/api/orders", methods=["POST"])
def api_create_order():
    body = request.get_json(silent=True) or {}
    cart_items = body.get("items", [])
    customer_phone = (body.get("customerPhone") or "").strip() or None
    order_type = (body.get("orderType") or "Takeaway").strip()
    delivery_address = (body.get("deliveryAddress") or "").strip()
    payment_method = (body.get("paymentMethod") or "Cash on Delivery").strip()

    # If the customer is logged in, link the order to their account and (if
    # they didn't type a phone number at checkout) use the one on file - so
    # Smart Coupons still recognises them without asking twice.
    customer_id = _get_session_customer_id(request.headers.get("X-Customer-Token"))
    if customer_id:
        account = database.get_customer_by_id(customer_id)
        if account and not customer_phone:
            customer_phone = account["phone"]

    if not isinstance(cart_items, list) or not cart_items:
        return jsonify({"error": "Cart is empty or invalid."}), 400

    if order_type not in database.ORDER_TYPES:
        return jsonify({"error": f"orderType must be one of {sorted(database.ORDER_TYPES)}."}), 400
    if payment_method not in database.PAYMENT_METHODS:
        return jsonify({"error": f"paymentMethod must be one of {sorted(database.PAYMENT_METHODS)}."}), 400
    if order_type == "Delivery" and not delivery_address:
        return jsonify({"error": "A delivery address is required for delivery orders."}), 400

    order = database.create_order(
        cart_items, customer_phone,
        order_type=order_type, delivery_address=delivery_address, payment_method=payment_method,
        customer_id=customer_id,
    )
    if not order:
        return jsonify({"error": "None of the items in the cart were valid."}), 400

    # For "UPI"/"Card" the customer pays online via Razorpay Checkout right
    # after this response comes back. "Cash on Delivery" skips the gateway
    # entirely. If Razorpay isn't configured on this server, the order still
    # goes through - it just falls back to Cash on Delivery / pay at the
    # counter, same as before this feature existed.
    if payment_method != "Cash on Delivery" and payment_gateway.is_configured():
        try:
            gateway_order = payment_gateway.create_payment_order(
                order["totalBill"], receipt=order["orderId"],
            )
            order = database.set_razorpay_order(order["orderId"], gateway_order["razorpayOrderId"])
            order["razorpayKeyId"] = gateway_order["keyId"]
            order["razorpayAmount"] = gateway_order["amount"]
        except RuntimeError:
            # Gateway briefly unavailable/misconfigured - don't block the
            # order, just leave paymentStatus as "Pending" for the customer
            # to settle at the counter instead.
            pass

    _broadcast_order_update(order)
    return jsonify(order), 201


@app.route("/api/orders/<order_number>", methods=["GET"])
def api_get_order(order_number):
    order = database.get_order(order_number)
    if not order:
        return jsonify({"error": "Order not found."}), 404
    return jsonify(order)


@app.route("/api/orders/<order_number>/live-tracking", methods=["GET"])
def api_live_tracking(order_number):
    order = database.get_order(order_number)
    if not order:
        return jsonify({"error": "Order not found."}), 404
    live_data = chatbot.get_live_tracking_summary(order)
    return jsonify(live_data)


# ---------------------------------------------------------------------------
# API: Payment Gateway (Razorpay)
# ---------------------------------------------------------------------------

@app.route("/api/payment/config", methods=["GET"])
def api_payment_config():
    """Lets the frontend know whether online payment is available at all,
    without exposing anything secret - the Razorpay key ID is meant to be
    public (it's the same value Checkout.js needs client-side)."""
    return jsonify({
        "available": payment_gateway.is_configured(),
        "keyId": payment_gateway.RAZORPAY_KEY_ID if payment_gateway.is_configured() else None,
    })


@app.route("/api/orders/<order_number>/payment/retry", methods=["POST"])
def api_payment_retry(order_number):
    """Opens a fresh Razorpay order so the customer can pay again after a
    failed or abandoned checkout attempt. Only makes sense for orders that
    were never fulfilled via Cash on Delivery."""
    order = database.get_order(order_number)
    if not order:
        return jsonify({"error": "Order not found."}), 404
    if order["paymentMethod"] == "Cash on Delivery":
        return jsonify({"error": "This order is set to Cash on Delivery - no online payment needed."}), 400
    if order["paymentStatus"] == "Paid":
        return jsonify({"error": "This order has already been paid."}), 400
    if not payment_gateway.is_configured():
        return jsonify({"error": "Online payment isn't configured on this server right now."}), 503

    database.reset_payment_pending(order_number)
    try:
        gateway_order = payment_gateway.create_payment_order(order["totalBill"], receipt=order_number)
    except RuntimeError as e:
        return jsonify({"error": str(e)}), 503

    order = database.set_razorpay_order(order_number, gateway_order["razorpayOrderId"])
    order["razorpayKeyId"] = gateway_order["keyId"]
    order["razorpayAmount"] = gateway_order["amount"]
    return jsonify(order)


@app.route("/api/orders/<order_number>/payment/verify", methods=["POST"])
def api_payment_verify(order_number):
    """Called by the frontend from Razorpay Checkout's success handler.
    Never trusts that callback at face value - re-verifies the HMAC
    signature server-side before marking the order as Paid."""
    order = database.get_order(order_number)
    if not order:
        return jsonify({"error": "Order not found."}), 404

    body = request.get_json(silent=True) or {}
    razorpay_order_id = body.get("razorpay_order_id")
    razorpay_payment_id = body.get("razorpay_payment_id")
    razorpay_signature = body.get("razorpay_signature")

    if not (razorpay_order_id and razorpay_payment_id and razorpay_signature):
        return jsonify({"error": "Missing Razorpay payment details."}), 400
    if razorpay_order_id != order.get("razorpayOrderId"):
        return jsonify({"error": "This payment doesn't match this order."}), 400

    if payment_gateway.verify_payment_signature(razorpay_order_id, razorpay_payment_id, razorpay_signature):
        updated = database.mark_payment_paid(order_number, razorpay_payment_id)
        return jsonify(updated)

    database.mark_payment_failed(order_number)
    return jsonify({"error": "Payment verification failed."}), 400


# ---------------------------------------------------------------------------
# API: Digital Bill (GST invoice - PDF download / email)
# ---------------------------------------------------------------------------

@app.route("/api/orders/<order_number>/invoice/summary", methods=["GET"])
def api_invoice_summary(order_number):
    """GST/coupon breakdown as JSON, so the confirmation page can show the
    numbers without generating a PDF just to read them."""
    order = database.get_order(order_number)
    if not order:
        return jsonify({"error": "Order not found."}), 404
    return jsonify(invoice.compute_bill_breakdown(order))


@app.route("/api/orders/<order_number>/invoice", methods=["GET"])
def api_invoice_download(order_number):
    pdf_buf = invoice.generate_invoice_pdf(order_number)
    if pdf_buf is None:
        return jsonify({"error": "Order not found."}), 404
    return send_file(
        pdf_buf,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"invoice-{order_number}.pdf",
    )


@app.route("/api/orders/<order_number>/invoice/email", methods=["POST"])
def api_invoice_email(order_number):
    body = request.get_json(silent=True) or {}
    to_email = (body.get("email") or "").strip()
    if not to_email or "@" not in to_email:
        return jsonify({"error": "A valid email address is required."}), 400

    try:
        invoice.send_invoice_email(order_number, to_email)
    except ValueError:
        return jsonify({"error": "Order not found."}), 404
    except RuntimeError as e:
        # e.g. SMTP not configured
        return jsonify({"error": str(e)}), 503
    except Exception as e:
        return jsonify({"error": f"Could not send email: {e}"}), 502

    return jsonify({"sent": True})


# ---------------------------------------------------------------------------
# API: Table Reservation System
# ---------------------------------------------------------------------------

@app.route("/api/tables", methods=["GET"])
def api_get_tables():
    return jsonify(database.get_all_tables())


@app.route("/api/reservations/availability", methods=["GET"])
def api_reservations_availability():
    date_str = (request.args.get("date") or "").strip()
    time_str = (request.args.get("time") or "").strip()
    if not date_str or not time_str:
        return jsonify({"error": "date and time query params are required."}), 400

    try:
        return jsonify(database.get_table_availability(date_str, time_str))
    except ValueError:
        return jsonify({"error": "Invalid date or time format."}), 400


@app.route("/api/reservations/month-summary", methods=["GET"])
def api_reservations_month_summary():
    # Public, PII-free (see the docstrings in database.py) - powers both the
    # customer-facing Availability Calendar and the admin dashboard's
    # calendar view of the same data.
    try:
        year = int(request.args.get("year"))
        month = int(request.args.get("month"))
        if not (1 <= month <= 12):
            raise ValueError
    except (TypeError, ValueError):
        return jsonify({"error": "year and month query params are required, e.g. ?year=2026&month=7."}), 400
    return jsonify(database.get_month_availability_summary(year, month))


@app.route("/api/reservations/week-grid", methods=["GET"])
def api_reservations_week_grid():
    start_date = (request.args.get("start_date") or "").strip()
    if not start_date:
        return jsonify({"error": "start_date query param is required."}), 400
    try:
        return jsonify(database.get_week_availability_grid(start_date))
    except ValueError:
        return jsonify({"error": "Invalid date format."}), 400


@app.route("/api/reservations", methods=["GET", "POST"])
def api_reservations():
    if request.method == "GET":
        # Only the admin dashboard lists every reservation - creating one
        # (POST, below) stays public so guests can book a table.
        if not _is_valid_admin_token(request.headers.get("X-Admin-Token")):
            return jsonify({"error": "Unauthorized. Please log in to the admin panel."}), 401
        return jsonify(database.get_all_reservations())

    body = request.get_json(silent=True) or {}
    table_id = body.get("tableId")
    date_str = (body.get("date") or "").strip()
    time_str = (body.get("time") or "").strip()
    guests = body.get("guests")
    guest_name = (body.get("name") or "").strip()
    guest_phone = (body.get("phone") or "").strip()

    if not table_id or not date_str or not time_str or not guests or not guest_name:
        return jsonify({"error": "tableId, date, time, guests and name are all required."}), 400

    result = database.create_reservation(table_id, date_str, time_str, guests, guest_name, guest_phone)
    if result and result.get("error"):
        return jsonify(result), 409
    if not result:
        return jsonify({"error": "Could not create the reservation."}), 400

    return jsonify(result), 201


@app.route("/api/reservations/<reservation_number>", methods=["GET"])
def api_get_reservation(reservation_number):
    reservation = database.get_reservation(reservation_number)
    if not reservation:
        return jsonify({"error": "Reservation not found."}), 404
    return jsonify(reservation)


# ---------------------------------------------------------------------------
# API: Smart Coupons
# ---------------------------------------------------------------------------

@app.route("/api/coupons/preview", methods=["POST"])
def api_coupons_preview():
    """
    Lets the cart show "you may unlock a reward" before checkout, using the
    same decision engine that runs when the order is actually placed. This
    is a preview only - the coupon is (re)decided and persisted for real
    when the order is submitted, so it always reflects the freshest history.
    """
    body = request.get_json(silent=True) or {}
    cart_items = body.get("items", [])
    customer_phone = (body.get("customerPhone") or "").strip() or None

    if not isinstance(cart_items, list):
        return jsonify({"error": "items must be a list."}), 400

    menu_by_id = database.get_menu_items_by_ids([item.get("id") for item in cart_items])
    total = sum(
        menu_by_id[item["id"]]["price"] * max(1, int(item.get("quantity", 1)))
        for item in cart_items
        if item.get("id") in menu_by_id
    )

    if customer_phone:
        stats = database.get_customer_stats(customer_phone) or {
            "orderCount": 0, "avgSpend": None, "lastOrderDate": None, "treatAttachRate": 0.0,
        }
    else:
        stats = None
    global_avg = database.get_overall_avg_order_value()
    coupon = smart_coupons.decide_coupon(total, stats, global_avg)
    return jsonify(coupon)


# ---------------------------------------------------------------------------
# API: Analytics (admin dashboard)
# ---------------------------------------------------------------------------

@app.route("/api/analytics/summary", methods=["GET"])
@require_admin_auth
def api_analytics_summary():
    return jsonify(database.get_analytics_summary(
        start_date=request.args.get("start_date"),
        end_date=request.args.get("end_date"),
    ))


@app.route("/api/analytics/staff-performance", methods=["GET"])
@require_admin_auth
def api_analytics_staff_performance():
    return jsonify(database.get_staff_performance(
        start_date=request.args.get("start_date"),
        end_date=request.args.get("end_date"),
    ))


@app.route("/api/analytics/table-utilization", methods=["GET"])
@require_admin_auth
def api_analytics_table_utilization():
    return jsonify(database.get_table_utilization(
        start_date=request.args.get("start_date"),
        end_date=request.args.get("end_date"),
    ))


@app.route("/api/admin/export/orders.csv", methods=["GET"])
@require_admin_auth
def api_export_orders_csv():
    start_date = request.args.get("start_date")
    end_date = request.args.get("end_date")
    csv_buf = admin_reports.generate_orders_csv(start_date, end_date)
    filename = f"orders-{start_date}-to-{end_date}.csv" if start_date and end_date else "orders-all-time.csv"
    return Response(
        csv_buf.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@app.route("/api/admin/export/report.pdf", methods=["GET"])
@require_admin_auth
def api_export_report_pdf():
    start_date = request.args.get("start_date")
    end_date = request.args.get("end_date")
    pdf_buf = admin_reports.generate_analytics_pdf(start_date, end_date)
    filename = f"analytics-report-{start_date}-to-{end_date}.pdf" if start_date and end_date else "analytics-report.pdf"
    return send_file(pdf_buf, mimetype="application/pdf", as_attachment=True, download_name=filename)


@app.route("/api/analytics/coupons", methods=["GET"])
@require_admin_auth
def api_analytics_coupons():
    return jsonify(database.get_coupon_analytics())


# ---------------------------------------------------------------------------
# API: Admin Control Panel — Menu (Add Food / Remove Food / Edit Price)
# ---------------------------------------------------------------------------

@app.route("/api/admin/menu", methods=["POST"])
@require_admin_auth
def api_admin_add_menu_item():
    body = request.get_json(silent=True) or {}
    if not (body.get("name") or "").strip():
        return jsonify({"error": "name is required."}), 400
    if body.get("price") in (None, ""):
        return jsonify({"error": "price is required."}), 400
    try:
        return jsonify(database.add_menu_item(body)), 201
    except (ValueError, TypeError):
        return jsonify({"error": "price must be a number."}), 400


@app.route("/api/admin/menu/<int:item_id>", methods=["PUT", "PATCH"])
@require_admin_auth
def api_admin_update_menu_item(item_id):
    body = request.get_json(silent=True) or {}
    updated = database.update_menu_item(item_id, body)
    if not updated:
        return jsonify({"error": "Menu item not found."}), 404
    return jsonify(updated)


@app.route("/api/admin/menu/<int:item_id>", methods=["DELETE"])
@require_admin_auth
def api_admin_delete_menu_item(item_id):
    if not database.delete_menu_item(item_id):
        return jsonify({"error": "Menu item not found."}), 404
    return jsonify({"deleted": True})


# ---------------------------------------------------------------------------
# API: Admin Control Panel — Inventory
# ---------------------------------------------------------------------------

@app.route("/api/admin/inventory", methods=["GET", "POST"])
@require_admin_auth
def api_admin_inventory():
    if request.method == "GET":
        return jsonify(database.get_all_inventory())

    body = request.get_json(silent=True) or {}
    if not (body.get("itemName") or "").strip():
        return jsonify({"error": "itemName is required."}), 400
    return jsonify(database.add_inventory_item(body)), 201


@app.route("/api/admin/inventory/<int:item_id>", methods=["PUT", "PATCH"])
@require_admin_auth
def api_admin_update_inventory(item_id):
    body = request.get_json(silent=True) or {}
    updated = database.update_inventory_item(item_id, body)
    if not updated:
        return jsonify({"error": "Inventory item not found."}), 404
    return jsonify(updated)


@app.route("/api/admin/inventory/<int:item_id>", methods=["DELETE"])
@require_admin_auth
def api_admin_delete_inventory(item_id):
    if not database.delete_inventory_item(item_id):
        return jsonify({"error": "Inventory item not found."}), 404
    return jsonify({"deleted": True})


# ---------------------------------------------------------------------------
# API: Admin Control Panel — Staff
# ---------------------------------------------------------------------------

@app.route("/api/admin/staff", methods=["GET", "POST"])
@require_admin_auth
def api_admin_staff():
    if request.method == "GET":
        return jsonify(database.get_all_staff())

    body = request.get_json(silent=True) or {}
    if not (body.get("name") or "").strip() or not (body.get("role") or "").strip():
        return jsonify({"error": "name and role are required."}), 400
    return jsonify(database.add_staff(body)), 201


@app.route("/api/admin/staff/<int:staff_id>", methods=["PUT", "PATCH"])
@require_admin_auth
def api_admin_update_staff(staff_id):
    body = request.get_json(silent=True) or {}
    updated = database.update_staff(staff_id, body)
    if not updated:
        return jsonify({"error": "Staff member not found."}), 404
    return jsonify(updated)


@app.route("/api/admin/staff/<int:staff_id>", methods=["DELETE"])
@require_admin_auth
def api_admin_delete_staff(staff_id):
    if not database.delete_staff(staff_id):
        return jsonify({"error": "Staff member not found."}), 404
    return jsonify({"deleted": True})


# ---------------------------------------------------------------------------
# API: Admin Control Panel — Orders
# ---------------------------------------------------------------------------

@app.route("/api/admin/orders", methods=["GET"])
@require_admin_auth
def api_admin_orders():
    return jsonify(database.get_all_orders_admin())


@app.route("/api/admin/orders/<order_number>/status", methods=["PUT"])
@require_admin_auth
def api_admin_update_order_status(order_number):
    body = request.get_json(silent=True) or {}
    status = (body.get("status") or "").strip()
    if status not in database.ORDER_STATUSES:
        return jsonify({"error": f"status must be one of {sorted(database.ORDER_STATUSES)}."}), 400
    updated = database.update_order_status(order_number, status)
    if not updated:
        return jsonify({"error": "Order not found."}), 404

    _broadcast_order_update(updated)

    # Best-effort SMS - a flaky SMS provider should never fail this request.
    try:
        phone = database.get_order_customer_phone(order_number)
        sms_notify.send_status_update(
            phone, updated["orderId"], updated["status"], updated["orderType"],
        )
    except Exception:
        pass

    return jsonify(updated)


@app.route("/api/admin/orders/<order_number>/staff", methods=["PUT"])
@require_admin_auth
def api_admin_assign_order_staff(order_number):
    body = request.get_json(silent=True) or {}
    staff_id = body.get("staffId")
    if staff_id is not None:
        try:
            staff_id = int(staff_id)
        except (TypeError, ValueError):
            return jsonify({"error": "staffId must be an integer or null."}), 400
    updated = database.assign_order_staff(order_number, staff_id)
    if not updated:
        return jsonify({"error": "Order not found."}), 404
    _broadcast_order_update(updated)
    return jsonify(updated)


# ---------------------------------------------------------------------------
# API: Admin Control Panel — Customers
# ---------------------------------------------------------------------------

@app.route("/api/admin/customers", methods=["GET"])
@require_admin_auth
def api_admin_customers():
    return jsonify(database.get_all_customers())


# ---------------------------------------------------------------------------
# API: AI Sales Prediction
# ---------------------------------------------------------------------------

@app.route("/api/analytics/predictions", methods=["GET"])
@require_admin_auth
def api_analytics_predictions():
    try:
        return jsonify(ml_predictions.get_sales_predictions())
    except Exception as e:
        return jsonify({"available": False, "reason": f"Prediction failed: {e}"}), 500


# ---------------------------------------------------------------------------
# API: Gemini chatbot
# ---------------------------------------------------------------------------

@app.route("/api/chat", methods=["POST"])
def api_chat():
    body = request.get_json(silent=True) or {}
    message = (body.get("message") or "").strip()
    history = body.get("history") or []

    if not message:
        return jsonify({"error": "Message is required."}), 400

    try:
        reply = chatbot.get_chat_reply(message, history)
    except RuntimeError as e:
        # e.g. missing API key
        return jsonify({"error": str(e)}), 503
    except Exception as e:
        return jsonify({"error": f"Gemini request failed: {e}"}), 502

    return jsonify({"reply": reply})


if __name__ == "__main__":
    database.init_db()
    port = int(os.environ.get("PORT", 5000))
    debug = not os.environ.get("RENDER")
    # socketio.run() instead of app.run() - same Flask app, same routes,
    # just also handles the WebSocket connections Live Order Tracking uses.
    socketio.run(app, host="0.0.0.0", port=port, debug=debug, allow_unsafe_werkzeug=True)
