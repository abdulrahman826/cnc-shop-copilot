"""Quotation service: flat-formula (`pricing_model == "flat_v2"`) orchestration.

Every calculation here is plain deterministic Python -- see
app/services/quotation_calculations.py. No AI is involved anywhere in this
file. The older geometry-based creation path (`pricing_model ==
"legacy_v1"`) has been retired along with the AI Agent that used to
collect its input conversationally; `get_by_number`/`search` still read
those 3 pre-existing rows correctly, but nothing creates new ones anymore.
"""

import logging

from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundException, ValidationException
from app.db.models.quotation import Quotation
from app.db.models.user import User
from app.repositories.material_repository import MaterialRepository
from app.repositories.quotation_repository import QuotationRepository
from app.schemas.quotation import (
    QuotationCreateFlat,
    QuotationFileAttach,
    QuotationSearchParams,
    QuotationUpdate,
)
from app.services.excel_export_service import ExcelExportService
from app.services.pdf_service import PdfService
from app.services.quotation_calculations import (
    calculate_effective_weight,
    calculate_final_total,
    calculate_material_cost,
    calculate_profit,
    calculate_subtotal,
)

logger = logging.getLogger(__name__)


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
        self, quotation: Quotation, *, log_level: int = logging.WARNING
    ) -> None:
        """Best-effort: a Supabase Storage outage must never block the caller."""
        self.excel.append_or_update_quotation_row(quotation)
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

    def create_quotation_v2(self, payload: QuotationCreateFlat, actor: User) -> Quotation:
        material = self.materials.get_by_name_ci(payload.material_name)
        if material is None:
            raise NotFoundException(f"Material '{payload.material_name}' not found")

        material_rate = payload.rate if payload.rate is not None else material.selling_rate
        profit_margin = payload.margin if payload.margin is not None else material.profit_margin

        effective_weight = calculate_effective_weight(payload.net_weight, payload.waste_percent)
        material_cost = calculate_material_cost(effective_weight, material_rate)
        subtotal = calculate_subtotal(material_cost, payload.laser_charges, payload.other_charges)
        profit_amount = calculate_profit(subtotal, profit_margin)
        final_total = calculate_final_total(subtotal, profit_amount)

        quotation = Quotation(
            quotation_number=self._generate_v2_quotation_number(),
            pricing_model="flat_v2",
            customer_name=payload.customer_name,
            customer_phone=payload.customer_phone,
            employee=actor,
            material_id=material.id,
            thickness=payload.thickness,
            net_weight=payload.net_weight,
            waste_percent=payload.waste_percent,
            effective_weight=effective_weight,
            material_rate=material_rate,
            material_cost=material_cost,
            laser_charge_total=payload.laser_charges,
            other_charges=payload.other_charges,
            subtotal=subtotal,
            profit_margin=profit_margin,
            profit_amount=profit_amount,
            quantity=payload.quantity,
            remarks=payload.remarks,
            final_total=final_total,
        )
        self.quotations.create(quotation)
        self.db.commit()
        self.db.refresh(quotation)

        self._sync_excel_and_pdf(quotation)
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
        if payload.thickness is not None:
            quotation.thickness = payload.thickness
        if payload.net_weight is not None:
            quotation.net_weight = payload.net_weight
        if payload.waste_percent is not None:
            quotation.waste_percent = payload.waste_percent
        if payload.laser_charges is not None:
            quotation.laser_charge_total = payload.laser_charges
        if payload.other_charges is not None:
            quotation.other_charges = payload.other_charges

        material_changed = False
        if payload.material_name is not None:
            material = self.materials.get_by_name_ci(payload.material_name)
            if material is None:
                raise NotFoundException(f"Material '{payload.material_name}' not found")
            quotation.material_id = material.id
            quotation.material = material
            material_changed = True

        # An explicit override always wins; otherwise only re-resolve from the
        # (possibly just-changed) Material -- an unrelated field edit must not
        # silently reset a rate/margin the employee deliberately overrode earlier.
        if payload.rate is not None:
            quotation.material_rate = payload.rate
        elif material_changed:
            quotation.material_rate = quotation.material.selling_rate

        if payload.margin is not None:
            quotation.profit_margin = payload.margin
        elif material_changed:
            quotation.profit_margin = quotation.material.profit_margin

        quotation.effective_weight = calculate_effective_weight(
            quotation.net_weight, quotation.waste_percent
        )
        quotation.material_cost = calculate_material_cost(
            quotation.effective_weight, quotation.material_rate
        )
        quotation.subtotal = calculate_subtotal(
            quotation.material_cost, quotation.laser_charge_total, quotation.other_charges
        )
        quotation.profit_amount = calculate_profit(quotation.subtotal, quotation.profit_margin)
        quotation.final_total = calculate_final_total(quotation.subtotal, quotation.profit_amount)

        self.db.commit()
        self.db.refresh(quotation)

        # An edit changing the numbers but leaving a stale PDF at the same URL
        # would be misleading, so a regeneration failure here is logged loudly
        # (still non-blocking) rather than at the quieter create/duplicate level.
        self._sync_excel_and_pdf(quotation, log_level=logging.ERROR)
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
            thickness=source.thickness,
            net_weight=source.net_weight,
            waste_percent=source.waste_percent,
            effective_weight=source.effective_weight,
            material_rate=source.material_rate,
            material_cost=source.material_cost,
            laser_charge_total=source.laser_charge_total,
            other_charges=source.other_charges,
            subtotal=source.subtotal,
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

        self._sync_excel_and_pdf(duplicate)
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
