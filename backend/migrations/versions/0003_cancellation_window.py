"""orders.cancellation_deadline / accepted_at (additive; existing rows stay NULL = no new window)

Revision ID: 0003
Revises: 0002
"""
from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("orders") as b:
        b.add_column(sa.Column("cancellation_deadline", sa.DateTime(timezone=True), nullable=True))
        b.add_column(sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("orders") as b:
        b.drop_column("accepted_at")
        b.drop_column("cancellation_deadline")
