"""ADR-009: aim seeds in the shared aim-graph cache, compiled by a system user.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-21
"""

from __future__ import annotations

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

SYSTEM_USER_ID = "00000000-0000-4000-8000-00000000a1e5"  # syncbud_core.compiler.seeds

UP = [
    "ALTER TABLE users DROP CONSTRAINT users_kind_check",
    "ALTER TABLE users ADD CONSTRAINT users_kind_check CHECK (kind IN ('guest', 'oauth', 'system'))",
    f"INSERT INTO users (id, kind) VALUES ('{SYSTEM_USER_ID}', 'system') ON CONFLICT (id) DO NOTHING",
    "ALTER TABLE aim_graphs ADD COLUMN seed_id varchar(64)",
    "ALTER TABLE aim_graphs ADD COLUMN provenance jsonb",
    "CREATE INDEX aim_graphs_seed_idx ON aim_graphs (seed_id) WHERE seed_id IS NOT NULL",
]
DOWN = [
    "DROP INDEX aim_graphs_seed_idx",
    "DELETE FROM aim_graphs WHERE seed_id IS NOT NULL",
    "ALTER TABLE aim_graphs DROP COLUMN provenance",
    "ALTER TABLE aim_graphs DROP COLUMN seed_id",
    f"DELETE FROM users WHERE id = '{SYSTEM_USER_ID}'",
    "ALTER TABLE users DROP CONSTRAINT users_kind_check",
    "ALTER TABLE users ADD CONSTRAINT users_kind_check CHECK (kind IN ('guest', 'oauth'))",
]


def upgrade() -> None:
    for stmt in UP:
        op.execute(stmt)


def downgrade() -> None:
    for stmt in DOWN:
        op.execute(stmt)
