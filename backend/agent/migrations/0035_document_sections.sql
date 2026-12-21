-- The documents seats know, one row per section, searched by meaning
-- (agent/seats/document_index.py). Read from the documents, never kept as memories:
-- a changed section is updated and embedded again, a removed one deleted. The
-- embedding is NULL until the job embeds it; `model` says which model did, so a
-- change of EMBEDDING_MODEL embeds every section again and dimensions never mix.
-- Needs the pgvector extension (image pgvector/pgvector:pg17); a database user
-- that may not create it needs an administrator to run this line once.
CREATE EXTENSION IF NOT EXISTS vector;
CREATE TABLE IF NOT EXISTS document_sections (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    doc TEXT NOT NULL,
    section TEXT NOT NULL,
    body TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    position INTEGER NOT NULL,
    model TEXT,
    embedding vector,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    embedded_at TIMESTAMPTZ,
    UNIQUE (doc, section)
);
CREATE INDEX IF NOT EXISTS document_sections_doc ON document_sections (doc, position);
