"""Add base_url column to credentials table.

Revision ID: h9i0j1k2l3m4
Revises: g8h9i0j1k2l3
Create Date: 2026-03-19

"""

from alembic import op
import sqlalchemy as sa

revision = "h9i0j1k2l3m4"
down_revision = "g8h9i0j1k2l3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "credentials",
        sa.Column("base_url", sa.String(1024), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("credentials", "base_url")
