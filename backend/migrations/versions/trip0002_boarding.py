"""Pickup instructions and private boarding confirmation for active rides."""

import secrets

import sqlalchemy as sa
from alembic import op

revision = "trip0002"
down_revision = "trip0001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("ride_order", sa.Column("pickup_note", sa.String(120), nullable=True))
    op.add_column("ride_order", sa.Column("boarding_code", sa.String(4), nullable=True))
    table = sa.table("ride_order", sa.column("id"), sa.column("status"), sa.column("boarding_code"))
    conn = op.get_bind()
    for identity in conn.scalars(sa.select(table.c.id).where(table.c.status == "ARRIVED")).all():
        conn.execute(
            table.update()
            .where(table.c.id == identity)
            .values(boarding_code=f"{secrets.randbelow(10000):04d}")
        )


def downgrade():
    op.drop_column("ride_order", "boarding_code")
    op.drop_column("ride_order", "pickup_note")
