"""Deterministic dimension-based weight/cost calculations (pricing_model == "flat_v2").

No AI, no geometry recognition, no vision estimation -- every input here is
typed directly by the employee over WhatsApp. The employee never types a
weight; it's derived from physical dimensions and the material's stored
density/purchase rate:

    length_m / width_m         = length_value / width_value converted to metres
    Calculated Area (m2)       = length_m x width_m
    Calculated Volume (m3)     = Area x (thickness_mm / 1000)
    Weight Before Waste (kg)   = Volume(m3) x Material.density(g/cm3) x 1000
                                 (Material.density is stored in g/cm3, the
                                 unit shop employees recognise -- see
                                 app/db/models/material.py -- and
                                 1 g/cm3 == 1000 kg/m3)
    Waste Weight (kg)          = Weight Before Waste x (Waste% / 100)
    Final Estimated Weight (kg)= Weight Before Waste - Waste Weight   (per sheet)

    Original Sheet Cost        = Weight Before Waste x Material.purchase_rate
    Break-even Cost Per Kg     = Original Sheet Cost / Final Estimated Weight

A quotation is created at this point, unpriced. A separate `PRICE <number>
<selling_price_per_kg>` command supplies the one number that's always a
manual business-judgment entry, never an auto-computed margin:

    Final Quotation Amount = Selling Price Per Kg x Final Estimated Weight x Quantity
    Profit Amount           = Final Quotation Amount - (Original Sheet Cost x Quantity)

See app/services/weight_estimation.py and laser_charge_calculators.py for
the older geometry-based (pricing_model == "legacy_v1") calculations,
which these do not replace -- they remain in use for the 3 pre-existing
production rows.
"""

from decimal import ROUND_HALF_UP, Decimal

_LENGTH_QUANTIZE = Decimal("0.000001")  # metres, generous precision for area/volume math
_AREA_QUANTIZE = Decimal("0.000001")  # matches Quotation.area_m2's Numeric(14, 6)
_VOLUME_QUANTIZE = Decimal("0.000000001")  # matches Quotation.volume_m3's Numeric(16, 9)
_WEIGHT_QUANTIZE = Decimal("0.001")  # matches Quotation.effective_weight's Numeric(10, 3)
_MONEY_QUANTIZE = Decimal("0.01")
_PERCENT_DIVISOR = Decimal("100")

_FEET_TO_METRES = Decimal("0.3048")
_INCHES_TO_METRES = Decimal("0.0254")
_MM_TO_METRES = Decimal("0.001")
_GCM3_TO_KGM3 = Decimal("1000")

_UNIT_TO_METRES = {
    "feet": _FEET_TO_METRES,
    "inches": _INCHES_TO_METRES,
}


def convert_length_to_meters(value: Decimal, unit: str) -> Decimal:
    """Convert a Length/Width typed in feet or inches to metres."""
    try:
        factor = _UNIT_TO_METRES[unit]
    except KeyError as exc:
        raise ValueError(f"Unsupported length unit: {unit!r}") from exc
    return (value * factor).quantize(_LENGTH_QUANTIZE, rounding=ROUND_HALF_UP)


def calculate_area_m2(length_m: Decimal, width_m: Decimal) -> Decimal:
    area = length_m * width_m
    return area.quantize(_AREA_QUANTIZE, rounding=ROUND_HALF_UP)


def calculate_volume_m3(area_m2: Decimal, thickness_mm: Decimal) -> Decimal:
    thickness_m = thickness_mm * _MM_TO_METRES
    volume = area_m2 * thickness_m
    return volume.quantize(_VOLUME_QUANTIZE, rounding=ROUND_HALF_UP)


def calculate_weight_before_waste(volume_m3: Decimal, material_density_g_cm3: Decimal) -> Decimal:
    """`material_density_g_cm3` is Material.density (g/cm3); converted to kg/m3 internally."""
    weight = volume_m3 * material_density_g_cm3 * _GCM3_TO_KGM3
    return weight.quantize(_WEIGHT_QUANTIZE, rounding=ROUND_HALF_UP)


def calculate_waste_weight(weight_before_waste: Decimal, waste_percent: Decimal) -> Decimal:
    waste = weight_before_waste * (waste_percent / _PERCENT_DIVISOR)
    return waste.quantize(_WEIGHT_QUANTIZE, rounding=ROUND_HALF_UP)


def calculate_final_estimated_weight(
    weight_before_waste: Decimal, waste_weight: Decimal
) -> Decimal:
    final_weight = weight_before_waste - waste_weight
    return final_weight.quantize(_WEIGHT_QUANTIZE, rounding=ROUND_HALF_UP)


def calculate_original_sheet_cost(
    weight_before_waste: Decimal, material_purchase_rate: Decimal
) -> Decimal:
    cost = weight_before_waste * material_purchase_rate
    return cost.quantize(_MONEY_QUANTIZE, rounding=ROUND_HALF_UP)


def calculate_breakeven_cost_per_kg(
    original_sheet_cost: Decimal, final_estimated_weight: Decimal
) -> Decimal:
    if final_estimated_weight <= 0:
        raise ValueError("final_estimated_weight must be > 0 to compute a break-even cost per kg")
    breakeven = original_sheet_cost / final_estimated_weight
    return breakeven.quantize(_MONEY_QUANTIZE, rounding=ROUND_HALF_UP)


def calculate_final_quotation_amount(
    selling_price_per_kg: Decimal, final_estimated_weight: Decimal, quantity: int
) -> Decimal:
    amount = selling_price_per_kg * final_estimated_weight * Decimal(quantity)
    return amount.quantize(_MONEY_QUANTIZE, rounding=ROUND_HALF_UP)


def calculate_profit_amount(
    final_quotation_amount: Decimal, original_sheet_cost: Decimal, quantity: int
) -> Decimal:
    profit = final_quotation_amount - (original_sheet_cost * Decimal(quantity))
    return profit.quantize(_MONEY_QUANTIZE, rounding=ROUND_HALF_UP)
