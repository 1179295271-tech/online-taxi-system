"""D06 unique pending offers and retained response reasons."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = "d060001"
down_revision = "d050002"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("dispatch_offer", sa.Column("response_reason", sa.VARCHAR(200), nullable=True))
    for field, target in (("pending_order_id", "order_id"), ("pending_driver_id", "driver_id")):
        op.add_column(
            "dispatch_offer",
            sa.Column(
                field,
                mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
                sa.Computed(
                    f"CASE WHEN status = 'PENDING' THEN {target} ELSE NULL END", persisted=False
                ),
                nullable=True,
            ),
        )
    op.create_index("uq_offer_pending_order", "dispatch_offer", ["pending_order_id"], unique=True)
    op.create_index("uq_offer_pending_driver", "dispatch_offer", ["pending_driver_id"], unique=True)


def downgrade():
    op.drop_index("uq_offer_pending_driver", table_name="dispatch_offer")
    op.drop_index("uq_offer_pending_order", table_name="dispatch_offer")
    for field in ("pending_driver_id", "pending_order_id", "response_reason"):
        op.drop_column("dispatch_offer", field)
