"""LaserCuttingRateHistory model.

A snapshot row written every time an employee updates a laser cutting
rate -- the audit trail, mirroring `MaterialPriceHistory`.
"""

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Numeric, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.db.models.laser_cutting_rate import LaserCuttingRate
    from app.db.models.user import User


class LaserCuttingRateHistory(Base):
    __tablename__ = "laser_cutting_rate_history"

    id: Mapped[int] = mapped_column(primary_key=True)
    laser_cutting_rate_id: Mapped[int] = mapped_column(
        ForeignKey("laser_cutting_rates.id"), index=True
    )
    rate_value: Mapped[float] = mapped_column(Numeric(12, 2))

    changed_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    changed_at: Mapped[datetime] = mapped_column(server_default=func.now(), index=True)

    laser_cutting_rate: Mapped["LaserCuttingRate"] = relationship(back_populates="history")
    changed_by: Mapped["User"] = relationship()

    def __repr__(self) -> str:
        return (
            f"LaserCuttingRateHistory(id={self.id!r}, "
            f"laser_cutting_rate_id={self.laser_cutting_rate_id!r})"
        )
