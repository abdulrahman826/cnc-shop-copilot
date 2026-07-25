"""Admin report service: monthly revenue/profit/usage aggregation.

Aggregation is done in Python over one filtered, eager-loaded query rather
than a complex grouped SQL query -- reasonable at a single shop's scale
(hundreds, not millions, of quotations per month), and keeps the "what
counts as most-used/top-customer" business logic readable and testable
without a database.

Estimated profit assumes the shop's only real cost basis is the material
itself (`design.material_purchase_rate x estimated_weight`); laser cutting
charges are treated as pure margin, since the spec doesn't define a cost
for laser cutting itself, only a charge to the customer.
"""

from decimal import Decimal

from sqlalchemy.orm import Session

from app.repositories.quotation_repository import QuotationRepository
from app.schemas.admin_report import MaterialUsage, MonthlyAdminReport, TopCustomer

_TOP_CUSTOMERS_LIMIT = 10


class AdminReportService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.quotations = QuotationRepository(db)

    def monthly_report(self, year: int, month: int) -> MonthlyAdminReport:
        quotations = self.quotations.list_for_period(year=year, month=month)

        total_quotations = len(quotations)
        total_jobs = sum(len(q.designs) for q in quotations)
        monthly_revenue = sum((q.final_total for q in quotations), Decimal("0"))

        estimated_material_cost = Decimal("0")
        material_stats: dict[str, dict[str, Decimal]] = {}
        customer_stats: dict[str, dict[str, Decimal]] = {}

        for quotation in quotations:
            customer = customer_stats.setdefault(
                quotation.customer_name,
                {"quotation_count": Decimal("0"), "total_revenue": Decimal("0")},
            )
            customer["quotation_count"] += 1
            customer["total_revenue"] += quotation.final_total

            for design in quotation.designs:
                weight = design.estimated_weight or Decimal("0")
                purchase_rate = design.material_purchase_rate or Decimal("0")
                estimated_material_cost += weight * purchase_rate

                material_name = design.material.name
                stats = material_stats.setdefault(
                    material_name, {"job_count": Decimal("0"), "total_weight_kg": Decimal("0")}
                )
                stats["job_count"] += 1
                stats["total_weight_kg"] += weight

        monthly_estimated_profit = monthly_revenue - estimated_material_cost

        material_usage = [
            MaterialUsage(
                material_name=name,
                job_count=int(stats["job_count"]),
                total_weight_kg=stats["total_weight_kg"],
            )
            for name, stats in sorted(
                material_stats.items(), key=lambda item: item[1]["job_count"], reverse=True
            )
        ]
        most_used_material = material_usage[0].material_name if material_usage else None

        top_customers = [
            TopCustomer(
                customer_name=name,
                quotation_count=int(stats["quotation_count"]),
                total_revenue=stats["total_revenue"],
            )
            for name, stats in sorted(
                customer_stats.items(), key=lambda item: item[1]["total_revenue"], reverse=True
            )
        ][:_TOP_CUSTOMERS_LIMIT]

        return MonthlyAdminReport(
            year=year,
            month=month,
            total_quotations=total_quotations,
            total_jobs=total_jobs,
            monthly_revenue=monthly_revenue,
            monthly_estimated_profit=monthly_estimated_profit,
            most_used_material=most_used_material,
            material_usage=material_usage,
            top_customers=top_customers,
        )
