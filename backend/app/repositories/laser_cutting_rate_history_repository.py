"""LaserCuttingRateHistory repository."""

from sqlalchemy import select

from app.db.models.laser_cutting_rate_history import LaserCuttingRateHistory
from app.repositories.base import BaseRepository


class LaserCuttingRateHistoryRepository(BaseRepository[LaserCuttingRateHistory]):
    model = LaserCuttingRateHistory

    def list_for_rate(self, laser_cutting_rate_id: int) -> list[LaserCuttingRateHistory]:
        stmt = (
            select(LaserCuttingRateHistory)
            .where(LaserCuttingRateHistory.laser_cutting_rate_id == laser_cutting_rate_id)
            .order_by(
                LaserCuttingRateHistory.changed_at.desc(), LaserCuttingRateHistory.id.desc()
            )
        )
        return list(self.db.scalars(stmt))
