"""LaserCuttingRate repository."""

from sqlalchemy import select

from app.db.models.laser_cutting_rate import LaserChargeMethod, LaserCuttingRate
from app.repositories.base import BaseRepository


class LaserCuttingRateRepository(BaseRepository[LaserCuttingRate]):
    model = LaserCuttingRate

    def get_by_method(self, charge_method: LaserChargeMethod) -> LaserCuttingRate | None:
        stmt = select(LaserCuttingRate).where(LaserCuttingRate.charge_method == charge_method)
        return self.db.scalars(stmt).first()

    def list_all(self) -> list[LaserCuttingRate]:
        stmt = select(LaserCuttingRate).order_by(LaserCuttingRate.charge_method)
        return list(self.db.scalars(stmt))
