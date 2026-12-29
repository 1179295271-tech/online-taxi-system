"""Provision system-managed staff details for existing administrator accounts."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = "b4d1f932ec07"
down_revision = "f3b5801ce9ad"
branch_labels = None
depends_on = None


def upgrade() -> None:
    staff = op.create_table(
        "admin_staff",
        sa.Column(
            "account_id",
            mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
            sa.ForeignKey("user_account.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("employee_no", sa.String(32), unique=True, nullable=False),
        sa.Column("department", sa.String(64), nullable=False),
    )
    db = op.get_bind()
    ids = db.scalars(sa.text("SELECT id FROM user_account WHERE role = 'ADMIN'")).all()
    if ids:
        db.execute(
            staff.insert(),
            [
                {
                    "account_id": account_id,
                    "employee_no": f"ADM-{account_id:06d}",
                    "department": "平台运营部",
                }
                for account_id in ids
            ],
        )


def downgrade() -> None:
    op.drop_table("admin_staff")
