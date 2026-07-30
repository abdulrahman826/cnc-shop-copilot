"""Material schemas."""

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class MaterialBase(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    density: Decimal = Field(gt=0, description="grams per cubic centimetre")
    purchase_rate: Decimal = Field(gt=0)
    selling_rate: Decimal = Field(gt=0)
    profit_margin: Decimal = Field(ge=0)


class MaterialCreate(MaterialBase):
    pass


class MaterialRateUpdate(BaseModel):
    """Partial update -- employees may update rate(s)/margin/density independently.

    Every field is optional so a request only needs to include what's
    actually changing; the service layer writes a MaterialPriceHistory
    snapshot of the resulting full state regardless of which fields moved.
    """

    density: Decimal | None = Field(default=None, gt=0, description="grams per cubic centimetre")
    purchase_rate: Decimal | None = Field(default=None, gt=0)
    selling_rate: Decimal | None = Field(default=None, gt=0)
    profit_margin: Decimal | None = Field(default=None, ge=0)


class MaterialRead(MaterialBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    updated_by_id: int
    updated_at: datetime


class MaterialPriceHistoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    density: Decimal | None
    purchase_rate: Decimal
    selling_rate: Decimal
    profit_margin: Decimal
    changed_by_id: int
    changed_at: datetime
