"""Quotation model.

A Quotation is the header/summary record for one customer request; it can
bundle multiple uploaded designs (see `Design`), each priced independently,
combined into `final_total`. `quotation_number` generation (e.g.
Q-2026-0001) is business logic that belongs to the Phase 3 service layer,
not the model -- this column only enforces the uniqueness constraint.

`pdf_url` is nullable and populated once Phase 7 generates the quotation
PDF; it's included now rather than added via a later migration since it's
core to the Quotation entity itself (job history needs to link back to the
document it produced), not speculative functionality.
"""

from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.models.mixins import TimestampMixin

if TYPE_CHECKING:
    from app.db.models.design import Design
    from app.db.models.user import User


class Quotation(TimestampMixin, Base):
    __tablename__ = "quotations"

    id: Mapped[int] = mapped_column(primary_key=True)
    quotation_number: Mapped[str] = mapped_column(String(30), unique=True, index=True)
    customer_name: Mapped[str] = mapped_column(String(150), index=True)

    employee_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    final_total: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    pdf_url: Mapped[str | None] = mapped_column(Text, default=None)

    employee: Mapped["User"] = relationship(back_populates="quotations")
    designs: Mapped[list["Design"]] = relationship(
        back_populates="quotation",
        cascade="all, delete-orphan",
        order_by="Design.id",
    )

    def __repr__(self) -> str:
        return f"Quotation(id={self.id!r}, quotation_number={self.quotation_number!r})"
