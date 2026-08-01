"""Admin-only analytics endpoints (monthly revenue/profit/usage reports, dashboard)."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.dependencies import get_db, require_admin
from app.schemas.admin_report import DashboardReport, MonthlyAdminReport, WorkbookLink
from app.services.admin_report_service import AdminReportService

router = APIRouter(
    prefix="/admin/reports", tags=["admin-reports"], dependencies=[Depends(require_admin)]
)


@router.get("/monthly", response_model=MonthlyAdminReport)
def get_monthly_report(
    year: int = Query(..., ge=2000, le=2100),
    month: int = Query(..., ge=1, le=12),
    db: Session = Depends(get_db),
) -> MonthlyAdminReport:
    return AdminReportService(db).monthly_report(year, month)


@router.get("/dashboard", response_model=DashboardReport)
def get_dashboard(db: Session = Depends(get_db)) -> DashboardReport:
    """Total/today's quotation counts, this month's revenue, most-used
    material, and the 5 most recent quotations -- the `DASHBOARD` WhatsApp
    command."""
    return AdminReportService(db).dashboard()


@router.get("/workbook", response_model=WorkbookLink)
def get_workbook_link(db: Session = Depends(get_db)) -> WorkbookLink:
    """Public Supabase Storage URL of the persistent Excel workbook -- the
    `SHEET` WhatsApp command."""
    return AdminReportService(db).workbook_url()
