"""Design repository."""

from sqlalchemy import select

from app.db.models.design import Design
from app.repositories.base import BaseRepository


class DesignRepository(BaseRepository[Design]):
    model = Design

    def list_for_quotation(self, quotation_id: int) -> list[Design]:
        stmt = select(Design).where(Design.quotation_id == quotation_id).order_by(Design.id)
        return list(self.db.scalars(stmt))
