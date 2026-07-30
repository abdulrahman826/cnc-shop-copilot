"""add dimension-based weight estimation fields to quotations

Adds the columns needed for automatic dimension-based weight estimation:
employees now type physical dimensions (Length/Width in feet-or-inches,
Thickness in mm) instead of a pre-known Net Weight, and the system derives
Area -> Volume -> Estimated Weight Before Waste -> Waste Weight -> Final
Estimated Weight from the material's density, then Original Sheet Cost ->
Break-even Cost Per Kg from the material's purchase rate (see
app/services/quotation_calculations.py). Quotations are created unpriced;
a separate `PRICE <number> <selling_price_per_kg>` command supplies the
one number that stays a manual business-judgment entry
(`selling_price_per_kg`), which is also when Final Quotation Amount and
Profit Amount get computed. `actual_amount_charged`/`amount_difference`
back the existing `CHARGED` command's estimated-vs-actual tracking.

All new columns are nullable, so this is purely additive -- no changes to
`materials` (its existing `density`/`purchase_rate` columns are exactly
what the new formula reads).

Revision ID: 7a4d9e2f6c31
Revises: 2c7bf120c97f
Create Date: 2026-07-31 00:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "7a4d9e2f6c31"
down_revision: Union[str, None] = "2c7bf120c97f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("quotations", sa.Column("length_value", sa.Numeric(10, 3), nullable=True))
    op.add_column("quotations", sa.Column("length_unit", sa.String(length=10), nullable=True))
    op.add_column("quotations", sa.Column("width_value", sa.Numeric(10, 3), nullable=True))
    op.add_column("quotations", sa.Column("width_unit", sa.String(length=10), nullable=True))
    op.add_column("quotations", sa.Column("area_m2", sa.Numeric(14, 6), nullable=True))
    op.add_column("quotations", sa.Column("volume_m3", sa.Numeric(16, 9), nullable=True))
    op.add_column("quotations", sa.Column("waste_weight", sa.Numeric(10, 3), nullable=True))
    op.add_column(
        "quotations", sa.Column("original_sheet_weight_manual", sa.Numeric(10, 3), nullable=True)
    )
    op.add_column("quotations", sa.Column("selling_price_per_kg", sa.Numeric(12, 2), nullable=True))
    op.add_column("quotations", sa.Column("actual_amount_charged", sa.Numeric(12, 2), nullable=True))
    op.add_column("quotations", sa.Column("amount_difference", sa.Numeric(12, 2), nullable=True))


def downgrade() -> None:
    op.drop_column("quotations", "amount_difference")
    op.drop_column("quotations", "actual_amount_charged")
    op.drop_column("quotations", "selling_price_per_kg")
    op.drop_column("quotations", "original_sheet_weight_manual")
    op.drop_column("quotations", "waste_weight")
    op.drop_column("quotations", "volume_m3")
    op.drop_column("quotations", "area_m2")
    op.drop_column("quotations", "width_unit")
    op.drop_column("quotations", "width_value")
    op.drop_column("quotations", "length_unit")
    op.drop_column("quotations", "length_value")
