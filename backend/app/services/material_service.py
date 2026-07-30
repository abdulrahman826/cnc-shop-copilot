"""Material service: rate-card management with a mandatory audit trail."""

from sqlalchemy.orm import Session

from app.core.exceptions import ConflictException, NotFoundException
from app.db.models.material import Material
from app.db.models.material_price_history import MaterialPriceHistory
from app.db.models.user import User
from app.repositories.material_price_history_repository import MaterialPriceHistoryRepository
from app.repositories.material_repository import MaterialRepository
from app.schemas.material import MaterialCreate, MaterialRateUpdate


class MaterialService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.materials = MaterialRepository(db)
        self.history = MaterialPriceHistoryRepository(db)

    def list_materials(self) -> list[Material]:
        return self.materials.list_all()

    def get_material(self, material_id: int) -> Material:
        material = self.materials.get(material_id)
        if material is None:
            raise NotFoundException(f"Material {material_id} not found")
        return material

    def create_material(self, payload: MaterialCreate, actor: User) -> Material:
        if self.materials.get_by_name(payload.name) is not None:
            raise ConflictException(f"Material '{payload.name}' already exists")

        material = self.materials.create(
            Material(
                name=payload.name,
                density=payload.density,
                purchase_rate=payload.purchase_rate,
                selling_rate=payload.selling_rate,
                profit_margin=payload.profit_margin,
                updated_by=actor,
            )
        )
        self.db.commit()
        return material

    def update_rates_by_name(
        self, name: str, payload: MaterialRateUpdate, actor: User
    ) -> Material:
        """Resolve a material by name (case-insensitive exact match, the shape a
        WhatsApp `UPDATE RATE` command naturally supplies) and delegate to
        `update_rates` so the history-writing logic isn't duplicated."""
        material = self.materials.get_by_name_ci(name)
        if material is None:
            raise NotFoundException(f"Material '{name}' not found")
        return self.update_rates(material.id, payload, actor)

    def update_rates(
        self, material_id: int, payload: MaterialRateUpdate, actor: User
    ) -> Material:
        """Apply a partial rate/margin update and record a full snapshot in history."""
        material = self.get_material(material_id)

        if payload.density is not None:
            material.density = payload.density
        if payload.purchase_rate is not None:
            material.purchase_rate = payload.purchase_rate
        if payload.selling_rate is not None:
            material.selling_rate = payload.selling_rate
        if payload.profit_margin is not None:
            material.profit_margin = payload.profit_margin
        material.updated_by = actor

        self.history.create(
            MaterialPriceHistory(
                material_id=material.id,
                density=material.density,
                purchase_rate=material.purchase_rate,
                selling_rate=material.selling_rate,
                profit_margin=material.profit_margin,
                changed_by=actor,
            )
        )
        self.db.commit()
        self.db.refresh(material)
        return material

    def get_price_history(self, material_id: int) -> list[MaterialPriceHistory]:
        self.get_material(material_id)  # raises NotFoundException if missing
        return self.history.list_for_material(material_id)
