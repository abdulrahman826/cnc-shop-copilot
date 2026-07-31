"""Quotation schemas.

`QuotationCreateFlat` is what `POST /quotations` accepts going forward
(pricing_model == "flat_v2") -- the old geometry/multi-design
`QuotationCreate` shape has been retired along with the AI Agent that used
to collect it conversationally; the n8n workflow now parses a fixed
WhatsApp message template directly into this shape. `DesignCreate`/
`DesignRead` (see app/schemas/design.py) are untouched and still used to
serialize the 3 pre-existing `legacy_v1` rows' `designs` list.

A `flat_v2` quotation is created unpriced (weight/cost breakdown only);
`QuotationSetPrice` is the follow-up `PRICE <number> <selling_price_per_kg>`
command that supplies the one number that's always a manual business
decision, never an auto-computed formula. `QuotationChargedUpdate` backs
the `CHARGED <number> [amount]` estimated-vs-actual tracking command.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.db.models.laser_cutting_rate import LaserChargeMethod
from app.schemas.design import DesignRead

LengthUnit = Literal["feet", "inches"]


class QuotationCreateFlat(BaseModel):
    """Input for one flat-formula quotation (pricing_model == "flat_v2").

    The acting employee is never a field here -- it's resolved server-side
    from the X-Employee-Phone header (see app/dependencies.py). No weight
    field exists: it's derived from Length/Width/Thickness and the
    material's stored density (see app/services/quotation_calculations.py).
    """

    customer_name: str = Field(min_length=1, max_length=150)
    customer_phone: str | None = Field(default=None, max_length=20)
    material_name: str = Field(min_length=1, max_length=100)
    length_value: Decimal = Field(gt=0)
    length_unit: LengthUnit = Field(default="feet")
    width_value: Decimal = Field(gt=0)
    width_unit: LengthUnit = Field(default="feet")
    thickness: Decimal = Field(gt=0, description="millimetres")
    quantity: int = Field(gt=0)
    waste_percent: Decimal = Field(ge=0, lt=100)
    original_sheet_weight_manual: Decimal | None = Field(
        default=None,
        gt=0,
        description="Reference only -- recorded in Excel, never used in any calculation.",
    )
    breakeven_buffer_amount: Decimal | None = Field(
        default=None,
        gt=0,
        description="Flat per-kg amount added to break-even cost",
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
    length_value: Decimal | None = Field(default=None, gt=0)
    length_unit: LengthUnit | None = Field(default=None)
    width_value: Decimal | None = Field(default=None, gt=0)
    width_unit: LengthUnit | None = Field(default=None)
    thickness: Decimal | None = Field(default=None, gt=0)
    quantity: int | None = Field(default=None, gt=0)
    waste_percent: Decimal | None = Field(default=None, ge=0, lt=100)
    original_sheet_weight_manual: Decimal | None = Field(default=None, gt=0)
    breakeven_buffer_amount: Decimal | None = Field(default=None, gt=0)
    remarks: str | None = Field(default=None, max_length=2000)


class QuotationSetPrice(BaseModel):
    """The `PRICE <number> <selling_price_per_kg>` command -- always a manual
    business-judgment entry, never derived from a formula."""

    selling_price_per_kg: Decimal = Field(gt=0)


class QuotationEstimateRequest(BaseModel):
    """A stateless 'just show me the weight and price' calculator -- reuses
    the exact same pure functions as quotation creation, but never touches
    the database, Excel, or PDF, and consumes no quotation number. No
    Customer Name, no Quantity: Quantity only matters once a job is priced,
    which this mode deliberately never does."""

    material_name: str = Field(min_length=1, max_length=100)
    length_value: Decimal = Field(gt=0)
    length_unit: LengthUnit = Field(default="feet")
    width_value: Decimal = Field(gt=0)
    width_unit: LengthUnit = Field(default="feet")
    thickness: Decimal = Field(gt=0, description="millimetres")
    waste_percent: Decimal = Field(ge=0, lt=100)
    breakeven_buffer_amount: Decimal | None = Field(default=None, gt=0)


class QuotationEstimateResponse(BaseModel):
    material_name: str
    area_m2: Decimal
    volume_m3: Decimal
    net_weight: Decimal  # weight before waste
    waste_percent: Decimal
    waste_weight: Decimal
    effective_weight: Decimal  # final estimated weight
    material_rate: Decimal  # purchase rate used
    material_cost: Decimal  # original sheet cost, unaffected by any buffer
    breakeven_cost_per_kg: Decimal  # buffered if breakeven_buffer_amount was given


class QuotationChargedUpdate(BaseModel):
    """The `CHARGED <number> [amount]` command. Omitted amount means "charged
    exactly the Final Quotation Amount" (difference of zero)."""

    actual_amount_charged: Decimal | None = Field(default=None, gt=0)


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
    employee_name: str | None = None

    # legacy_v1 fields
    laser_charge_method: LaserChargeMethod | None
    laser_rate_value: Decimal | None
    designs: list[DesignRead]

    # flat_v2 fields
    material_id: int | None
    material_name: str | None = None
    length_value: Decimal | None
    length_unit: str | None
    width_value: Decimal | None
    width_unit: str | None
    thickness: Decimal | None
    area_m2: Decimal | None
    volume_m3: Decimal | None
    net_weight: Decimal | None  # Estimated Weight Before Waste
    waste_percent: Decimal | None
    waste_weight: Decimal | None
    effective_weight: Decimal | None  # Final Estimated Weight
    original_sheet_weight_manual: Decimal | None
    material_rate: Decimal | None  # Material Purchase Price Per Kg
    material_cost: Decimal | None  # Original Sheet Cost
    other_charges: Decimal
    subtotal: Decimal | None  # Break-even Cost Per Kg
    selling_price_per_kg: Decimal | None
    profit_margin: Decimal | None
    profit_amount: Decimal | None
    quantity: int | None
    actual_amount_charged: Decimal | None
    amount_difference: Decimal | None
    remarks: str | None
    design_file_url: str | None
    image_url: str | None

    # shared
    laser_charge_total: Decimal
    final_total: Decimal  # Final Quotation Amount, 0 until priced
    pdf_url: str | None
    created_at: datetime


class QuotationSearchParams(BaseModel):
    customer_name: str | None = None
    customer_phone: str | None = None
    quotation_number: str | None = None
    material_name: str | None = None
    date_from: date | None = None
    date_to: date | None = None
