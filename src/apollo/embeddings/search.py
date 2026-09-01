"""Exact local semantic search and deterministic hybrid rank fusion."""

from __future__ import annotations

import math
import sqlite3

from apollo.core.config import RetrievalSettings
from apollo.document.models import Citation
from apollo.embeddings.codec import decode_vector
from apollo.embeddings.models import HybridResult, SemanticResult
from apollo.embeddings.provider import EmbeddingProvider
from apollo.retrieval.models import RetrievalResult
from apollo.retrieval.search import LexicalSearch
from apollo.storage.database import ApolloDatabase


class SemanticSearch:
    def __init__(self, database: ApolloDatabase, provider: EmbeddingProvider) -> None:
        self.database = database
        self.provider = provider

    def search(
        self, query: str, *, limit: int = 10, path_filter: str | None = None
    ) -> list[SemanticResult]:
        if not query.strip():
            raise ValueError("query must not be empty")
        if limit < 1:
            raise ValueError("limit must be positive")
        query_vector = self.provider.embed_queries([query])[0].values
        sql = """SELECT c.*,v.dimension,v.vector_blob
        FROM embedding_vectors v JOIN embedding_chunks c ON c.id=v.chunk_id
        WHERE v.provider_fingerprint=?"""
        parameters: list[object] = [self.provider.identity.fingerprint]
        if path_filter:
            sql += " AND c.normalized_path LIKE ? ESCAPE '\\'"
            parameters.append(LexicalSearch.path_pattern(path_filter))
        sql += " ORDER BY c.normalized_path COLLATE NOCASE,c.id"
        scored: list[tuple[float, sqlite3.Row]] = []
        with self.database.connect() as connection:
            for row in connection.execute(sql, parameters):
                stored = decode_vector(bytes(row["vector_blob"]), int(row["dimension"]))
                score = self._cosine(query_vector, stored)
                scored.append((score, row))
        scored.sort(
            key=lambda item: (
                -item[0],
                str(item[1]["normalized_path"]).casefold(),
                str(item[1]["id"]),
            )
        )
        return [
            SemanticResult(
                chunk_id=str(row["id"]),
                source_document_id=str(row["source_document_id"]),
                note_id=str(row["note_id"]),
                normalized_path=str(row["normalized_path"]),
                text=str(row["text"]),
                cosine_score=score,
                rank=rank,
                citation=Citation.model_validate_json(str(row["citation_json"])),
                provider_fingerprint=self.provider.identity.fingerprint,
            )
            for rank, (score, row) in enumerate(scored[:limit], start=1)
        ]

    @staticmethod
    def _cosine(left: list[float], right: list[float]) -> float:
        if len(left) != len(right):
            raise ValueError("query and stored vector dimensions differ")
        left_norm = math.sqrt(sum(value * value for value in left))
        right_norm = math.sqrt(sum(value * value for value in right))
        if left_norm == 0 or right_norm == 0:
            raise ValueError("zero vector cannot be ranked")
        score = sum(a * b for a, b in zip(left, right, strict=True)) / (left_norm * right_norm)
        return max(-1.0, min(1.0, score))


class HybridSearch:
    def __init__(
        self,
        database: ApolloDatabase,
        provider: EmbeddingProvider,
        settings: RetrievalSettings,
    ) -> None:
        self.database = database
        self.lexical = LexicalSearch(database)
        self.semantic = SemanticSearch(database, provider)
        self.settings = settings

    def search(
        self, query: str, *, limit: int = 10, path_filter: str | None = None
    ) -> list[HybridResult]:
        candidates = max(limit, self.settings.semantic_candidates)
        lexical = self.lexical.search(query, limit=candidates, path_filter=path_filter)
        semantic = self.semantic.search(query, limit=candidates, path_filter=path_filter)
        lexical_by_document: dict[str, tuple[int, RetrievalResult]] = {}
        for rank, result in enumerate(lexical, start=1):
            lexical_by_document.setdefault(result.document_id, (rank, result))
        semantic_by_document: dict[str, tuple[int, SemanticResult]] = {}
        for rank, result in enumerate(semantic, start=1):
            semantic_by_document.setdefault(result.source_document_id, (rank, result))

        document_ids = sorted(set(lexical_by_document) | set(semantic_by_document))
        note_ids = sorted(
            {
                entry[1].note_id
                for entry in [
                    *lexical_by_document.values(),
                    *semantic_by_document.values(),
                ]
            }
        )
        titles = self._titles(note_ids)
        fused: list[HybridResult] = []
        for document_id in document_ids:
            lexical_entry = lexical_by_document.get(document_id)
            semantic_entry = semantic_by_document.get(document_id)
            score = 0.0
            if lexical_entry:
                score += self.settings.lexical_weight / (
                    self.settings.hybrid_rrf_k + lexical_entry[0]
                )
            if semantic_entry:
                score += self.settings.semantic_weight / (
                    self.settings.hybrid_rrf_k + semantic_entry[0]
                )
            if lexical_entry:
                note_id = lexical_entry[1].note_id
                chosen_path = lexical_entry[1].normalized_path
                excerpt = lexical_entry[1].excerpt
                citation = lexical_entry[1].citation
            elif semantic_entry:
                note_id = semantic_entry[1].note_id
                chosen_path = semantic_entry[1].normalized_path
                excerpt = semantic_entry[1].text
                citation = semantic_entry[1].citation
            else:  # pragma: no cover - union invariant
                continue
            fused.append(
                HybridResult(
                    source_document_id=document_id,
                    note_id=note_id,
                    normalized_path=chosen_path,
                    title=titles.get(note_id, chosen_path),
                    fused_score=score,
                    rank=1,
                    lexical_rank=lexical_entry[0] if lexical_entry else None,
                    semantic_rank=semantic_entry[0] if semantic_entry else None,
                    lexical_score=lexical_entry[1].lexical_score if lexical_entry else None,
                    semantic_score=(semantic_entry[1].cosine_score if semantic_entry else None),
                    excerpt=excerpt,
                    citation=citation,
                )
            )
        fused.sort(
            key=lambda item: (-item.fused_score, item.normalized_path.casefold(), item.note_id)
        )
        return [
            item.model_copy(update={"rank": rank}) for rank, item in enumerate(fused[:limit], 1)
        ]

    def _titles(self, note_ids: list[str]) -> dict[str, str]:
        if not note_ids:
            return {}
        placeholders = ",".join("?" for _ in note_ids)
        with self.database.connect() as connection:
            rows = connection.execute(
                f"SELECT id,title FROM notes WHERE id IN ({placeholders})", note_ids
            ).fetchall()
        return {str(row["id"]): str(row["title"]) for row in rows}
