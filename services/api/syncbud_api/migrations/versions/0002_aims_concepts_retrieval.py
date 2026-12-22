"""M1: uploads, aims, compiled graphs, concepts, items, evidence, retrieval (SRS 9.1).

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-21
"""

from __future__ import annotations

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

UP = """
CREATE TABLE uploads (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    filename varchar(200) NOT NULL,
    kind varchar(8) NOT NULL CHECK (kind IN ('pdf', 'txt', 'md')),
    size integer NOT NULL CHECK (size > 0 AND size <= 10485760),
    content bytea NOT NULL,
    sha256 char(64) NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX uploads_user_idx ON uploads (user_id, created_at);

CREATE TABLE aim_graphs (
    id uuid PRIMARY KEY,
    canonical_key varchar(200) NOT NULL,
    graph jsonb NOT NULL,
    items jsonb NOT NULL DEFAULT '{}'::jsonb,
    aim_type jsonb,
    key_embedding vector(384),
    cacheable boolean NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX aim_graphs_cache_idx ON aim_graphs USING hnsw (key_embedding vector_cosine_ops)
    WHERE cacheable;

CREATE TABLE aims (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    text varchar(500) NOT NULL,
    upload_ids jsonb NOT NULL DEFAULT '[]'::jsonb,
    status varchar(16) NOT NULL CHECK (status IN
        ('queued', 'compiling', 'ready', 'failed', 'refused', 'needs_rephrase')),
    message varchar(280),
    aim_type jsonb,
    graph_id uuid REFERENCES aim_graphs(id) ON DELETE SET NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX aims_user_idx ON aims (user_id, created_at DESC);

CREATE TABLE compile_jobs (
    id uuid PRIMARY KEY,
    aim_id uuid NOT NULL REFERENCES aims(id) ON DELETE CASCADE,
    stage varchar(24) NOT NULL,
    status varchar(16) NOT NULL CHECK (status IN ('queued', 'running', 'done', 'failed')),
    error varchar(500),
    notes jsonb NOT NULL DEFAULT '[]'::jsonb,
    started_at timestamptz,
    finished_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX compile_jobs_aim_idx ON compile_jobs (aim_id);

CREATE TABLE concepts (
    id uuid PRIMARY KEY,
    aim_id uuid NOT NULL REFERENCES aims(id) ON DELETE CASCADE,
    node_id varchar(64) NOT NULL,
    position integer NOT NULL,
    label varchar(120) NOT NULL,
    summary varchar(280) NOT NULL DEFAULT '',
    oracle varchar(8) NOT NULL CHECK (oracle IN ('math', 'code', 'rubric')),
    kernel_task jsonb NOT NULL,
    relations jsonb NOT NULL,
    prereqs jsonb NOT NULL DEFAULT '[]'::jsonb,
    mcq jsonb NOT NULL DEFAULT '[]'::jsonb,
    UNIQUE (aim_id, node_id)
);

CREATE TABLE items (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    concept_id uuid NOT NULL REFERENCES concepts(id) ON DELETE CASCADE,
    kind varchar(8) NOT NULL CHECK (kind IN ('math', 'code', 'rubric')),
    seed integer NOT NULL,
    surface integer NOT NULL,
    payload jsonb NOT NULL,
    answered_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX items_user_concept_idx ON items (user_id, concept_id, created_at);

CREATE TABLE evidence (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    concept_id uuid NOT NULL REFERENCES concepts(id) ON DELETE CASCADE,
    item_id uuid REFERENCES items(id) ON DELETE SET NULL,
    type varchar(24) NOT NULL,
    outcome real NOT NULL CHECK (outcome >= 0 AND outcome <= 1),
    weight real NOT NULL CHECK (weight > 0),
    judged boolean NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX evidence_user_concept_idx ON evidence (user_id, concept_id, created_at);

CREATE TABLE concept_state (
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    concept_id uuid NOT NULL REFERENCES concepts(id) ON DELETE CASCADE,
    stage varchar(16) NOT NULL CHECK (stage IN ('NEW', 'TRANSFER', 'UNDERSTOOD')),
    score real NOT NULL DEFAULT 0,
    answered integer NOT NULL DEFAULT 0,
    correct integer NOT NULL DEFAULT 0,
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, concept_id)
);

CREATE TABLE documents (
    id uuid PRIMARY KEY,
    aim_id uuid NOT NULL REFERENCES aims(id) ON DELETE CASCADE,
    kind varchar(16) NOT NULL CHECK (kind IN ('wikipedia', 'upload')),
    title varchar(300) NOT NULL,
    url varchar(2048),
    headings jsonb NOT NULL DEFAULT '[]'::jsonb,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX documents_aim_idx ON documents (aim_id);

CREATE TABLE chunks (
    id varchar(24) NOT NULL,
    aim_id uuid NOT NULL REFERENCES aims(id) ON DELETE CASCADE,
    document_id uuid NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    heading varchar(300) NOT NULL,
    text text NOT NULL,
    ordinal integer NOT NULL,
    embedding vector(384) NOT NULL,
    tsv tsvector GENERATED ALWAYS AS (to_tsvector('english', heading || ' ' || text)) STORED,
    PRIMARY KEY (aim_id, id)
);
CREATE INDEX chunks_embedding_idx ON chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX chunks_tsv_idx ON chunks USING gin (tsv);
"""

DOWN = """
DROP TABLE chunks; DROP TABLE documents; DROP TABLE concept_state; DROP TABLE evidence;
DROP TABLE items; DROP TABLE concepts; DROP TABLE compile_jobs; DROP TABLE aims;
DROP TABLE aim_graphs; DROP TABLE uploads;
"""


def upgrade() -> None:
    for stmt in filter(None, (s.strip() for s in UP.split(";\n"))):
        op.execute(stmt)


def downgrade() -> None:
    for stmt in filter(None, (s.strip() for s in DOWN.split(";"))):
        op.execute(stmt)
