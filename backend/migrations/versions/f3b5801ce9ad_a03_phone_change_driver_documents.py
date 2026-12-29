"""Bind phone-change challenges to accounts and retain both driver documents by version."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = "f3b5801ce9ad"
down_revision = "3638bd187a50"
branch_labels = None
depends_on = None


def upgrade() -> None:
    key = mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite")
    with op.batch_alter_table("sms_challenge") as batch:
        batch.add_column(sa.Column("account_id", key, nullable=True))
        batch.create_foreign_key(
            "fk_sms_change_account", "user_account", ["account_id"], ["id"], ondelete="CASCADE"
        )
    with op.batch_alter_table("identity_document") as batch:
        for kind in ("driving", "vehicle"):
            field = kind + "_file_id"
            batch.add_column(sa.Column(field, key, nullable=True))
            batch.create_foreign_key("fk_identity_" + kind, "private_file", [field], ["id"])


def downgrade() -> None:
    with op.batch_alter_table("identity_document") as batch:
        for kind in ("driving", "vehicle"):
            batch.drop_constraint("fk_identity_" + kind, type_="foreignkey")
            batch.drop_column(kind + "_file_id")
    with op.batch_alter_table("sms_challenge") as batch:
        batch.drop_constraint("fk_sms_change_account", type_="foreignkey")
        batch.drop_column("account_id")
