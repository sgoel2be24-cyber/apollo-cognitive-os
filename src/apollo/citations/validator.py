"""Validate indexed citation spans without modifying source notes."""

from __future__ import annotations

import hashlib
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from apollo.storage.database import ApolloDatabase


class CitationValidation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    checked: int = Field(ge=0)
    valid: int = Field(ge=0)
    invalid: int = Field(ge=0)
    source_mismatches: int = Field(ge=0)


class CitationValidator:
    def __init__(self, database: ApolloDatabase, vault_path: Path) -> None:
        self.database = database
        self.vault_path = vault_path.resolve()

    def validate(self) -> CitationValidation:
        checked = valid = invalid = mismatches = 0
        with self.database.connect() as connection:
            rows = connection.execute(
                """SELECT c.*,n.source_sha256,b.text AS block_text,h.text AS heading_text
                FROM citations c JOIN notes n ON n.id=c.note_id
                LEFT JOIN blocks b ON c.target_type='block' AND b.id=c.target_id
                LEFT JOIN headings h ON c.target_type='heading' AND h.id=c.target_id
                ORDER BY c.normalized_path,c.char_start,c.id"""
            ).fetchall()
            for row in rows:
                checked += 1
                path = (self.vault_path / Path(str(row["normalized_path"]))).resolve()
                try:
                    path.relative_to(self.vault_path)
                except ValueError:
                    invalid += 1
                    continue
                if not path.is_file():
                    invalid += 1
                    continue
                raw = path.read_bytes()
                if hashlib.sha256(raw).hexdigest() != str(row["source_sha256"]):
                    mismatches += 1
                    invalid += 1
                    continue
                text = raw.decode("utf-8", errors="strict")
                start = int(row["char_start"])
                end = int(row["char_end"])
                if start < 0 or end < start or end > len(text):
                    invalid += 1
                    continue
                excerpt = text[start:end]
                expected = (
                    row["block_text"] if row["target_type"] == "block" else row["heading_text"]
                )
                if expected is not None and str(expected).strip() not in excerpt:
                    invalid += 1
                    continue
                valid += 1
        return CitationValidation(
            checked=checked, valid=valid, invalid=invalid, source_mismatches=mismatches
        )
