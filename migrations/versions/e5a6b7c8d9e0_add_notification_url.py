"""add notification url

Revision ID: e5a6b7c8d9e0
Revises: b4d5e6f7a8b9
Create Date: 2026-12-18 14:30:00.000000

"""
from alembic import op
import sqlalchemy as sa


revision = "e5a6b7c8d9e0"
down_revision = "b4d5e6f7a8b9"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "notification",
        sa.Column("url", sa.String(length=255), nullable=True),
    )


def downgrade():
    op.drop_column("notification", "url")
