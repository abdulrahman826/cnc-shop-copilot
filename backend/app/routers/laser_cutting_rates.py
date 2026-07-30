"""Laser cutting rate endpoints.

LEGACY -- superseded by flat manual entry for `pricing_model == "flat_v2"`
quotations, which take a "Laser Charges" number directly in the WhatsApp
template rather than looking up a per-method rate here. Left in place
(not removed) so the 3 pre-existing `legacy_v1` quotations' method-based
history/rates remain readable; nothing in the current creation flow calls
this anymore.

Open to any employee, matching the shop's requirement that laser cutting
charges be configurable by employees. `PATCH /{charge_method}` both
creates the rate on first use and updates it thereafter (see
LaserCuttingRateService.upsert_rate) -- there's no separate create route,
since "the rate for a given method doesn't exist yet" isn't a meaningfully
different action from "changing it."
"""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.models.laser_cutting_rate import LaserChargeMethod
from app.db.models.user import User
from app.dependencies import get_current_user, get_db
from app.schemas.laser_cutting_rate import (
    LaserCuttingRateHistoryRead,
    LaserCuttingRateRead,
    LaserCuttingRateUpdate,
)
from app.services.laser_cutting_rate_service import LaserCuttingRateService

router = APIRouter(
    prefix="/laser-cutting-rates",
    tags=["laser-cutting-rates"],
    dependencies=[Depends(get_current_user)],
)


@router.get("", response_model=list[LaserCuttingRateRead])
def list_laser_cutting_rates(db: Session = Depends(get_db)) -> list[LaserCuttingRateRead]:
    return LaserCuttingRateService(db).list_rates()


@router.patch("/{charge_method}", response_model=LaserCuttingRateRead)
def update_laser_cutting_rate(
    charge_method: LaserChargeMethod,
    payload: LaserCuttingRateUpdate,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> LaserCuttingRateRead:
    return LaserCuttingRateService(db).upsert_rate(charge_method, payload, actor)


@router.get("/{charge_method}/history", response_model=list[LaserCuttingRateHistoryRead])
def get_laser_cutting_rate_history(
    charge_method: LaserChargeMethod, db: Session = Depends(get_db)
) -> list[LaserCuttingRateHistoryRead]:
    return LaserCuttingRateService(db).get_history(charge_method)
