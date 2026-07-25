"""Design model.

One uploaded design (DXF/PDF/PNG/JPG/phone photo) within a Quotation.
Dimensions (`thickness`/`length`/`width`) are always the values the
employee supplies after being asked for them -- the system never guesses
these from the file (see AI Vision phase 6, which only estimates the
metal-covered fraction of the area the employee already specified).

`material_rate` and `material_purchase_rate` are snapshots of
`Material.selling_rate`/`purchase_rate` at the time this design was priced,
not live references -- material rates change over time (tracked in
`MaterialPriceHistory`), and a quotation must remain accurate to what the
customer was actually quoted even if the material's rate is updated
afterwards. `material_purchase_rate` isn't shown to the customer; it's the
shop's own cost basis, kept so admin profit reports stay accurate for past
quotations regardless of later purchase-rate changes.

Laser cutting charges are NOT stored per design -- per the shop's pricing
model, a laser charge method is chosen once for the whole quotation and
may apply per-job (not per-design) or per-sheet/per-kg aggregated across
every design in the job. See `Quotation.laser_charge_total`.
"""

from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Integer, Numeric, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.models.mixins import TimestampMixin

if TYPE_CHECKING:
    from app.db.models.material import Material
    from app.db.models.quotation import Quotation


class Design(TimestampMixin, Base):
    __tablename__ = "designs"

    id: Mapped[int] = mapped_column(primary_key=True)
    quotation_id: Mapped[int] = mapped_column(ForeignKey("quotations.id"), index=True)
    material_id: Mapped[int] = mapped_column(ForeignKey("materials.id"))

    uploaded_file_url: Mapped[str] = mapped_column(Text)

    thickness: Mapped[float] = mapped_column(Numeric(8, 2))  # millimetres
    length: Mapped[float] = mapped_column(Numeric(10, 2))  # millimetres
    width: Mapped[float] = mapped_column(Numeric(10, 2))  # millimetres
    quantity: Mapped[int] = mapped_column(Integer)

    estimated_weight: Mapped[float | None] = mapped_column(Numeric(10, 3), default=None)  # kg

    material_rate: Mapped[float | None] = mapped_column(Numeric(12, 2), default=None)
    material_purchase_rate: Mapped[float | None] = mapped_column(Numeric(12, 2), default=None)
    material_cost: Mapped[float | None] = mapped_column(Numeric(12, 2), default=None)

    quotation: Mapped["Quotation"] = relationship(back_populates="designs")
    material: Mapped["Material"] = relationship(back_populates="designs")

    def __repr__(self) -> str:
        return f"Design(id={self.id!r}, quotation_id={self.quotation_id!r})"
