"""Quotation schemas."""

from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.db.models.laser_cutting_rate import LaserChargeMethod
from app.schemas.design import DesignCreate, DesignRead


class QuotationCreate(BaseModel):
    """A quotation may bundle multiple designs; they're combined into one final_total.

    The acting employee is never a field here -- it's resolved server-side
    from the X-Employee-Phone header (see app/dependencies.py), so a
    request can't claim to be from someone it isn't.
    """

    customer_name: str = Field(min_length=1, max_length=150)
    laser_charge_method: LaserChargeMethod
    designs: list[DesignCreate] = Field(min_length=1)


class QuotationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    quotation_number: str
    customer_name: str
    employee_id: int
    laser_charge_method: LaserChargeMethod
    laser_rate_value: Decimal
    laser_charge_total: Decimal
    final_total: Decimal
    pdf_url: str | None
    created_at: datetime
    designs: list[DesignRead]


class QuotationSearchParams(BaseModel):
    customer_name: str | None = None
    quotation_number: str | None = None
    date_from: date | None = None
    date_to: date | None = None
