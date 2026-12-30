"""D04 observation evidence and explicit bill quality.

Revision ID: d040001
Revises: d030001
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = "d040001"
down_revision = "d030001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "ride_order",
        sa.Column("billing_status", sa.VARCHAR(24), nullable=False, server_default="NOT_READY"),
    )
    op.add_column("ride_order", sa.Column("billing_review_reason", sa.VARCHAR(500), nullable=True))
    op.add_column("ride_order", sa.Column("service_eta_json", sa.JSON, nullable=True))
    op.add_column(
        "trip_sample", sa.Column("coord_system", sa.VARCHAR(16), nullable=False, server_default="GCJ02")
    )
    op.add_column(
        "trip_sample",
        sa.Column(
            "received_at", sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"), nullable=True
        ),
    )
    op.add_column("trip_sample", sa.Column("input_digest", sa.CHAR(64), nullable=True))
    # Legacy evidence without receipt metadata must be reviewed; never invent it.
    op.execute(
        "UPDATE ride_order SET billing_status = 'REVIEW_REQUIRED', "
        "billing_review_reason = 'LEGACY_OBSERVATIONS' WHERE status = 'IN_TRIP'"
    )
    op.execute(
        "UPDATE ride_order SET billing_status = 'FROZEN' "
        "WHERE actual_fare IS NOT NULL AND status IN ('WAIT_PAYMENT','COMPLETED')"
    )


def downgrade():
    for field in ("input_digest", "received_at", "coord_system"):
        op.drop_column("trip_sample", field)
    for field in ("service_eta_json", "billing_review_reason", "billing_status"):
        op.drop_column("ride_order", field)
