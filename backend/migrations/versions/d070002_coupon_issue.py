"""Track daily and administrator-issued personal ride coupons."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = "d070002"
down_revision = "demo0002"
branch_labels = None
depends_on = None


def upgrade():
    identifier = mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite")
    op.create_table(
        "coupon_issue",
        sa.Column(
            "promotion_id",
            identifier,
            sa.ForeignKey("promotion.id"),
            primary_key=True,
            autoincrement=False,
        ),
        sa.Column("account_id", identifier, sa.ForeignKey("user_account.id"), nullable=False),
        sa.Column("admin_id", identifier, sa.ForeignKey("user_account.id")),
        sa.Column("issue_key", sa.String(100), nullable=False, unique=True),
    )
    op.create_index("ix_coupon_issue_account_id", "coupon_issue", ["account_id"])


def downgrade():
    # Older versions cannot enforce personal ownership.
    op.execute("UPDATE promotion SET enabled = 0 WHERE id IN (SELECT promotion_id FROM coupon_issue)")
    op.drop_table("coupon_issue")
