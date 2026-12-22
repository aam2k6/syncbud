"""D-032 follow-up: a map with concepts still being prepared is "partial", not "ready".

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-22
"""

from __future__ import annotations

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

OLD = "('queued', 'compiling', 'ready', 'failed', 'refused', 'needs_rephrase')"
NEW = "('queued', 'compiling', 'ready', 'partial', 'failed', 'refused', 'needs_rephrase')"


def upgrade() -> None:
    op.execute("ALTER TABLE aims DROP CONSTRAINT aims_status_check")
    op.execute(f"ALTER TABLE aims ADD CONSTRAINT aims_status_check CHECK (status IN {NEW})")


def downgrade() -> None:
    op.execute("UPDATE aims SET status = 'ready' WHERE status = 'partial'")
    op.execute("ALTER TABLE aims DROP CONSTRAINT aims_status_check")
    op.execute(f"ALTER TABLE aims ADD CONSTRAINT aims_status_check CHECK (status IN {OLD})")
