"""Quotation repository."""

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.db.models.design import Design
from app.db.models.quotation import Quotation
from app.repositories.base import BaseRepository


class QuotationRepository(BaseRepository[Quotation]):
    model = Quotation

    def get_by_quotation_number(self, quotation_number: str) -> Quotation | None:
        stmt = select(Quotation).where(Quotation.quotation_number == quotation_number)
        return self.db.scalars(stmt).first()

    def count_for_year(self, year: int) -> int:
        """How many quotations already exist for `year` -- used to number the next one."""
        stmt = select(func.count()).select_from(Quotation).where(
            func.extract("year", Quotation.created_at) == year
        )
        return self.db.scalar(stmt) or 0

    def list_for_period(self, *, year: int, month: int) -> list[Quotation]:
        """All quotations created in a given calendar month, with designs/materials
        eager-loaded -- feeds the admin monthly report's aggregations."""
        stmt = (
            select(Quotation)
            .options(selectinload(Quotation.designs).selectinload(Design.material))
            .where(
                func.extract("year", Quotation.created_at) == year,
                func.extract("month", Quotation.created_at) == month,
            )
            .order_by(Quotation.created_at)
        )
        return list(self.db.scalars(stmt))

    def search(
        self,
        *,
        customer_name: str | None = None,
        quotation_number: str | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        offset: int = 0,
        limit: int = 100,
    ) -> list[Quotation]:
        """Search job history by customer name, quotation number, and/or date range.

        `customer_name`/`quotation_number` are matched case-insensitively and
        partially (substring), since employees searching from WhatsApp are
        unlikely to type an exact, fully-cased match.
        """
        stmt = select(Quotation).options(selectinload(Quotation.designs))

        if customer_name:
            stmt = stmt.where(Quotation.customer_name.ilike(f"%{customer_name}%"))
        if quotation_number:
            stmt = stmt.where(Quotation.quotation_number.ilike(f"%{quotation_number}%"))
        if date_from:
            stmt = stmt.where(Quotation.created_at >= date_from)
        if date_to:
            stmt = stmt.where(Quotation.created_at <= date_to)

        stmt = stmt.order_by(Quotation.created_at.desc()).offset(offset).limit(limit)
        return list(self.db.scalars(stmt))
