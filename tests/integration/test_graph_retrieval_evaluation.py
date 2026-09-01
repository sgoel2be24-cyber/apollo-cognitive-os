from __future__ import annotations

import shutil
from pathlib import Path

from apollo.citations.validator import CitationValidator
from apollo.core.config import ApolloSettings, PrivacySettings
from apollo.evaluation.runner import RetrievalEvaluator
from apollo.indexing.indexer import VaultIndexer
from apollo.retrieval.search import LexicalSearch
from apollo.storage.database import ApolloDatabase


def indexed_fixture(
    fixture_vault: Path, tmp_path: Path
) -> tuple[Path, ApolloSettings, ApolloDatabase]:
    vault = tmp_path / "vault"
    shutil.copytree(fixture_vault, vault)
    settings = ApolloSettings(
        vault_path=vault,
        data_path=tmp_path / "data",
        privacy=PrivacySettings(excluded_paths=["Excluded", ".git", ".obsidian"]),
    )
    database = ApolloDatabase(tmp_path / "data" / "apollo.db", vault)
    VaultIndexer(settings, database).index(rebuild=True)
    return vault, settings, database


def graph_snapshot(database: ApolloDatabase) -> tuple[list[tuple[str, ...]], list[tuple[str, ...]]]:
    with database.connect() as connection:
        nodes = [
            tuple(str(value) for value in row)
            for row in connection.execute(
                "SELECT id,node_type,coalesce(note_id,''),label,properties_json "
                "FROM graph_nodes ORDER BY id"
            )
        ]
        edges = [
            tuple(str(value) for value in row)
            for row in connection.execute(
                "SELECT id,source_id,target_id,edge_type,properties_json "
                "FROM graph_edges ORDER BY id"
            )
        ]
    return nodes, edges


def test_fts_queries_ranking_filters_and_citations(fixture_vault: Path, tmp_path: Path) -> None:
    _vault, _settings, database = indexed_fixture(fixture_vault, tmp_path)
    search = LexicalSearch(database)
    results = search.search('"offline reliability"', limit=5)
    assert results
    assert results[0].normalized_path == "Projects/Aurora Garden.md"
    assert results[0].citation.span.line_start > 0
    assert results == search.search('"offline reliability"', limit=5)
    filtered = search.search("workflow", path_filter="Projects/", limit=10)
    assert filtered and all(result.normalized_path.startswith("Projects/") for result in filtered)
    assert search.search("Aurora", field="title", limit=5)
    assert search.search("Project Aurora", field="aliases", limit=5)


def test_citation_validation_and_graph_reproducibility(fixture_vault: Path, tmp_path: Path) -> None:
    vault, settings, database = indexed_fixture(fixture_vault, tmp_path)
    validation = CitationValidator(database, vault).validate()
    assert validation.checked > 0
    assert validation.invalid == 0
    first = graph_snapshot(database)
    VaultIndexer(settings, database).index(rebuild=True)
    second = graph_snapshot(database)
    assert first == second
    assert first[0] and first[1]


def test_ambiguous_and_unresolved_links_are_not_silently_resolved(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    (vault / "A").mkdir(parents=True)
    (vault / "B").mkdir()
    (vault / "A" / "Same.md").write_text("# A\n", encoding="utf-8")
    (vault / "B" / "Same.md").write_text("# B\n", encoding="utf-8")
    (vault / "Source.md").write_text("# Source\n\n[[Same]] and [[Missing]]\n", encoding="utf-8")
    settings = ApolloSettings(vault_path=vault, data_path=tmp_path / "data")
    database = ApolloDatabase(tmp_path / "data" / "apollo.db", vault)
    VaultIndexer(settings, database).index()
    with database.connect() as connection:
        statuses = {
            str(row["target"]): str(row["resolution_status"])
            for row in connection.execute("SELECT target,resolution_status FROM links")
        }
    assert statuses == {"Same": "ambiguous", "Missing": "unresolved"}


def test_relative_heading_and_block_links_resolve_deterministically(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    (vault / "Folder").mkdir(parents=True)
    (vault / "Target.md").write_text("# Target\n\n## Part\n\nEvidence ^proof\n", encoding="utf-8")
    (vault / "Folder" / "Source.md").write_text(
        "# Source\n\n[part](../Target.md#Part) [[../Target#^proof]]\n", encoding="utf-8"
    )
    settings = ApolloSettings(vault_path=vault, data_path=tmp_path / "data")
    database = ApolloDatabase(tmp_path / "data" / "apollo.db", vault)
    VaultIndexer(settings, database).index()
    with database.connect() as connection:
        edge_types = [
            str(row[0])
            for row in connection.execute(
                "SELECT edge_type FROM graph_edges "
                "WHERE edge_type LIKE 'links_to_%' ORDER BY edge_type"
            )
        ]
    assert edge_types == ["links_to_block", "links_to_heading"]


def test_public_retrieval_evaluation_is_measured(fixture_vault: Path, tmp_path: Path) -> None:
    _vault, _settings, database = indexed_fixture(fixture_vault, tmp_path)
    corpus = Path(__file__).resolve().parents[2] / "evals" / "public" / "retrieval-v1.json"
    report = RetrievalEvaluator(LexicalSearch(database)).run(corpus, k=5)
    assert report.metrics.question_count == 20
    assert report.metrics.repeatability == 1.0
    assert 0 <= report.metrics.hit_rate_at_k <= 1
    assert report.metrics.mean_latency_ms >= 0


def test_graph_foreign_keys_are_valid(fixture_vault: Path, tmp_path: Path) -> None:
    _vault, _settings, database = indexed_fixture(fixture_vault, tmp_path)
    with database.connect() as connection:
        failures = connection.execute("PRAGMA foreign_key_check").fetchall()
        graph_types = {
            str(row[0]) for row in connection.execute("SELECT DISTINCT edge_type FROM graph_edges")
        }
    assert failures == []
    assert "contains_heading" in graph_types
    assert "contains_block" in graph_types
