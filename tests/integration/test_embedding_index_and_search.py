from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from apollo.core.config import ApolloSettings, EmbeddingSettings, PrivacySettings
from apollo.embeddings.indexer import EmbeddingIndexer
from apollo.embeddings.models import EmbeddingVector
from apollo.embeddings.provider import EmbeddingProvider, FakeEmbeddingProvider
from apollo.embeddings.search import HybridSearch, SemanticSearch
from apollo.indexing.indexer import VaultIndexer
from apollo.storage.database import DATABASE_SCHEMA_VERSION, ApolloDatabase


def phase2_settings(vault: Path, data: Path) -> ApolloSettings:
    return ApolloSettings(
        vault_path=vault,
        data_path=data,
        sandbox_path=data / "sandbox",
        privacy=PrivacySettings(excluded_paths=["Excluded", ".git", ".obsidian"]),
        embeddings=EmbeddingSettings(
            provider="fake",
            model_id="apollo/fake-v1",
            revision="v1",
            dimension=384,
            max_tokens=512,
            chunk_max_characters=400,
            chunk_overlap_characters=40,
        ),
    )


def prepared(
    fixture_vault: Path, tmp_path: Path
) -> tuple[Path, ApolloSettings, ApolloDatabase, FakeEmbeddingProvider]:
    vault = tmp_path / "vault"
    shutil.copytree(fixture_vault, vault)
    settings = phase2_settings(vault, tmp_path / "data")
    database = ApolloDatabase(tmp_path / "data" / "apollo.db", vault)
    VaultIndexer(settings, database).index(rebuild=True)
    provider = FakeEmbeddingProvider(settings.embeddings)
    return vault, settings, database, provider


def vector_snapshot(database: ApolloDatabase) -> list[tuple[object, ...]]:
    with database.connect() as connection:
        return [
            tuple(row)
            for row in connection.execute(
                """SELECT c.id,c.source_document_id,c.note_id,c.normalized_path,c.ordinal,
                c.text,c.text_sha256,c.chunker_version,c.citation_json,v.provider_fingerprint,
                v.dimension,v.vector_blob,v.vector_sha256
                FROM embedding_chunks c JOIN embedding_vectors v ON v.chunk_id=c.id
                ORDER BY c.id,v.provider_fingerprint"""
            )
        ]


def test_database_migrates_to_phase2_schema(tmp_path: Path) -> None:
    database = ApolloDatabase(tmp_path / "apollo.db")
    database.initialize()
    assert database.schema_version() == DATABASE_SCHEMA_VERSION == 2
    with database.connect() as connection:
        tables = {
            str(row[0])
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
    assert {"embedding_models", "embedding_chunks", "embedding_vectors", "embedding_runs"} <= tables


def test_incremental_embeddings_reuse_and_rollback(fixture_vault: Path, tmp_path: Path) -> None:
    _vault, settings, database, provider = prepared(fixture_vault, tmp_path)
    indexer = EmbeddingIndexer(settings, database, provider)
    first = indexer.index()
    assert first.embedded_chunks == first.scanned_chunks > 0
    initial = vector_snapshot(database)
    second = indexer.index()
    assert second.embedded_chunks == 0
    assert second.reused_chunks == second.scanned_chunks
    assert vector_snapshot(database) == initial
    rolled_back = indexer.rollback(first.id)
    assert rolled_back.status == "rolled_back"
    assert vector_snapshot(database) == []


def test_full_and_incremental_embedding_state_are_equivalent(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    note = vault / "One.md"
    note.write_text("# One\n\nOffline garden reminder.\n", encoding="utf-8")
    settings = phase2_settings(vault, tmp_path / "incremental")
    database = ApolloDatabase(tmp_path / "incremental" / "apollo.db", vault)
    provider = FakeEmbeddingProvider(settings.embeddings)
    VaultIndexer(settings, database).index()
    EmbeddingIndexer(settings, database, provider).index()

    note.write_text("# One\n\nOffline garden care reminder updated.\n", encoding="utf-8")
    (vault / "Two.md").write_text("# Two\n\nResearch workflow.\n", encoding="utf-8")
    VaultIndexer(settings, database).index()
    EmbeddingIndexer(settings, database, provider).index()
    incremental = vector_snapshot(database)

    full_settings = phase2_settings(vault, tmp_path / "full")
    full_database = ApolloDatabase(tmp_path / "full" / "apollo.db", vault)
    full_provider = FakeEmbeddingProvider(full_settings.embeddings)
    VaultIndexer(full_settings, full_database).index(rebuild=True)
    EmbeddingIndexer(full_settings, full_database, full_provider).index()
    assert incremental == vector_snapshot(full_database)


class FailingProvider(EmbeddingProvider):
    def __init__(self, delegate: FakeEmbeddingProvider) -> None:
        self._delegate = delegate

    @property
    def identity(self):  # type: ignore[no-untyped-def]
        return self._delegate.identity

    def embed_documents(self, texts: list[str]) -> list[EmbeddingVector]:
        raise RuntimeError("synthetic embedding failure")

    def embed_queries(self, texts: list[str]) -> list[EmbeddingVector]:
        return self._delegate.embed_queries(texts)


def test_embedding_failure_leaves_no_partial_vectors(fixture_vault: Path, tmp_path: Path) -> None:
    _vault, settings, database, provider = prepared(fixture_vault, tmp_path)
    with pytest.raises(RuntimeError, match="synthetic embedding failure"):
        EmbeddingIndexer(settings, database, FailingProvider(provider)).index()
    assert vector_snapshot(database) == []


def test_semantic_and_hybrid_search_are_deterministic_and_cited(
    fixture_vault: Path, tmp_path: Path
) -> None:
    _vault, settings, database, provider = prepared(fixture_vault, tmp_path)
    EmbeddingIndexer(settings, database, provider).index()
    semantic = SemanticSearch(database, provider)
    first = semantic.search("offline plant care", limit=5)
    second = semantic.search("offline plant care", limit=5)
    assert first == second
    assert first[0].normalized_path == "Projects/Aurora Garden.md"
    assert first[0].citation.span.line_start > 0
    hybrid = HybridSearch(database, provider, settings.retrieval)
    fused = hybrid.search("offline plant care", limit=5)
    assert fused == hybrid.search("offline plant care", limit=5)
    assert fused[0].normalized_path == "Projects/Aurora Garden.md"
    assert all(result.rank == index for index, result in enumerate(fused, start=1))
    assert len({result.source_document_id for result in fused}) == len(fused)
    assert fused[0].lexical_rank is not None
    assert fused[0].citation.internal_block_id == fused[0].source_document_id
