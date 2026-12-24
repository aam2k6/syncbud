"""M2: hobby nodes and schemas (global cache), seeds, the learner's hobby profile, pairwise
choices and schema patches (SRS 9.1; FR-INT-4, FR-INT-5, FR-INT-8, FR-INT-7).

Numbered 0007 because M1.5 (branch m1.5-recall) adds 0006; when M2 is rebased after M1.5
merges, down_revision becomes "0006" (docs/plans/M2.md).

Revision ID: 0007
Revises: 0005
Create Date: 2026-12-23
"""

from __future__ import annotations

from alembic import op

revision = "0007"
down_revision = "0005"
branch_labels = None
depends_on = None

UP = """
CREATE TABLE hobby_nodes (
    id uuid PRIMARY KEY,
    wikidata_qid varchar(16),
    label varchar(120) NOT NULL,
    description varchar(280) NOT NULL DEFAULT '',
    depth smallint NOT NULL CHECK (depth BETWEEN 0 AND 3),
    parent_id uuid REFERENCES hobby_nodes(id) ON DELETE SET NULL,
    source_urls jsonb NOT NULL DEFAULT '[]'::jsonb,
    created_at timestamptz NOT NULL DEFAULT now()
);
-- FR-INT-4: one global node per Wikidata item and depth
CREATE UNIQUE INDEX hobby_nodes_qid_depth ON hobby_nodes (wikidata_qid, depth)
    WHERE wikidata_qid IS NOT NULL;
CREATE INDEX hobby_nodes_parent_idx ON hobby_nodes (parent_id);

CREATE TABLE hobby_schemas (
    id uuid PRIMARY KEY,
    hobby_node_id uuid NOT NULL REFERENCES hobby_nodes(id) ON DELETE CASCADE,
    version integer NOT NULL,
    lean boolean NOT NULL,
    schema jsonb NOT NULL,
    fetched_at timestamptz NOT NULL
);
CREATE INDEX hobby_schemas_node_idx ON hobby_schemas (hobby_node_id, fetched_at DESC);

CREATE TABLE hobby_seeds (
    category varchar(32) NOT NULL,
    rank smallint NOT NULL,
    hobby_node_id uuid NOT NULL REFERENCES hobby_nodes(id) ON DELETE CASCADE,
    PRIMARY KEY (category, rank)
);

CREATE TABLE user_hobbies (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    label varchar(80) NOT NULL,
    node_path uuid[] NOT NULL CHECK (cardinality(node_path) BETWEEN 1 AND 4),
    weight double precision NOT NULL DEFAULT 1.0 CHECK (weight > 0),
    status varchar(16) NOT NULL
        CHECK (status IN ('resolving', 'ready', 'thin_sources', 'not_found')),
    source varchar(12) NOT NULL CHECK (source IN ('onboarding', 'drawer', 'switcher')),
    position smallint NOT NULL DEFAULT 0,
    removed_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX user_hobbies_active_idx ON user_hobbies (user_id, position) WHERE removed_at IS NULL;

CREATE TABLE pairwise_choices (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    winner_hobby_id uuid NOT NULL REFERENCES user_hobbies(id) ON DELETE CASCADE,
    loser_hobby_id uuid NOT NULL REFERENCES user_hobbies(id) ON DELETE CASCADE,
    source varchar(8) NOT NULL CHECK (source IN ('versus', 'reorder', 'override')),
    weight double precision NOT NULL CHECK (weight > 0 AND weight <= 1),
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (winner_hobby_id <> loser_hobby_id)
);
CREATE INDEX pairwise_choices_user_idx ON pairwise_choices (user_id, created_at);

CREATE TABLE schema_patches (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    hobby_schema_id uuid NOT NULL REFERENCES hobby_schemas(id) ON DELETE CASCADE,
    patch jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
"""

DOWN = """
DROP TABLE schema_patches;
DROP TABLE pairwise_choices;
DROP TABLE user_hobbies;
DROP TABLE hobby_seeds;
DROP TABLE hobby_schemas;
DROP TABLE hobby_nodes;
"""


def upgrade() -> None:  # asyncpg runs one statement per call
    for stmt in filter(None, (s.strip() for s in UP.split(";\n"))):
        op.execute(stmt)


def downgrade() -> None:
    for stmt in filter(None, (s.strip() for s in DOWN.split(";"))):
        op.execute(stmt)
