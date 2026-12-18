"""add opt-in lab reminders

Revision ID: f6a7b8c9d0e1
Revises: e5a6b7c8d9e0
Create Date: 2026-12-18 20:57:00.000000

"""
from alembic import op
import sqlalchemy as sa


revision = "f6a7b8c9d0e1"
down_revision = "e5a6b7c8d9e0"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("lab_reservation", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "reminder_enabled",
                sa.Boolean(),
                server_default=sa.text("false"),
                nullable=False,
            )
        )
        batch_op.alter_column(
            "reminder_sent_at",
            existing_type=sa.DateTime(),
            type_=sa.DateTime(timezone=True),
            existing_nullable=True,
            postgresql_using="reminder_sent_at AT TIME ZONE 'UTC'",
        )


def downgrade():
    with op.batch_alter_table("lab_reservation", schema=None) as batch_op:
        batch_op.alter_column(
            "reminder_sent_at",
            existing_type=sa.DateTime(timezone=True),
            type_=sa.DateTime(),
            existing_nullable=True,
            postgresql_using="reminder_sent_at AT TIME ZONE 'UTC'",
        )
        batch_op.drop_column("reminder_enabled")
