"""add reservation reminder sent timestamps

Revision ID: b4d5e6f7a8b9
Revises: a3f4e6b8c9d0
Create Date: 2026-12-18 03:24:54.159000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = "b4d5e6f7a8b9"
down_revision = "a3f4e6b8c9d0"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("event_reservation", schema=None) as batch_op:
        batch_op.add_column(sa.Column("reminder_sent_at", sa.DateTime(), nullable=True))

    with op.batch_alter_table("lab_reservation", schema=None) as batch_op:
        batch_op.add_column(sa.Column("reminder_sent_at", sa.DateTime(), nullable=True))


def downgrade():
    with op.batch_alter_table("lab_reservation", schema=None) as batch_op:
        batch_op.drop_column("reminder_sent_at")

    with op.batch_alter_table("event_reservation", schema=None) as batch_op:
        batch_op.drop_column("reminder_sent_at")
