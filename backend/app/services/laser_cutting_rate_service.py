"""LaserCuttingRate service: rate management with a mandatory audit trail.

Mirrors MaterialService's update+history pattern. `upsert_rate` handles both
"set this method's rate for the first time" and "update it" identically --
there's no special-casing per LaserChargeMethod, which is what keeps adding
a new charging method later a matter of one enum value and one calculator
function (see app/services/laser_charge_calculators.py), not a change here.
"""

from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundException
from app.db.models.laser_cutting_rate import LaserChargeMethod, LaserCuttingRate
from app.db.models.laser_cutting_rate_history import LaserCuttingRateHistory
from app.db.models.user import User
from app.repositories.laser_cutting_rate_history_repository import (
    LaserCuttingRateHistoryRepository,
)
from app.repositories.laser_cutting_rate_repository import LaserCuttingRateRepository
from app.schemas.laser_cutting_rate import LaserCuttingRateUpdate


class LaserCuttingRateService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.rates = LaserCuttingRateRepository(db)
        self.history = LaserCuttingRateHistoryRepository(db)

    def list_rates(self) -> list[LaserCuttingRate]:
        return self.rates.list_all()

    def get_rate(self, charge_method: LaserChargeMethod) -> LaserCuttingRate:
        rate = self.rates.get_by_method(charge_method)
        if rate is None:
            raise NotFoundException(
                f"No rate configured yet for charge method '{charge_method.value}'"
            )
        return rate

    def upsert_rate(
        self, charge_method: LaserChargeMethod, payload: LaserCuttingRateUpdate, actor: User
    ) -> LaserCuttingRate:
        rate = self.rates.get_by_method(charge_method)
        if rate is None:
            rate = self.rates.create(
                LaserCuttingRate(
                    charge_method=charge_method, rate_value=payload.rate_value, updated_by=actor
                )
            )
        else:
            rate.rate_value = payload.rate_value
            rate.updated_by = actor
            self.db.flush()

        self.history.create(
            LaserCuttingRateHistory(
                laser_cutting_rate_id=rate.id,
                rate_value=payload.rate_value,
                changed_by=actor,
            )
        )
        self.db.commit()
        self.db.refresh(rate)
        return rate

    def get_history(self, charge_method: LaserChargeMethod) -> list[LaserCuttingRateHistory]:
        rate = self.get_rate(charge_method)
        return self.history.list_for_rate(rate.id)
