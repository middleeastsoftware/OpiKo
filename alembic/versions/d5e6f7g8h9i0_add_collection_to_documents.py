"""add collection to documents

Revision ID: d5e6f7g8h9i0
Revises: c4d5e6f7g8h9
Create Date: 2026-03-16 18:30:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d5e6f7g8h9i0"
down_revision: Union[str, None] = "c4d5e6f7g8h9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "documents",
        sa.Column(
            "collection",
            sa.String(100),
            nullable=False,
            server_default="default",
        ),
    )
    op.create_index("ix_documents_collection", "documents", ["collection"])
    op.create_index(
        "ix_documents_collection_status", "documents", ["collection", "status"]
    )
    op.add_column(
        "ingest_jobs",
        sa.Column("collection", sa.String(100), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("ingest_jobs", "collection")
    op.drop_index("ix_documents_collection_status", table_name="documents")
    op.drop_index("ix_documents_collection", table_name="documents")
    op.drop_column("documents", "collection")
