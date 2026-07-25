"""Deterministic weight estimation.

Per the spec: the system never uses AI to do arithmetic. A vision model
(Phase 6) estimates `metal_area_ratio` -- what fraction of the employee-
supplied rectangle (length x width) is actually metal, once holes/cutouts/
empty space are accounted for. Everything downstream of that ratio is plain
Python.

Until Phase 6 exists, callers may omit `metal_area_ratio` and it defaults to
1.0 (the full rectangle is treated as solid metal) -- a conservative
over-estimate, not a guess at real dimensions; length/width/thickness/
quantity always come from the employee, never from the AI.

Units: length/width/thickness in millimetres, density in grams per cubic
centimetre (see app/db/models/material.py for why), result in kilograms.
"""

from decimal import ROUND_HALF_UP, Decimal

_MM3_TO_KG_DIVISOR = Decimal("1000000")  # 1000 (mm^3 -> cm^3) * 1000 (g -> kg)
_WEIGHT_QUANTIZE = Decimal("0.001")  # matches Design.estimated_weight's Numeric(10, 3)


def estimate_weight_kg(
    *,
    length_mm: Decimal,
    width_mm: Decimal,
    thickness_mm: Decimal,
    material_density_g_per_cm3: Decimal,
    metal_area_ratio: Decimal = Decimal("1"),
) -> Decimal:
    """Estimate a single piece's weight in kilograms.

    `metal_area_ratio` must be in (0, 1]; the caller (schema layer) is
    responsible for validating that range.
    """
    area_mm2 = length_mm * width_mm * metal_area_ratio
    volume_mm3 = area_mm2 * thickness_mm
    weight_kg = (volume_mm3 * material_density_g_per_cm3) / _MM3_TO_KG_DIVISOR
    return weight_kg.quantize(_WEIGHT_QUANTIZE, rounding=ROUND_HALF_UP)
