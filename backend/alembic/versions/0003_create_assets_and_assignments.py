"""Create asset inventory and assignment history tables.

Revision ID: 0003_create_assets_and_assignments
Revises: 0002_create_users_table
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision = "0003_create_assets_and_assignments"
down_revision = "0002_create_users_table"
branch_labels = None
depends_on = None

asset_category = postgresql.ENUM(
    "LAPTOP", "MONITOR", "KEYBOARD", "MOUSE", "PRINTER",
    name="asset_category", create_type=False,
)
asset_status = postgresql.ENUM(
    "AVAILABLE", "ASSIGNED", "MAINTENANCE", "RETIRED",
    name="asset_status", create_type=False,
)


def upgrade() -> None:
    """Create native enums, inventory, and assignment history."""
    # This revision ID is 34 characters, exceeding Alembic's default 32.
    op.alter_column(
        "alembic_version", "version_num", existing_type=sa.String(32), type_=sa.String(64)
    )
    asset_category.create(op.get_bind(), checkfirst=False)
    asset_status.create(op.get_bind(), checkfirst=False)
    op.create_table(
        "assets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("asset_tag", sa.String(), nullable=False),
        sa.Column("serial_number", sa.String(), unique=True, nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("category", asset_category, nullable=False),
        sa.Column("status", asset_status, server_default="AVAILABLE", nullable=False),
        sa.Column(
            "specs_json", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_assets_asset_tag", "assets", ["asset_tag"], unique=True)
    op.create_table(
        "asset_assignments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("asset_id", sa.Integer(), sa.ForeignKey("assets.id"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("assigned_by_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column(
            "assigned_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("returned_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
    )
    op.create_index("ix_asset_assignments_asset_id", "asset_assignments", ["asset_id"])
    op.create_index("ix_asset_assignments_user_id", "asset_assignments", ["user_id"])
    op.create_index(
        "uq_asset_assignments_active_asset", "asset_assignments", ["asset_id"],
        unique=True, postgresql_where=sa.text("returned_at IS NULL"),
    )


def downgrade() -> None:
    """Remove assignment history, inventory, and their enum types."""
    op.drop_table("asset_assignments")
    op.drop_table("assets")
    asset_status.drop(op.get_bind(), checkfirst=False)
    asset_category.drop(op.get_bind(), checkfirst=False)
    # Retain the wider version column for future revisions.
