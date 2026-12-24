"""Add lost asset status, persistent audit history and token revocation.

Revision ID: 0005_security_audit_history
Revises: 0004_create_tickets_and_comments
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision = "0005_security_audit_history"
down_revision = "0004_create_tickets_and_comments"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Extend the native enum and create indexed audit and revocation tables."""
    op.execute("ALTER TYPE asset_status ADD VALUE 'LOST'")
    op.create_table(
        "ticket_history",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("ticket_id", sa.Integer(), sa.ForeignKey("tickets.id"), nullable=False),
        sa.Column("actor_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("field_changed", sa.String(40), nullable=False),
        sa.Column("old_value", sa.Text(), nullable=True),
        sa.Column("new_value", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    for column in ("ticket_id", "actor_id"):
        op.create_index(f"ix_ticket_history_{column}", "ticket_history", [column])
    op.create_table(
        "activity_logs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("actor_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("action", sa.String(80), nullable=False),
        sa.Column("entity_type", sa.String(40), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=True),
        sa.Column("outcome", sa.String(20), nullable=False),
        sa.Column("details", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    for column in ("actor_id", "action", "entity_type", "entity_id", "outcome", "created_at"):
        op.create_index(f"ix_activity_logs_{column}", "activity_logs", [column])
    op.create_table(
        "revoked_tokens",
        sa.Column("jti", sa.String(36), primary_key=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_revoked_tokens_expires_at", "revoked_tokens", ["expires_at"])


def downgrade() -> None:
    """Drop audit tables and restore the old enum, rejecting remaining LOST assets."""
    op.drop_table("revoked_tokens")
    op.drop_table("activity_logs")
    op.drop_table("ticket_history")
    op.execute("ALTER TABLE assets ALTER COLUMN status DROP DEFAULT")
    op.execute("ALTER TYPE asset_status RENAME TO asset_status_with_lost")
    op.execute("CREATE TYPE asset_status AS ENUM ('AVAILABLE', 'ASSIGNED', 'MAINTENANCE', 'RETIRED')")
    op.execute("ALTER TABLE assets ALTER COLUMN status TYPE asset_status USING status::text::asset_status")
    op.execute("ALTER TABLE assets ALTER COLUMN status SET DEFAULT 'AVAILABLE'::asset_status")
    op.execute("DROP TYPE asset_status_with_lost")
