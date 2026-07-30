"""Deterministic flat-pricing calculations (pricing_model == "flat_v2").

No AI, no geometry, no vision estimation -- every input here is typed
directly by the employee over WhatsApp. This is the entire pricing
formula for the redesigned quotation flow:

    Effective Weight = Net Weight x (1 + Waste% / 100)
    Material Cost     = Effective Weight x Material Rate
    Subtotal          = Material Cost + Laser Charges + Other Charges
    Profit            = Subtotal x (Profit Margin / 100)
    Final Total       = Subtotal + Profit

See app/services/weight_estimation.py and laser_charge_calculators.py for
the older geometry-based (pricing_model == "legacy_v1") calculations,
which these do not replace -- they remain in use for the 3 pre-existing
production rows.
"""

from decimal import ROUND_HALF_UP, Decimal

_WEIGHT_QUANTIZE = Decimal("0.001")  # matches Quotation.effective_weight's Numeric(10, 3)
_MONEY_QUANTIZE = Decimal("0.01")
_PERCENT_DIVISOR = Decimal("100")


def calculate_effective_weight(net_weight: Decimal, waste_percent: Decimal) -> Decimal:
    effective = net_weight * (Decimal("1") + waste_percent / _PERCENT_DIVISOR)
    return effective.quantize(_WEIGHT_QUANTIZE, rounding=ROUND_HALF_UP)


def calculate_material_cost(effective_weight: Decimal, material_rate: Decimal) -> Decimal:
    cost = effective_weight * material_rate
    return cost.quantize(_MONEY_QUANTIZE, rounding=ROUND_HALF_UP)


def calculate_subtotal(
    material_cost: Decimal, laser_charges: Decimal, other_charges: Decimal
) -> Decimal:
    subtotal = material_cost + laser_charges + other_charges
    return subtotal.quantize(_MONEY_QUANTIZE, rounding=ROUND_HALF_UP)


def calculate_profit(subtotal: Decimal, profit_margin: Decimal) -> Decimal:
    profit = subtotal * (profit_margin / _PERCENT_DIVISOR)
    return profit.quantize(_MONEY_QUANTIZE, rounding=ROUND_HALF_UP)


def calculate_final_total(subtotal: Decimal, profit: Decimal) -> Decimal:
    total = subtotal + profit
    return total.quantize(_MONEY_QUANTIZE, rounding=ROUND_HALF_UP)
