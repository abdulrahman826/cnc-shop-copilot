"""Material rate-card endpoints.

Reading the rate card and updating rates/margin are open to any employee
(explicit spec requirement). Creating a brand-new material type, and
viewing its price history, are admin-only -- the former is a bigger
decision than adjusting an existing rate, the latter is listed under the
spec's ADMIN REPORTS section.
"""

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.db.models.user import User
from app.dependencies import get_current_user, get_db, require_admin
from app.schemas.material import (
    MaterialCreate,
    MaterialPriceHistoryRead,
    MaterialRateUpdate,
    MaterialRead,
)
from app.services.material_service import MaterialService

router = APIRouter(
    prefix="/materials", tags=["materials"], dependencies=[Depends(get_current_user)]
)


@router.get("", response_model=list[MaterialRead])
def list_materials(db: Session = Depends(get_db)) -> list[MaterialRead]:
    return MaterialService(db).list_materials()


@router.get("/{material_id}", response_model=MaterialRead)
def get_material(material_id: int, db: Session = Depends(get_db)) -> MaterialRead:
    return MaterialService(db).get_material(material_id)


@router.post("", response_model=MaterialRead, status_code=status.HTTP_201_CREATED)
def create_material(
    payload: MaterialCreate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_admin),
) -> MaterialRead:
    return MaterialService(db).create_material(payload, actor)


@router.patch("/{material_id}/rates", response_model=MaterialRead)
def update_material_rates(
    material_id: int,
    payload: MaterialRateUpdate,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> MaterialRead:
    return MaterialService(db).update_rates(material_id, payload, actor)


@router.patch("/by-name/{name}/rates", response_model=MaterialRead)
def update_material_rates_by_name(
    name: str,
    payload: MaterialRateUpdate,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> MaterialRead:
    """Resolve by name (case-insensitive exact match) -- the shape a WhatsApp
    `UPDATE RATE` command naturally supplies, without the employee needing to
    know the material's numeric id."""
    return MaterialService(db).update_rates_by_name(name, payload, actor)


@router.get(
    "/{material_id}/price-history",
    response_model=list[MaterialPriceHistoryRead],
    dependencies=[Depends(require_admin)],
)
def get_material_price_history(
    material_id: int, db: Session = Depends(get_db)
) -> list[MaterialPriceHistoryRead]:
    return MaterialService(db).get_price_history(material_id)
