"""Resolve links and materialize a deterministic typed graph in SQLite."""

from __future__ import annotations

import json
import posixpath
import sqlite3
from collections import defaultdict
from pathlib import PurePosixPath

from apollo.document.identifiers import stable_id
from apollo.knowledge.models import GraphEdgeType, GraphNodeType, ResolutionStatus

MARKDOWN_EXTENSIONS = {"", ".md", ".markdown"}


class GraphBuilder:
    """Build a reproducible graph without silently resolving ambiguous references."""

    def rebuild(self, connection: sqlite3.Connection, run_id: str) -> None:
        connection.execute("DELETE FROM graph_edges")
        connection.execute("DELETE FROM graph_nodes")
        connection.execute(
            "DELETE FROM indexing_findings WHERE run_id=? AND code LIKE 'link_%'", (run_id,)
        )

        notes = connection.execute(
            "SELECT id,normalized_path,title FROM notes ORDER BY normalized_path COLLATE NOCASE"
        ).fetchall()
        by_path: dict[str, list[sqlite3.Row]] = defaultdict(list)
        by_stem: dict[str, list[sqlite3.Row]] = defaultdict(list)
        by_alias: dict[str, list[sqlite3.Row]] = defaultdict(list)
        for note in notes:
            path = str(note["normalized_path"])
            by_path[path.casefold()].append(note)
            by_stem[PurePosixPath(path).stem.casefold()].append(note)
        for alias in connection.execute(
            "SELECT a.alias,n.id,n.normalized_path,n.title FROM aliases a "
            "JOIN notes n ON n.id=a.note_id ORDER BY a.alias,n.normalized_path"
        ):
            by_alias[str(alias["alias"]).casefold()].append(alias)

        for note in notes:
            self._node(
                connection,
                str(note["id"]),
                GraphNodeType.NOTE,
                str(note["id"]),
                str(note["title"]),
                {"path": str(note["normalized_path"])},
            )
        self._structural_nodes(connection)

        links = connection.execute("SELECT * FROM links ORDER BY note_id,char_start,id").fetchall()
        for link in links:
            self._resolve_link(connection, link, by_path, by_stem, by_alias, run_id)

    def _structural_nodes(self, connection: sqlite3.Connection) -> None:
        for heading in connection.execute(
            "SELECT id,note_id,parent_heading_id,text,heading_path_json FROM headings "
            "ORDER BY note_id,line_start,id"
        ):
            heading_id = str(heading["id"])
            note_id = str(heading["note_id"])
            self._node(
                connection,
                heading_id,
                GraphNodeType.HEADING,
                note_id,
                str(heading["text"]),
                {"heading_path": json.loads(str(heading["heading_path_json"]))},
            )
            self._edge(connection, note_id, heading_id, GraphEdgeType.CONTAINS_HEADING)
            if heading["parent_heading_id"]:
                self._edge(
                    connection,
                    str(heading["parent_heading_id"]),
                    heading_id,
                    GraphEdgeType.PARENT_HEADING,
                )
        for block in connection.execute(
            "SELECT id,note_id,heading_id,block_type FROM blocks ORDER BY note_id,line_start,id"
        ):
            block_id = str(block["id"])
            note_id = str(block["note_id"])
            self._node(
                connection,
                block_id,
                GraphNodeType.BLOCK,
                note_id,
                str(block["block_type"]),
                {},
            )
            parent = str(block["heading_id"] or note_id)
            self._edge(connection, parent, block_id, GraphEdgeType.CONTAINS_BLOCK)
        for tag in connection.execute("SELECT id,value FROM tags ORDER BY value COLLATE NOCASE"):
            tag_id = str(tag["id"])
            self._node(connection, tag_id, GraphNodeType.TAG, None, str(tag["value"]), {})
        for relation in connection.execute(
            "SELECT note_id,tag_id FROM note_tags GROUP BY note_id,tag_id ORDER BY note_id,tag_id"
        ):
            self._edge(
                connection,
                str(relation["note_id"]),
                str(relation["tag_id"]),
                GraphEdgeType.TAGGED_WITH,
            )
        for alias in connection.execute(
            "SELECT note_id,alias FROM aliases ORDER BY note_id,alias COLLATE NOCASE"
        ):
            alias_value = str(alias["alias"])
            alias_id = stable_id("alias", str(alias["note_id"]), alias_value.casefold())
            self._node(
                connection,
                alias_id,
                GraphNodeType.ALIAS,
                str(alias["note_id"]),
                alias_value,
                {},
            )
            self._edge(
                connection,
                str(alias["note_id"]),
                alias_id,
                GraphEdgeType.HAS_ALIAS,
            )

    def _resolve_link(
        self,
        connection: sqlite3.Connection,
        link: sqlite3.Row,
        by_path: dict[str, list[sqlite3.Row]],
        by_stem: dict[str, list[sqlite3.Row]],
        by_alias: dict[str, list[sqlite3.Row]],
        run_id: str,
    ) -> None:
        source_note_id = str(link["note_id"])
        source_path_row = connection.execute(
            "SELECT normalized_path FROM notes WHERE id=?", (source_note_id,)
        ).fetchone()
        source_path = str(source_path_row["normalized_path"])
        target = str(link["target"])
        extension = PurePosixPath(target).suffix.casefold()
        embedded = bool(link["embedded"])
        if extension not in MARKDOWN_EXTENSIONS:
            node_id = stable_id("attachment", target.casefold())
            self._node(
                connection,
                node_id,
                GraphNodeType.ATTACHMENT,
                None,
                target,
                {"target": target},
            )
            self._edge(
                connection,
                source_note_id,
                node_id,
                GraphEdgeType.EMBEDS if embedded else GraphEdgeType.UNRESOLVED_REFERENCE,
                {"link_id": str(link["id"])},
            )
            self._update_resolution(connection, str(link["id"]), None, ResolutionStatus.ATTACHMENT)
            return

        candidates = self._candidates(source_path, target, by_path, by_stem, by_alias)
        if len(candidates) != 1:
            status = ResolutionStatus.AMBIGUOUS if candidates else ResolutionStatus.UNRESOLVED
            node_id = stable_id("unresolved", target.casefold(), status.value)
            self._node(
                connection,
                node_id,
                GraphNodeType.UNRESOLVED_NOTE,
                None,
                target or source_path,
                {"status": status.value, "candidate_count": len(candidates)},
            )
            self._edge(
                connection,
                source_note_id,
                node_id,
                GraphEdgeType.UNRESOLVED_REFERENCE,
                {"link_id": str(link["id"]), "status": status.value},
            )
            self._update_resolution(connection, str(link["id"]), None, status)
            connection.execute(
                "INSERT INTO indexing_findings(run_id,note_id,code,severity,message,details_json) "
                "VALUES(?,?,?,?,?,?)",
                (
                    run_id,
                    source_note_id,
                    f"link_{status.value}",
                    "warning",
                    "Link target could not be resolved uniquely.",
                    json.dumps({"link_id": str(link["id"]), "candidate_count": len(candidates)}),
                ),
            )
            return

        target_note = candidates[0]
        target_note_id = str(target_note["id"])
        target_node_id = target_note_id
        edge_type = GraphEdgeType.EMBEDS if embedded else GraphEdgeType.LINKS_TO_NOTE
        fragment = str(link["fragment"] or "")
        if fragment.startswith("^"):
            block = connection.execute(
                "SELECT id FROM blocks WHERE note_id=? AND explicit_block_id=?",
                (target_note_id, fragment[1:]),
            ).fetchone()
            if block:
                target_node_id = str(block["id"])
                edge_type = GraphEdgeType.LINKS_TO_BLOCK
        elif fragment:
            normalized_fragment = fragment.casefold().replace("-", " ")
            heading_rows = connection.execute(
                "SELECT id,text FROM headings WHERE note_id=? ORDER BY line_start",
                (target_note_id,),
            ).fetchall()
            matched = [
                row
                for row in heading_rows
                if str(row["text"]).casefold().replace("-", " ") == normalized_fragment
            ]
            if len(matched) == 1:
                target_node_id = str(matched[0]["id"])
                edge_type = GraphEdgeType.LINKS_TO_HEADING
        self._edge(
            connection,
            source_note_id,
            target_node_id,
            edge_type,
            {"link_id": str(link["id"])},
        )
        self._update_resolution(
            connection, str(link["id"]), target_note_id, ResolutionStatus.RESOLVED
        )

    @staticmethod
    def _candidates(
        source_path: str,
        target: str,
        by_path: dict[str, list[sqlite3.Row]],
        by_stem: dict[str, list[sqlite3.Row]],
        by_alias: dict[str, list[sqlite3.Row]],
    ) -> list[sqlite3.Row]:
        if not target:
            return by_path.get(source_path.casefold(), [])
        cleaned = target.replace("\\", "/")
        suffix = PurePosixPath(cleaned).suffix.casefold()
        with_extension = cleaned if suffix in {".md", ".markdown"} else f"{cleaned}.md"
        if cleaned.startswith("./") or cleaned.startswith("../"):
            parent = str(PurePosixPath(source_path).parent)
            resolved = posixpath.normpath(posixpath.join(parent, with_extension))
            return by_path.get(resolved.casefold(), [])
        direct = by_path.get(with_extension.casefold(), [])
        if direct:
            return direct
        key = PurePosixPath(cleaned).stem.casefold()
        combined: dict[str, sqlite3.Row] = {}
        for row in [*by_stem.get(key, []), *by_alias.get(cleaned.casefold(), [])]:
            combined[str(row["id"])] = row
        return sorted(combined.values(), key=lambda row: str(row["normalized_path"]).casefold())

    @staticmethod
    def _node(
        connection: sqlite3.Connection,
        node_id: str,
        node_type: GraphNodeType,
        note_id: str | None,
        label: str,
        properties: dict[str, object],
    ) -> None:
        connection.execute(
            "INSERT OR REPLACE INTO graph_nodes VALUES(?,?,?,?,?)",
            (node_id, node_type.value, note_id, label, json.dumps(properties, sort_keys=True)),
        )

    @staticmethod
    def _edge(
        connection: sqlite3.Connection,
        source_id: str,
        target_id: str,
        edge_type: GraphEdgeType,
        properties: dict[str, object] | None = None,
    ) -> None:
        properties = properties or {}
        properties_json = json.dumps(properties, sort_keys=True)
        edge_id = stable_id("edge", source_id, edge_type.value, target_id, properties_json)
        connection.execute(
            "INSERT OR REPLACE INTO graph_edges VALUES(?,?,?,?,?)",
            (edge_id, source_id, target_id, edge_type.value, properties_json),
        )

    @staticmethod
    def _update_resolution(
        connection: sqlite3.Connection,
        link_id: str,
        resolved_note_id: str | None,
        status: ResolutionStatus,
    ) -> None:
        connection.execute(
            "UPDATE links SET resolved_note_id=?,resolution_status=? WHERE id=?",
            (resolved_note_id, status.value, link_id),
        )
