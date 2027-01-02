"""D-130: worked examples (stage TEACH). Concepts already started keep their stage.

Revision ID: 0009
Revises: 0008
Create Date: 2027-01-02
"""

from __future__ import annotations

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

STAGES = "ALTER TABLE concept_state ADD CONSTRAINT concept_state_stage_check CHECK (stage IN ({}))"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE lessons (
            id uuid PRIMARY KEY,
            user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            concept_id uuid NOT NULL REFERENCES concepts(id) ON DELETE CASCADE,
            number integer NOT NULL CHECK (number > 0),
            kind varchar(16) NOT NULL CHECK (kind IN ('math', 'code')),
            payload jsonb NOT NULL,
            results jsonb NOT NULL DEFAULT '[]'::jsonb,
            created_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (user_id, concept_id, number)
        )
    """)
    op.execute("ALTER TABLE concept_state DROP CONSTRAINT concept_state_stage_check")
    op.execute(STAGES.format("'NEW', 'TEACH', 'TRANSFER', 'UNDERSTOOD'"))


def downgrade() -> None:
    op.execute("UPDATE concept_state SET stage = 'TRANSFER' WHERE stage = 'TEACH'")
    op.execute("ALTER TABLE concept_state DROP CONSTRAINT concept_state_stage_check")
    op.execute(STAGES.format("'NEW', 'TRANSFER', 'UNDERSTOOD'"))
    op.execute("DROP TABLE lessons")
