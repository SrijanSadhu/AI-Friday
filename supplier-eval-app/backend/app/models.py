from sqlalchemy import Column, Integer, String, Float, Date
from .database import Base


class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"

    id = Column(Integer, primary_key=True, index=True)
    po_id = Column(String, unique=True, index=True)
    supplier = Column(String, index=True)
    order_date = Column(Date, nullable=True)
    delivery_date = Column(Date, nullable=True)
    item_category = Column(String)
    order_status = Column(String)
    quantity = Column(Integer)
    unit_price = Column(Float)
    negotiated_price = Column(Float)
    defective_units = Column(Integer, default=0)
    compliance = Column(String)  # "Yes" / "No"


class StakeholderFeedback(Base):
    __tablename__ = "stakeholder_feedback"

    id = Column(Integer, primary_key=True, index=True)
    supplier = Column(String, index=True)
    author_role = Column(String)
    comment = Column(String)
    sentiment = Column(String)  # Positive / Neutral / Negative
    date_submitted = Column(Date, nullable=True)
