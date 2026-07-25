"""MaterialPriceHistory repository."""

from sqlalchemy import select

from app.db.models.material_price_history import MaterialPriceHistory
from app.repositories.base import BaseRepository


class MaterialPriceHistoryRepository(BaseRepository[MaterialPriceHistory]):
    model = MaterialPriceHistory

    def list_for_material(self, material_id: int) -> list[MaterialPriceHistory]:
        stmt = (
            select(MaterialPriceHistory)
            .where(MaterialPriceHistory.material_id == material_id)
            # Tie-break on id: changed_at has only second-level precision on
            # some backends, so two updates in the same second would
            # otherwise sort arbitrarily.
            .order_by(MaterialPriceHistory.changed_at.desc(), MaterialPriceHistory.id.desc())
        )
        return list(self.db.scalars(stmt))
