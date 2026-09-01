"""Transactional incremental embedding generation and rollback."""

from __future__ import annotations

import json
import sqlite3
import time
from datetime import UTC, datetime

from apollo.core.config import ApolloSettings
from apollo.document.identifiers import stable_id
from apollo.document.models import Citation, Span
from apollo.embeddings.chunker import DeterministicChunker
from apollo.embeddings.codec import encode_vector
from apollo.embeddings.models import EmbeddingChunk, EmbeddingRun, EmbeddingVector
from apollo.embeddings.provider import EmbeddingProvider
from apollo.storage.database import ApolloDatabase


class EmbeddingIndexer:
    def __init__(
        self,
        settings: ApolloSettings,
        database: ApolloDatabase,
        provider: EmbeddingProvider,
    ) -> None:
        if not settings.read_only:
            raise ValueError("embedding indexing requires read_only=true")
        if provider.identity.dimension != settings.embeddings.dimension:
            raise ValueError("provider and configured dimensions differ")
        self.settings = settings
        self.database = database
        self.provider = provider
        self.chunker = DeterministicChunker(
            settings.embeddings.chunk_max_characters,
            settings.embeddings.chunk_overlap_characters,
        )

    def index(self) -> EmbeddingRun:
        started = time.perf_counter()
        self.database.initialize()
        expected = self._expected_chunks()
        fingerprint = self.provider.identity.fingerprint
        with self.database.connect() as connection:
            existing_ids = {
                str(row[0])
                for row in connection.execute(
                    "SELECT chunk_id FROM embedding_vectors WHERE provider_fingerprint=?",
                    (fingerprint,),
                )
            }
        expected_ids = set(expected)
        missing_ids = sorted(expected_ids - existing_ids)
        stale_ids = sorted(existing_ids - expected_ids)
        reusable_ids = sorted(expected_ids & existing_ids)
        run_seed = "|".join(
            [
                fingerprint,
                f"before:{','.join(sorted(existing_ids))}",
                *(f"{chunk.id}:{chunk.text_sha256}" for chunk in expected.values()),
            ]
        )
        run_id = stable_id("embedding_run", run_seed)

        vectors = self._embed([expected[chunk_id] for chunk_id in missing_ids])
        now = datetime.now(UTC).isoformat()
        with self.database.transaction() as connection:
            self._upsert_model(connection)
            connection.execute(
                """INSERT INTO embedding_runs(
                id,provider_fingerprint,started_at,status,scanned_chunks
                ) VALUES(?,?,?,'running',?)
                ON CONFLICT(id) DO UPDATE SET started_at=excluded.started_at,completed_at=NULL,
                status='running',scanned_chunks=excluded.scanned_chunks,embedded_chunks=0,
                reused_chunks=0,removed_chunks=0,errors=0,duration_ms=NULL""",
                (run_id, fingerprint, now, len(expected)),
            )
            connection.execute("DELETE FROM embedding_run_backups WHERE run_id=?", (run_id,))
            for chunk_id in [*missing_ids, *stale_ids]:
                self._backup(connection, run_id, chunk_id, fingerprint)
            for chunk_id, vector in zip(missing_ids, vectors, strict=True):
                chunk = expected[chunk_id]
                self._upsert_chunk(connection, chunk)
                blob, digest = encode_vector(vector, self.provider.identity.dimension)
                connection.execute(
                    """INSERT OR REPLACE INTO embedding_vectors(
                    chunk_id,provider_fingerprint,dimension,vector_blob,vector_sha256,embedded_run_id
                    ) VALUES(?,?,?,?,?,?)""",
                    (
                        chunk.id,
                        fingerprint,
                        self.provider.identity.dimension,
                        blob,
                        digest,
                        run_id,
                    ),
                )
            for chunk_id in stale_ids:
                connection.execute(
                    "DELETE FROM embedding_vectors WHERE chunk_id=? AND provider_fingerprint=?",
                    (chunk_id, fingerprint),
                )
                connection.execute(
                    "DELETE FROM embedding_chunks WHERE id=? "
                    "AND NOT EXISTS(SELECT 1 FROM embedding_vectors WHERE chunk_id=?)",
                    (chunk_id, chunk_id),
                )
            duration = int((time.perf_counter() - started) * 1000)
            connection.execute(
                """UPDATE embedding_runs SET completed_at=?,status='completed',embedded_chunks=?,
                reused_chunks=?,removed_chunks=?,errors=0,duration_ms=? WHERE id=?""",
                (
                    datetime.now(UTC).isoformat(),
                    len(missing_ids),
                    len(reusable_ids),
                    len(stale_ids),
                    duration,
                    run_id,
                ),
            )
        return EmbeddingRun(
            id=run_id,
            provider_fingerprint=fingerprint,
            status="completed",
            scanned_chunks=len(expected),
            embedded_chunks=len(missing_ids),
            reused_chunks=len(reusable_ids),
            removed_chunks=len(stale_ids),
            errors=0,
            duration_ms=int((time.perf_counter() - started) * 1000),
        )

    def rollback(self, run_id: str | None = None) -> EmbeddingRun:
        fingerprint = self.provider.identity.fingerprint
        self.database.initialize()
        with self.database.transaction() as connection:
            if run_id is None:
                row = connection.execute(
                    """SELECT r.id FROM embedding_runs r WHERE r.provider_fingerprint=?
                    AND r.status='completed' AND EXISTS(
                        SELECT 1 FROM embedding_run_backups b WHERE b.run_id=r.id
                    ) ORDER BY r.completed_at DESC,r.id DESC LIMIT 1""",
                    (fingerprint,),
                ).fetchone()
                if row is None:
                    raise ValueError("no completed embedding run to roll back")
                run_id = str(row["id"])
            run = connection.execute(
                "SELECT * FROM embedding_runs WHERE id=? AND provider_fingerprint=?",
                (run_id, fingerprint),
            ).fetchone()
            if run is None or str(run["status"]) != "completed":
                raise ValueError("embedding run is not rollback-eligible")
            backups = connection.execute(
                "SELECT * FROM embedding_run_backups WHERE run_id=? ORDER BY chunk_id",
                (run_id,),
            ).fetchall()
            for backup in backups:
                chunk_id = str(backup["chunk_id"])
                connection.execute(
                    "DELETE FROM embedding_vectors WHERE chunk_id=? AND provider_fingerprint=?",
                    (chunk_id, fingerprint),
                )
                if bool(backup["existed"]):
                    chunk = EmbeddingChunk.model_validate_json(str(backup["chunk_json"]))
                    self._upsert_chunk(connection, chunk)
                    connection.execute(
                        "INSERT INTO embedding_vectors VALUES(?,?,?,?,?,?)",
                        (
                            chunk_id,
                            fingerprint,
                            int(backup["dimension"]),
                            bytes(backup["vector_blob"]),
                            str(backup["vector_sha256"]),
                            run_id,
                        ),
                    )
                else:
                    connection.execute(
                        "DELETE FROM embedding_chunks WHERE id=? "
                        "AND NOT EXISTS(SELECT 1 FROM embedding_vectors WHERE chunk_id=?)",
                        (chunk_id, chunk_id),
                    )
            connection.execute(
                "UPDATE embedding_runs SET status='rolled_back' WHERE id=?", (run_id,)
            )
        return EmbeddingRun(
            id=run_id,
            provider_fingerprint=fingerprint,
            status="rolled_back",
            scanned_chunks=int(run["scanned_chunks"]),
            embedded_chunks=int(run["embedded_chunks"]),
            reused_chunks=int(run["reused_chunks"]),
            removed_chunks=int(run["removed_chunks"]),
            errors=int(run["errors"]),
            duration_ms=int(run["duration_ms"] or 0),
        )

    def _expected_chunks(self) -> dict[str, EmbeddingChunk]:
        chunks: dict[str, EmbeddingChunk] = {}
        with self.database.connect() as connection:
            rows = connection.execute(
                """SELECT b.id AS source_document_id,b.note_id AS source_note_id,
                n.normalized_path,b.text,c.id AS citation_id,c.heading_path_json,
                c.block_id AS explicit_block_id,c.internal_block_id,c.char_start,c.char_end,
                c.byte_start,c.byte_end,c.line_start,c.line_end
                FROM blocks b JOIN notes n ON n.id=b.note_id
                JOIN citations c ON c.target_type='block' AND c.target_id=b.id
                ORDER BY n.normalized_path COLLATE NOCASE,b.line_start,b.id"""
            ).fetchall()
            for row in rows:
                citation = Citation(
                    id=str(row["citation_id"]),
                    note_id=str(row["source_note_id"]),
                    normalized_path=str(row["normalized_path"]),
                    heading_path=json.loads(str(row["heading_path_json"])),
                    block_id=row["explicit_block_id"],
                    internal_block_id=row["internal_block_id"],
                    span=Span(
                        character_start=int(row["char_start"]),
                        character_end=int(row["char_end"]),
                        byte_start=int(row["byte_start"]),
                        byte_end=int(row["byte_end"]),
                        line_start=int(row["line_start"]),
                        line_end=int(row["line_end"]),
                    ),
                )
                for chunk in self.chunker.chunk_block(
                    source_document_id=str(row["source_document_id"]),
                    note_id=str(row["source_note_id"]),
                    normalized_path=str(row["normalized_path"]),
                    text=str(row["text"]),
                    citation=citation,
                ):
                    chunks[chunk.id] = chunk
        return dict(sorted(chunks.items()))

    def _embed(self, chunks: list[EmbeddingChunk]) -> list[EmbeddingVector]:
        vectors: list[EmbeddingVector] = []
        batch_size = self.settings.embeddings.batch_size
        for start in range(0, len(chunks), batch_size):
            batch = chunks[start : start + batch_size]
            encoded = self.provider.embed_documents([chunk.text for chunk in batch])
            if len(encoded) != len(batch):
                raise RuntimeError("embedding provider returned the wrong vector count")
            vectors.extend(encoded)
        return vectors

    def _upsert_model(self, connection: sqlite3.Connection) -> None:
        identity = self.provider.identity
        connection.execute(
            "INSERT OR REPLACE INTO embedding_models VALUES(?,?,?,?,?,?,?)",
            (
                identity.fingerprint,
                identity.provider,
                identity.model_id,
                identity.revision,
                identity.dimension,
                identity.max_tokens,
                identity.model_dump_json(),
            ),
        )

    @staticmethod
    def _upsert_chunk(connection: sqlite3.Connection, chunk: EmbeddingChunk) -> None:
        connection.execute(
            "INSERT OR REPLACE INTO embedding_chunks VALUES(?,?,?,?,?,?,?,?,?)",
            (
                chunk.id,
                chunk.source_document_id,
                chunk.note_id,
                chunk.normalized_path,
                chunk.ordinal,
                chunk.text,
                chunk.text_sha256,
                chunk.chunker_version,
                chunk.citation.model_dump_json(),
            ),
        )

    @staticmethod
    def _backup(
        connection: sqlite3.Connection, run_id: str, chunk_id: str, fingerprint: str
    ) -> None:
        row = connection.execute(
            """SELECT c.*,v.dimension,v.vector_blob,v.vector_sha256
            FROM embedding_vectors v JOIN embedding_chunks c ON c.id=v.chunk_id
            WHERE v.chunk_id=? AND v.provider_fingerprint=?""",
            (chunk_id, fingerprint),
        ).fetchone()
        if row is None:
            connection.execute(
                "INSERT INTO embedding_run_backups(run_id,chunk_id,existed) VALUES(?,?,0)",
                (run_id, chunk_id),
            )
            return
        chunk = EmbeddingChunk(
            id=str(row["id"]),
            source_document_id=str(row["source_document_id"]),
            note_id=str(row["note_id"]),
            normalized_path=str(row["normalized_path"]),
            ordinal=int(row["ordinal"]),
            text=str(row["text"]),
            text_sha256=str(row["text_sha256"]),
            chunker_version=str(row["chunker_version"]),
            citation=Citation.model_validate_json(str(row["citation_json"])),
        )
        connection.execute(
            "INSERT INTO embedding_run_backups VALUES(?,?,?,?,?,?,?)",
            (
                run_id,
                chunk_id,
                1,
                chunk.model_dump_json(),
                int(row["dimension"]),
                bytes(row["vector_blob"]),
                str(row["vector_sha256"]),
            ),
        )
