"""Deterministic citation-aligned text chunking."""

from __future__ import annotations

import hashlib
import re

from apollo.document.identifiers import stable_id
from apollo.document.models import Citation, Span
from apollo.embeddings.models import EmbeddingChunk

CHUNKER_VERSION = "phase2-char-v1"


class DeterministicChunker:
    def __init__(self, max_characters: int = 1600, overlap_characters: int = 160) -> None:
        if max_characters < 100 or overlap_characters < 0 or overlap_characters >= max_characters:
            raise ValueError("invalid chunk boundaries")
        self.max_characters = max_characters
        self.overlap_characters = overlap_characters

    def chunk_block(
        self,
        *,
        source_document_id: str,
        note_id: str,
        normalized_path: str,
        text: str,
        citation: Citation,
    ) -> list[EmbeddingChunk]:
        if not text.strip():
            return []
        chunks: list[EmbeddingChunk] = []
        for ordinal, (start, end) in enumerate(self._ranges(text)):
            raw = text[start:end]
            chunk_text = raw.strip()
            if not chunk_text:
                continue
            stripped_start = start + len(raw) - len(raw.lstrip())
            stripped_end = stripped_start + len(chunk_text)
            digest = hashlib.sha256(chunk_text.encode("utf-8")).hexdigest()
            chunk_id = stable_id(
                "embedding_chunk",
                source_document_id,
                CHUNKER_VERSION,
                str(ordinal),
                digest,
            )
            chunks.append(
                EmbeddingChunk(
                    id=chunk_id,
                    source_document_id=source_document_id,
                    note_id=note_id,
                    normalized_path=normalized_path,
                    ordinal=ordinal,
                    text=chunk_text,
                    text_sha256=digest,
                    chunker_version=CHUNKER_VERSION,
                    citation=self._citation(citation, text, stripped_start, stripped_end, chunk_id),
                )
            )
        return chunks

    def _ranges(self, text: str) -> list[tuple[int, int]]:
        ranges: list[tuple[int, int]] = []
        start = 0
        while start < len(text):
            hard_end = min(len(text), start + self.max_characters)
            end = hard_end
            if hard_end < len(text):
                candidates = [match.end() for match in re.finditer(r"\s+", text[start:hard_end])]
                if candidates and candidates[-1] >= self.max_characters // 2:
                    end = start + candidates[-1]
            ranges.append((start, end))
            if end >= len(text):
                break
            next_start = max(start + 1, end - self.overlap_characters)
            whitespace = re.search(r"\S", text[next_start:end])
            start = next_start + (whitespace.start() if whitespace else 0)
        return ranges

    @staticmethod
    def _citation(base: Citation, text: str, start: int, end: int, chunk_id: str) -> Citation:
        prefix = text[:start]
        selected = text[start:end]
        line_start = base.span.line_start + prefix.count("\n")
        line_end = line_start + selected.count("\n")
        span = Span(
            character_start=base.span.character_start + start,
            character_end=base.span.character_start + end,
            byte_start=base.span.byte_start + len(prefix.encode("utf-8")),
            byte_end=base.span.byte_start + len(text[:end].encode("utf-8")),
            line_start=line_start,
            line_end=max(line_start, line_end),
        )
        return Citation(
            id=stable_id("citation", chunk_id),
            note_id=base.note_id,
            normalized_path=base.normalized_path,
            heading_path=base.heading_path,
            block_id=base.block_id,
            internal_block_id=chunk_id,
            span=span,
        )
