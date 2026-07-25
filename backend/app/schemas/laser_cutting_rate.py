"""LaserCuttingRate schemas."""

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.db.models.laser_cutting_rate import LaserChargeMethod


class LaserCuttingRateUpdate(BaseModel):
    rate_value: Decimal = Field(gt=0)


class LaserCuttingRateRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    charge_method: LaserChargeMethod
    rate_value: Decimal
    updated_by_id: int
    updated_at: datetime


class LaserCuttingRateHistoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    rate_value: Decimal
    changed_by_id: int
    changed_at: datetime
