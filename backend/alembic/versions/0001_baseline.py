"""Establish the migration history before adding application tables."""

revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Advance to the baseline revision."""


def downgrade() -> None:
    """Revert the baseline revision."""
