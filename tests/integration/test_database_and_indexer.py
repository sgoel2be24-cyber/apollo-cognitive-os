from __future__ import annotations

import hashlib
import shutil
import sqlite3
from pathlib import Path

import pytest

from apollo.core.config import ApolloSettings, PrivacySettings
from apollo.document.parser import MarkdownParser
from apollo.indexing.indexer import VaultIndexer
from apollo.storage.database import DATABASE_SCHEMA_VERSION, ApolloDatabase


def settings_for(vault: Path, data: Path) -> ApolloSettings:
    return ApolloSettings(
        vault_path=vault,
        data_path=data,
        sandbox_path=data / "sandbox",
        privacy=PrivacySettings(excluded_paths=["Excluded", ".git", ".obsidian"]),
    )


def database_counts(path: Path) -> dict[str, int]:
    tables = ["notes", "headings", "blocks", "links", "tags", "aliases", "citations"]
    with sqlite3.connect(path) as connection:
        return {
            table: int(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
            for table in tables
        }


def logical_snapshot(path: Path) -> dict[str, list[tuple[object, ...]]]:
    queries = {
        "notes": (
            "SELECT id,normalized_path,title,source_sha256,size_bytes,frontmatter_json,"
            "parsed_json FROM notes ORDER BY id"
        ),
        "headings": "SELECT * FROM headings ORDER BY id",
        "blocks": "SELECT * FROM blocks ORDER BY id",
        "links": "SELECT * FROM links ORDER BY id",
        "tags": "SELECT * FROM tags ORDER BY id",
        "note_tags": "SELECT * FROM note_tags ORDER BY note_id,tag_id,char_start",
        "aliases": "SELECT * FROM aliases ORDER BY note_id,alias",
        "citations": "SELECT * FROM citations ORDER BY id",
        "graph_nodes": "SELECT * FROM graph_nodes ORDER BY id",
        "graph_edges": "SELECT * FROM graph_edges ORDER BY id",
        "search": (
            "SELECT document_id,note_id,normalized_path,title,heading,body,tags,aliases "
            "FROM search_fts ORDER BY document_id"
        ),
    }
    with sqlite3.connect(path) as connection:
        return {
            name: [tuple(row) for row in connection.execute(sql)] for name, sql in queries.items()
        }


def tree_hashes(root: Path) -> dict[str, str]:
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in root.rglob("*")
        if path.is_file()
    }


def test_database_initialization_and_version(tmp_path: Path) -> None:
    database = ApolloDatabase(tmp_path / "apollo.db")
    database.initialize()
    assert database.schema_version() == DATABASE_SCHEMA_VERSION


def test_database_rejects_location_inside_vault(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    with pytest.raises(ValueError, match="outside"):
        ApolloDatabase(vault / "apollo.db", vault)


def test_full_then_unchanged_incremental_index(fixture_vault: Path, tmp_path: Path) -> None:
    copied = tmp_path / "vault"
    shutil.copytree(fixture_vault, copied)
    settings = settings_for(copied, tmp_path / "data")
    database = ApolloDatabase(tmp_path / "data" / "apollo.db", copied)
    indexer = VaultIndexer(settings, database)
    before = tree_hashes(copied)
    first = indexer.index(rebuild=True)
    second = indexer.index()
    assert first.parsed_files == first.scanned_files
    assert second.parsed_files == 0
    assert second.unchanged_files == second.scanned_files
    assert tree_hashes(copied) == before


def test_incremental_add_update_delete_and_full_equivalence(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "one.md").write_text("# One\n\nOriginal\n", encoding="utf-8")
    settings = settings_for(vault, tmp_path / "incremental")
    incremental_path = tmp_path / "incremental" / "apollo.db"
    indexer = VaultIndexer(settings, ApolloDatabase(incremental_path, vault))
    first = indexer.index()
    assert first.added_files == 1

    (vault / "one.md").write_text("# One\n\nUpdated #tag\n", encoding="utf-8")
    (vault / "two.md").write_text("# Two\n\n[[One]]\n", encoding="utf-8")
    changed = indexer.index()
    assert changed.updated_files == 1
    assert changed.added_files == 1

    (vault / "one.md").unlink()
    deleted = indexer.index()
    assert deleted.removed_files == 1

    full_path = tmp_path / "full" / "apollo.db"
    full = VaultIndexer(
        settings_for(vault, tmp_path / "full"), ApolloDatabase(full_path, vault)
    ).index(rebuild=True)
    assert full.parsed_files == 1
    assert database_counts(incremental_path) == database_counts(full_path)
    assert logical_snapshot(incremental_path) == logical_snapshot(full_path)


def test_incremental_rename_is_inferred_by_identical_content(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    original = vault / "Original.md"
    original.write_text("# Stable\n\nContent\n", encoding="utf-8")
    database = ApolloDatabase(tmp_path / "data" / "apollo.db", vault)
    indexer = VaultIndexer(settings_for(vault, tmp_path / "data"), database)
    indexer.index()
    original.rename(vault / "Moved.md")
    result = indexer.index()
    assert result.renamed_files == 1
    assert result.added_files == 0
    assert result.removed_files == 0


class FailingParser(MarkdownParser):
    def parse(self, normalized_path: str, source: str):  # type: ignore[no-untyped-def]
        if normalized_path == "bad.md":
            raise RuntimeError("synthetic parser failure")
        return super().parse(normalized_path, source)


def test_indexing_transaction_rolls_back_on_parser_failure(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "good.md").write_text("# Good\n", encoding="utf-8")
    (vault / "bad.md").write_text("# Bad\n", encoding="utf-8")
    database = ApolloDatabase(tmp_path / "data" / "apollo.db", vault)
    indexer = VaultIndexer(settings_for(vault, tmp_path / "data"), database, FailingParser())
    with pytest.raises(RuntimeError, match="synthetic parser failure"):
        indexer.index()
    with database.connect() as connection:
        assert connection.execute("SELECT COUNT(*) FROM notes").fetchone()[0] == 0
