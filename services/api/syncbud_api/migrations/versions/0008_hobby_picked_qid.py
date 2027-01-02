"""D-128: remember the Wikidata item a learner picked, so a lookup lost in a reboot can be queued
again for that same item.

Revision ID: 0008
Revises: 0007
Create Date: 2027-01-02
"""

from __future__ import annotations

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE user_hobbies ADD COLUMN picked_qid varchar(16)")


def downgrade() -> None:
    op.execute("ALTER TABLE user_hobbies DROP COLUMN picked_qid")
