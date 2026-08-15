"""
Run this once (or whenever data/procurement_kpi.csv changes) to (re)build
the SQLite database used by the API.

    python -m app.seed
"""
import os
import random
from datetime import date

from .database import engine, SessionLocal, Base
from .models import PurchaseOrder, StakeholderFeedback
from .csv_utils import parse_csv_text

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CSV_PATH = os.path.join(BASE_DIR, "data", "procurement_kpi.csv")

FEEDBACK_TEMPLATES = {
    "Positive": [
        "Consistently meets our quality specs; QA sign-off is usually painless.",
        "Responsive account team, easy to escalate urgent orders with them.",
        "Pricing has stayed competitive even with the RM_status market.",
        "Documentation and compliance paperwork always arrives complete.",
    ],
    "Neutral": [
        "Performance is acceptable but nothing stands out versus alternatives.",
        "Lead times are workable if we order with enough buffer.",
        "No major issues this quarter, but we haven't stress-tested them on rush orders.",
    ],
    "Negative": [
        "Had two shipments this quarter with above-average defect counts.",
        "Delivery dates keep slipping without proactive notice from the supplier.",
        "Compliance paperwork was missing on a recent controlled-materials order.",
        "Price increases came with little notice ahead of renewal.",
    ],
}

ROLES = ["Quality Manager", "Plant Ops Lead", "Procurement Analyst", "Warehouse Supervisor"]


def seed_orders(session):
    session.query(PurchaseOrder).delete()
    with open(CSV_PATH, newline="") as f:
        text = f.read()
    for row in parse_csv_text(text):
        po = PurchaseOrder(
            po_id=row["po_id"],
            supplier=row["supplier"],
            order_date=row["order_date"],
            delivery_date=row["delivery_date"],
            item_category=row["item_category"],
            order_status=row["order_status"],
            quantity=row["quantity"],
            unit_price=row["unit_price"],
            negotiated_price=row["negotiated_price"],
            defective_units=row["defective_units"],
            compliance=row["compliance"],
        )
        session.add(po)
    session.commit()


def seed_feedback(session):
    session.query(StakeholderFeedback).delete()
    suppliers = [r[0] for r in session.query(PurchaseOrder.supplier).distinct().all()]
    random.seed(7)
    for supplier in suppliers:
        n_comments = random.randint(3, 6)
        for _ in range(n_comments):
            sentiment = random.choices(
                ["Positive", "Neutral", "Negative"], weights=[0.45, 0.30, 0.25]
            )[0]
            comment = random.choice(FEEDBACK_TEMPLATES[sentiment]).replace(
                "RM_status", "raw materials market"
            )
            fb = StakeholderFeedback(
                supplier=supplier,
                author_role=random.choice(ROLES),
                comment=comment,
                sentiment=sentiment,
                date_submitted=date(2025, random.randint(1, 12), random.randint(1, 28)),
            )
            session.add(fb)
    session.commit()


def main():
    Base.metadata.create_all(bind=engine)
    session = SessionLocal()
    try:
        seed_orders(session)
        seed_feedback(session)
        print("Database seeded successfully.")
    finally:
        session.close()


if __name__ == "__main__":
    main()
