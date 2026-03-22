"""Add GIN index on chunks.content for full-text search.

Revision ID: l3m4n5o6p7q8
Revises: a92e007977e7
Create Date: 2026-03-22

"""

from alembic import op

revision = "l3m4n5o6p7q8"
down_revision = "a92e007977e7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_chunks_content_tsvector "
        "ON chunks USING GIN(to_tsvector('english', content))"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_chunks_content_tsvector")
