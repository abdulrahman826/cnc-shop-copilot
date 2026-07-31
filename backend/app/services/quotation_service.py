"""Quotation service: flat-formula (`pricing_model == "flat_v2"`) orchestration.

Every calculation here is plain deterministic Python -- see
app/services/quotation_calculations.py. No AI is involved anywhere in this
file. The older geometry-based creation path (`pricing_model ==
"legacy_v1"`) has been retired along with the AI Agent that used to
collect its input conversationally; `get_by_number`/`search` still read
those 3 pre-existing rows correctly, but nothing creates new ones anymore.

`create_quotation_v2` creates a quotation **unpriced**: the weight/cost
breakdown is fully computed, but `selling_price_per_kg` stays `None` and
`final_total` stays at its `0` sentinel until a follow-up `PRICE` command
calls `set_selling_price` -- see app/db/models/quotation.py's docstring.
No PDF is generated until that point either, since there's nothing final
to show beforehand.
"""

import logging
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundException, ValidationException
from app.db.models.quotation import Quotation
from app.db.models.user import User
from app.repositories.material_repository import MaterialRepository
from app.repositories.quotation_repository import QuotationRepository
from app.schemas.quotation import (
    QuotationChargedUpdate,
    QuotationCreateFlat,
    QuotationEstimateRequest,
    QuotationEstimateResponse,
    QuotationFileAttach,
    QuotationSearchParams,
    QuotationSetPrice,
    QuotationUpdate,
)
from app.services.excel_export_service import ExcelExportService
from app.services.pdf_service import PdfService
from app.services.quotation_calculations import (
    calculate_area_m2,
    calculate_breakeven_cost_per_kg,
    calculate_final_estimated_weight,
    calculate_final_quotation_amount,
    calculate_original_sheet_cost,
    calculate_profit_amount,
    calculate_volume_m3,
    calculate_waste_weight,
    calculate_weight_before_waste,
    convert_length_to_meters,
)

logger = logging.getLogger(__name__)

_UNPRICED_TOTAL = Decimal("0.00")
_MONEY_QUANTIZE = Decimal("0.01")


def _apply_breakeven_buffer(subtotal: Decimal, buffer_amount: Decimal | None) -> Decimal:
    """Adds a flat per-kg amount to the break-even cost per kg -- applied after
    calculate_breakeven_cost_per_kg() returns, never inside it. Never touches
    material_cost (the true Original Sheet Cost) or profit calculations."""
    if buffer_amount is None:
        return subtotal
    return (subtotal + buffer_amount).quantize(_MONEY_QUANTIZE, rounding=ROUND_HALF_UP)


class QuotationService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.quotations = QuotationRepository(db)
        self.materials = MaterialRepository(db)
        self.excel = ExcelExportService()
        self.pdf = PdfService()

    def _generate_v2_quotation_number(self) -> str:
        sequence = self.quotations.max_v2_sequence() + 1
        return f"Q{sequence:04d}"

    def _sync_excel_and_pdf(
        self, quotation: Quotation, *, log_level: int = logging.WARNING, skip_pdf: bool = False
    ) -> None:
        """Best-effort: a Supabase Storage outage must never block the caller."""
        self.excel.append_or_update_quotation_row(quotation)
        if not skip_pdf:
            try:
                self.pdf.generate(quotation)
            except Exception:
                logger.log(
                    log_level,
                    "Failed to (re)generate PDF for quotation %s",
                    quotation.quotation_number,
                    exc_info=True,
                )
        self.db.commit()

    def _compute_weight_and_cost(self, quotation: Quotation, material) -> None:
        """Populates every field derivable before a selling price is known."""
        length_m = convert_length_to_meters(quotation.length_value, quotation.length_unit)
        width_m = convert_length_to_meters(quotation.width_value, quotation.width_unit)
        area_m2 = calculate_area_m2(length_m, width_m)
        volume_m3 = calculate_volume_m3(area_m2, quotation.thickness)
        weight_before_waste = calculate_weight_before_waste(volume_m3, material.density)
        waste_weight = calculate_waste_weight(weight_before_waste, quotation.waste_percent)
        final_estimated_weight = calculate_final_estimated_weight(
            weight_before_waste, waste_weight
        )
        original_sheet_cost = calculate_original_sheet_cost(
            weight_before_waste, material.purchase_rate
        )
        breakeven_cost_per_kg = calculate_breakeven_cost_per_kg(
            original_sheet_cost, final_estimated_weight
        )

        quotation.area_m2 = area_m2
        quotation.volume_m3 = volume_m3
        quotation.net_weight = weight_before_waste
        quotation.waste_weight = waste_weight
        quotation.effective_weight = final_estimated_weight
        quotation.material_rate = material.purchase_rate
        quotation.material_cost = original_sheet_cost
        quotation.subtotal = breakeven_cost_per_kg

    def estimate(self, payload: QuotationEstimateRequest) -> QuotationEstimateResponse:
        """Same formula as quotation creation, zero persistence: no DB row,
        no Excel sync, no PDF, no quotation number consumed."""
        material = self.materials.get_by_name_ci(payload.material_name)
        if material is None:
            raise NotFoundException(f"Material '{payload.material_name}' not found")

        length_m = convert_length_to_meters(payload.length_value, payload.length_unit)
        width_m = convert_length_to_meters(payload.width_value, payload.width_unit)
        area_m2 = calculate_area_m2(length_m, width_m)
        volume_m3 = calculate_volume_m3(area_m2, payload.thickness)
        weight_before_waste = calculate_weight_before_waste(volume_m3, material.density)
        waste_weight = calculate_waste_weight(weight_before_waste, payload.waste_percent)
        final_estimated_weight = calculate_final_estimated_weight(
            weight_before_waste, waste_weight
        )
        original_sheet_cost = calculate_original_sheet_cost(
            weight_before_waste, material.purchase_rate
        )
        breakeven_cost_per_kg = calculate_breakeven_cost_per_kg(
            original_sheet_cost, final_estimated_weight
        )
        breakeven_cost_per_kg = _apply_breakeven_buffer(
            breakeven_cost_per_kg, payload.breakeven_buffer_amount
        )

        return QuotationEstimateResponse(
            material_name=material.name,
            area_m2=area_m2,
            volume_m3=volume_m3,
            net_weight=weight_before_waste,
            waste_percent=payload.waste_percent,
            waste_weight=waste_weight,
            effective_weight=final_estimated_weight,
            material_rate=material.purchase_rate,
            material_cost=original_sheet_cost,
            breakeven_cost_per_kg=breakeven_cost_per_kg,
        )

    def create_quotation_v2(self, payload: QuotationCreateFlat, actor: User) -> Quotation:
        material = self.materials.get_by_name_ci(payload.material_name)
        if material is None:
            raise NotFoundException(f"Material '{payload.material_name}' not found")

        quotation = Quotation(
            quotation_number=self._generate_v2_quotation_number(),
            pricing_model="flat_v2",
            customer_name=payload.customer_name,
            customer_phone=payload.customer_phone,
            employee=actor,
            material_id=material.id,
            material=material,
            length_value=payload.length_value,
            length_unit=payload.length_unit,
            width_value=payload.width_value,
            width_unit=payload.width_unit,
            thickness=payload.thickness,
            waste_percent=payload.waste_percent,
            original_sheet_weight_manual=payload.original_sheet_weight_manual,
            quantity=payload.quantity,
            remarks=payload.remarks,
            final_total=_UNPRICED_TOTAL,
        )
        self._compute_weight_and_cost(quotation, material)
        quotation.subtotal = _apply_breakeven_buffer(
            quotation.subtotal, payload.breakeven_buffer_amount
        )

        self.quotations.create(quotation)
        self.db.commit()
        self.db.refresh(quotation)

        self._sync_excel_and_pdf(quotation, skip_pdf=True)
        return quotation

    def set_selling_price(
        self, quotation_number: str, payload: QuotationSetPrice, actor: User
    ) -> Quotation:
        quotation = self.get_by_number(quotation_number)
        if quotation.pricing_model != "flat_v2":
            raise ValidationException(
                f"Quotation '{quotation_number}' is an old-format quotation and can't be priced."
            )

        quotation.selling_price_per_kg = payload.selling_price_per_kg
        quotation.final_total = calculate_final_quotation_amount(
            payload.selling_price_per_kg, quotation.effective_weight, quotation.quantity
        )
        quotation.profit_amount = calculate_profit_amount(
            quotation.final_total, quotation.material_cost, quotation.quantity
        )

        self.db.commit()
        self.db.refresh(quotation)

        self._sync_excel_and_pdf(quotation)
        return quotation

    def record_actual_amount(
        self, quotation_number: str, payload: QuotationChargedUpdate
    ) -> Quotation:
        quotation = self.get_by_number(quotation_number)
        if quotation.pricing_model != "flat_v2":
            raise ValidationException(
                f"Quotation '{quotation_number}' is an old-format quotation and can't be charged."
            )
        if quotation.final_total <= 0:
            raise ValidationException(
                f"Quotation '{quotation_number}' hasn't been priced yet -- send "
                f"PRICE {quotation_number} <selling price per kg> first."
            )

        actual = (
            payload.actual_amount_charged
            if payload.actual_amount_charged is not None
            else quotation.final_total
        )
        quotation.actual_amount_charged = actual
        quotation.amount_difference = actual - quotation.final_total

        self.db.commit()
        self.db.refresh(quotation)

        self._sync_excel_and_pdf(quotation, skip_pdf=True)
        return quotation

    def attach_files(self, quotation_number: str, payload: QuotationFileAttach) -> Quotation:
        """Save file URL(s) resolved by n8n after an ATTACH command. Only fields
        explicitly provided are touched -- never clears the sibling file field."""
        quotation = self.get_by_number(quotation_number)
        if payload.design_file_url is not None:
            quotation.design_file_url = payload.design_file_url
        if payload.image_url is not None:
            quotation.image_url = payload.image_url
        self.db.commit()
        self.db.refresh(quotation)
        return quotation

    def update_quotation(
        self, quotation_number: str, payload: QuotationUpdate, actor: User
    ) -> Quotation:
        quotation = self.get_by_number(quotation_number)
        if quotation.pricing_model != "flat_v2":
            raise ValidationException(
                f"Quotation '{quotation_number}' is an old-format quotation and can't be edited."
            )

        if payload.customer_name is not None:
            quotation.customer_name = payload.customer_name
        if payload.customer_phone is not None:
            quotation.customer_phone = payload.customer_phone
        if payload.remarks is not None:
            quotation.remarks = payload.remarks
        if payload.quantity is not None:
            quotation.quantity = payload.quantity
        if payload.length_value is not None:
            quotation.length_value = payload.length_value
        if payload.length_unit is not None:
            quotation.length_unit = payload.length_unit
        if payload.width_value is not None:
            quotation.width_value = payload.width_value
        if payload.width_unit is not None:
            quotation.width_unit = payload.width_unit
        if payload.thickness is not None:
            quotation.thickness = payload.thickness
        if payload.waste_percent is not None:
            quotation.waste_percent = payload.waste_percent
        if payload.original_sheet_weight_manual is not None:
            quotation.original_sheet_weight_manual = payload.original_sheet_weight_manual

        if payload.material_name is not None:
            material = self.materials.get_by_name_ci(payload.material_name)
            if material is None:
                raise NotFoundException(f"Material '{payload.material_name}' not found")
            quotation.material_id = material.id
            quotation.material = material
        else:
            material = quotation.material

        self._compute_weight_and_cost(quotation, material)
        quotation.subtotal = _apply_breakeven_buffer(
            quotation.subtotal, payload.breakeven_buffer_amount
        )

        # The selling price itself never resets on a dimension/material edit,
        # but the amount it produces must stay consistent with the freshly
        # recomputed weight/cost -- an unpriced quotation simply stays unpriced.
        if quotation.selling_price_per_kg is not None:
            quotation.final_total = calculate_final_quotation_amount(
                quotation.selling_price_per_kg, quotation.effective_weight, quotation.quantity
            )
            quotation.profit_amount = calculate_profit_amount(
                quotation.final_total, quotation.material_cost, quotation.quantity
            )

        self.db.commit()
        self.db.refresh(quotation)

        # An edit changing the numbers but leaving a stale PDF at the same URL
        # would be misleading, so a regeneration failure here is logged loudly
        # (still non-blocking) rather than at the quieter create/duplicate level.
        # Still unpriced quotations have no PDF to regenerate yet.
        self._sync_excel_and_pdf(
            quotation, log_level=logging.ERROR, skip_pdf=quotation.selling_price_per_kg is None
        )
        return quotation

    def duplicate_quotation(self, quotation_number: str, actor: User) -> Quotation:
        source = self.get_by_number(quotation_number)
        if source.pricing_model != "flat_v2":
            raise ValidationException(
                f"Quotation '{quotation_number}' is an old-format quotation "
                "and can't be duplicated."
            )

        duplicate = Quotation(
            quotation_number=self._generate_v2_quotation_number(),
            pricing_model="flat_v2",
            customer_name=source.customer_name,
            customer_phone=source.customer_phone,
            employee=actor,
            material_id=source.material_id,
            length_value=source.length_value,
            length_unit=source.length_unit,
            width_value=source.width_value,
            width_unit=source.width_unit,
            thickness=source.thickness,
            area_m2=source.area_m2,
            volume_m3=source.volume_m3,
            net_weight=source.net_weight,
            waste_percent=source.waste_percent,
            waste_weight=source.waste_weight,
            effective_weight=source.effective_weight,
            original_sheet_weight_manual=source.original_sheet_weight_manual,
            material_rate=source.material_rate,
            material_cost=source.material_cost,
            subtotal=source.subtotal,
            selling_price_per_kg=source.selling_price_per_kg,
            profit_margin=source.profit_margin,
            profit_amount=source.profit_amount,
            quantity=source.quantity,
            remarks=source.remarks,
            final_total=source.final_total,
            # design_file_url/image_url/pdf_url intentionally left unset --
            # a duplicate is a fresh job, never delete-uploaded-files applies
            # here since there's nothing to reuse (never delete uploaded
            # files automatically, but never fabricate ownership of them
            # either).
        )
        self.quotations.create(duplicate)
        self.db.commit()
        self.db.refresh(duplicate)

        self._sync_excel_and_pdf(duplicate, skip_pdf=duplicate.selling_price_per_kg is None)
        return duplicate

    def get_by_number(self, quotation_number: str) -> Quotation:
        quotation = self.quotations.get_by_quotation_number(quotation_number)
        if quotation is None:
            raise NotFoundException(f"Quotation '{quotation_number}' not found")
        return quotation

    def search(self, params: QuotationSearchParams) -> list[Quotation]:
        return self.quotations.search(
            customer_name=params.customer_name,
            customer_phone=params.customer_phone,
            quotation_number=params.quotation_number,
            material_name=params.material_name,
            date_from=params.date_from,
            date_to=params.date_to,
        )
