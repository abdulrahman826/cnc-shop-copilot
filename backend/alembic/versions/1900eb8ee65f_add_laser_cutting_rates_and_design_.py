"""add laser cutting rates and design purchase rate

Hand-written for the same reason as the previous revision (no live Postgres
available to autogenerate against safely). The `quotations` table gains its
laser-charge snapshot columns as NOT NULL directly, without a transitional
nullable step, since this schema has not yet been applied to any database
with real rows -- see docs/architecture.md for the "run this against your
actual Supabase database" note before Phase 3 endpoints go live.

Revision ID: 1900eb8ee65f
Revises: 3b1191038466
Create Date: 2026-07-25 12:43:09.259359

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "1900eb8ee65f"
down_revision: Union[str, None] = "3b1191038466"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "laser_cutting_rates",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("charge_method", sa.String(length=30), nullable=False),
        sa.Column("rate_value", sa.Numeric(12, 2), nullable=False),
        sa.Column("updated_by_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            server_default=sa.func.now(),
            onupdate=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_laser_cutting_rates_charge_method",
        "laser_cutting_rates",
        ["charge_method"],
        unique=True,
    )

    op.create_table(
        "laser_cutting_rate_history",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "laser_cutting_rate_id",
            sa.Integer(),
            sa.ForeignKey("laser_cutting_rates.id"),
            nullable=False,
        ),
        sa.Column("rate_value", sa.Numeric(12, 2), nullable=False),
        sa.Column("changed_by_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("changed_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )
    op.create_index(
        "ix_laser_cutting_rate_history_laser_cutting_rate_id",
        "laser_cutting_rate_history",
        ["laser_cutting_rate_id"],
    )
    op.create_index(
        "ix_laser_cutting_rate_history_changed_at",
        "laser_cutting_rate_history",
        ["changed_at"],
    )

    op.add_column(
        "quotations", sa.Column("laser_charge_method", sa.String(length=30), nullable=False)
    )
    op.add_column(
        "quotations", sa.Column("laser_rate_value", sa.Numeric(12, 2), nullable=False)
    )
    op.add_column(
        "quotations",
        sa.Column("laser_charge_total", sa.Numeric(12, 2), nullable=False, server_default="0"),
    )

    op.add_column("designs", sa.Column("material_purchase_rate", sa.Numeric(12, 2), nullable=True))
    op.drop_column("designs", "laser_cutting_charges")
    op.drop_column("designs", "design_total")


def downgrade() -> None:
    op.add_column("designs", sa.Column("design_total", sa.Numeric(12, 2), nullable=True))
    op.add_column(
        "designs", sa.Column("laser_cutting_charges", sa.Numeric(12, 2), nullable=True)
    )
    op.drop_column("designs", "material_purchase_rate")

    op.drop_column("quotations", "laser_charge_total")
    op.drop_column("quotations", "laser_rate_value")
    op.drop_column("quotations", "laser_charge_method")

    op.drop_index(
        "ix_laser_cutting_rate_history_changed_at", table_name="laser_cutting_rate_history"
    )
    op.drop_index(
        "ix_laser_cutting_rate_history_laser_cutting_rate_id",
        table_name="laser_cutting_rate_history",
    )
    op.drop_table("laser_cutting_rate_history")

    op.drop_index("ix_laser_cutting_rates_charge_method", table_name="laser_cutting_rates")
    op.drop_table("laser_cutting_rates")
