"""Persist step-by-step development journey controls."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = "demo0001"
down_revision = "live0001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "demo_journey",
        sa.Column(
            "order_id",
            mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
            sa.ForeignKey("ride_order.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "scenario_id",
            sa.String(32),
            sa.ForeignKey("city_scenario.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("phase", sa.String(16), nullable=False),
        sa.Column("route_json", sa.JSON(), nullable=False),
        sa.Column("travelled_m", sa.DECIMAL(12, 3), nullable=False),
        sa.Column("target_m", sa.DECIMAL(12, 3), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"), nullable=False
        ),
        sa.Column("revision", sa.Integer(), nullable=False),
    )


def downgrade():
    op.drop_table("demo_journey")
