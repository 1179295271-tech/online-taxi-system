"""D08 approved refund intents and recovery metadata, preserving historical records."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = "d080001"
down_revision = "d060001"
branch_labels = depends_on = None


def upgrade():
    columns = [
        sa.Column(
            "ticket_id", mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"), nullable=True
        ),
        sa.Column(
            "actor_id", mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"), nullable=True
        ),
        sa.Column("reason", sa.VARCHAR(200), nullable=True),
        sa.Column(
            "updated_at", sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"), nullable=True
        ),
        sa.Column("last_error", sa.VARCHAR(64), nullable=True),
    ]
    with op.batch_alter_table("refund_record") as batch:
        for column in columns:
            batch.add_column(column)
        batch.create_foreign_key("fk_refund_ticket", "service_ticket", ["ticket_id"], ["id"])
        batch.create_foreign_key("fk_refund_actor", "user_account", ["actor_id"], ["id"])
        batch.create_index("uq_refund_ticket", ["ticket_id"], unique=True)


def downgrade():
    with op.batch_alter_table("refund_record") as batch:
        batch.drop_constraint("fk_refund_actor", type_="foreignkey")
        batch.drop_constraint("fk_refund_ticket", type_="foreignkey")
        batch.drop_index("uq_refund_ticket")
        for name in ("last_error", "updated_at", "reason", "actor_id", "ticket_id"):
            batch.drop_column(name)
