"""Add s3_key column to documents table.

Revision ID: j1k2l3m4n5o6
Revises: i0j1k2l3m4n5
Create Date: 2026-03-20

"""

from alembic import op
import sqlalchemy as sa

revision = "j1k2l3m4n5o6"
down_revision = "i0j1k2l3m4n5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "documents",
        sa.Column("s3_key", sa.String(1024), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("documents", "s3_key")
