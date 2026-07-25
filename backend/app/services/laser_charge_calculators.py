"""Laser cutting charge calculators.

The shop charges for laser cutting using one of several methods, chosen per
quotation (not per design) -- see `Quotation.laser_charge_method` and
`app/db/models/laser_cutting_rate.py` for why. This module is a small
strategy registry: each `LaserChargeMethod` maps to one pure function that
aggregates across every design in the quotation into a single charge.

Adding a new method later (e.g. cut-length or machine-time based) means
adding an enum value and a calculator function here -- nothing about the
Quotation/Design schema, routers, or existing calculators needs to change,
as long as the new method's inputs are already on Design (or the Design
model gains one more optional column, which is an additive migration, not
a redesign).
"""

from collections.abc import Callable
from decimal import ROUND_HALF_UP, Decimal
from typing import Protocol

from app.db.models.laser_cutting_rate import LaserChargeMethod

_CHARGE_QUANTIZE = Decimal("0.01")


class ChargeableDesign(Protocol):
    """The minimal shape a calculator needs -- decouples this module from the ORM."""

    estimated_weight: Decimal | None
    quantity: int


LaserChargeCalculator = Callable[[Decimal, list[ChargeableDesign]], Decimal]


def _flat_per_design(rate_value: Decimal, designs: list[ChargeableDesign]) -> Decimal:
    return rate_value * len(designs)


def _flat_per_job(rate_value: Decimal, designs: list[ChargeableDesign]) -> Decimal:
    return rate_value


def _per_kg(rate_value: Decimal, designs: list[ChargeableDesign]) -> Decimal:
    total_weight = sum((d.estimated_weight or Decimal("0")) for d in designs)
    return rate_value * total_weight


def _per_sheet(rate_value: Decimal, designs: list[ChargeableDesign]) -> Decimal:
    total_sheets = sum(d.quantity for d in designs)
    return rate_value * total_sheets


_CALCULATORS: dict[LaserChargeMethod, LaserChargeCalculator] = {
    LaserChargeMethod.FLAT_PER_DESIGN: _flat_per_design,
    LaserChargeMethod.FLAT_PER_JOB: _flat_per_job,
    LaserChargeMethod.PER_KG: _per_kg,
    LaserChargeMethod.PER_SHEET: _per_sheet,
}


def calculate_laser_charge(
    method: LaserChargeMethod, rate_value: Decimal, designs: list[ChargeableDesign]
) -> Decimal:
    """Compute the total laser cutting charge for a whole quotation."""
    try:
        calculator = _CALCULATORS[method]
    except KeyError as exc:
        raise ValueError(f"No calculator registered for laser charge method: {method}") from exc

    return calculator(rate_value, designs).quantize(_CHARGE_QUANTIZE, rounding=ROUND_HALF_UP)
