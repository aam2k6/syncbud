"""M0: users and onboarding_runs (SRS 9.1).

Revision ID: 0001
Revises:
Create Date: 2026-12-20
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("oauth_provider", sa.String(32)),
        sa.Column("oauth_sub", sa.String(255)),
        sa.Column("onboarding_completed_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.CheckConstraint("kind IN ('guest', 'oauth')", name="users_kind_check"),
        sa.UniqueConstraint("oauth_provider", "oauth_sub", name="users_oauth_unique"),
    )
    op.create_index("users_guest_last_seen_idx", "users", ["last_seen_at"],
                    postgresql_where=sa.text("kind = 'guest'"))
    op.create_table(
        "onboarding_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("step_timings", postgresql.JSONB(), nullable=False),
        sa.Column("skipped_steps", postgresql.JSONB(), nullable=False),
        sa.Column("hobby_count", sa.Integer(), nullable=False),
        sa.Column("teach_plain", sa.Boolean(), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
    )
    op.create_index("onboarding_runs_user_id_idx", "onboarding_runs", ["user_id"])


def downgrade() -> None:
    op.drop_table("onboarding_runs")
    op.drop_table("users")
