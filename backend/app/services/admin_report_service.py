"""Admin report service: monthly revenue/profit/usage aggregation + dashboard.

Aggregation is done in Python over one filtered, eager-loaded query rather
than a complex grouped SQL query -- reasonable at a single shop's scale
(hundreds, not millions, of quotations per month), and keeps the "what
counts as most-used/top-customer" business logic readable and testable
without a database.

`_aggregate_stats` handles both pricing models: `legacy_v1` quotations
still assume the shop's only real cost basis is the material itself
(`design.material_purchase_rate x estimated_weight`, treating laser
charges as pure margin, since the original spec didn't define a laser
cutting cost). `flat_v2` quotations use the already-computed
`Quotation.profit_amount` directly -- a more accurate figure than
re-deriving one, since it's the actual quoted profit from the formula in
`app/services/quotation_calculations.py`, not an estimate.
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.db.models.quotation import Quotation
from app.repositories.quotation_repository import QuotationRepository
from app.schemas.admin_report import (
    DashboardReport,
    MaterialUsage,
    MonthlyAdminReport,
    QuotationSummary,
    TopCustomer,
    WorkbookLink,
)
from app.services.excel_export_service import WORKBOOK_PATH
from app.services.storage_client import StorageClient

_TOP_CUSTOMERS_LIMIT = 10
_RECENT_QUOTATIONS_LIMIT = 5


@dataclass
class _AggregatedStats:
    total_jobs: int = 0
    monthly_revenue: Decimal = Decimal("0")
    total_profit: Decimal = Decimal("0")
    material_stats: dict[str, dict[str, Decimal]] = field(default_factory=dict)
    customer_stats: dict[str, dict[str, Decimal]] = field(default_factory=dict)

    @property
    def material_usage(self) -> list[MaterialUsage]:
        return [
            MaterialUsage(
                material_name=name,
                job_count=int(stats["job_count"]),
                total_weight_kg=stats["total_weight_kg"],
            )
            for name, stats in sorted(
                self.material_stats.items(), key=lambda item: item[1]["job_count"], reverse=True
            )
        ]

    @property
    def most_used_material(self) -> str | None:
        usage = self.material_usage
        return usage[0].material_name if usage else None

    @property
    def top_customers(self) -> list[TopCustomer]:
        return [
            TopCustomer(
                customer_name=name,
                quotation_count=int(stats["quotation_count"]),
                total_revenue=stats["total_revenue"],
            )
            for name, stats in sorted(
                self.customer_stats.items(),
                key=lambda item: item[1]["total_revenue"],
                reverse=True,
            )
        ][:_TOP_CUSTOMERS_LIMIT]


def _aggregate_stats(quotations: list[Quotation]) -> _AggregatedStats:
    stats = _AggregatedStats()

    for quotation in quotations:
        customer = stats.customer_stats.setdefault(
            quotation.customer_name,
            {"quotation_count": Decimal("0"), "total_revenue": Decimal("0")},
        )
        customer["quotation_count"] += 1
        customer["total_revenue"] += quotation.final_total
        stats.monthly_revenue += quotation.final_total

        if quotation.pricing_model == "flat_v2":
            stats.total_jobs += 1
            stats.total_profit += quotation.profit_amount or Decimal("0")
            if quotation.material is not None:
                material_stats = stats.material_stats.setdefault(
                    quotation.material.name,
                    {"job_count": Decimal("0"), "total_weight_kg": Decimal("0")},
                )
                material_stats["job_count"] += 1
                material_stats["total_weight_kg"] += quotation.effective_weight or Decimal("0")
        else:
            row_material_cost = Decimal("0")
            for design in quotation.designs:
                stats.total_jobs += 1
                weight = design.estimated_weight or Decimal("0")
                purchase_rate = design.material_purchase_rate or Decimal("0")
                row_material_cost += weight * purchase_rate

                material_stats = stats.material_stats.setdefault(
                    design.material.name,
                    {"job_count": Decimal("0"), "total_weight_kg": Decimal("0")},
                )
                material_stats["job_count"] += 1
                material_stats["total_weight_kg"] += weight
            stats.total_profit += quotation.final_total - row_material_cost

    return stats


class AdminReportService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.quotations = QuotationRepository(db)

    def monthly_report(self, year: int, month: int) -> MonthlyAdminReport:
        quotations = self.quotations.list_for_period(year=year, month=month)
        stats = _aggregate_stats(quotations)

        return MonthlyAdminReport(
            year=year,
            month=month,
            total_quotations=len(quotations),
            total_jobs=stats.total_jobs,
            monthly_revenue=stats.monthly_revenue,
            monthly_estimated_profit=stats.total_profit,
            most_used_material=stats.most_used_material,
            material_usage=stats.material_usage,
            top_customers=stats.top_customers,
        )

    def workbook_url(self) -> WorkbookLink:
        return WorkbookLink(workbook_url=StorageClient().public_url(WORKBOOK_PATH))

    def dashboard(self) -> DashboardReport:
        today = date.today()
        this_month_quotations = self.quotations.list_for_period(year=today.year, month=today.month)
        stats = _aggregate_stats(this_month_quotations)

        recent = self.quotations.list_recent(_RECENT_QUOTATIONS_LIMIT)

        return DashboardReport(
            total_quotations=self.quotations.count_all(),
            today_quotations=self.quotations.count_for_date(today),
            monthly_revenue=stats.monthly_revenue,
            most_used_material=stats.most_used_material,
            recent_quotations=[
                QuotationSummary(
                    quotation_number=q.quotation_number,
                    customer_name=q.customer_name,
                    final_total=q.final_total,
                    created_at=q.created_at,
                )
                for q in recent
            ],
        )
