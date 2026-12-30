"""A06 shared order notification receipts."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = "a060001"
down_revision = "d030001"
branch_labels = None
depends_on = None


def upgrade():
    key = mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite")
    op.create_table(
        "event_delivery",
        sa.Column("id", key, primary_key=True, autoincrement=True),
        sa.Column("order_id", key, sa.ForeignKey("ride_order.id"), nullable=False),
        sa.Column(
            "event_id",
            key,
            sa.ForeignKey("outbox_event.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sqlite_autoincrement=True,
    )
    op.create_index("idx_delivery_order_cursor", "event_delivery", ["order_id", "id"])


def downgrade():
    op.drop_table("event_delivery")
