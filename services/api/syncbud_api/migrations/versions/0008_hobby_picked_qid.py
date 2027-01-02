"""D-128: remember what a learner asked for (the words, and the Wikidata item if one was picked), so a
lookup lost in a reboot can be queued again for the same thing.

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
    op.execute("ALTER TABLE user_hobbies ADD COLUMN picked_qid varchar(16), "
        "ADD COLUMN asked_for varchar(80)")


def downgrade() -> None:
    op.execute("ALTER TABLE user_hobbies DROP COLUMN picked_qid, DROP COLUMN asked_for")
