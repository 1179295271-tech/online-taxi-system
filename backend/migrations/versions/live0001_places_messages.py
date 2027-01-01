"""Account-owned places and order-scoped messages."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = "live0001"
down_revision = "city0001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "driver_profile",
        sa.Column("dispatch_preference", sa.String(16), nullable=False, server_default="BOTH"),
    )
    key = mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite")
    op.create_table(
        "saved_place",
        sa.Column("id", key, primary_key=True, autoincrement=True),
        sa.Column(
            "account_id", key, sa.ForeignKey("user_account.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("label", sa.String(32), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("longitude", sa.DECIMAL(11, 7), nullable=False),
        sa.Column("latitude", sa.DECIMAL(10, 7), nullable=False),
        sa.Column("city", sa.String(40), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("uq_saved_place_label", "saved_place", ["account_id", "label"], unique=True)
    op.create_table(
        "order_message",
        sa.Column("id", key, primary_key=True, autoincrement=True),
        sa.Column("order_id", key, sa.ForeignKey("ride_order.id", ondelete="CASCADE"), nullable=False),
        sa.Column(
            "sender_id", key, sa.ForeignKey("user_account.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "request_key",
            sa.String(100).with_variant(mysql.VARCHAR(100, collation="utf8mb4_bin"), "mysql"),
            nullable=False,
        ),
        sa.Column("content", sa.String(500), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index(
        "uq_order_message_request",
        "order_message",
        ["order_id", "sender_id", "request_key"],
        unique=True,
    )
    op.create_index("ix_order_message_page", "order_message", ["order_id", "id"])


def downgrade():
    op.drop_column("driver_profile", "dispatch_preference")
    op.drop_table("order_message")
    op.drop_table("saved_place")
