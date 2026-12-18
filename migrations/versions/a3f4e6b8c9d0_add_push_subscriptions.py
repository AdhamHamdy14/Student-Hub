"""add push subscriptions

Revision ID: a3f4e6b8c9d0
revises: c4e6b8a1d2f3
Create Date: 2026-12-18 02:47:16.408000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = "a3f4e6b8c9d0"
down_revision = "c4e6b8a1d2f3"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "push_subscription",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("profile_id", sa.BigInteger(), nullable=False),
        sa.Column("endpoint", sa.Text(), nullable=False),
        sa.Column("p256dh", sa.String(length=255), nullable=False),
        sa.Column("auth", sa.String(length=255), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["profile_id"],
            ["profile.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "profile_id",
            "endpoint",
            name="push_subscription_profile_endpoint_unique",
        ),
    )
    op.create_index(
        "push_subscription_profile_id_idx",
        "push_subscription",
        ["profile_id"],
    )


def downgrade():
    op.drop_index(
        "push_subscription_profile_id_idx",
        table_name="push_subscription",
    )
    op.drop_table("push_subscription")
