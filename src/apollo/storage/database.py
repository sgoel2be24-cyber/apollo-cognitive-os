"""SQLite schema, migrations, and transaction boundaries."""

from __future__ import annotations

import sqlite3
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

DATABASE_SCHEMA_VERSION = 2

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS schema_info (
    version INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS vaults (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    root_fingerprint TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS index_runs (
    id TEXT PRIMARY KEY,
    vault_id TEXT NOT NULL REFERENCES vaults(id) ON DELETE CASCADE,
    started_at TEXT NOT NULL,
    completed_at TEXT,
    status TEXT NOT NULL,
    scanned_files INTEGER NOT NULL DEFAULT 0,
    parsed_files INTEGER NOT NULL DEFAULT 0,
    unchanged_files INTEGER NOT NULL DEFAULT 0,
    added_files INTEGER NOT NULL DEFAULT 0,
    updated_files INTEGER NOT NULL DEFAULT 0,
    removed_files INTEGER NOT NULL DEFAULT 0,
    renamed_files INTEGER NOT NULL DEFAULT 0,
    warnings INTEGER NOT NULL DEFAULT 0,
    errors INTEGER NOT NULL DEFAULT 0,
    duration_ms INTEGER
);

CREATE TABLE IF NOT EXISTS files (
    normalized_path TEXT PRIMARY KEY,
    note_id TEXT NOT NULL UNIQUE,
    sha256 TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    modified_at_ns INTEGER NOT NULL,
    indexed_run_id TEXT NOT NULL REFERENCES index_runs(id)
);
CREATE INDEX IF NOT EXISTS idx_files_sha256 ON files(sha256);

CREATE TABLE IF NOT EXISTS notes (
    id TEXT PRIMARY KEY,
    normalized_path TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    source_sha256 TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    frontmatter_json TEXT,
    parsed_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_notes_title ON notes(title COLLATE NOCASE);

CREATE TABLE IF NOT EXISTS note_metadata (
    note_id TEXT NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
    key TEXT NOT NULL,
    value_json TEXT NOT NULL,
    PRIMARY KEY(note_id, key)
);

CREATE TABLE IF NOT EXISTS headings (
    id TEXT PRIMARY KEY,
    note_id TEXT NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
    parent_heading_id TEXT REFERENCES headings(id) ON DELETE CASCADE,
    level INTEGER NOT NULL,
    text TEXT NOT NULL,
    heading_path_json TEXT NOT NULL,
    line_start INTEGER NOT NULL,
    line_end INTEGER NOT NULL,
    char_start INTEGER NOT NULL,
    char_end INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_headings_note ON headings(note_id, line_start);

CREATE TABLE IF NOT EXISTS blocks (
    id TEXT PRIMARY KEY,
    note_id TEXT NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
    heading_id TEXT REFERENCES headings(id) ON DELETE SET NULL,
    block_type TEXT NOT NULL,
    text TEXT NOT NULL,
    explicit_block_id TEXT,
    task_completed INTEGER,
    language TEXT,
    line_start INTEGER NOT NULL,
    line_end INTEGER NOT NULL,
    char_start INTEGER NOT NULL,
    char_end INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_blocks_note ON blocks(note_id, line_start);
CREATE UNIQUE INDEX IF NOT EXISTS idx_blocks_explicit
ON blocks(note_id, explicit_block_id) WHERE explicit_block_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS links (
    id TEXT PRIMARY KEY,
    note_id TEXT NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
    source_block_id TEXT REFERENCES blocks(id) ON DELETE SET NULL,
    kind TEXT NOT NULL,
    target TEXT NOT NULL,
    display_text TEXT,
    fragment TEXT,
    embedded INTEGER NOT NULL,
    resolved_note_id TEXT REFERENCES notes(id) ON DELETE SET NULL,
    resolution_status TEXT NOT NULL DEFAULT 'pending',
    line_start INTEGER NOT NULL,
    char_start INTEGER NOT NULL,
    char_end INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_links_note ON links(note_id);
CREATE INDEX IF NOT EXISTS idx_links_target ON links(target COLLATE NOCASE);

CREATE TABLE IF NOT EXISTS tags (
    id TEXT PRIMARY KEY,
    value TEXT NOT NULL UNIQUE COLLATE NOCASE
);
CREATE TABLE IF NOT EXISTS note_tags (
    note_id TEXT NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
    tag_id TEXT NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    line_start INTEGER NOT NULL,
    char_start INTEGER NOT NULL,
    PRIMARY KEY(note_id, tag_id, char_start)
);

CREATE TABLE IF NOT EXISTS aliases (
    note_id TEXT NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
    alias TEXT NOT NULL COLLATE NOCASE,
    PRIMARY KEY(note_id, alias)
);
CREATE INDEX IF NOT EXISTS idx_aliases_value ON aliases(alias COLLATE NOCASE);

CREATE TABLE IF NOT EXISTS citations (
    id TEXT PRIMARY KEY,
    note_id TEXT NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
    target_type TEXT NOT NULL,
    target_id TEXT NOT NULL,
    normalized_path TEXT NOT NULL,
    heading_path_json TEXT NOT NULL,
    block_id TEXT,
    internal_block_id TEXT,
    line_start INTEGER NOT NULL,
    line_end INTEGER NOT NULL,
    char_start INTEGER NOT NULL,
    char_end INTEGER NOT NULL,
    byte_start INTEGER NOT NULL,
    byte_end INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_citations_note ON citations(note_id, line_start);

CREATE TABLE IF NOT EXISTS graph_nodes (
    id TEXT PRIMARY KEY,
    node_type TEXT NOT NULL,
    note_id TEXT REFERENCES notes(id) ON DELETE CASCADE,
    label TEXT NOT NULL,
    properties_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS graph_edges (
    id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL REFERENCES graph_nodes(id) ON DELETE CASCADE,
    target_id TEXT NOT NULL REFERENCES graph_nodes(id) ON DELETE CASCADE,
    edge_type TEXT NOT NULL,
    properties_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_graph_edges_source ON graph_edges(source_id, edge_type);
CREATE INDEX IF NOT EXISTS idx_graph_edges_target ON graph_edges(target_id, edge_type);

CREATE TABLE IF NOT EXISTS indexing_findings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL REFERENCES index_runs(id) ON DELETE CASCADE,
    note_id TEXT REFERENCES notes(id) ON DELETE CASCADE,
    code TEXT NOT NULL,
    severity TEXT NOT NULL,
    message TEXT NOT NULL,
    details_json TEXT NOT NULL DEFAULT '{}'
);

CREATE VIRTUAL TABLE IF NOT EXISTS search_fts USING fts5(
    document_id UNINDEXED,
    note_id UNINDEXED,
    normalized_path,
    title,
    heading,
    body,
    tags,
    aliases,
    tokenize = 'unicode61 remove_diacritics 2'
);
"""

MIGRATION_2_SQL = """
CREATE TABLE IF NOT EXISTS embedding_models (
    fingerprint TEXT PRIMARY KEY,
    provider TEXT NOT NULL,
    model_id TEXT NOT NULL,
    revision TEXT NOT NULL,
    dimension INTEGER NOT NULL,
    max_tokens INTEGER NOT NULL,
    config_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS embedding_runs (
    id TEXT PRIMARY KEY,
    provider_fingerprint TEXT NOT NULL REFERENCES embedding_models(fingerprint),
    started_at TEXT NOT NULL,
    completed_at TEXT,
    status TEXT NOT NULL,
    scanned_chunks INTEGER NOT NULL DEFAULT 0,
    embedded_chunks INTEGER NOT NULL DEFAULT 0,
    reused_chunks INTEGER NOT NULL DEFAULT 0,
    removed_chunks INTEGER NOT NULL DEFAULT 0,
    errors INTEGER NOT NULL DEFAULT 0,
    duration_ms INTEGER
);

CREATE TABLE IF NOT EXISTS embedding_chunks (
    id TEXT PRIMARY KEY,
    source_document_id TEXT NOT NULL,
    note_id TEXT NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
    normalized_path TEXT NOT NULL,
    ordinal INTEGER NOT NULL,
    text TEXT NOT NULL,
    text_sha256 TEXT NOT NULL,
    chunker_version TEXT NOT NULL,
    citation_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_embedding_chunks_note
ON embedding_chunks(note_id, source_document_id, ordinal);

CREATE TABLE IF NOT EXISTS embedding_vectors (
    chunk_id TEXT NOT NULL REFERENCES embedding_chunks(id) ON DELETE CASCADE,
    provider_fingerprint TEXT NOT NULL REFERENCES embedding_models(fingerprint),
    dimension INTEGER NOT NULL,
    vector_blob BLOB NOT NULL,
    vector_sha256 TEXT NOT NULL,
    embedded_run_id TEXT NOT NULL REFERENCES embedding_runs(id),
    PRIMARY KEY(chunk_id, provider_fingerprint)
);
CREATE INDEX IF NOT EXISTS idx_embedding_vectors_provider
ON embedding_vectors(provider_fingerprint, chunk_id);

CREATE TABLE IF NOT EXISTS embedding_run_backups (
    run_id TEXT NOT NULL REFERENCES embedding_runs(id) ON DELETE CASCADE,
    chunk_id TEXT NOT NULL,
    existed INTEGER NOT NULL,
    chunk_json TEXT,
    dimension INTEGER,
    vector_blob BLOB,
    vector_sha256 TEXT,
    PRIMARY KEY(run_id, chunk_id)
);
"""


class ApolloDatabase:
    """Own a rebuildable SQLite database outside the canonical vault."""

    def __init__(self, path: Path, vault_path: Path | None = None) -> None:
        self.path = path.resolve()
        if vault_path is not None:
            try:
                self.path.relative_to(vault_path.resolve())
            except ValueError:
                pass
            else:
                raise ValueError("SQLite database must be outside the canonical vault")

    def connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = WAL")
        return connection

    def initialize(self) -> None:
        with self.connect() as connection:
            connection.executescript(SCHEMA_SQL)
            row = connection.execute("SELECT version FROM schema_info LIMIT 1").fetchone()
            if row is None:
                connection.execute("INSERT INTO schema_info(version) VALUES (1)")
                version = 1
            else:
                version = int(row["version"])
            if version > DATABASE_SCHEMA_VERSION:
                raise RuntimeError(
                    f"Unsupported database schema {version}; expected {DATABASE_SCHEMA_VERSION}"
                )
            if version < 2:
                connection.executescript(MIGRATION_2_SQL)
                connection.execute("UPDATE schema_info SET version = 2")
                version = 2
            if version != DATABASE_SCHEMA_VERSION:
                raise RuntimeError(f"No migration path from schema {version}")

    @contextmanager
    def transaction(self) -> Generator[sqlite3.Connection]:
        connection = self.connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def schema_version(self) -> int:
        with self.connect() as connection:
            row = connection.execute("SELECT version FROM schema_info LIMIT 1").fetchone()
            if row is None:
                raise RuntimeError("Database is not initialized")
            return int(row["version"])
