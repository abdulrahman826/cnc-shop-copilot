"""Quotation model.

A Quotation is the header/summary record for one customer request.
`pricing_model` distinguishes the two shapes this table now holds:

- `"legacy_v1"` (the original design): a quotation bundles multiple
  uploaded designs (see `Design`), each priced from geometry (length x
  width x thickness x density), combined into `final_total`. Numbering:
  `Q-{year}-{seq:04d}`.
- `"flat_v2"` (current): one flat quotation per WhatsApp message. The
  employee types physical dimensions (Length/Width/Thickness) plus
  Material/Quantity/Waste%; weight and cost are derived automatically
  from the material's density/purchase rate (see
  `app/services/quotation_calculations.py`). No `Design` children.
  Numbering: `Q{seq:04d}`.

`pricing_model` defaults to `"legacy_v1"` at the database level so the
existing production rows classify correctly with zero explicit backfill.
`laser_charge_method`/`laser_rate_value` are nullable because `flat_v2`
rows don't use the method-based `LaserCuttingRate` system at all --
`laser_charge_total` is simply hardcoded to `0` for those rows (see
`app/services/laser_charge_calculators.py` for how `legacy_v1` rows
compute it instead).

`flat_v2` quotations are created **unpriced**: `NEW QUOTATION` computes
and stores the weight/cost breakdown but leaves `selling_price_per_kg`
`NULL` and `final_total` at its `0` sentinel. A separate WhatsApp
`PRICE <number> <selling_price_per_kg>` command (see
`QuotationService.set_selling_price`) supplies the one number that's
always business judgment, never an auto-computed formula, and that's
also the point the first PDF is generated.

`pdf_url` is populated by `app/services/pdf_service.py` once generated;
`design_file_url`/`image_url` are populated by a later `ATTACH` WhatsApp
command (see `QuotationService.attach_files`), never at creation time --
`flat_v2` quotations are created text-only and get their `quotation_number`
before any file exists to attach. `excel_synced_at` tracks whether this
row has been written into the persistent Excel workbook (see
`app/services/excel_export_service.py`); export failures never block
quotation creation, so a `NULL` here just means "not yet synced," not an
error state.
"""

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Enum, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.models.laser_cutting_rate import LaserChargeMethod
from app.db.models.mixins import TimestampMixin

if TYPE_CHECKING:
    from app.db.models.design import Design
    from app.db.models.material import Material
    from app.db.models.user import User


class Quotation(TimestampMixin, Base):
    __tablename__ = "quotations"

    id: Mapped[int] = mapped_column(primary_key=True)
    quotation_number: Mapped[str] = mapped_column(String(30), unique=True, index=True)
    pricing_model: Mapped[str] = mapped_column(
        String(20), default="legacy_v1", server_default="legacy_v1"
    )
    customer_name: Mapped[str] = mapped_column(String(150), index=True)
    customer_phone: Mapped[str | None] = mapped_column(String(20), index=True, default=None)

    employee_id: Mapped[int] = mapped_column(ForeignKey("users.id"))

    # --- legacy_v1 fields (method-based laser charge, geometry-based Design children) ---
    laser_charge_method: Mapped[LaserChargeMethod | None] = mapped_column(
        Enum(LaserChargeMethod, name="quotation_laser_charge_method", native_enum=False, length=30),
        default=None,
    )
    laser_rate_value: Mapped[float | None] = mapped_column(Numeric(12, 2), default=None)

    # --- flat_v2 fields: dimension-based weight estimation, priced in a second step ---
    material_id: Mapped[int | None] = mapped_column(ForeignKey("materials.id"), default=None)
    length_value: Mapped[float | None] = mapped_column(Numeric(10, 3), default=None)
    length_unit: Mapped[str | None] = mapped_column(String(10), default=None)  # "feet" | "inches"
    width_value: Mapped[float | None] = mapped_column(Numeric(10, 3), default=None)
    width_unit: Mapped[str | None] = mapped_column(String(10), default=None)  # "feet" | "inches"
    thickness: Mapped[float | None] = mapped_column(Numeric(8, 2), default=None)  # millimetres
    area_m2: Mapped[float | None] = mapped_column(Numeric(14, 6), default=None)
    volume_m3: Mapped[float | None] = mapped_column(Numeric(16, 9), default=None)
    # Estimated Weight Before Waste, kg
    net_weight: Mapped[float | None] = mapped_column(Numeric(10, 3), default=None)
    waste_percent: Mapped[float | None] = mapped_column(Numeric(6, 2), default=None)
    waste_weight: Mapped[float | None] = mapped_column(Numeric(10, 3), default=None)  # kg
    # Final Estimated Weight, kg
    effective_weight: Mapped[float | None] = mapped_column(Numeric(10, 3), default=None)
    # Reference only, never used in any calculation.
    original_sheet_weight_manual: Mapped[float | None] = mapped_column(
        Numeric(10, 3), default=None
    )
    # Material Purchase Price Per Kg (snapshot from Material.purchase_rate)
    material_rate: Mapped[float | None] = mapped_column(Numeric(12, 2), default=None)
    material_cost: Mapped[float | None] = mapped_column(Numeric(12, 2), default=None)  # sheet cost
    other_charges: Mapped[float] = mapped_column(Numeric(12, 2), default=0, server_default="0")
    subtotal: Mapped[float | None] = mapped_column(Numeric(12, 2), default=None)  # break-even/kg
    selling_price_per_kg: Mapped[float | None] = mapped_column(Numeric(12, 2), default=None)
    profit_margin: Mapped[float | None] = mapped_column(Numeric(6, 2), default=None)  # unused
    profit_amount: Mapped[float | None] = mapped_column(Numeric(12, 2), default=None)
    quantity: Mapped[int | None] = mapped_column(Integer, default=None)
    actual_amount_charged: Mapped[float | None] = mapped_column(Numeric(12, 2), default=None)
    amount_difference: Mapped[float | None] = mapped_column(Numeric(12, 2), default=None)
    remarks: Mapped[str | None] = mapped_column(Text, default=None)
    design_file_url: Mapped[str | None] = mapped_column(Text, default=None)
    image_url: Mapped[str | None] = mapped_column(Text, default=None)
    excel_synced_at: Mapped[datetime | None] = mapped_column(default=None)

    # --- shared across both pricing models ---
    laser_charge_total: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    final_total: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    pdf_url: Mapped[str | None] = mapped_column(Text, default=None)

    employee: Mapped["User"] = relationship(back_populates="quotations")
    material: Mapped["Material | None"] = relationship()
    designs: Mapped[list["Design"]] = relationship(
        back_populates="quotation",
        cascade="all, delete-orphan",
        order_by="Design.id",
    )

    @property
    def material_name(self) -> str | None:
        """Convenience read-only accessor for QuotationRead -- not a DB column."""
        return self.material.name if self.material else None

    @property
    def employee_name(self) -> str | None:
        """Convenience read-only accessor for QuotationRead -- not a DB column."""
        return self.employee.name if self.employee else None

    def __repr__(self) -> str:
        return f"Quotation(id={self.id!r}, quotation_number={self.quotation_number!r})"
