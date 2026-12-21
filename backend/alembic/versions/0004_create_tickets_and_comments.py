"""Create support ticket and comment tables.

Revision ID: 0004_create_tickets_and_comments
Revises: 0003_create_assets_and_assignments
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision = "0004_create_tickets_and_comments"
down_revision = "0003_create_assets_and_assignments"
branch_labels = None
depends_on = None

ticket_category = postgresql.ENUM(
    "HARDWARE", "SOFTWARE", "NETWORK", "ACCESS", "OTHER",
    name="ticket_category", create_type=False,
)
ticket_priority = postgresql.ENUM(
    "LOW", "MEDIUM", "HIGH", "CRITICAL",
    name="ticket_priority", create_type=False,
)
ticket_status = postgresql.ENUM(
    "OPEN", "IN_PROGRESS", "RESOLVED", "CLOSED",
    name="ticket_status", create_type=False,
)


def upgrade() -> None:
    """Create native enums, tickets, and ticket comments."""
    ticket_category.create(op.get_bind(), checkfirst=False)
    ticket_priority.create(op.get_bind(), checkfirst=False)
    ticket_status.create(op.get_bind(), checkfirst=False)
    op.create_table(
        "tickets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("category", ticket_category, nullable=False),
        sa.Column("priority", ticket_priority, nullable=False),
        sa.Column("status", ticket_status, server_default="OPEN", nullable=False),
        sa.Column("requester_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("assignee_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("asset_id", sa.Integer(), sa.ForeignKey("assets.id"), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_tickets_requester_id", "tickets", ["requester_id"])
    op.create_index("ix_tickets_assignee_id", "tickets", ["assignee_id"])
    op.create_index("ix_tickets_asset_id", "tickets", ["asset_id"])
    op.create_table(
        "ticket_comments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "ticket_id", sa.Integer(), sa.ForeignKey("tickets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("author_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("is_internal", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_ticket_comments_ticket_id", "ticket_comments", ["ticket_id"])


def downgrade() -> None:
    """Remove comments, tickets, and their enum types."""
    op.drop_table("ticket_comments")
    op.drop_table("tickets")
    ticket_status.drop(op.get_bind(), checkfirst=False)
    ticket_priority.drop(op.get_bind(), checkfirst=False)
    ticket_category.drop(op.get_bind(), checkfirst=False)
