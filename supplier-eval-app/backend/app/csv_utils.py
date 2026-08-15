"""
csv_utils.py
------------
Shared CSV parsing for the procurement purchase-order schema. Used by:
  - app/seed.py           (loads backend/data/procurement_kpi.csv into SQLite)
  - the /api/upload endpoint (parses a user-supplied CSV in-memory, no DB write)

Expected columns (case/spacing tolerant):
    PO_ID, Supplier, Order_Date, Delivery_Date, Item_Category,
    Order_Status, Quantity, Unit_Price, Negotiated_Price,
    Defective_Units, Compliance

Dates may be YYYY-MM-DD, MM/DD/YYYY, or DD-MM-YYYY. Delivery_Date may be
blank (order not yet delivered / cancelled). If Negotiated_Price is
missing it falls back to Unit_Price. If PO_ID is missing one is
generated. Unknown/extra columns are ignored.
"""
import csv
import io
from datetime import datetime

REQUIRED_ANY = {"supplier"}  # the one column we can't live without

# maps normalized header -> canonical field name
HEADER_ALIASES = {
    "po_id": "po_id", "poid": "po_id", "purchaseorderid": "po_id", "order_id": "po_id",
    "supplier": "supplier", "vendor": "supplier", "supplier_name": "supplier",
    "order_date": "order_date", "orderdate": "order_date", "po_date": "order_date",
    "delivery_date": "delivery_date", "deliverydate": "delivery_date", "received_date": "delivery_date",
    "item_category": "item_category", "category": "item_category", "itemcategory": "item_category",
    "order_status": "order_status", "status": "order_status", "orderstatus": "order_status",
    "quantity": "quantity", "qty": "quantity",
    "unit_price": "unit_price", "unitprice": "unit_price", "price": "unit_price",
    "negotiated_price": "negotiated_price", "negotiatedprice": "negotiated_price", "final_price": "negotiated_price",
    "defective_units": "defective_units", "defects": "defective_units", "defectiveunits": "defective_units",
    "compliance": "compliance", "compliant": "compliance",
}

DATE_FORMATS = ["%Y-%m-%d", "%m/%d/%Y", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d"]


class CSVParseError(ValueError):
    pass


def _normalize_header(h: str) -> str:
    return h.strip().lower().replace(" ", "_").replace("-", "_")


def parse_date(value):
    if value is None:
        return None
    value = str(value).strip()
    if not value:
        return None
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    return None


def _to_float(value, default=0.0):
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return default


def _to_int(value, default=0):
    try:
        return int(round(float(str(value).strip())))
    except (TypeError, ValueError):
        return default


def parse_csv_text(text: str):
    """
    Parses CSV text into a list of normalized order dicts matching the
    PurchaseOrder shape (plain dicts, not ORM rows -- keys: po_id,
    supplier, order_date, delivery_date, item_category, order_status,
    quantity, unit_price, negotiated_price, defective_units, compliance).

    Raises CSVParseError with a human-readable message on malformed input.
    """
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise CSVParseError("The file appears to be empty or is not a valid CSV.")

    colmap = {}
    for h in reader.fieldnames:
        norm = _normalize_header(h)
        if norm in HEADER_ALIASES:
            colmap[h] = HEADER_ALIASES[norm]

    if "supplier" not in colmap.values():
        raise CSVParseError(
            "Couldn't find a 'Supplier' column. Expected headers like: "
            "PO_ID, Supplier, Order_Date, Delivery_Date, Item_Category, "
            "Order_Status, Quantity, Unit_Price, Negotiated_Price, "
            "Defective_Units, Compliance."
        )

    rows = []
    auto_id = 1
    for raw_row in reader:
        mapped = {}
        for h, v in raw_row.items():
            if h in colmap:
                mapped[colmap[h]] = v

        supplier = (mapped.get("supplier") or "").strip()
        if not supplier:
            continue  # skip blank rows

        order_date = parse_date(mapped.get("order_date")) 
        quantity = _to_int(mapped.get("quantity"), default=0)
        unit_price = _to_float(mapped.get("unit_price"), default=0.0)
        negotiated_price = mapped.get("negotiated_price")
        negotiated_price = _to_float(negotiated_price, default=unit_price) if negotiated_price not in (None, "") else unit_price

        row = {
            "po_id": (mapped.get("po_id") or "").strip() or f"UP-{auto_id:05d}",
            "supplier": supplier,
            "order_date": order_date,
            "delivery_date": parse_date(mapped.get("delivery_date")),
            "item_category": (mapped.get("item_category") or "Uncategorized").strip() or "Uncategorized",
            "order_status": (mapped.get("order_status") or "Delivered").strip() or "Delivered",
            "quantity": quantity,
            "unit_price": unit_price,
            "negotiated_price": negotiated_price,
            "defective_units": _to_int(mapped.get("defective_units"), default=0),
            "compliance": "Yes" if str(mapped.get("compliance", "Yes")).strip().lower() in ("yes", "y", "true", "1", "compliant") else "No",
        }

        if row["order_date"] is None:
            # metrics computation needs an order_date; skip rows we truly can't place in time
            continue

        rows.append(row)
        auto_id += 1

    if not rows:
        raise CSVParseError(
            "No usable rows were found. Check that Supplier and Order_Date "
            "columns are populated and Order_Date is in YYYY-MM-DD format."
        )

    return rows
