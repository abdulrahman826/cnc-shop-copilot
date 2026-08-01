"""Admin report schemas."""

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel


class TopCustomer(BaseModel):
    customer_name: str
    quotation_count: int
    total_revenue: Decimal


class MaterialUsage(BaseModel):
    material_name: str
    job_count: int
    total_weight_kg: Decimal


class MonthlyAdminReport(BaseModel):
    year: int
    month: int
    total_quotations: int
    # Counts individual design line items (one per uploaded file) -- distinct from total
    # physical sheets, which would additionally weight by quantity.
    total_jobs: int
    monthly_revenue: Decimal
    monthly_estimated_profit: Decimal
    most_used_material: str | None
    material_usage: list[MaterialUsage]
    top_customers: list[TopCustomer]


class QuotationSummary(BaseModel):
    quotation_number: str
    customer_name: str
    final_total: Decimal
    created_at: datetime


class DashboardReport(BaseModel):
    total_quotations: int
    today_quotations: int
    monthly_revenue: Decimal
    most_used_material: str | None
    recent_quotations: list[QuotationSummary]


class WorkbookLink(BaseModel):
    workbook_url: str
