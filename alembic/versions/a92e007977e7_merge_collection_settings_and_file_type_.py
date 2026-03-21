"""merge collection settings and file type migrations

Revision ID: a92e007977e7
Revises: 0b7287bdecc7, k2l3m4n5o6p7
Create Date: 2026-03-21 20:31:17.795106

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a92e007977e7'
down_revision: Union[str, None] = ('0b7287bdecc7', 'k2l3m4n5o6p7')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
