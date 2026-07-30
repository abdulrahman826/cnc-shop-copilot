"""add flat pricing v2 fields to quotations

Adds the columns needed for the formula-only WhatsApp redesign: a new
`pricing_model` discriminator (`"legacy_v1"` for the 3 existing geometry-
based production rows, `"flat_v2"` for everything created going forward
from a typed Net Weight + Waste% via the new WhatsApp command syntax) plus
the flat quotation fields themselves. All new columns are nullable (or
have a server default) so this is purely additive -- the existing
`legacy_v1` rows are backfilled with the correct `pricing_model` for free
via the server default, and every other new column stays NULL for them.

`laser_charge_method`/`laser_rate_value` are loosened from NOT NULL to
nullable since `flat_v2` rows don't use the method-based laser charge
system at all (see app/db/models/quotation.py docstring).

Revision ID: 2c7bf120c97f
Revises: 1900eb8ee65f
Create Date: 2026-07-30 00:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "2c7bf120c97f"
down_revision: Union[str, None] = "1900eb8ee65f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column("quotations", "laser_charge_method", nullable=True)
    op.alter_column("quotations", "laser_rate_value", nullable=True)

    op.add_column(
        "quotations",
        sa.Column("pricing_model", sa.String(length=20), nullable=False, server_default="legacy_v1"),
    )
    op.add_column("quotations", sa.Column("customer_phone", sa.String(length=20), nullable=True))
    op.add_column("quotations", sa.Column("material_id", sa.Integer(), nullable=True))
    op.add_column("quotations", sa.Column("thickness", sa.Numeric(8, 2), nullable=True))
    op.add_column("quotations", sa.Column("net_weight", sa.Numeric(10, 3), nullable=True))
    op.add_column("quotations", sa.Column("waste_percent", sa.Numeric(6, 2), nullable=True))
    op.add_column("quotations", sa.Column("effective_weight", sa.Numeric(10, 3), nullable=True))
    op.add_column("quotations", sa.Column("material_rate", sa.Numeric(12, 2), nullable=True))
    op.add_column("quotations", sa.Column("material_cost", sa.Numeric(12, 2), nullable=True))
    op.add_column(
        "quotations",
        sa.Column("other_charges", sa.Numeric(12, 2), nullable=False, server_default="0"),
    )
    op.add_column("quotations", sa.Column("subtotal", sa.Numeric(12, 2), nullable=True))
    op.add_column("quotations", sa.Column("profit_margin", sa.Numeric(6, 2), nullable=True))
    op.add_column("quotations", sa.Column("profit_amount", sa.Numeric(12, 2), nullable=True))
    op.add_column("quotations", sa.Column("quantity", sa.Integer(), nullable=True))
    op.add_column("quotations", sa.Column("remarks", sa.Text(), nullable=True))
    op.add_column("quotations", sa.Column("design_file_url", sa.Text(), nullable=True))
    op.add_column("quotations", sa.Column("image_url", sa.Text(), nullable=True))
    op.add_column("quotations", sa.Column("excel_synced_at", sa.DateTime(), nullable=True))

    op.create_foreign_key(
        "fk_quotations_material_id", "quotations", "materials", ["material_id"], ["id"]
    )
    op.create_index("ix_quotations_customer_phone", "quotations", ["customer_phone"])
    op.create_index("ix_quotations_pricing_model", "quotations", ["pricing_model"])


def downgrade() -> None:
    # Note: this will fail (or silently drop data) once any flat_v2 row
    # exists, since restoring NOT NULL on laser_charge_method/laser_rate_value
    # requires every row to have a value -- same caveat as the previous
    # migration's downgrade for the same two columns.
    op.drop_index("ix_quotations_pricing_model", table_name="quotations")
    op.drop_index("ix_quotations_customer_phone", table_name="quotations")
    op.drop_constraint("fk_quotations_material_id", "quotations", type_="foreignkey")

    op.drop_column("quotations", "excel_synced_at")
    op.drop_column("quotations", "image_url")
    op.drop_column("quotations", "design_file_url")
    op.drop_column("quotations", "remarks")
    op.drop_column("quotations", "quantity")
    op.drop_column("quotations", "profit_amount")
    op.drop_column("quotations", "profit_margin")
    op.drop_column("quotations", "subtotal")
    op.drop_column("quotations", "other_charges")
    op.drop_column("quotations", "material_cost")
    op.drop_column("quotations", "material_rate")
    op.drop_column("quotations", "effective_weight")
    op.drop_column("quotations", "waste_percent")
    op.drop_column("quotations", "net_weight")
    op.drop_column("quotations", "thickness")
    op.drop_column("quotations", "material_id")
    op.drop_column("quotations", "customer_phone")
    op.drop_column("quotations", "pricing_model")

    op.alter_column("quotations", "laser_rate_value", nullable=False)
    op.alter_column("quotations", "laser_charge_method", nullable=False)
