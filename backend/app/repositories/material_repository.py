"""Material repository."""

from sqlalchemy import func, select

from app.db.models.material import Material
from app.repositories.base import BaseRepository


class MaterialRepository(BaseRepository[Material]):
    model = Material

    def get_by_name(self, name: str) -> Material | None:
        stmt = select(Material).where(Material.name == name)
        return self.db.scalars(stmt).first()

    def get_by_name_ci(self, name: str) -> Material | None:
        """Case-insensitive *exact* match -- never fuzzy/substring, so material
        resolution from a WhatsApp command never silently guesses the wrong one."""
        stmt = select(Material).where(func.lower(Material.name) == name.lower())
        return self.db.scalars(stmt).first()

    def list_all(self) -> list[Material]:
        stmt = select(Material).order_by(Material.name)
        return list(self.db.scalars(stmt))
