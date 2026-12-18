"""Establish the initial migration baseline.

Revision ID: 0001_baseline
Revises:
"""

revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Establish the baseline without creating application tables."""
    pass


def downgrade() -> None:
    """Revert the empty baseline without dropping application tables."""
    pass
