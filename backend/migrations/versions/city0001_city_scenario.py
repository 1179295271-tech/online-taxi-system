"""Owned city simulation and fleet controls, separate from algorithm evaluation runs."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = "city0001"
down_revision = "d100002"
branch_labels = None
depends_on = None


def upgrade():
    key = mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite")
    op.create_table(
        "city_scenario",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("owner_id", key, sa.ForeignKey("user_account.id"), nullable=False),
        sa.Column("network_id", key, sa.ForeignKey("road_network.id"), nullable=False),
        sa.Column("config_json", sa.JSON, nullable=False),
        sa.Column("fleet_json", sa.JSON, nullable=False),
        sa.Column("trace_json", sa.JSON, nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_city_scenario_owner_id", "city_scenario", ["owner_id"])


def downgrade():
    op.drop_table("city_scenario")
