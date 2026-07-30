"""Quotation schemas.

`QuotationCreateFlat` is what `POST /quotations` accepts going forward
(pricing_model == "flat_v2") -- the old geometry/multi-design
`QuotationCreate` shape has been retired along with the AI Agent that used
to collect it conversationally; the n8n workflow now parses a fixed
WhatsApp message template directly into this shape. `DesignCreate`/
`DesignRead` (see app/schemas/design.py) are untouched and still used to
serialize the 3 pre-existing `legacy_v1` rows' `designs` list.
"""

from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.db.models.laser_cutting_rate import LaserChargeMethod
from app.schemas.design import DesignRead


class QuotationCreateFlat(BaseModel):
    """Input for one flat-formula quotation (pricing_model == "flat_v2").

    The acting employee is never a field here -- it's resolved server-side
    from the X-Employee-Phone header (see app/dependencies.py).
    """

    customer_name: str = Field(min_length=1, max_length=150)
    customer_phone: str | None = Field(default=None, max_length=20)
    material_name: str = Field(min_length=1, max_length=100)
    thickness: Decimal = Field(gt=0, description="millimetres")
    net_weight: Decimal = Field(gt=0, description="kilograms, employee-typed")
    waste_percent: Decimal = Field(ge=0)
    rate: Decimal | None = Field(
        default=None, gt=0, description="Overrides the material's stored rate, this quotation only."
    )
    margin: Decimal | None = Field(
        default=None, ge=0, description="Overrides the material's stored margin, quotation only."
    )
    laser_charges: Decimal = Field(ge=0)
    other_charges: Decimal = Field(default=Decimal("0"), ge=0)
    quantity: int | None = Field(
        default=None, gt=0, description="Informational only, not part of the pricing formula."
    )
    remarks: str | None = Field(default=None, max_length=2000)


class QuotationUpdate(BaseModel):
    """Partial update for a flat_v2 quotation -- only changed fields need to be sent.

    Rejected (ValidationException) for legacy_v1 quotations -- see
    QuotationService.update_quotation.
    """

    customer_name: str | None = Field(default=None, min_length=1, max_length=150)
    customer_phone: str | None = Field(default=None, max_length=20)
    material_name: str | None = Field(default=None, min_length=1, max_length=100)
    thickness: Decimal | None = Field(default=None, gt=0)
    net_weight: Decimal | None = Field(default=None, gt=0)
    waste_percent: Decimal | None = Field(default=None, ge=0)
    rate: Decimal | None = Field(default=None, gt=0)
    margin: Decimal | None = Field(default=None, ge=0)
    laser_charges: Decimal | None = Field(default=None, ge=0)
    other_charges: Decimal | None = Field(default=None, ge=0)
    quantity: int | None = Field(default=None, gt=0)
    remarks: str | None = Field(default=None, max_length=2000)


class QuotationFileAttach(BaseModel):
    """Attach a design file and/or image URL, resolved by n8n after an ATTACH command.

    Only fields explicitly provided are updated -- never clears the
    sibling file field.
    """

    design_file_url: str | None = None
    image_url: str | None = None


class QuotationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    quotation_number: str
    pricing_model: str
    customer_name: str
    customer_phone: str | None
    employee_id: int

    # legacy_v1 fields
    laser_charge_method: LaserChargeMethod | None
    laser_rate_value: Decimal | None
    designs: list[DesignRead]

    # flat_v2 fields
    material_id: int | None
    material_name: str | None = None
    thickness: Decimal | None
    net_weight: Decimal | None
    waste_percent: Decimal | None
    effective_weight: Decimal | None
    material_rate: Decimal | None
    material_cost: Decimal | None
    other_charges: Decimal
    subtotal: Decimal | None
    profit_margin: Decimal | None
    profit_amount: Decimal | None
    quantity: int | None
    remarks: str | None
    design_file_url: str | None
    image_url: str | None

    # shared
    laser_charge_total: Decimal
    final_total: Decimal
    pdf_url: str | None
    created_at: datetime


class QuotationSearchParams(BaseModel):
    customer_name: str | None = None
    customer_phone: str | None = None
    quotation_number: str | None = None
    material_name: str | None = None
    date_from: date | None = None
    date_to: date | None = None
