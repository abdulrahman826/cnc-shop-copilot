"""Admin-only analytics endpoints (monthly revenue/profit/usage reports)."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.dependencies import get_db, require_admin
from app.schemas.admin_report import MonthlyAdminReport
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
