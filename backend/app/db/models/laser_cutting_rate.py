"""LaserCuttingRate model.

Laser cutting charges are configurable by employees and support multiple
charging methods (flat per design, flat per job, per kg, per sheet), with
more methods (e.g. cut-length or machine-time based) expected to be added
later. Each `LaserChargeMethod` has exactly one current rate row -- when an
employee updates it, the previous value is snapshotted to
`LaserCuttingRateHistory` (see that module), mirroring how `Material` rates
are tracked.

Deliberately NOT storing this as a single flat table of arbitrary methods
plus ad-hoc code branching everywhere it's used -- `app/services/
laser_charge_calculators.py` holds one calculator function per method in a
registry, so adding a new method later only means adding an enum value and
a calculator function, never touching this model or the quotation/design
schema.
"""

import enum
from typing import TYPE_CHECKING

from sqlalchemy import Enum, ForeignKey, Numeric
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.models.mixins import TimestampMixin

if TYPE_CHECKING:
    from app.db.models.laser_cutting_rate_history import LaserCuttingRateHistory
    from app.db.models.user import User


class LaserChargeMethod(str, enum.Enum):
    FLAT_PER_DESIGN = "flat_per_design"
    FLAT_PER_JOB = "flat_per_job"
    PER_KG = "per_kg"
    PER_SHEET = "per_sheet"


class LaserCuttingRate(TimestampMixin, Base):
    __tablename__ = "laser_cutting_rates"

    id: Mapped[int] = mapped_column(primary_key=True)
    charge_method: Mapped[LaserChargeMethod] = mapped_column(
        Enum(LaserChargeMethod, name="laser_charge_method", native_enum=False, length=30),
        unique=True,
    )
    rate_value: Mapped[float] = mapped_column(Numeric(12, 2))

    updated_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))

    updated_by: Mapped["User"] = relationship()
    history: Mapped[list["LaserCuttingRateHistory"]] = relationship(
        back_populates="laser_cutting_rate",
        order_by="(LaserCuttingRateHistory.changed_at.desc(), LaserCuttingRateHistory.id.desc())",
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:
        return f"LaserCuttingRate(id={self.id!r}, charge_method={self.charge_method!r})"
