"""Quotation service: the core "create a quotation" orchestration.

This is the one place weight and cost calculations happen, and they are
plain deterministic Python -- see app/services/weight_estimation.py and
app/services/laser_charge_calculators.py. No AI is involved in arithmetic
anywhere in this file.
"""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundException
from app.db.models.design import Design
from app.db.models.quotation import Quotation
from app.db.models.user import User
from app.repositories.laser_cutting_rate_repository import LaserCuttingRateRepository
from app.repositories.material_repository import MaterialRepository
from app.repositories.quotation_repository import QuotationRepository
from app.schemas.quotation import QuotationCreate, QuotationSearchParams
from app.services.laser_charge_calculators import calculate_laser_charge
from app.services.weight_estimation import estimate_weight_kg

_MONEY_QUANTIZE = Decimal("0.01")


class QuotationService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.quotations = QuotationRepository(db)
        self.materials = MaterialRepository(db)
        self.laser_rates = LaserCuttingRateRepository(db)

    def _generate_quotation_number(self, year: int) -> str:
        sequence = self.quotations.count_for_year(year) + 1
        return f"Q-{year}-{sequence:04d}"

    def create_quotation(self, payload: QuotationCreate, actor: User) -> Quotation:
        laser_rate = self.laser_rates.get_by_method(payload.laser_charge_method)
        if laser_rate is None:
            raise NotFoundException(
                f"No laser cutting rate configured for method "
                f"'{payload.laser_charge_method.value}'. An employee must set one via "
                "PATCH /api/v1/laser-cutting-rates/{method} first."
            )

        year = date.today().year
        quotation = Quotation(
            quotation_number=self._generate_quotation_number(year),
            customer_name=payload.customer_name,
            employee=actor,
            laser_charge_method=payload.laser_charge_method,
            laser_rate_value=laser_rate.rate_value,
        )
        # Add the quotation to the session immediately: each material lookup
        # below can trigger autoflush, and flushing a quotation that's only
        # reachable via User.quotations' backref (not yet added itself)
        # produces a spurious "not in session" warning.
        self.quotations.create(quotation)

        designs: list[Design] = []
        for design_input in payload.designs:
            material = self.materials.get_by_name(design_input.material_name)
            if material is None:
                raise NotFoundException(f"Material '{design_input.material_name}' not found")

            estimated_weight = estimate_weight_kg(
                length_mm=design_input.length,
                width_mm=design_input.width,
                thickness_mm=design_input.thickness,
                material_density_g_per_cm3=material.density,
                metal_area_ratio=design_input.metal_area_ratio,
            )
            material_cost = (estimated_weight * material.selling_rate).quantize(
                _MONEY_QUANTIZE, rounding=ROUND_HALF_UP
            )

            design = Design(
                # material_id (not material=material) deliberately -- assigning the
                # object reference would append this pending Design into the
                # already-persistent Material.designs collection, which SQLAlchemy
                # warns about until this Design is itself added to the session.
                material_id=material.id,
                uploaded_file_url=design_input.uploaded_file_url,
                thickness=design_input.thickness,
                length=design_input.length,
                width=design_input.width,
                quantity=design_input.quantity,
                estimated_weight=estimated_weight,
                material_rate=material.selling_rate,
                material_purchase_rate=material.purchase_rate,
                material_cost=material_cost,
            )
            designs.append(design)
            quotation.designs.append(design)

        laser_charge_total = calculate_laser_charge(
            payload.laser_charge_method, laser_rate.rate_value, designs
        )
        quotation.laser_charge_total = laser_charge_total
        quotation.final_total = (
            sum((d.material_cost for d in designs), Decimal("0")) + laser_charge_total
        )

        self.db.commit()
        self.db.refresh(quotation)
        return quotation

    def get_by_number(self, quotation_number: str) -> Quotation:
        quotation = self.quotations.get_by_quotation_number(quotation_number)
        if quotation is None:
            raise NotFoundException(f"Quotation '{quotation_number}' not found")
        return quotation

    def search(self, params: QuotationSearchParams) -> list[Quotation]:
        return self.quotations.search(
            customer_name=params.customer_name,
            quotation_number=params.quotation_number,
            date_from=params.date_from,
            date_to=params.date_to,
        )
