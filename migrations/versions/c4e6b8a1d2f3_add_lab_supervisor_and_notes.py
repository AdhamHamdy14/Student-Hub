"""add lab supervisor and notes

Revision ID: c4e6b8a1d2f3
Revises: 9f41c7b2e6ad
Create Date: 2026-12-12 00:46:32

"""
from alembic import op
import sqlalchemy as sa


revision = "c4e6b8a1d2f3"
down_revision = "9f41c7b2e6ad"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("lab", schema=None) as batch_op:
        batch_op.add_column(sa.Column("supervisor", sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column("notes", sa.Text(), nullable=True))


def downgrade():
    with op.batch_alter_table("lab", schema=None) as batch_op:
        batch_op.drop_column("notes")
        batch_op.drop_column("supervisor")
