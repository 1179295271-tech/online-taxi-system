"""Allow order-scoped driver simulations without a passenger scenario."""

import sqlalchemy as sa
from alembic import op

revision = "demo0002"
down_revision = "demo0001"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("demo_journey") as batch:
        batch.alter_column("scenario_id", existing_type=sa.String(32), nullable=True)


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT count(*) FROM demo_journey WHERE scenario_id IS NULL")):
        raise RuntimeError("请先归档订单级模拟记录，再回退至仅支持场景的版本")
    with op.batch_alter_table("demo_journey") as batch:
        batch.alter_column("scenario_id", existing_type=sa.String(32), nullable=False)
