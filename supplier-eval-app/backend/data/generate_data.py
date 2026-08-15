"""
generate_data.py
-----------------
Generates a realistic manufacturing-procurement dataset used to seed the
application's database.

Schema is modeled after the publicly available Kaggle dataset:
  "Procurement KPI Analysis Dataset" (shahriarkabir)
  https://www.kaggle.com/datasets/shahriarkabir/procurement-kpi-analysis-dataset
  -> 700 anonymized purchase orders (2022-2023), 5 suppliers, columns:
     PO_ID, Supplier, Order_Date, Delivery_Date, Item_Category,
     Order_Status, Quantity, Unit_Price, Negotiated_Price,
     Defective_Units, Compliance

Because this sandbox has no internet access to download the Kaggle file
directly (and Kaggle requires an authenticated API call), this script
synthesizes data with the SAME columns/shape/statistical flavor described
in the dataset's public documentation (5-8 suppliers, delays, partial
orders, missing delivery dates, inflationary price trends, compliance
gaps). Swap in the real CSV any time -- see README "Using the real
Kaggle dataset" section.
"""
import csv
import random
from datetime import date, timedelta

random.seed(42)

SUPPLIERS = [
    {"name": "Alpha_Inc", "category": "Electronics", "base_reliability": 0.93, "base_defect": 0.02, "base_price_drift": 0.06},
    {"name": "Beta_Metals", "category": "Raw Materials", "base_reliability": 0.86, "base_defect": 0.05, "base_price_drift": 0.11},
]

ITEM_CATEGORIES = ["Electronics", "Raw Materials", "Packaging", "Machinery Parts", "Chemicals"]
ORDER_STATUSES_WEIGHTS = [("Delivered", 0.78), ("Pending", 0.08), ("Cancelled", 0.05), ("Partially Delivered", 0.09)]

START_DATE = date(2024, 1, 1)
END_DATE = date(2025, 12, 31)
N_ORDERS = 50
ROWS_PER_SUPPLIER = N_ORDERS // len(SUPPLIERS)


def random_date(start, end):
    delta = (end - start).days
    return start + timedelta(days=random.randint(0, delta))


def weighted_choice(choices):
    r = random.random()
    upto = 0
    for choice, weight in choices:
        upto += weight
        if r <= upto:
            return choice
    return choices[-1][0]


def gen_row(po_id, supplier):
    order_date = random_date(START_DATE, END_DATE)
    status = weighted_choice(ORDER_STATUSES_WEIGHTS)

    # Reliability drives on-time vs delayed delivery
    reliability = supplier["base_reliability"] + random.uniform(-0.05, 0.05)
    reliability = min(max(reliability, 0.5), 0.99)

    quantity = random.choice([50, 100, 150, 200, 250, 300, 500, 750, 1000])
    original_price = round(random.uniform(5, 500), 2)

    # inflationary drift over time (later orders cost a bit more)
    days_in = (order_date - START_DATE).days
    drift_factor = 1 + supplier["base_price_drift"] * (days_in / 730)
    negotiated_price = round(original_price * drift_factor * random.uniform(0.92, 1.04), 2)

    delivery_date = ""
    if status in ("Delivered", "Partially Delivered"):
        # expected lead time 5-20 days; unreliable suppliers slip further
        expected_lead = random.randint(5, 20)
        slip = 0 if random.random() < reliability else random.randint(1, 25)
        delivery_date = (order_date + timedelta(days=expected_lead + slip)).isoformat()

    defect_rate_draw = supplier["base_defect"] + random.uniform(-0.015, 0.02)
    defect_rate_draw = max(defect_rate_draw, 0)
    defective_units = int(round(quantity * defect_rate_draw)) if status != "Cancelled" else 0

    compliance = "Yes" if random.random() < (reliability + 0.03) else "No"

    return {
        "PO_ID": f"PO-{po_id:05d}",
        "Supplier": supplier["name"],
        "Order_Date": order_date.isoformat(),
        "Delivery_Date": delivery_date,
        "Item_Category": supplier["category"],
        "Order_Status": status,
        "Quantity": quantity,
        "Unit_Price": original_price,
        "Negotiated_Price": negotiated_price,
        "Defective_Units": defective_units,
        "Compliance": compliance,
    }


def main():
    rows = []
    po_id = 1
    for supplier in SUPPLIERS:
        for _ in range(ROWS_PER_SUPPLIER):
            rows.append(gen_row(po_id, supplier))
            po_id += 1
    rows.sort(key=lambda r: r["Order_Date"])

    out_path = "procurement_kpi.csv"
    fieldnames = list(rows[0].keys())
    with open(out_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    print(f"Wrote {len(rows)} rows to {out_path}")


if __name__ == "__main__":
    main()
