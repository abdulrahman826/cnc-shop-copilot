"""Design schemas."""

from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class DesignCreate(BaseModel):
    """Input for one uploaded design within a quotation.

    Every dimension here must come from the employee -- the system never
    guesses length/width/thickness/quantity from the uploaded file (see
    docs/architecture.md). `metal_area_ratio` is the one field that *can*
    eventually come from AI (Phase 6's vision model estimates it); until
    then it defaults to 1.0, a conservative full-rectangle assumption, not
    a guess at the dimensions themselves.
    """

    material_name: str = Field(min_length=1, max_length=100)
    uploaded_file_url: str = Field(min_length=1)
    thickness: Decimal = Field(gt=0, description="millimetres")
    length: Decimal = Field(gt=0, description="millimetres")
    width: Decimal = Field(gt=0, description="millimetres")
    quantity: int = Field(gt=0)
    metal_area_ratio: Decimal = Field(
        default=Decimal("1"),
        gt=0,
        le=1,
        description=(
            "Fraction of length x width that is actually metal once holes/cutouts are "
            "accounted for. Defaults to 1 (solid rectangle) until Phase 6 supplies a "
            "vision-estimated ratio."
        ),
    )


class DesignRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    material_id: int
    uploaded_file_url: str
    thickness: Decimal
    length: Decimal
    width: Decimal
    quantity: int
    estimated_weight: Decimal | None
    material_rate: Decimal | None
    material_purchase_rate: Decimal | None
    material_cost: Decimal | None
