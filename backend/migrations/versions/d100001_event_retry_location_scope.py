"""D10 durable retry schedule and order scope for the latest driver location."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = "d100001"
down_revision = "d060001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "outbox_event",
        sa.Column("next_attempt_at", sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql")),
    )
    with op.batch_alter_table("driver_location") as batch:
        batch.add_column(
            sa.Column("order_id", mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"))
        )
        batch.create_foreign_key(
            "fk_location_order", "ride_order", ["order_id"], ["id"], ondelete="SET NULL"
        )


def downgrade():
    with op.batch_alter_table("driver_location") as batch:
        batch.drop_constraint("fk_location_order", type_="foreignkey")
        batch.drop_column("order_id")
    op.drop_column("outbox_event", "next_attempt_at")
