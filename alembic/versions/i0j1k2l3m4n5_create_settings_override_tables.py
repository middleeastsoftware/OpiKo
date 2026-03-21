"""Create settings_overrides and settings_audit_log tables.

Revision ID: i0j1k2l3m4n5
Revises: h9i0j1k2l3m4
Create Date: 2026-03-20

"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "i0j1k2l3m4n5"
down_revision = "h9i0j1k2l3m4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "settings_overrides",
        sa.Column("key", sa.String(100), primary_key=True),
        sa.Column("value", JSONB, nullable=False),
        sa.Column("category", sa.String(20), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
        ),
        sa.Column("updated_by", sa.String(100), nullable=True),
        sa.CheckConstraint(
            "category IN ('safe', 'careful', 'protected')",
            name="ck_settings_overrides_category",
        ),
    )

    op.create_table(
        "settings_audit_log",
        sa.Column(
            "id",
            sa.Uuid,
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("key", sa.String(100), nullable=False),
        sa.Column("old_value", JSONB, nullable=True),
        sa.Column("new_value", JSONB, nullable=False),
        sa.Column("category", sa.String(20), nullable=False),
        sa.Column("changed_by", sa.String(100), nullable=True),
        sa.Column("reason", sa.Text, nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
        ),
    )
    op.create_index(
        "ix_settings_audit_log_key_created",
        "settings_audit_log",
        ["key", "created_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_settings_audit_log_key_created",
        table_name="settings_audit_log",
    )
    op.drop_table("settings_audit_log")
    op.drop_table("settings_overrides")
