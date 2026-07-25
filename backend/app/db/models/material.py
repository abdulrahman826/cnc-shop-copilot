"""Material model.

`density` is stored in grams per cubic centimetre (g/cm^3) -- the
conventional unit for metal density (mild steel ~7.85, aluminium ~2.70,
stainless ~8.00), chosen because it's the unit shop employees will
recognise, rather than an SI unit they'd have to convert in their heads.
The weight-estimation service (Phase 6) is responsible for converting
alongside area (mm^2) and thickness (mm) into a final kg figure.

`purchase_rate`, `selling_rate`, and `profit_margin` are all stored
explicitly (rather than deriving selling_rate from purchase_rate + margin
at read time) because employees are allowed to edit rates and margins
independently -- see `MaterialPriceHistory` for the audit trail every
update must produce.
"""

from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.models.mixins import TimestampMixin

if TYPE_CHECKING:
    from app.db.models.design import Design
    from app.db.models.material_price_history import MaterialPriceHistory
    from app.db.models.user import User


class Material(TimestampMixin, Base):
    __tablename__ = "materials"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    density: Mapped[float] = mapped_column(Numeric(8, 4))
    purchase_rate: Mapped[float] = mapped_column(Numeric(12, 2))
    selling_rate: Mapped[float] = mapped_column(Numeric(12, 2))
    profit_margin: Mapped[float] = mapped_column(Numeric(6, 2))

    updated_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))

    updated_by: Mapped["User"] = relationship(back_populates="materials_updated")
    price_history: Mapped[list["MaterialPriceHistory"]] = relationship(
        back_populates="material",
        order_by="(MaterialPriceHistory.changed_at.desc(), MaterialPriceHistory.id.desc())",
        cascade="all, delete-orphan",
    )
    designs: Mapped[list["Design"]] = relationship(back_populates="material")

    def __repr__(self) -> str:
        return f"Material(id={self.id!r}, name={self.name!r})"
