"""Add pptx xlsx csv file types to PostgreSQL enum

Revision ID: 0b7287bdecc7
Revises: j1k2l3m4n5o6
Create Date: 2026-03-21 19:17:09.633004

"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '0b7287bdecc7'
down_revision: Union[str, None] = 'j1k2l3m4n5o6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Add new values to the file_type PostgreSQL enum
    op.execute("ALTER TYPE file_type ADD VALUE IF NOT EXISTS 'pptx'")
    op.execute("ALTER TYPE file_type ADD VALUE IF NOT EXISTS 'xlsx'")
    op.execute("ALTER TYPE file_type ADD VALUE IF NOT EXISTS 'csv'")


def downgrade() -> None:
    # PostgreSQL doesn't support removing enum values — no-op
    pass
