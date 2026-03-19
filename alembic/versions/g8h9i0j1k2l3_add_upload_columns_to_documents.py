"""Add upload tracking columns to documents table.

Revision ID: g8h9i0j1k2l3
Revises: f7g8h9i0j1k2
Create Date: 2026-03-19

"""

from alembic import op
import sqlalchemy as sa

revision = "g8h9i0j1k2l3"
down_revision = "f7g8h9i0j1k2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    source_type_enum = sa.Enum(
        "path", "upload", "url", "s3",
        name="source_type",
    )
    source_type_enum.create(op.get_bind(), checkfirst=True)

    op.add_column(
        "documents",
        sa.Column("source_type", source_type_enum, nullable=True),
    )
    op.add_column(
        "documents",
        sa.Column("original_filename", sa.String(512), nullable=True),
    )
    op.add_column(
        "documents",
        sa.Column("file_size_bytes", sa.BigInteger(), nullable=True),
    )
    op.create_index(
        "ix_documents_source_type", "documents", ["source_type"],
    )


def downgrade() -> None:
    op.drop_index("ix_documents_source_type", table_name="documents")
    op.drop_column("documents", "file_size_bytes")
    op.drop_column("documents", "original_filename")
    op.drop_column("documents", "source_type")

    source_type_enum = sa.Enum(
        "path", "upload", "url", "s3",
        name="source_type",
    )
    source_type_enum.drop(op.get_bind(), checkfirst=True)
