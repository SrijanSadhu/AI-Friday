from pydantic import BaseModel
from typing import List, Optional


class SupplierSummary(BaseModel):
    supplier: str
    item_category: str
    total_orders: int
    on_time_delivery_pct: float
    avg_delivery_days: float
    defect_rate_pct: float
    compliance_pct: float
    avg_negotiated_price: float
    price_trend_pct: float
    total_spend: float
    risk_score: float
    risk_band: str


class PriceTrendPoint(BaseModel):
    period: str
    avg_price: float


class DeliveryTrendPoint(BaseModel):
    period: str
    avg_delivery_days: float
    on_time_pct: float


class DefectTrendPoint(BaseModel):
    period: str
    defect_rate_pct: float


class SupplierMetrics(BaseModel):
    summary: SupplierSummary
    price_trend: List[PriceTrendPoint]
    delivery_trend: List[DeliveryTrendPoint]
    defect_trend: List[DefectTrendPoint]
    feedback: List[str]


class ReportRequest(BaseModel):
    supplier: str
    extra_context: Optional[str] = None
    tone: Optional[str] = "professional"


class ReportResponse(BaseModel):
    supplier: str
    report_markdown: str
    generated_with: str


class UploadReportRequest(BaseModel):
    supplier: str
    extra_context: Optional[str] = None
    tone: Optional[str] = "professional"
