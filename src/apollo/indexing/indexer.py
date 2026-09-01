"""Deterministic transactional indexer for parsed vault notes."""

from __future__ import annotations

import json
import sqlite3
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from apollo.core.config import ApolloSettings
from apollo.document.identifiers import stable_id
from apollo.document.models import Citation, ParsedNote
from apollo.document.parser import MarkdownParser
from apollo.knowledge.graph import GraphBuilder
from apollo.storage.database import ApolloDatabase
from apollo.vault.inventory import inventory_vault


class IndexStats(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: str
    status: Literal["completed", "failed"]
    scanned_files: int = Field(ge=0)
    parsed_files: int = Field(ge=0)
    unchanged_files: int = Field(ge=0)
    added_files: int = Field(ge=0)
    updated_files: int = Field(ge=0)
    removed_files: int = Field(ge=0)
    renamed_files: int = Field(ge=0)
    warnings: int = Field(ge=0)
    errors: int = Field(ge=0)
    duration_ms: int = Field(ge=0)


class VaultIndexer:
    def __init__(
        self,
        settings: ApolloSettings,
        database: ApolloDatabase,
        parser: MarkdownParser | None = None,
    ) -> None:
        if not settings.read_only:
            raise ValueError("Phase 1 indexing requires read_only=true")
        self.settings = settings
        self.database = database
        self.parser = parser or MarkdownParser()

    def index(self, *, rebuild: bool = False) -> IndexStats:
        started = time.perf_counter()
        inventory = inventory_vault(self.settings)
        markdown_records = [record for record in inventory.records if record.is_markdown]
        root = self.settings.vault_path.resolve()
        vault_fingerprint = inventory.vault_root_sha256
        vault_id = stable_id("vault", vault_fingerprint)
        run_seed = "|".join(
            f"{record.normalized_path}:{record.sha256}" for record in markdown_records
        )
        run_id = stable_id("index_run", vault_id, run_seed, "rebuild" if rebuild else "incremental")
        now = datetime.now(UTC).isoformat()
        parsed = unchanged = added = updated = removed = renamed = warnings = errors = 0

        self.database.initialize()
        try:
            with self.database.transaction() as connection:
                connection.execute(
                    "INSERT OR IGNORE INTO vaults(id,name,root_fingerprint,created_at) "
                    "VALUES(?,?,?,?)",
                    (vault_id, root.name, vault_fingerprint, now),
                )
                connection.execute(
                    "INSERT OR IGNORE INTO index_runs(id,vault_id,started_at,status) "
                    "VALUES(?,?,?,'running')",
                    (run_id, vault_id, now),
                )
                connection.execute(
                    "UPDATE index_runs SET started_at=?,completed_at=NULL,status='running' "
                    "WHERE id=?",
                    (now, run_id),
                )
                if rebuild:
                    connection.execute("DELETE FROM search_fts")
                    connection.execute("DELETE FROM notes")
                    connection.execute("DELETE FROM files")
                    connection.execute("DELETE FROM graph_edges")
                    connection.execute("DELETE FROM graph_nodes")

                existing_rows = connection.execute(
                    "SELECT normalized_path,note_id,sha256 FROM files"
                ).fetchall()
                existing = {str(row["normalized_path"]): row for row in existing_rows}
                current_paths = {record.normalized_path for record in markdown_records}
                removed_paths = sorted(set(existing) - current_paths, key=str.casefold)
                new_records = [
                    record for record in markdown_records if record.normalized_path not in existing
                ]
                removed_by_hash: dict[str, list[str]] = {}
                for path in removed_paths:
                    removed_by_hash.setdefault(str(existing[path]["sha256"]), []).append(path)

                renamed_new_paths: set[str] = set()
                renamed_old_paths: set[str] = set()
                for record in new_records:
                    candidates = removed_by_hash.get(record.sha256, [])
                    if len(candidates) == 1:
                        renamed += 1
                        renamed_new_paths.add(record.normalized_path)
                        renamed_old_paths.add(candidates[0])

                for old_path in removed_paths:
                    old_note_id = str(existing[old_path]["note_id"])
                    connection.execute("DELETE FROM search_fts WHERE note_id = ?", (old_note_id,))
                    connection.execute("DELETE FROM notes WHERE normalized_path = ?", (old_path,))
                    connection.execute("DELETE FROM files WHERE normalized_path = ?", (old_path,))
                    if old_path not in renamed_old_paths:
                        removed += 1

                for record in markdown_records:
                    prior = existing.get(record.normalized_path)
                    if prior is not None and str(prior["sha256"]) == record.sha256:
                        unchanged += 1
                        continue
                    source = (
                        (root / Path(record.normalized_path))
                        .read_bytes()
                        .decode("utf-8", errors="strict")
                    )
                    parsed_note = self.parser.parse(record.normalized_path, source)
                    self._replace_note(connection, parsed_note, record.modified_at_ns, run_id)
                    parsed += 1
                    if prior is None:
                        if record.normalized_path not in renamed_new_paths:
                            added += 1
                    else:
                        updated += 1

                connection.execute(
                    "DELETE FROM tags WHERE id NOT IN (SELECT DISTINCT tag_id FROM note_tags)"
                )
                GraphBuilder().rebuild(connection, run_id)
                warnings = int(
                    connection.execute(
                        "SELECT COUNT(*) FROM indexing_findings "
                        "WHERE run_id=? AND severity='warning'",
                        (run_id,),
                    ).fetchone()[0]
                )
                errors = int(
                    connection.execute(
                        "SELECT COUNT(*) FROM indexing_findings "
                        "WHERE run_id=? AND severity='error'",
                        (run_id,),
                    ).fetchone()[0]
                )

                duration_ms = int((time.perf_counter() - started) * 1000)
                completed = datetime.now(UTC).isoformat()
                values = (
                    completed,
                    len(markdown_records),
                    parsed,
                    unchanged,
                    added,
                    updated,
                    removed,
                    renamed,
                    warnings,
                    errors,
                    duration_ms,
                    run_id,
                )
                connection.execute(
                    """UPDATE index_runs SET completed_at=?,status='completed',scanned_files=?,
                    parsed_files=?,unchanged_files=?,added_files=?,updated_files=?,removed_files=?,
                    renamed_files=?,warnings=?,errors=?,duration_ms=? WHERE id=?""",
                    values,
                )
            return IndexStats(
                run_id=run_id,
                status="completed",
                scanned_files=len(markdown_records),
                parsed_files=parsed,
                unchanged_files=unchanged,
                added_files=added,
                updated_files=updated,
                removed_files=removed,
                renamed_files=renamed,
                warnings=warnings,
                errors=errors,
                duration_ms=int((time.perf_counter() - started) * 1000),
            )
        except Exception:
            raise

    def _replace_note(
        self,
        connection: sqlite3.Connection,
        parsed: ParsedNote,
        modified_at_ns: int,
        run_id: str,
    ) -> None:
        note = parsed.note
        prior = connection.execute(
            "SELECT id FROM notes WHERE normalized_path = ?", (note.normalized_path,)
        ).fetchone()
        if prior is not None:
            connection.execute("DELETE FROM search_fts WHERE note_id = ?", (str(prior["id"]),))
        connection.execute("DELETE FROM notes WHERE normalized_path = ?", (note.normalized_path,))
        frontmatter_json = (
            json.dumps(note.frontmatter.data, sort_keys=True, ensure_ascii=False)
            if note.frontmatter
            else None
        )
        connection.execute(
            "INSERT INTO notes VALUES(?,?,?,?,?,?,?)",
            (
                note.id,
                note.normalized_path,
                note.title,
                note.source_sha256,
                note.size_bytes,
                frontmatter_json,
                note.model_dump_json(),
            ),
        )
        connection.execute(
            "INSERT OR REPLACE INTO files VALUES(?,?,?,?,?,?)",
            (
                note.normalized_path,
                note.id,
                note.source_sha256,
                note.size_bytes,
                modified_at_ns,
                run_id,
            ),
        )
        if note.frontmatter:
            for key, value in sorted(note.frontmatter.data.items()):
                connection.execute(
                    "INSERT INTO note_metadata VALUES(?,?,?)",
                    (note.id, str(key), json.dumps(value, sort_keys=True, ensure_ascii=False)),
                )
        for heading in note.headings:
            connection.execute(
                "INSERT INTO headings VALUES(?,?,?,?,?,?,?,?,?,?)",
                (
                    heading.id,
                    note.id,
                    heading.parent_heading_id,
                    heading.level,
                    heading.text,
                    json.dumps(heading.path, ensure_ascii=False),
                    heading.span.line_start,
                    heading.span.line_end,
                    heading.span.character_start,
                    heading.span.character_end,
                ),
            )
            self._insert_citation(connection, heading.citation, "heading", heading.id)
            connection.execute(
                "INSERT INTO search_fts VALUES(?,?,?,?,?,?,?,?)",
                (
                    heading.id,
                    note.id,
                    note.normalized_path,
                    note.title,
                    heading.text,
                    "",
                    "",
                    " ".join(note.aliases),
                ),
            )
        tag_values = " ".join(sorted({tag.value for tag in note.tags}, key=str.casefold))
        aliases = " ".join(note.aliases)
        for block in note.blocks:
            connection.execute(
                "INSERT INTO blocks VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    block.id,
                    note.id,
                    block.heading_id,
                    block.block_type.value,
                    block.text,
                    block.explicit_block_id,
                    block.task_completed,
                    block.language,
                    block.span.line_start,
                    block.span.line_end,
                    block.span.character_start,
                    block.span.character_end,
                ),
            )
            self._insert_citation(connection, block.citation, "block", block.id)
            connection.execute(
                "INSERT INTO search_fts VALUES(?,?,?,?,?,?,?,?)",
                (
                    block.id,
                    note.id,
                    note.normalized_path,
                    note.title,
                    " / ".join(block.heading_path),
                    block.text,
                    tag_values,
                    aliases,
                ),
            )
        for link in note.links:
            connection.execute(
                "INSERT INTO links(id,note_id,source_block_id,kind,target,display_text,fragment,"
                "embedded,line_start,char_start,char_end) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (
                    link.id,
                    note.id,
                    link.source_block_id,
                    link.kind.value,
                    link.target,
                    link.display_text,
                    link.fragment,
                    link.embedded,
                    link.span.line_start,
                    link.span.character_start,
                    link.span.character_end,
                ),
            )
        for tag in note.tags:
            tag_id = stable_id("tag", tag.value.casefold())
            connection.execute("INSERT OR IGNORE INTO tags VALUES(?,?)", (tag_id, tag.value))
            connection.execute(
                "INSERT INTO note_tags VALUES(?,?,?,?)",
                (note.id, tag_id, tag.span.line_start, tag.span.character_start),
            )
        for alias in note.aliases:
            connection.execute("INSERT INTO aliases VALUES(?,?)", (note.id, alias))
        for finding in note.findings:
            connection.execute(
                "INSERT INTO indexing_findings(run_id,note_id,code,severity,message) "
                "VALUES(?,?,?,?,?)",
                (run_id, note.id, finding.code, finding.severity, finding.message),
            )
        self._insert_citation(connection, note.citation, "note", note.id)
        connection.execute(
            "INSERT INTO search_fts VALUES(?,?,?,?,?,?,?,?)",
            (
                note.id,
                note.id,
                note.normalized_path,
                note.title,
                "",
                "",
                tag_values,
                aliases,
            ),
        )

    @staticmethod
    def _insert_citation(
        connection: sqlite3.Connection, citation: Citation, target_type: str, target_id: str
    ) -> None:
        connection.execute(
            "INSERT INTO citations VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                citation.id,
                citation.note_id,
                target_type,
                target_id,
                citation.normalized_path,
                json.dumps(citation.heading_path, ensure_ascii=False),
                citation.block_id,
                citation.internal_block_id,
                citation.span.line_start,
                citation.span.line_end,
                citation.span.character_start,
                citation.span.character_end,
                citation.span.byte_start,
                citation.span.byte_end,
            ),
        )
