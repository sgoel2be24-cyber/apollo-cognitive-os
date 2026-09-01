from __future__ import annotations

import shutil
from pathlib import Path

from apollo.core.config import ApolloSettings, EmbeddingSettings, PrivacySettings
from apollo.embeddings.indexer import EmbeddingIndexer
from apollo.embeddings.provider import FakeEmbeddingProvider
from apollo.embeddings.search import HybridSearch, SemanticSearch
from apollo.evaluation.phase2_runner import Phase2RetrievalEvaluator
from apollo.indexing.indexer import VaultIndexer
from apollo.retrieval.search import LexicalSearch
from apollo.storage.database import ApolloDatabase


def test_phase2_public_evaluation_is_complete_and_repeatable(
    fixture_vault: Path, tmp_path: Path
) -> None:
    vault = tmp_path / "vault"
    shutil.copytree(fixture_vault, vault)
    settings = ApolloSettings(
        vault_path=vault,
        data_path=tmp_path / "data",
        privacy=PrivacySettings(excluded_paths=["Excluded", ".git", ".obsidian"]),
        embeddings=EmbeddingSettings(
            provider="fake",
            model_id="apollo/fake-v1",
            revision="v1",
            dimension=384,
        ),
    )
    database = ApolloDatabase(settings.data_path / "apollo.db", vault)
    VaultIndexer(settings, database).index(rebuild=True)
    provider = FakeEmbeddingProvider(settings.embeddings)
    EmbeddingIndexer(settings, database, provider).index()
    evaluator = Phase2RetrievalEvaluator(
        LexicalSearch(database),
        SemanticSearch(database, provider),
        HybridSearch(database, provider, settings.retrieval),
    )
    corpus = Path(__file__).resolve().parents[2] / "evals" / "public" / "retrieval-v1.json"
    report = evaluator.run(corpus, k=5)
    assert report.lexical.question_count == 20
    assert report.semantic.question_count == 20
    assert report.hybrid.question_count == 20
    assert report.lexical.repeatability == 1.0
    assert report.semantic.repeatability == 1.0
    assert report.hybrid.repeatability == 1.0
    assert 0 <= report.hybrid.mean_reciprocal_rank <= 1
