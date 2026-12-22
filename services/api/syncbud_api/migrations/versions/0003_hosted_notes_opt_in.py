"""ADR-008: per-learner opt-in to send uploaded-notes excerpts to a hosted model (off).

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-21
"""

from __future__ import annotations

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE users ADD COLUMN hosted_notes_opt_in boolean NOT NULL DEFAULT false"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE users DROP COLUMN hosted_notes_opt_in")
