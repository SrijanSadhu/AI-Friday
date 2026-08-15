"""
metrics.py
----------
Turns raw purchase-order rows into the structured KPI set the rest of the
app (dashboard + AI report generator) relies on:

  - On-time delivery %  (business rule: delivered within 20 days of order
    date counts as "on time" -- this threshold is configurable below and
    should be tuned to your real contractual lead times)
  - Average delivery time (days)
  - Defect rate % (defective units / units received)
  - Compliance %
  - Average negotiated price + price trend % (first half of history vs
    second half)
  - Total spend
  - Composite Risk Score (0-100, lower is better) and Risk Band
"""
from collections import defaultdict
from datetime import date
from statistics import mean

ON_TIME_THRESHOLD_DAYS = 20


def _period_key(d: date) -> str:
    return f"{d.year}-{d.month:02d}"


def compute_supplier_metrics(orders, feedback_comments):
    """
    orders: list of dict-like rows with keys matching PurchaseOrder columns
    feedback_comments: list of comment strings for this supplier
    """
    if not orders:
        return None

    total_orders = len(orders)
    delivered = [o for o in orders if o["delivery_date"] is not None]

    # Delivery time + on-time %
    delivery_days = []
    on_time_count = 0
    for o in delivered:
        days = (o["delivery_date"] - o["order_date"]).days
        delivery_days.append(days)
        if days <= ON_TIME_THRESHOLD_DAYS:
            on_time_count += 1
    avg_delivery_days = round(mean(delivery_days), 1) if delivery_days else 0.0
    on_time_pct = round(100 * on_time_count / len(delivered), 1) if delivered else 0.0

    # Defect rate (exclude cancelled orders, which never received units)
    received = [o for o in orders if o["order_status"] != "Cancelled"]
    total_units = sum(o["quantity"] for o in received)
    total_defects = sum(o["defective_units"] for o in received)
    defect_rate_pct = round(100 * total_defects / total_units, 2) if total_units else 0.0

    # Compliance
    compliance_pct = round(100 * sum(1 for o in orders if o["compliance"] == "Yes") / total_orders, 1)

    # Price / spend
    priced = [o for o in orders if o["negotiated_price"] is not None]
    avg_price = round(mean(o["negotiated_price"] for o in priced), 2) if priced else 0.0
    total_spend = round(sum(o["negotiated_price"] * o["quantity"] for o in received), 2)

    price_trend_pct = 0.0
    if len(priced) >= 4:
        ordered_by_date = sorted(priced, key=lambda o: o["order_date"])
        midpoint = len(ordered_by_date) // 2
        first_half = ordered_by_date[:midpoint]
        second_half = ordered_by_date[midpoint:]
        avg_first = mean(o["negotiated_price"] for o in first_half)
        avg_second = mean(o["negotiated_price"] for o in second_half)
        if avg_first > 0:
            price_trend_pct = round(100 * (avg_second - avg_first) / avg_first, 1)

    # --- Composite risk score (0 = best, 100 = worst) ---
    late_pct = 100 - on_time_pct
    noncompliance_pct = 100 - compliance_pct
    price_risk = max(price_trend_pct, 0)  # only rising prices add risk
    risk_score = round(
        0.35 * late_pct
        + 0.30 * (defect_rate_pct * 4)  # scale defect rate (small numbers) up
        + 0.20 * noncompliance_pct
        + 0.15 * min(price_risk * 2, 100),
        1,
    )
    risk_score = min(risk_score, 100.0)

    if risk_score < 20:
        risk_band = "Low"
    elif risk_score < 45:
        risk_band = "Medium"
    else:
        risk_band = "High"

    summary = {
        "total_orders": total_orders,
        "on_time_delivery_pct": on_time_pct,
        "avg_delivery_days": avg_delivery_days,
        "defect_rate_pct": defect_rate_pct,
        "compliance_pct": compliance_pct,
        "avg_negotiated_price": avg_price,
        "price_trend_pct": price_trend_pct,
        "total_spend": total_spend,
        "risk_score": risk_score,
        "risk_band": risk_band,
    }

    # --- Monthly trend series ---
    price_by_period = defaultdict(list)
    delivery_by_period = defaultdict(list)
    ontime_by_period = defaultdict(lambda: [0, 0])
    defect_by_period = defaultdict(lambda: [0, 0])

    for o in orders:
        key = _period_key(o["order_date"])
        if o["negotiated_price"] is not None:
            price_by_period[key].append(o["negotiated_price"])
        if o["order_status"] != "Cancelled":
            defect_by_period[key][0] += o["defective_units"]
            defect_by_period[key][1] += o["quantity"]
        if o["delivery_date"] is not None:
            days = (o["delivery_date"] - o["order_date"]).days
            delivery_by_period[key].append(days)
            ontime_by_period[key][1] += 1
            if days <= ON_TIME_THRESHOLD_DAYS:
                ontime_by_period[key][0] += 1

    periods = sorted(set(price_by_period) | set(delivery_by_period) | set(defect_by_period))

    price_trend = [
        {"period": p, "avg_price": round(mean(price_by_period[p]), 2)}
        for p in periods if price_by_period.get(p)
    ]
    delivery_trend = [
        {
            "period": p,
            "avg_delivery_days": round(mean(delivery_by_period[p]), 1) if delivery_by_period.get(p) else 0,
            "on_time_pct": round(100 * ontime_by_period[p][0] / ontime_by_period[p][1], 1) if ontime_by_period[p][1] else 0,
        }
        for p in periods if delivery_by_period.get(p)
    ]
    defect_trend = [
        {
            "period": p,
            "defect_rate_pct": round(100 * defect_by_period[p][0] / defect_by_period[p][1], 2) if defect_by_period[p][1] else 0,
        }
        for p in periods if defect_by_period.get(p)
    ]

    return {
        "summary": summary,
        "price_trend": price_trend,
        "delivery_trend": delivery_trend,
        "defect_trend": defect_trend,
        "feedback": feedback_comments,
    }
