"""FTS5 lexical search with deterministic ranking and exact citations."""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Literal

from apollo.document.models import Citation, Span
from apollo.retrieval.models import RetrievalResult
from apollo.storage.database import ApolloDatabase

SearchField = Literal["all", "title", "heading", "body", "tags", "aliases", "path"]
STOPWORDS = {
    "a",
    "an",
    "and",
    "before",
    "did",
    "does",
    "for",
    "from",
    "how",
    "is",
    "it",
    "of",
    "or",
    "should",
    "that",
    "the",
    "to",
    "was",
    "what",
    "when",
    "which",
    "why",
    "with",
}


class LexicalSearch:
    def __init__(self, database: ApolloDatabase) -> None:
        self.database = database

    def search(
        self,
        query: str,
        *,
        limit: int = 10,
        path_filter: str | None = None,
        field: SearchField = "all",
    ) -> list[RetrievalResult]:
        if limit < 1:
            raise ValueError("limit must be positive")
        match_query = self.interpret_query(query, field)
        sql = """
        SELECT document_id,note_id,normalized_path,title,heading,body,tags,aliases,
               bm25(search_fts,0.0,0.0,2.0,8.0,5.0,1.0,4.0,6.0) AS score,
               snippet(search_fts,5,'[',']',' … ',24) AS excerpt
        FROM search_fts
        WHERE search_fts MATCH ?
        """
        parameters: list[object] = [match_query]
        if path_filter:
            sql += " AND normalized_path LIKE ? ESCAPE '\\'"
            parameters.append(self.path_pattern(path_filter))
        sql += " ORDER BY score ASC, normalized_path COLLATE NOCASE ASC, document_id ASC LIMIT ?"
        parameters.append(limit)
        try:
            with self.database.connect() as connection:
                rows = connection.execute(sql, parameters).fetchall()
                return [self._result(connection, row, query) for row in rows]
        except sqlite3.OperationalError as error:
            raise ValueError(f"Invalid lexical query: {query}") from error

    @staticmethod
    def interpret_query(query: str, field: SearchField = "all") -> str:
        stripped = query.strip()
        if not stripped:
            raise ValueError("query must not be empty")
        phrases = re.findall(r'"([^"]+)"', stripped)
        if phrases:
            terms = [f'"{phrase.replace(chr(34), "")}"' for phrase in phrases]
        else:
            words = re.findall(r"[\w/-]+", stripped.casefold(), re.UNICODE)
            meaningful = [word for word in words if word not in STOPWORDS and len(word) > 1]
            terms = [f'"{word}"' for word in meaningful or words]
        expression = " OR ".join(terms)
        if field != "all":
            return f"{field}:({expression})"
        return expression

    @staticmethod
    def path_pattern(path_filter: str) -> str:
        escaped = path_filter.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        return f"%{escaped}%"

    @staticmethod
    def _result(connection: sqlite3.Connection, row: sqlite3.Row, query: str) -> RetrievalResult:
        citation_row = connection.execute(
            "SELECT * FROM citations WHERE target_id=? ORDER BY target_type LIMIT 1",
            (str(row["document_id"]),),
        ).fetchone()
        if citation_row is None:
            raise RuntimeError(f"Missing citation for document {row['document_id']}")
        citation = Citation(
            id=str(citation_row["id"]),
            note_id=str(citation_row["note_id"]),
            normalized_path=str(citation_row["normalized_path"]),
            heading_path=json.loads(str(citation_row["heading_path_json"])),
            block_id=citation_row["block_id"],
            internal_block_id=citation_row["internal_block_id"],
            span=Span(
                line_start=int(citation_row["line_start"]),
                line_end=int(citation_row["line_end"]),
                character_start=int(citation_row["char_start"]),
                character_end=int(citation_row["char_end"]),
                byte_start=int(citation_row["byte_start"]),
                byte_end=int(citation_row["byte_end"]),
            ),
        )
        field = LexicalSearch._matched_field(row, query)
        return RetrievalResult(
            note_id=str(row["note_id"]),
            document_id=str(row["document_id"]),
            normalized_path=str(row["normalized_path"]),
            title=str(row["title"]),
            excerpt=str(row["excerpt"] or row["body"]),
            matched_field=field,
            lexical_score=float(row["score"]),
            citation=citation,
            metadata={
                "heading": str(row["heading"]),
                "tags": str(row["tags"]),
                "aliases": str(row["aliases"]),
            },
        )

    @staticmethod
    def _matched_field(
        row: sqlite3.Row, query: str
    ) -> Literal["title", "heading", "body", "tags", "aliases", "path"]:
        terms = [term for term in re.findall(r"[\w/-]+", query.casefold()) if term not in STOPWORDS]
        fields: tuple[tuple[str, str], ...] = (
            ("title", str(row["title"])),
            ("heading", str(row["heading"])),
            ("tags", str(row["tags"])),
            ("aliases", str(row["aliases"])),
            ("path", str(row["normalized_path"])),
            ("body", str(row["body"])),
        )
        for name, value in fields:
            if any(term in value.casefold() for term in terms):
                return name  # type: ignore[return-value]
        return "body"
