"""MaterialPriceHistory model.

A full snapshot of a Material's rates/margin/density is written here every
time an employee updates one, satisfying the requirement that "every update
must be recorded in a history table." Snapshotting all fields (rather than
a single changed-field diff) keeps the history trivially readable -- one
row is a complete point-in-time view of the material's pricing.

`density` is nullable because rows written before density became editable
have no value for it -- not because a new snapshot can ever omit it.
"""

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Numeric, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.db.models.material import Material
    from app.db.models.user import User


class MaterialPriceHistory(Base):
    __tablename__ = "material_price_history"

    id: Mapped[int] = mapped_column(primary_key=True)
    material_id: Mapped[int] = mapped_column(ForeignKey("materials.id"), index=True)

    density: Mapped[float | None] = mapped_column(Numeric(8, 4), default=None)
    purchase_rate: Mapped[float] = mapped_column(Numeric(12, 2))
    selling_rate: Mapped[float] = mapped_column(Numeric(12, 2))
    profit_margin: Mapped[float] = mapped_column(Numeric(6, 2))

    changed_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    changed_at: Mapped[datetime] = mapped_column(server_default=func.now(), index=True)

    material: Mapped["Material"] = relationship(back_populates="price_history")
    changed_by: Mapped["User"] = relationship(back_populates="material_price_changes")

    def __repr__(self) -> str:
        return (
            f"MaterialPriceHistory(id={self.id!r}, material_id={self.material_id!r}, "
            f"changed_at={self.changed_at!r})"
        )
