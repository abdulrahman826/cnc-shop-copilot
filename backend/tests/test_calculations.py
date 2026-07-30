"""Unit tests for the deterministic calculation services (no AI, no DB)."""

from dataclasses import dataclass
from decimal import Decimal

import pytest

from app.db.models.laser_cutting_rate import LaserChargeMethod
from app.services.laser_charge_calculators import calculate_laser_charge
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


# --- flat_v2 dimension-based formula (app/services/quotation_calculations.py) ---


def test_convert_length_to_meters_feet() -> None:
    assert convert_length_to_meters(Decimal("5"), "feet") == Decimal("1.524000")


def test_convert_length_to_meters_inches() -> None:
    assert convert_length_to_meters(Decimal("60"), "inches") == Decimal("1.524000")


def test_convert_length_to_meters_rejects_unknown_unit() -> None:
    with pytest.raises(ValueError):
        convert_length_to_meters(Decimal("5"), "yards")


def test_calculate_breakeven_cost_per_kg_rejects_zero_weight() -> None:
    with pytest.raises(ValueError):
        calculate_breakeven_cost_per_kg(Decimal("100"), Decimal("0"))


def test_full_flat_v2_formula_chain_matches_hand_calculation() -> None:
    # 5ft x 4ft x 3mm mild steel (density 7.85 g/cm3, purchase rate 60/kg),
    # 10% waste, quantity 2, priced at 100/kg -- every intermediate value
    # below was hand-derived (see quotation_calculations.py's formula docstring).
    length_m = convert_length_to_meters(Decimal("5"), "feet")
    width_m = convert_length_to_meters(Decimal("4"), "feet")
    area_m2 = calculate_area_m2(length_m, width_m)
    volume_m3 = calculate_volume_m3(area_m2, Decimal("3"))
    weight_before_waste = calculate_weight_before_waste(volume_m3, Decimal("7.85"))
    waste_weight = calculate_waste_weight(weight_before_waste, Decimal("10"))
    final_estimated_weight = calculate_final_estimated_weight(weight_before_waste, waste_weight)
    original_sheet_cost = calculate_original_sheet_cost(weight_before_waste, Decimal("60"))
    breakeven_cost_per_kg = calculate_breakeven_cost_per_kg(
        original_sheet_cost, final_estimated_weight
    )
    final_quotation_amount = calculate_final_quotation_amount(
        Decimal("100"), final_estimated_weight, 2
    )
    profit_amount = calculate_profit_amount(final_quotation_amount, original_sheet_cost, 2)

    assert area_m2 == Decimal("1.858061")
    assert volume_m3 == Decimal("0.005574183")
    assert weight_before_waste == Decimal("43.757")
    assert waste_weight == Decimal("4.376")
    assert final_estimated_weight == Decimal("39.381")
    assert original_sheet_cost == Decimal("2625.42")
    assert breakeven_cost_per_kg == Decimal("66.67")
    assert final_quotation_amount == Decimal("7876.20")
    assert profit_amount == Decimal("2625.36")
