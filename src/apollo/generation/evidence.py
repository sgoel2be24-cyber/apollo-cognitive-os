"""Deterministic retrieval orchestration and token-aware evidence packaging."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from apollo.core.config import GenerationSettings
from apollo.document.models import Citation
from apollo.embeddings.search import HybridSearch, SemanticSearch
from apollo.generation.models import EvidenceItem, EvidencePackage, RetrievalMode
from apollo.generation.provider import GenerationProvider
from apollo.retrieval.search import LexicalSearch
from apollo.storage.database import ApolloDatabase

PROMPT_VERSION = "grounded-answer-v1"


@dataclass(frozen=True)
class _Candidate:
    source_document_id: str
    normalized_path: str
    heading_path: tuple[str, ...]
    citation: Citation
    text: str
    retrieval_mode: RetrievalMode
    rank: int
    score: float


def normalize_query(query: str) -> str:
    return " ".join(query.strip().split())


class EvidenceBuilder:
    def __init__(
        self,
        database: ApolloDatabase,
        lexical: LexicalSearch,
        semantic: SemanticSearch | None,
        hybrid: HybridSearch | None,
        provider: GenerationProvider,
        settings: GenerationSettings,
    ) -> None:
        self.database = database
        self.lexical = lexical
        self.semantic = semantic
        self.hybrid = hybrid
        self.provider = provider
        self.settings = settings

    def build(self, query: str, mode: RetrievalMode) -> EvidencePackage:
        normalized = normalize_query(query)
        if not normalized:
            raise ValueError("query must not be empty")
        candidates = self._retrieve(normalized, mode)
        selected, omitted = self._budget(candidates)
        payload = "|".join(
            (normalized, mode.value, *(item.source_document_id for item in selected))
        )
        package_id = "evidence_package_" + hashlib.sha256(payload.encode()).hexdigest()[:24]
        items = [
            EvidenceItem(
                id=f"E{index:03d}",
                source_document_id=item.source_document_id,
                normalized_path=item.normalized_path,
                heading_path=list(item.heading_path),
                citation=item.citation,
                text=item.text,
                retrieval_mode=item.retrieval_mode,
                rank=item.rank,
                score=item.score,
                source_fingerprint=hashlib.sha256(item.text.encode()).hexdigest(),
                token_count=self.provider.count_tokens(item.text),
                truncated=item.text.endswith(" … [truncated]"),
            )
            for index, item in enumerate(selected, start=1)
        ]
        return EvidencePackage(
            id=package_id,
            query=query,
            normalized_query=normalized,
            retrieval_mode=mode,
            items=items,
            omitted_evidence_ids=omitted,
            total_tokens=sum(item.token_count for item in items),
            token_budget=self.settings.total_evidence_tokens,
            prompt_version=PROMPT_VERSION,
        )

    def _retrieve(self, query: str, mode: RetrievalMode) -> list[_Candidate]:
        limit = self.settings.evidence_candidates
        if mode == RetrievalMode.LEXICAL:
            return self._lexical(query, limit)
        if mode == RetrievalMode.SEMANTIC:
            if self.semantic is None:
                raise ValueError("semantic retrieval is not configured")
            return self._semantic(query, limit)
        if mode == RetrievalMode.HYBRID:
            if self.hybrid is None:
                raise ValueError("hybrid retrieval is not configured")
            return self._hybrid(query, limit)
        if mode == RetrievalMode.LEXICAL_FIRST:
            lexical = self._lexical(query, limit)
            if not self._lexical_is_weak(query, lexical):
                return lexical
            if self.hybrid is None:
                return lexical
            return self._merge(lexical, self._hybrid(query, limit))
        if mode == RetrievalMode.COMPARISON:
            lexical = self._lexical(query, limit)
            hybrid = self._hybrid(query, limit) if self.hybrid is not None else []
            return self._merge(lexical, hybrid)
        raise ValueError(f"unsupported retrieval mode: {mode}")

    def _lexical(self, query: str, limit: int) -> list[_Candidate]:
        return [
            _Candidate(
                source_document_id=result.document_id,
                normalized_path=result.normalized_path,
                heading_path=tuple(result.citation.heading_path),
                citation=result.citation,
                text=self._source_text(result.document_id, result.excerpt),
                retrieval_mode=RetrievalMode.LEXICAL,
                rank=index,
                score=result.lexical_score,
            )
            for index, result in enumerate(self.lexical.search(query, limit=limit), start=1)
        ]

    def _semantic(self, query: str, limit: int) -> list[_Candidate]:
        assert self.semantic is not None
        return [
            _Candidate(
                source_document_id=result.source_document_id,
                normalized_path=result.normalized_path,
                heading_path=tuple(result.citation.heading_path),
                citation=result.citation,
                text=result.text,
                retrieval_mode=RetrievalMode.SEMANTIC,
                rank=result.rank,
                score=result.cosine_score,
            )
            for result in self.semantic.search(query, limit=limit)
        ]

    def _hybrid(self, query: str, limit: int) -> list[_Candidate]:
        assert self.hybrid is not None
        return [
            _Candidate(
                source_document_id=result.source_document_id,
                normalized_path=result.normalized_path,
                heading_path=tuple(result.citation.heading_path),
                citation=result.citation,
                text=self._source_text(result.source_document_id, result.excerpt),
                retrieval_mode=RetrievalMode.HYBRID,
                rank=result.rank,
                score=result.fused_score,
            )
            for result in self.hybrid.search(query, limit=limit)
        ]

    def _source_text(self, document_id: str, fallback: str) -> str:
        with self.database.connect() as connection:
            row = connection.execute(
                "SELECT body FROM search_fts WHERE document_id=? LIMIT 1", (document_id,)
            ).fetchone()
        if row is not None and str(row["body"]).strip():
            return str(row["body"]).strip()
        return re.sub(r"\[([^]]+)\]", r"\1", fallback).strip()

    @staticmethod
    def _merge(first: list[_Candidate], second: list[_Candidate]) -> list[_Candidate]:
        merged: dict[str, _Candidate] = {}
        for candidate in (*first, *second):
            key = (
                candidate.source_document_id
                + "|"
                + hashlib.sha256(candidate.text.encode()).hexdigest()
            )
            merged.setdefault(key, candidate)
        return sorted(
            merged.values(),
            key=lambda item: (
                min(item.rank, 10_000),
                item.normalized_path.casefold(),
                item.source_document_id,
            ),
        )

    @staticmethod
    def _lexical_is_weak(query: str, candidates: list[_Candidate]) -> bool:
        if len(candidates) < 3:
            return True
        terms = {term.casefold() for term in re.findall(r"[\w'-]+", query) if len(term) > 2}
        if not terms:
            return False
        top_text = " ".join(item.text for item in candidates[:3]).casefold()
        coverage = sum(term in top_text for term in terms) / len(terms)
        return coverage < 0.5

    def _budget(self, candidates: list[_Candidate]) -> tuple[list[_Candidate], list[str]]:
        deduplicated: list[_Candidate] = []
        seen_documents: set[str] = set()
        seen_text: set[str] = set()
        for candidate in candidates:
            text_key = hashlib.sha256(
                " ".join(candidate.text.split()).casefold().encode()
            ).hexdigest()
            if candidate.source_document_id in seen_documents or text_key in seen_text:
                continue
            seen_documents.add(candidate.source_document_id)
            seen_text.add(text_key)
            deduplicated.append(candidate)

        selected: list[_Candidate] = []
        omitted: list[str] = []
        sources: set[str] = set()
        used_tokens = 0
        for index, candidate in enumerate(deduplicated, start=1):
            if candidate.normalized_path not in sources:
                if len(sources) >= self.settings.evidence_source_limit:
                    omitted.append(candidate.source_document_id)
                    continue
                sources.add(candidate.normalized_path)
            remaining = self.settings.total_evidence_tokens - used_tokens
            if remaining <= 0:
                omitted.extend(item.source_document_id for item in deduplicated[index - 1 :])
                break
            item_budget = min(remaining, self.settings.per_source_tokens)
            text = self._truncate_to_tokens(candidate.text, item_budget)
            if not text:
                omitted.append(candidate.source_document_id)
                continue
            chosen = _Candidate(
                source_document_id=candidate.source_document_id,
                normalized_path=candidate.normalized_path,
                heading_path=candidate.heading_path,
                citation=candidate.citation,
                text=text,
                retrieval_mode=candidate.retrieval_mode,
                rank=candidate.rank,
                score=candidate.score,
            )
            selected.append(chosen)
            used_tokens += self.provider.count_tokens(text)
        return selected, omitted

    def _truncate_to_tokens(self, text: str, budget: int) -> str:
        if self.provider.count_tokens(text) <= budget:
            return text
        suffix = " … [truncated]"
        low, high = 0, len(text)
        while low < high:
            middle = (low + high + 1) // 2
            candidate = text[:middle].rsplit(maxsplit=1)[0].rstrip() + suffix
            if self.provider.count_tokens(candidate) <= budget:
                low = middle
            else:
                high = middle - 1
        truncated = text[:low].rsplit(maxsplit=1)[0].rstrip()
        return truncated + suffix if truncated else ""
