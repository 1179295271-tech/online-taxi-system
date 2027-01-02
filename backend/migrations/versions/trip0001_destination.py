"""Persist the effective destination separately from the accepted quotation."""

import sqlalchemy as sa
from alembic import op

revision = "trip0001"
down_revision = "d070002"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("ride_order", sa.Column("destination_change_json", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("ride_order", "destination_change_json")
