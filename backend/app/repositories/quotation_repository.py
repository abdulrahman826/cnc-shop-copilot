"""Quotation repository."""

from datetime import date

from sqlalchemy import Integer, cast, func, select
from sqlalchemy.orm import selectinload

from app.db.models.design import Design
from app.db.models.material import Material
from app.db.models.quotation import Quotation
from app.repositories.base import BaseRepository


class QuotationRepository(BaseRepository[Quotation]):
    model = Quotation

    def get_by_quotation_number(self, quotation_number: str) -> Quotation | None:
        stmt = select(Quotation).where(Quotation.quotation_number == quotation_number)
        return self.db.scalars(stmt).first()

    def count_for_year(self, year: int) -> int:
        """How many legacy_v1 quotations already exist for `year` -- used to number the next one."""
        stmt = select(func.count()).select_from(Quotation).where(
            func.extract("year", Quotation.created_at) == year
        )
        return self.db.scalar(stmt) or 0

    def max_v2_sequence(self) -> int:
        """Highest existing flat_v2 quotation_number sequence (e.g. 7 for "Q0007"),
        or 0 if none exist yet -- used to number the next one as Q{seq+1:04d}.

        Note: like `count_for_year`, this has the same theoretical race window
        under concurrent creates (two requests could read the same max before
        either commits) -- an inherited, not newly-introduced, limitation at
        this shop's scale.
        """
        stmt = select(func.max(cast(func.substr(Quotation.quotation_number, 2), Integer))).where(
            Quotation.pricing_model == "flat_v2"
        )
        return self.db.scalar(stmt) or 0

    def count_all(self) -> int:
        return self.db.scalar(select(func.count()).select_from(Quotation)) or 0

    def count_for_date(self, d: date) -> int:
        stmt = (
            select(func.count())
            .select_from(Quotation)
            .where(func.date(Quotation.created_at) == d)
        )
        return self.db.scalar(stmt) or 0

    def list_recent(self, limit: int = 5) -> list[Quotation]:
        stmt = (
            select(Quotation)
            .options(selectinload(Quotation.material))
            .order_by(Quotation.created_at.desc())
            .limit(limit)
        )
        return list(self.db.scalars(stmt))

    def list_for_period(self, *, year: int, month: int) -> list[Quotation]:
        """All quotations created in a given calendar month, with designs/materials
        eager-loaded -- feeds the admin monthly report's aggregations."""
        stmt = (
            select(Quotation)
            .options(
                selectinload(Quotation.designs).selectinload(Design.material),
                selectinload(Quotation.material),
            )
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
        customer_phone: str | None = None,
        quotation_number: str | None = None,
        material_name: str | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        offset: int = 0,
        limit: int = 100,
    ) -> list[Quotation]:
        """Search job history by customer name/phone, quotation number, material,
        and/or date range.

        Text fields are matched case-insensitively and partially (substring),
        since employees searching from WhatsApp are unlikely to type an exact,
        fully-cased match.
        """
        stmt = select(Quotation).options(
            selectinload(Quotation.designs), selectinload(Quotation.material)
        )

        if customer_name:
            stmt = stmt.where(Quotation.customer_name.ilike(f"%{customer_name}%"))
        if customer_phone:
            stmt = stmt.where(Quotation.customer_phone.ilike(f"%{customer_phone}%"))
        if quotation_number:
            stmt = stmt.where(Quotation.quotation_number.ilike(f"%{quotation_number}%"))
        if material_name:
            stmt = stmt.join(Material, Quotation.material_id == Material.id).where(
                Material.name.ilike(f"%{material_name}%")
            )
        if date_from:
            stmt = stmt.where(Quotation.created_at >= date_from)
        if date_to:
            stmt = stmt.where(Quotation.created_at <= date_to)

        stmt = stmt.order_by(Quotation.created_at.desc()).offset(offset).limit(limit)
        return list(self.db.scalars(stmt))
