"""
AI Sales Prediction - trains small regression models on the restaurant's
own historical daily revenue (from the orders table) and forecasts:

  - Tomorrow's sales
  - Weekend sales (the upcoming Saturday + Sunday)
  - Festival sales (the next upcoming festival date)
  - Monthly revenue (this calendar month, actual-so-far + projected rest)

Algorithms
----------
  - Linear Regression        (captures the overall trend)
  - Random Forest Regressor  (captures day-of-week / seasonal patterns)
  - XGBoost Regressor        (gradient boosting, usually the sharpest of
                               the three - falls back to scikit-learn's
                               GradientBoostingRegressor if the xgboost
                               package isn't installed, so the feature
                               still works out of the box)

This is intentionally lightweight: the training set is one row per
*calendar day* (not per order), so even a year of history is only a few
hundred rows. There's no reason to persist a trained model to disk - it
retrains in well under a second on every request, so predictions always
reflect the very latest orders.

NOTE: this is a portfolio/demo project, so this is a genuinely-trained
(not hard-coded) but fairly simple model. With more real-world data you'd
want to also feed in weather, local events, marketing spend, etc.
"""

from collections import defaultdict
from datetime import date, timedelta

import numpy as np
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import LinearRegression

try:
    from xgboost import XGBRegressor

    HAS_XGBOOST = True
except ImportError:  # xgboost is an optional extra - see requirements.txt
    HAS_XGBOOST = False

import database

MIN_TRAINING_DAYS = 10  # need at least this many days of history to train

# ---------------------------------------------------------------------------
# Festival calendar
# ---------------------------------------------------------------------------
# A small set of major Indian festivals/holidays that reliably move
# restaurant footfall. Fixed-date holidays repeat every year; the
# variable-date ones (Holi, Diwali, ...) are lunar/lunisolar and are listed
# per-year - 2026 dates below are confirmed for 2026 and will need updating
# for 2027+.

FIXED_DATE_FESTIVALS = {
    (1, 1): "New Year's Day",
    (1, 26): "Republic Day",
    (8, 15): "Independence Day",
    (10, 2): "Gandhi Jayanti",
    (12, 25): "Christmas",
    (12, 31): "New Year's Eve",
}

VARIABLE_DATE_FESTIVALS = {
    2026: {
        (1, 14): "Makar Sankranti",
        (3, 3): "Holi",
        (3, 31): "Mahavir Jayanti",
        (10, 11): "Navratri Begins",
        (11, 8): "Diwali",
    },
}


def _festival_lookup(year):
    """All known festivals for a given year, as {(month, day): name}."""
    festivals = dict(FIXED_DATE_FESTIVALS)
    festivals.update(VARIABLE_DATE_FESTIVALS.get(year, {}))
    return festivals


def _is_festival(d: date):
    return _festival_lookup(d.year).get((d.month, d.day))


def _next_festival(after: date, horizon_days=120):
    """First known festival strictly after `after`, searching up to
    `horizon_days` ahead. Returns (date, name) or (None, None)."""
    for i in range(1, horizon_days + 1):
        d = after + timedelta(days=i)
        name = _is_festival(d)
        if name:
            return d, name
    return None, None


# ---------------------------------------------------------------------------
# Feature engineering
# ---------------------------------------------------------------------------

def _features_for_date(d: date, day_index: int):
    """
    Turn a calendar date into a numeric feature row.
    day_index = number of days since the first day of training data - lets
    the models learn a growth/decline trend over time.
    """
    return [
        day_index,
        d.weekday(),               # 0=Mon ... 6=Sun
        1 if d.weekday() >= 5 else 0,   # is_weekend
        d.day,                      # day of month (captures month-end payday effects etc.)
        d.month,
        1 if _is_festival(d) else 0,
    ]


FEATURE_NAMES = ["day_index", "weekday", "is_weekend", "day_of_month", "month", "is_festival"]


def _build_training_set(series):
    """series: output of database.get_daily_revenue_series()."""
    start = series[0]["date"]
    X, y = [], []
    for row in series:
        day_index = (row["date"] - start).days
        X.append(_features_for_date(row["date"], day_index))
        y.append(row["revenue"])
    return np.array(X, dtype=float), np.array(y, dtype=float), start


def _train_models(X, y):
    models = {
        "Linear Regression": LinearRegression(),
        "Random Forest": RandomForestRegressor(
            n_estimators=200, max_depth=6, random_state=42
        ),
    }
    if HAS_XGBOOST:
        models["XGBoost"] = XGBRegressor(
            n_estimators=200,
            max_depth=4,
            learning_rate=0.08,
            random_state=42,
            objective="reg:squarederror",
        )
    else:
        # Gradient boosting is xgboost's closest scikit-learn equivalent -
        # keeps the "3 algorithms" story true even without the extra dep.
        models["XGBoost"] = GradientBoostingRegressor(
            n_estimators=200, max_depth=3, learning_rate=0.08, random_state=42
        )

    fitted = {}
    for name, model in models.items():
        model.fit(X, y)
        fitted[name] = model
    return fitted


def _predict_all(models, feature_row):
    x = np.array([feature_row], dtype=float)
    preds = {}
    for name, model in models.items():
        pred = float(model.predict(x)[0])
        preds[name] = max(0.0, round(pred, 2))
    ensemble = round(sum(preds.values()) / len(preds), 2)
    return preds, ensemble


def _model_fit_quality(models, X, y):
    """Simple in-sample R^2 per model, just to show as a confidence hint.
    (In-sample, not held-out - fine for a demo dashboard metric, not a
    claim of true predictive accuracy.)"""
    scores = {}
    for name, model in models.items():
        try:
            scores[name] = round(float(model.score(X, y)), 3)
        except Exception:
            scores[name] = None
    return scores


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def get_sales_predictions():
    series = database.get_daily_revenue_series()

    if len(series) < MIN_TRAINING_DAYS:
        return {
            "available": False,
            "reason": (
                f"Need at least {MIN_TRAINING_DAYS} days of order history to train "
                f"the model (have {len(series)}). Run "
                "`python seed_demo_orders.py` in the backend folder for sample data, "
                "or place a few real orders."
            ),
            "trainingDays": len(series),
            "minTrainingDays": MIN_TRAINING_DAYS,
        }

    X, y, start = _build_training_set(series)
    models = _train_models(X, y)
    fit_quality = _model_fit_quality(models, X, y)

    today = series[-1]["date"]
    last_day_index = (today - start).days

    # ---- Tomorrow's sales ----
    tomorrow = today + timedelta(days=1)
    tomorrow_feats = _features_for_date(tomorrow, last_day_index + 1)
    tomorrow_by_model, tomorrow_ensemble = _predict_all(models, tomorrow_feats)

    # ---- Weekend sales (upcoming Saturday + Sunday) ----
    days_until_saturday = (5 - today.weekday()) % 7
    days_until_saturday = days_until_saturday if days_until_saturday else 7
    saturday = today + timedelta(days=days_until_saturday)
    sunday = saturday + timedelta(days=1)

    sat_feats = _features_for_date(saturday, (saturday - start).days)
    sun_feats = _features_for_date(sunday, (sunday - start).days)
    _, sat_ensemble = _predict_all(models, sat_feats)
    _, sun_ensemble = _predict_all(models, sun_feats)
    weekend_total = round(sat_ensemble + sun_ensemble, 2)

    # ---- Festival sales (next upcoming festival) ----
    festival_date, festival_name = _next_festival(today)
    festival_block = None
    if festival_date:
        fest_feats = _features_for_date(festival_date, (festival_date - start).days)
        fest_by_model, fest_ensemble = _predict_all(models, fest_feats)
        # Compare avg revenue on historical festival days vs. regular days,
        # so the "festival boost" shown is grounded in this restaurant's
        # own data where possible.
        festival_days_hist = [r["revenue"] for r in series if _is_festival(r["date"])]
        normal_days_hist = [r["revenue"] for r in series if not _is_festival(r["date"])]
        boost_pct = None
        if festival_days_hist and normal_days_hist:
            avg_fest = sum(festival_days_hist) / len(festival_days_hist)
            avg_norm = sum(normal_days_hist) / len(normal_days_hist)
            if avg_norm > 0:
                boost_pct = round(((avg_fest - avg_norm) / avg_norm) * 100, 1)
        festival_block = {
            "date": festival_date.isoformat(),
            "label": festival_date.strftime("%b %d, %Y"),
            "name": festival_name,
            "predictedRevenue": fest_ensemble,
            "byModel": fest_by_model,
            "historicalBoostPct": boost_pct,
            "daysAway": (festival_date - today).days,
        }

    # ---- Monthly revenue (this calendar month: actual so far + projected rest) ----
    month_start = today.replace(day=1)
    actual_this_month = round(
        sum(r["revenue"] for r in series if r["date"] >= month_start), 2
    )
    if today.month == 12:
        next_month_start = date(today.year + 1, 1, 1)
    else:
        next_month_start = date(today.year, today.month + 1, 1)
    days_in_month = (next_month_start - month_start).days
    remaining_days = [
        month_start + timedelta(days=i)
        for i in range(days_in_month)
        if (month_start + timedelta(days=i)) > today
    ]
    projected_rest = 0.0
    for d in remaining_days:
        feats = _features_for_date(d, (d - start).days)
        _, ens = _predict_all(models, feats)
        projected_rest += ens
    projected_month_total = round(actual_this_month + projected_rest, 2)

    return {
        "available": True,
        "trainingDays": len(series),
        "modelFitR2": fit_quality,
        "usingRealXgboost": HAS_XGBOOST,
        "tomorrow": {
            "date": tomorrow.isoformat(),
            "label": tomorrow.strftime("%A, %b %d"),
            "predictedRevenue": tomorrow_ensemble,
            "byModel": tomorrow_by_model,
        },
        "weekend": {
            "saturday": saturday.isoformat(),
            "sunday": sunday.isoformat(),
            "label": f"{saturday.strftime('%b %d')} - {sunday.strftime('%b %d')}",
            "predictedRevenue": weekend_total,
            "saturdayRevenue": sat_ensemble,
            "sundayRevenue": sun_ensemble,
        },
        "festival": festival_block,
        "month": {
            "label": today.strftime("%B %Y"),
            "actualSoFar": actual_this_month,
            "projectedRemaining": round(projected_rest, 2),
            "projectedTotal": projected_month_total,
            "daysElapsed": (today - month_start).days + 1,
            "daysInMonth": days_in_month,
        },
    }
