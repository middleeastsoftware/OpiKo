"""add credentials table

Revision ID: a2b3c4d5e6f7
Revises: 1fa9afa569e3
Create Date: 2026-03-15 01:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a2b3c4d5e6f7"
down_revision: Union[str, None] = "1fa9afa569e3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "credentials",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "provider", sa.String(length=50), nullable=False
        ),
        sa.Column(
            "name", sa.String(length=100), nullable=False
        ),
        sa.Column(
            "encrypted_value", sa.Text(), nullable=False
        ),
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "last_accessed_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "provider",
            "name",
            name="uq_credentials_provider_name",
        ),
    )
    op.create_index(
        "ix_credentials_provider",
        "credentials",
        ["provider"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_credentials_provider",
        table_name="credentials",
    )
    op.drop_table("credentials")
