"""D-036: concepts a compile left with placeholder details are "preparing" until filled.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-23
"""

from __future__ import annotations

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE concepts ADD COLUMN preparing boolean NOT NULL DEFAULT false")


def downgrade() -> None:
    op.execute("ALTER TABLE concepts DROP COLUMN preparing")
