"""D03 unique active passenger/driver occupancy and case-sensitive request keys.

Revision ID: d030001
Revises: dde49d9e1056
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = "d030001"
down_revision = "dde49d9e1056"
branch_labels = None
depends_on = None


def upgrade():
    # Adding virtual generated columns works on SQLite without rebuilding inbound FKs.
    for name, expression, comment in (
        (
            "active_passenger_id",
            (
                "CASE WHEN order_type = 'IMMEDIATE' AND status NOT IN "
                "('COMPLETED','CANCELLED') THEN passenger_id ELSE NULL END"
            ),
            "即时未结束订单的乘客唯一占用",
        ),
        (
            "active_driver_id",
            "CASE WHEN status IN ('ACCEPTED','ARRIVED','IN_TRIP') THEN driver_id ELSE NULL END",
            "已接未结束行程的司机唯一占用",
        ),
    ):
        op.add_column(
            "ride_order",
            sa.Column(
                name,
                mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
                sa.Computed(expression, persisted=False),
                nullable=True,
                comment=comment,
            ),
        )
    op.create_index("uq_order_active_passenger", "ride_order", ["active_passenger_id"], unique=True)
    op.create_index("uq_order_active_driver", "ride_order", ["active_driver_id"], unique=True)
    if op.get_bind().dialect.name == "mysql":
        op.alter_column(
            "request_dedup",
            "request_key",
            existing_type=sa.VARCHAR(100),
            type_=mysql.VARCHAR(100, collation="utf8mb4_bin"),
            existing_nullable=False,
            existing_comment="请求标识",
        )


def downgrade():
    if op.get_bind().dialect.name == "mysql":
        # Refuse lossy rollback if distinct case-sensitive retained keys would collide.
        collision = (
            op.get_bind()
            .execute(
                sa.text(
                    "SELECT 1 FROM request_dedup GROUP BY account_scope, action, "
                    "request_key COLLATE utf8mb4_0900_ai_ci HAVING COUNT(*) > 1 LIMIT 1"
                )
            )
            .first()
        )
        if collision:
            raise RuntimeError("Case-distinct retained request keys prevent a lossless downgrade")
        op.alter_column(
            "request_dedup",
            "request_key",
            existing_type=mysql.VARCHAR(100, collation="utf8mb4_bin"),
            type_=mysql.VARCHAR(100, collation="utf8mb4_0900_ai_ci"),
            existing_nullable=False,
            existing_comment="请求标识",
        )
    op.drop_index("uq_order_active_driver", table_name="ride_order")
    op.drop_index("uq_order_active_passenger", table_name="ride_order")
    op.drop_column("ride_order", "active_driver_id")
    op.drop_column("ride_order", "active_passenger_id")
