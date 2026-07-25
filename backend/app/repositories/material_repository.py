"""Material repository."""

from sqlalchemy import select

from app.db.models.material import Material
from app.repositories.base import BaseRepository


class MaterialRepository(BaseRepository[Material]):
    model = Material

    def get_by_name(self, name: str) -> Material | None:
        stmt = select(Material).where(Material.name == name)
        return self.db.scalars(stmt).first()

    def list_all(self) -> list[Material]:
        stmt = select(Material).order_by(Material.name)
        return list(self.db.scalars(stmt))
