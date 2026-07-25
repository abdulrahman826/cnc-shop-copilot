"""Unit tests for the deterministic calculation services (no AI, no DB)."""

from dataclasses import dataclass
from decimal import Decimal

import pytest

from app.db.models.laser_cutting_rate import LaserChargeMethod
from app.services.laser_charge_calculators import calculate_laser_charge
from app.services.weight_estimation import estimate_weight_kg


def test_estimate_weight_kg_full_rectangle_mild_steel() -> None:
    # 1000mm x 500mm x 3mm mild steel (density 7.85 g/cm^3), full coverage.
    weight = estimate_weight_kg(
        length_mm=Decimal("1000"),
        width_mm=Decimal("500"),
        thickness_mm=Decimal("3"),
        material_density_g_per_cm3=Decimal("7.85"),
    )
    # volume = 1000*500*3 = 1,500,000 mm^3 = 1500 cm^3; weight = 1500*7.85g = 11775g = 11.775kg
    assert weight == Decimal("11.775")


def test_estimate_weight_kg_scales_with_metal_area_ratio() -> None:
    full = estimate_weight_kg(
        length_mm=Decimal("1000"),
        width_mm=Decimal("500"),
        thickness_mm=Decimal("3"),
        material_density_g_per_cm3=Decimal("7.85"),
        metal_area_ratio=Decimal("1"),
    )
    half = estimate_weight_kg(
        length_mm=Decimal("1000"),
        width_mm=Decimal("500"),
        thickness_mm=Decimal("3"),
        material_density_g_per_cm3=Decimal("7.85"),
        metal_area_ratio=Decimal("0.5"),
    )
    assert half == (full / 2).quantize(Decimal("0.001"))


@dataclass
class _FakeDesign:
    estimated_weight: Decimal | None
    quantity: int


def test_flat_per_design_multiplies_by_design_count() -> None:
    designs = [_FakeDesign(Decimal("1"), 2), _FakeDesign(Decimal("2"), 3)]
    total = calculate_laser_charge(LaserChargeMethod.FLAT_PER_DESIGN, Decimal("100"), designs)
    assert total == Decimal("200.00")  # 100 * 2 designs


def test_flat_per_job_ignores_design_count() -> None:
    designs = [_FakeDesign(Decimal("1"), 2), _FakeDesign(Decimal("2"), 3)]
    total = calculate_laser_charge(LaserChargeMethod.FLAT_PER_JOB, Decimal("500"), designs)
    assert total == Decimal("500.00")


def test_per_kg_sums_weight_across_designs() -> None:
    designs = [_FakeDesign(Decimal("2.5"), 1), _FakeDesign(Decimal("1.5"), 4)]
    total = calculate_laser_charge(LaserChargeMethod.PER_KG, Decimal("20"), designs)
    assert total == Decimal("80.00")  # (2.5 + 1.5) * 20


def test_per_sheet_sums_quantity_across_designs() -> None:
    designs = [_FakeDesign(Decimal("1"), 2), _FakeDesign(Decimal("1"), 3)]
    total = calculate_laser_charge(LaserChargeMethod.PER_SHEET, Decimal("15"), designs)
    assert total == Decimal("75.00")  # (2 + 3) * 15


def test_unknown_charge_method_raises() -> None:
    with pytest.raises(ValueError):
        calculate_laser_charge("not_a_real_method", Decimal("1"), [])  # type: ignore[arg-type]
