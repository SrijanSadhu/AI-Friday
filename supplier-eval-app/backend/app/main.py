import os
from datetime import datetime, date
from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, Depends, HTTPException, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, Response
from sqlalchemy.orm import Session
from sqlalchemy import func

from .database import get_db, engine, Base
from .models import PurchaseOrder, StakeholderFeedback
from .metrics import compute_supplier_metrics
from .ai_report import generate_report
from .pdf_export import markdown_to_pdf_bytes
from .schemas import ReportRequest, ReportResponse, UploadReportRequest
from .csv_utils import parse_csv_text, CSVParseError

Base.metadata.create_all(bind=engine)

app = FastAPI(title="AI Supplier Evaluation Report Generator", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

FRONTEND_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "frontend")

# In-memory store for a user-uploaded CSV dataset. This is intentionally kept
# separate from the seeded SQLite database (no DB write) so uploads are cheap,
# disposable, and never overwrite the demo dataset. Single-process/demo scope
# -- replace with per-session storage if this needs to support concurrent users.
_UPLOAD_STORE = {"filename": None, "orders": []}


def _uploaded_orders_for(supplier: str = None):
    orders = _UPLOAD_STORE["orders"]
    if supplier:
        orders = [o for o in orders if o["supplier"] == supplier]
    return orders


def _row_to_dict(o: PurchaseOrder) -> dict:
    return {
        "po_id": o.po_id,
        "supplier": o.supplier,
        "order_date": o.order_date,
        "delivery_date": o.delivery_date,
        "item_category": o.item_category,
        "order_status": o.order_status,
        "quantity": o.quantity,
        "unit_price": o.unit_price,
        "negotiated_price": o.negotiated_price,
        "defective_units": o.defective_units,
        "compliance": o.compliance,
    }


@app.get("/api/health")
def health():
    return {"status": "ok", "time": datetime.utcnow().isoformat()}


@app.get("/api/suppliers")
def list_suppliers(db: Session = Depends(get_db)):
    rows = db.query(PurchaseOrder.supplier, PurchaseOrder.item_category).distinct().all()
    seen = {}
    for supplier, category in rows:
        seen.setdefault(supplier, category)
    return [{"supplier": s, "item_category": c} for s, c in sorted(seen.items())]


@app.get("/api/orders")
def list_orders(supplier: str = None, db: Session = Depends(get_db)):
    q = db.query(PurchaseOrder)
    if supplier:
        q = q.filter(PurchaseOrder.supplier == supplier)
    orders = q.order_by(PurchaseOrder.order_date.desc()).limit(500).all()
    return [_row_to_dict(o) for o in orders]


@app.get("/api/suppliers/{supplier}/metrics")
def supplier_metrics(supplier: str, db: Session = Depends(get_db)):
    orders = db.query(PurchaseOrder).filter(PurchaseOrder.supplier == supplier).all()
    if not orders:
        raise HTTPException(status_code=404, detail="Supplier not found")
    feedback_rows = (
        db.query(StakeholderFeedback.comment)
        .filter(StakeholderFeedback.supplier == supplier)
        .all()
    )
    feedback = [f[0] for f in feedback_rows]
    order_dicts = [_row_to_dict(o) for o in orders]
    metrics = compute_supplier_metrics(order_dicts, feedback)
    metrics["supplier"] = supplier
    return metrics


@app.get("/api/suppliers/compare")
def compare_suppliers(db: Session = Depends(get_db)):
    suppliers = [r[0] for r in db.query(PurchaseOrder.supplier).distinct().all()]
    results = []
    for s in suppliers:
        orders = db.query(PurchaseOrder).filter(PurchaseOrder.supplier == s).all()
        feedback_rows = db.query(StakeholderFeedback.comment).filter(StakeholderFeedback.supplier == s).all()
        m = compute_supplier_metrics([_row_to_dict(o) for o in orders], [f[0] for f in feedback_rows])
        results.append({"supplier": s, **m["summary"]})
    results.sort(key=lambda r: r["risk_score"])
    return results


@app.post("/api/report/generate", response_model=ReportResponse)
def generate_supplier_report(req: ReportRequest, db: Session = Depends(get_db)):
    orders = db.query(PurchaseOrder).filter(PurchaseOrder.supplier == req.supplier).all()
    if not orders:
        raise HTTPException(status_code=404, detail="Supplier not found")
    feedback_rows = db.query(StakeholderFeedback.comment).filter(StakeholderFeedback.supplier == req.supplier).all()
    feedback = [f[0] for f in feedback_rows]
    metrics = compute_supplier_metrics([_row_to_dict(o) for o in orders], feedback)

    report_md, generated_with = generate_report(
        supplier=req.supplier, metrics=metrics, extra_context=req.extra_context, tone=req.tone
    )
    return ReportResponse(supplier=req.supplier, report_markdown=report_md, generated_with=generated_with)


@app.post("/api/report/pdf")
def generate_supplier_report_pdf(req: ReportRequest, db: Session = Depends(get_db)):
    orders = db.query(PurchaseOrder).filter(PurchaseOrder.supplier == req.supplier).all()
    if not orders:
        raise HTTPException(status_code=404, detail="Supplier not found")
    feedback_rows = db.query(StakeholderFeedback.comment).filter(StakeholderFeedback.supplier == req.supplier).all()
    feedback = [f[0] for f in feedback_rows]
    metrics = compute_supplier_metrics([_row_to_dict(o) for o in orders], feedback)
    report_md, generated_with = generate_report(
        supplier=req.supplier, metrics=metrics, extra_context=req.extra_context, tone=req.tone
    )
    pdf_bytes = markdown_to_pdf_bytes(
        title=f"Supplier Evaluation Report: {req.supplier}",
        subtitle=f"Generated {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')} — engine: {generated_with}",
        markdown_text=report_md,
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={req.supplier}_evaluation_report.pdf"},
    )


# ---------------------------------------------------------------------------
# Custom CSV upload: lets a procurement user drop in their own dataset and
# get scorecards / AI reports from it without touching the seeded database.
# ---------------------------------------------------------------------------

@app.post("/api/upload")
async def upload_csv(file: UploadFile = File(...)):
    raw = await file.read()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = raw.decode("latin-1")
        except Exception:
            raise HTTPException(status_code=400, detail="Could not read file as text. Please upload a UTF-8 CSV.")

    try:
        orders = parse_csv_text(text)
    except CSVParseError as e:
        raise HTTPException(status_code=400, detail=str(e))

    _UPLOAD_STORE["filename"] = file.filename
    _UPLOAD_STORE["orders"] = orders

    suppliers = sorted({o["supplier"] for o in orders})
    return {
        "filename": file.filename,
        "rows_loaded": len(orders),
        "suppliers": [
            {"supplier": s, "item_category": next(o["item_category"] for o in orders if o["supplier"] == s)}
            for s in suppliers
        ],
    }


@app.delete("/api/upload")
def clear_upload():
    _UPLOAD_STORE["filename"] = None
    _UPLOAD_STORE["orders"] = []
    return {"status": "cleared"}


@app.get("/api/upload/suppliers")
def upload_suppliers():
    orders = _UPLOAD_STORE["orders"]
    seen = {}
    for o in orders:
        seen.setdefault(o["supplier"], o["item_category"])
    return {
        "filename": _UPLOAD_STORE["filename"],
        "suppliers": [{"supplier": s, "item_category": c} for s, c in sorted(seen.items())],
    }


@app.get("/api/upload/orders")
def upload_orders(supplier: str = None):
    orders = _uploaded_orders_for(supplier)
    orders = sorted(orders, key=lambda o: o["order_date"] or date.min, reverse=True)[:500]
    return orders


@app.get("/api/upload/suppliers/{supplier}/metrics")
def upload_supplier_metrics(supplier: str):
    orders = _uploaded_orders_for(supplier)
    if not orders:
        raise HTTPException(status_code=404, detail="Supplier not found in uploaded dataset")
    metrics = compute_supplier_metrics(orders, [])
    metrics["supplier"] = supplier
    return metrics


@app.get("/api/upload/suppliers/compare")
def upload_compare_suppliers():
    orders = _UPLOAD_STORE["orders"]
    suppliers = sorted({o["supplier"] for o in orders})
    results = []
    for s in suppliers:
        m = compute_supplier_metrics(_uploaded_orders_for(s), [])
        results.append({"supplier": s, **m["summary"]})
    results.sort(key=lambda r: r["risk_score"])
    return results


@app.post("/api/upload/report/generate", response_model=ReportResponse)
def upload_generate_report(req: UploadReportRequest):
    orders = _uploaded_orders_for(req.supplier)
    if not orders:
        raise HTTPException(status_code=404, detail="Supplier not found in uploaded dataset")
    metrics = compute_supplier_metrics(orders, [])
    report_md, generated_with = generate_report(
        supplier=req.supplier, metrics=metrics, extra_context=req.extra_context, tone=req.tone
    )
    return ReportResponse(supplier=req.supplier, report_markdown=report_md, generated_with=generated_with)


@app.post("/api/upload/report/pdf")
def upload_generate_report_pdf(req: UploadReportRequest):
    orders = _uploaded_orders_for(req.supplier)
    if not orders:
        raise HTTPException(status_code=404, detail="Supplier not found in uploaded dataset")
    metrics = compute_supplier_metrics(orders, [])
    report_md, generated_with = generate_report(
        supplier=req.supplier, metrics=metrics, extra_context=req.extra_context, tone=req.tone
    )
    pdf_bytes = markdown_to_pdf_bytes(
        title=f"Supplier Evaluation Report: {req.supplier}",
        subtitle=f"Generated {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')} — engine: {generated_with} — source: uploaded CSV",
        markdown_text=report_md,
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={req.supplier}_evaluation_report.pdf"},
    )


# Serve frontend static files last so /api/* routes above take priority
app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
