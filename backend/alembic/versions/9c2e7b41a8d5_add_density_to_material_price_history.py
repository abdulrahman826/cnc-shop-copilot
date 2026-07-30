"""add density to material_price_history

Material density becomes an editable field alongside purchase_rate/
selling_rate/profit_margin -- the same PATCH .../rates endpoint and
WhatsApp UPDATE RATE command now accept an optional Density value.
MaterialPriceHistory's snapshot-on-every-change pattern needs a matching
column so density edits are captured in the same audit trail as rate/
margin edits. Nullable and additive: existing history rows predate
density being editable and simply have no value for it.

Revision ID: 9c2e7b41a8d5
Revises: 7a4d9e2f6c31
Create Date: 2026-07-30 00:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "9c2e7b41a8d5"
down_revision: Union[str, None] = "7a4d9e2f6c31"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "material_price_history", sa.Column("density", sa.Numeric(8, 4), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("material_price_history", "density")
