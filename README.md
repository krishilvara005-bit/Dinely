# Dinely — Restaurant Ordering App

Converted from a static HTML/CSS/JS prototype into a proper full-stack app:

- **Backend:** Python (Flask) + SQLite, with a Gemini-powered AI menu assistant
- **Frontend:** the original HTML/CSS/JS, now talking to the backend over a REST API

```
RRM/
├── backend/
│   ├── app.py            # Flask app: serves the frontend + REST API + WebSocket
│   ├── database.py        # SQLite schema, seeding, queries
│   ├── seed_data.py        # The 50-item menu (moved out of frontend JS)
│   ├── chatbot.py          # Gemini API integration (the AI assistant)
│   ├── smart_coupons.py     # Smart Coupons AI decision engine
│   ├── sms_notify.py        # Twilio SMS on order status change (optional)
│   ├── admin_reports.py     # CSV/PDF exports for Admin Analytics
│   ├── requirements.txt
│   └── .env.example        # Copy to .env and add your Gemini key
└── frontend/
    ├── index.html
    ├── menu.html
    ├── bill.html
    ├── track.html           # Public "Track My Order" lookup page
    ├── admin.html           # Admin Analytics Dashboard
    ├── admin.css
    ├── admin.js
    ├── style.css
    ├── script.js
    └── images/              # all dish photos + logo
```

## What changed from the original

- The menu is no longer a hard-coded JS array — it lives in SQLite and is served from `GET /api/menu`.
- "Buy" now posts the cart to `POST /api/orders`. The backend recalculates the total from its own prices (never trusts the client), stores the order, and returns an order number.
- `bill.html` fetches the real order from `GET /api/orders/<order_id>` instead of reading `localStorage`.
- The shopping cart itself still lives in the browser (`localStorage`), same as before — no reason to move that server-side.
- Added a floating **"Ask AI"** button (robot icon) on every page. It opens a chat panel that calls `POST /api/chat`, which is powered by Google's Gemini API and only recommends dishes that are actually on the menu.
- Added an **Admin Analytics Dashboard** (`admin.html`, linked from the footer of every page) with charts for daily/weekly/monthly revenue, most/least ordered food, peak ordering time, customer growth, and average order value. See below.
- Added **AI Sales Prediction** to that same dashboard — three real ML models (Linear Regression, Random Forest, XGBoost) train live on the order history and forecast tomorrow's sales, weekend sales, the next festival's sales, and this month's projected revenue. See below.
- Added **Smart Coupons** — instead of a random/blanket discount, a rule-based decision engine picks the reward that fits *this* customer's own order history (given optionally via a phone number at checkout): a loyalty discount for consistent big spenders, a free treat for regulars who skip extras, a win-back offer for lapsed customers, or a welcome discount for a promising first order. See below.
- Added **Customer Login** — an optional account system (name + phone + password) so returning customers can log in from any page, see their **order history**, and have their phone auto-filled at checkout for Smart Coupons. Guest checkout (no account) still works exactly as before. See below.
- Added **Live Order Tracking** — a status tracker (Pending → Preparing → Ready → Completed) that pushes updates to the customer's browser in real time over WebSocket the moment the admin panel changes an order's status, plus a simulated live delivery map, optional SMS alerts, browser notifications, and a public "Track My Order" page anyone can use without logging in. See below.
- Added a **Table Availability Calendar** to the Reservation page — a month heat-map and a week time-slot grid so guests can see when there's room before picking a date, with one click carrying straight into the existing booking flow. The admin dashboard's Table Reservations card gets the same calendar, plus a click-to-see-bookings day panel. See below.

## Setup

### 1. Backend

```bash
cd backend
python -m venv venv
source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env
# then edit .env and paste your real key:
#   GEMINI_API_KEY=your-gemini-api-key-here
```

Get a free Gemini API key at **https://aistudio.google.com/apikey**.

Optional: for SMS alerts on order status changes, also add `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, and `TWILIO_FROM_NUMBER` to `.env` (free trial account at **https://www.twilio.com/try-twilio**). Everything else about Live Order Tracking — the live tracker, WebSocket push, delivery map, browser notifications — works fully without it; SMS is just skipped if it's not configured.

### 2. Run it

```bash
python app.py
```

This starts everything on **http://localhost:5000** — the Flask server serves both the API and the frontend, so there's nothing else to run. Open that URL in your browser.

(If port 5000 is taken, set `PORT=5001` etc. in `.env`.)

## Admin Analytics Dashboard

Open **http://localhost:5000/admin.html** (or click "Admin" in any page's footer). It's built with **Chart.js**, styled to match the rest of the site, and shows:

- Daily / Weekly / Monthly Revenue
- Most Ordered Food / Least Ordered Food (by quantity)
- Peak Ordering Time (orders by hour of day)
- Customer Growth — this app has no customer accounts, so this is a clearly-labelled proxy: cumulative order count over time, treating one order as one visit
- Average Order Value (overall stat + weekly trend)
- **Staff Performance** — orders handled, revenue generated, and average order value per staff member. Computed only from orders actually assigned to someone via the **Staff** column on the Orders tab (Control Panel) — there's no simulated data here, so an unassigned order just doesn't count toward anyone.
- **Table Utilization** — reservation count, average party size, and a booked-minutes/available-minutes utilization % per table, from real reservation data (assumes the restaurant's posted 8 AM–11 PM hours and each reservation's fixed 90-minute slot).

All of it is computed live from `orders` / `order_items` / `reservations` / `staff` in `restaurant.db`, mainly via `GET /api/analytics/summary` (plus `/api/analytics/staff-performance` and `/api/analytics/table-utilization` for the two Operations cards).

**Custom date range.** The filter bar at the top of the Dashboard tab lets you pick a start/end date - every chart, table, and the two exports below all scope to that window instead of their default lookback (14 days / 8 weeks / 6 months / etc.). Click Reset to go back to the defaults.

**Live updates.** The Dashboard (like the Orders tab) refreshes itself automatically over the same WebSocket connection Live Order Tracking uses — whenever any order is created or changes status, the charts and Operations cards quietly re-fetch a moment later (debounced ~1.5s so a burst of orders doesn't hammer the server). No manual refresh needed, though the Refresh button still works too.

**Exports.** "Export CSV" downloads every order in the current date range (or all-time, if no range is set) as a spreadsheet-ready CSV. "Export PDF" generates a one-page-ish snapshot report (via `reportlab`, the same library `invoice.py` uses for the customer bill PDF) covering totals, top/bottom sellers, staff performance, and table utilization for that same window.

> **Note on Recharts:** the task called for both Chart.js and Recharts, but Recharts is a React charting library and this project's frontend is plain HTML/CSS/JS (no React, no build step) — introducing it here would mean bolting on a whole React setup for one page. Chart.js works natively with `<script>` + `<canvas>`, so it's used for all charts to stay consistent with the rest of the codebase. Say the word if you'd actually like a React-based version of this page instead.

Since a fresh database has no orders, seed some realistic demo history to see the dashboard fully populated:

```bash
cd backend
python seed_demo_orders.py            # adds ~70 days of sample orders
python seed_demo_orders.py --reset    # wipes existing orders first, then reseeds
```

## AI Sales Prediction

Also on `admin.html`, above the analytics charts. Unlike the analytics section (which
just aggregates past orders), this trains three regression models **on the fly**, on
every request, using the restaurant's own daily revenue history:

| Algorithm | scikit-learn / xgboost class | Role |
|---|---|---|
| Linear Regression | `LinearRegression` | overall revenue trend |
| Random Forest | `RandomForestRegressor` | day-of-week / seasonal patterns |
| XGBoost | `XGBRegressor` (falls back to `GradientBoostingRegressor` if `xgboost` isn't installed) | sharper non-linear patterns |

Each day of history becomes one training row, with features for day-of-week,
weekend flag, day of month, month, a day-index trend term, and a festival flag
(a small built-in calendar of major Indian festivals/holidays, in
`backend/ml_predictions.py`). The three models' predictions for a target date are
averaged into a single forecast.

It predicts:

- **Tomorrow's sales** — forecast for `today + 1`
- **Weekend sales** — the upcoming Saturday + Sunday combined
- **Festival sales** — the next festival on the built-in calendar, plus how much
  of a boost (or dip) that festival has historically shown vs. a normal day, if
  there's enough history to tell
- **Monthly revenue** — this calendar month's actual revenue-to-date plus the
  projected revenue for the remaining days

Needs at least 10 days of order history to train (see "Admin Analytics Dashboard"
above for the demo-data seeder) — with less than that it shows a clear
"not enough data yet" message instead of guessing. Model retraining takes a
fraction of a second since the dataset is one row per day, not per order, so
there's no model file to manage — it's always trained on the latest orders.

> **Honesty note:** this is a genuinely trained model on real (if limited) data,
> not a hard-coded number — but it's still a small demo dataset with simple
> features. Treat the numbers as illustrative of the *technique*, not as
> production-grade forecasting.

## Smart Coupons

Also on `admin.html`, and live on the cart/checkout flow. The idea: **instead of
giving every customer the same random coupon, decide the reward from that
specific customer's own order history.**

> Customer usually spends ₹800 → AI gives a 15% discount.
> Another customer rarely orders anything extra → AI gives a free dessert instead.

At checkout (the cart modal on `menu.html`), there's an **optional** phone number
field. It's never required to place an order — but if given, it lets the engine
recognise a repeat customer and personalise their reward:

| Customer pattern | Reward | Why |
|---|---|---|
| Consistently spends a lot (avg ≥ ₹700 across 3+ orders) | **% discount** (15%) | Already a high-value regular — reinforce the habit |
| Orders often but rarely adds a treat/extra | **Free treat item** | Upsells a category they're missing, instead of discounting food they'd already buy |
| Hasn't ordered in 21+ days | **Win-back discount** (20%) | A stronger offer to bring a lapsed customer back |
| First tracked order, but a solid-sized cart | **Welcome discount** (10%) | Good first impression without over-discounting an unproven relationship |
| No phone given, but a large cart | Small blanket discount (8%) | No history to personalise against, but the order size still deserves *something* |

The live preview shown while building the cart (`POST /api/coupons/preview`) uses
the exact same decision logic as the one that actually gets applied and stored
when the order is placed (`POST /api/orders`) — so what you see in the cart is
what you get on the bill.

**Honesty note on the "AI":** there's no historical "which coupon actually
changed behaviour" outcome data available in a demo project (that would need
months of A/B-tested offers per customer), so this is a transparent, weighted
**rule-based decision engine** (`backend/smart_coupons.py`) rather than a model
trained on labelled outcomes — the same approach real coupon engines use under
the hood. Every decision returns a plain-English `reason`, so it's never a
black box; both the cart preview and the admin dashboard show it.

The admin dashboard's **Smart Coupons** panel shows how many coupons have been
issued, the total value given away, a breakdown by which rule fired, and the
10 most recently issued coupons — all computed live from the `orders` table's
saved `coupon_*` columns via `GET /api/analytics/coupons`.

To see it populated immediately, `seed_demo_orders.py` (see above) creates a
handful of repeat "regular" customers with their own phone numbers and runs
their demo orders through this same real decision engine, so the admin panel
has realistic history right after a fresh seed.

## Customer Login

Click **Login** in the header (any customer-facing page) to sign up or log in with a name, phone number, and password. It's entirely optional - guest checkout still works exactly like before, with the same optional phone number field at checkout for Smart Coupons.

Once logged in:

- The nav link becomes the customer's first name and opens their account panel instead.
- **My Orders** in that panel lists every order they've placed while logged in, newest first, each linking to its bill/tracking page.
- Checkout auto-fills their phone number (so Smart Coupons still recognises them) without asking again.
- The session is a simple token stored in the browser (`localStorage`), valid for 30 days or until they log out - restarting the server logs everyone out, since sessions live in memory only (same trade-off the admin login makes, just with a longer expiry since customers aren't expected to log back in every few hours).

Passwords are hashed with Werkzeug's `generate_password_hash`/`check_password_hash` (salted PBKDF2) - never stored in plain text.

## Live Order Tracking

Every order carries a status - `Pending → Preparing → Ready → Completed` (or `Cancelled`) - that admin staff move through the **Orders** tab of the dashboard. The customer sees that same status update live, without refreshing:

- **WebSocket push.** The moment admin changes a status, `app.py` pushes it over Socket.IO to anyone watching that order (`bill.html` right after checkout, or `track.html`). A slow 20-second poll runs alongside as a safety net in case a connection drops - so the tracker stays correct either way, but updates normally arrive instantly rather than on the next poll tick. The admin dashboard's own Orders tab gets the same live push, so newly placed orders and status changes appear there instantly too.
- **Live delivery map.** For `Delivery` orders, once the status is `Ready` a small map animates a rider moving from the restaurant toward the delivery address. **This is a simulation** - there's no real GPS/rider hardware here, and geocoding a free-text address would need a paid Maps API key, so each order instead gets a deterministic, realistic-looking drop-off point a couple of km from the restaurant, and the rider's position is interpolated over the delivery window. It's a believable demo of what live tracking looks like, not a real fleet-tracking integration.
- **Browser notifications.** A "Notify Me on Updates" button on the tracker requests the browser's Notification permission (never auto-prompted) and fires a native notification whenever the order's status changes, even if that tab isn't focused.
- **SMS notifications.** If Twilio credentials are set in `.env`, a text goes out on each status change too. Optional and fails silently if not configured - never blocks the status update itself.
- **Track My Order** (`track.html`, linked from every page's footer). A public page where anyone can look up any order by its ID and get the same live tracker/map/notifications - no login required, since the order ID itself is the credential (same as the confirmation page right after checkout).

## Table Availability Calendar

The Reservation page (`reservation.html`) has an **Availability Calendar** above the booking form - a browsing aid so guests can see when there's room before committing to a date/time, and the admin dashboard's **Table Reservations** card gets the same view for ops.

- **Month view** is a heat-map calendar: each day is colour-coded *wide open / some bookings / filling up / nearly full*, based on booked-vs-available table-minutes that day (same underlying assumption as Table Utilization in Admin Analytics: 8 AM–11 PM hours, each reservation's fixed 90-minute slot). Click a day to drill into that week.
- **Week view** is a 7-day x time-slot grid - the same colour scale, but per time slot instead of per day. Click any open slot and it fills in the date/time on the booking form above and jumps straight into the existing "Find a Table" floor-plan flow, so browsing the calendar and actually booking are one continuous motion rather than two disconnected tools.
- Both views are powered by two new **public, PII-free** endpoints (`/api/reservations/month-summary`, `/api/reservations/week-grid`) - just counts and percentages, no guest names or phone numbers, so they're safe to expose without a login the same way the existing single-slot availability check already is.
- The **admin dashboard** reuses the exact same month view (toggle "List / Calendar" on the Table Reservations card) but clicking a day opens a detail panel listing that day's actual bookings - guest name, phone, table, time - pulled from the reservations the dashboard already has loaded (no extra request, no PII in the calendar endpoints themselves).

## API reference

| Method | Route                    | Description                                   |
|--------|--------------------------|------------------------------------------------|
| GET    | `/api/menu`              | List all menu items                            |
| POST   | `/api/customers/register` | Body: `{"name","phone","password","email"?}` → creates an account, returns a session `token` + `customer` |
| POST   | `/api/customers/login`   | Body: `{"phone","password"}` → returns a session `token` + `customer` |
| POST   | `/api/customers/logout`  | Requires `X-Customer-Token` header → invalidates that session |
| GET    | `/api/customers/me`      | Requires `X-Customer-Token` → the logged-in customer's profile |
| GET    | `/api/customers/me/orders` | Requires `X-Customer-Token` → that customer's order history, newest first |
| POST   | `/api/orders`            | Body: `{"items":[{"id":1,"quantity":2}], "customerPhone":"9876543210"}` → creates an order (phone is optional; used for Smart Coupons), returns it including the awarded `smartCoupon`. If `X-Customer-Token` is sent, the order is linked to that account and the phone auto-fills from it. |
| GET    | `/api/orders/<order_id>` | Fetch a specific order by its ID (e.g. `TSH-...`), including its `smartCoupon`, live `status`, and (for Delivery orders) the simulated `delivery` map payload |
| PUT    | `/api/admin/orders/<order_id>/status` | Admin only. Body: `{"status": "Preparing"}` → updates the order's status, pushes it live to WebSocket subscribers, and best-effort SMS's the customer |
| PUT    | `/api/admin/orders/<order_id>/staff` | Admin only. Body: `{"staffId": 3}` (or `null` to unassign) → assigns the order to a staff member for Staff Performance analytics |
| GET    | `/api/analytics/staff-performance` | Admin only. Optional `?start_date=&end_date=`. Orders handled / revenue / AOV per staff member |
| GET    | `/api/analytics/table-utilization` | Admin only. Optional `?start_date=&end_date=` (defaults to trailing 30 days). Reservation-based utilization per table |
| GET    | `/api/admin/export/orders.csv` | Admin only. Optional `?start_date=&end_date=`. Downloads every matching order as CSV |
| GET    | `/api/admin/export/report.pdf` | Admin only. Optional `?start_date=&end_date=`. Downloads a full analytics snapshot as PDF |
| POST   | `/api/coupons/preview`   | Body: `{"items":[...], "customerPhone":"..."}` → previews the Smart Coupon that would be awarded, without placing an order |
| GET    | `/api/analytics/coupons` | Smart Coupons summary for the admin dashboard — totals, breakdown by segment, recently issued |
| POST   | `/api/chat`              | Body: `{"message":"...", "history":[...]}` → Gemini reply |
| GET    | `/api/analytics/summary` | Admin only. Optional `?start_date=&end_date=` (defaults to the fixed 14-day/8-week/6-month windows). Aggregated revenue, food ranking, peak hours, growth & AOV data for the admin dashboard |
| GET    | `/api/analytics/predictions` | AI Sales Prediction — tomorrow/weekend/festival/monthly revenue forecasts from the trained models |
| GET    | `/api/reservations/availability` | Query: `?date=YYYY-MM-DD&time=HH:MM` → every table with an `available` flag for that single slot (powers the booking floor plan) |
| GET    | `/api/reservations/month-summary` | Public, PII-free. Query: `?year=YYYY&month=MM` → per-day reservation count + booked-% heat-map bucket, for the Availability Calendar's month view |
| GET    | `/api/reservations/week-grid` | Public, PII-free. Query: `?start_date=YYYY-MM-DD` → the Mon-Sun week containing that date, with free-table counts per time slot, for the Availability Calendar's week view |

**WebSocket events** (Socket.IO, same origin as the API):

| Direction | Event | Payload | Description |
|-----------|-------|---------|--------------|
| client → server | `subscribe_order` | `{"orderId": "TSH-..."}` | Join that order's room to receive its live status updates |
| client → server | `subscribe_admin_orders` | — | Join the shared room the admin dashboard listens on |
| server → client | `order_status` | the full order object | Sent whenever that order is created or its status changes |

## Notes

- The database file `backend/restaurant.db` is created automatically on first run and seeded with the menu. Delete it any time to reset (it will reseed on the next start).
- The Gemini model defaults to `gemini-2.5-flash`. You can override it with `GEMINI_MODEL` in `.env` (e.g. `gemini-flash-latest` for whichever is newest).
- If `GEMINI_API_KEY` isn't set, the rest of the site (menu, cart, checkout) still works fine — only the AI chat button will show a friendly error until you add a key.
- Smart Coupons only personalises against phone numbers customers actually type in — an anonymous checkout (no phone) still works exactly as before, just without a personalised reward.
- Live Order Tracking's WebSocket support runs in Flask-SocketIO's `threading` mode on the same dev server as the rest of the app - no extra process or eventlet/gevent dependency needed at this scale. A real production deployment would want a proper ASGI/WSGI setup for the WebSocket layer.
- SMS notifications are entirely optional - without Twilio credentials in `.env`, they're just skipped; the live tracker, WebSocket push, delivery map, and browser notifications all work regardless.
- Staff Performance only reflects orders an admin has actually assigned to someone (Orders tab → Staff column) - nothing is inferred or simulated. Table Utilization assumes the restaurant's posted 8 AM–11 PM hours and each reservation's fixed 90-minute slot; both are noted directly on the dashboard/PDF, not just here.
