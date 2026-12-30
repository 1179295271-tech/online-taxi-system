"""D05 payment reconciliation metadata.

Revision ID: d050001
Revises: d040001
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = "d050001"
down_revision = "d040001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "payment_record",
        sa.Column(
            "updated_at", sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"), nullable=True
        ),
    )
    op.add_column("payment_record", sa.Column("payment_parameters_json", sa.JSON, nullable=True))
    op.add_column("payment_record", sa.Column("last_error", sa.VARCHAR(64), nullable=True))
    op.execute("UPDATE payment_record SET updated_at = COALESCE(confirmed_at, created_at)")


def downgrade():
    for field in ("last_error", "payment_parameters_json", "updated_at"):
        op.drop_column("payment_record", field)
