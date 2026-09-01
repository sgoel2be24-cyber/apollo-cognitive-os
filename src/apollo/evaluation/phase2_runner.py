"""Compare lexical, semantic, and hybrid retrieval on the frozen public corpus."""

from __future__ import annotations

import json
import statistics
import time
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel, ConfigDict

from apollo.core.contracts import EvaluationQuestion
from apollo.document.models import Citation
from apollo.embeddings.models import HybridResult, SemanticResult
from apollo.embeddings.search import HybridSearch, SemanticSearch
from apollo.retrieval.models import EvaluationMetrics, RetrievalResult
from apollo.retrieval.search import LexicalSearch


class CitedResult(Protocol):
    normalized_path: str
    citation: Citation

    def model_dump(self) -> dict[str, object]: ...


class Phase2EvaluationReport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lexical: EvaluationMetrics
    semantic: EvaluationMetrics
    hybrid: EvaluationMetrics
    failures: dict[str, list[str]]


class Phase2RetrievalEvaluator:
    def __init__(
        self, lexical: LexicalSearch, semantic: SemanticSearch, hybrid: HybridSearch
    ) -> None:
        self.lexical = lexical
        self.semantic = semantic
        self.hybrid = hybrid

    def run(self, corpus_path: Path, *, k: int = 5) -> Phase2EvaluationReport:
        raw = json.loads(corpus_path.read_text(encoding="utf-8"))
        questions = [EvaluationQuestion.model_validate(item) for item in raw["questions"]]
        lexical_metrics, lexical_failures = self._measure(
            questions, lambda query: self.lexical.search(query, limit=k), k
        )
        semantic_metrics, semantic_failures = self._measure(
            questions, lambda query: self.semantic.search(query, limit=k), k
        )
        hybrid_metrics, hybrid_failures = self._measure(
            questions, lambda query: self.hybrid.search(query, limit=k), k
        )
        return Phase2EvaluationReport(
            lexical=lexical_metrics,
            semantic=semantic_metrics,
            hybrid=hybrid_metrics,
            failures={
                "lexical": lexical_failures,
                "semantic": semantic_failures,
                "hybrid": hybrid_failures,
            },
        )

    @staticmethod
    def _measure(
        questions: list[EvaluationQuestion],
        retrieve: Callable[
            [str], list[RetrievalResult] | list[SemanticResult] | list[HybridResult]
        ],
        k: int,
    ) -> tuple[EvaluationMetrics, list[str]]:
        hits = path_hits = citation_hits = repeatable = 0
        recalls: list[float] = []
        reciprocal_ranks: list[float] = []
        latencies: list[float] = []
        failures: list[str] = []
        for question in questions:
            started = time.perf_counter()
            results = retrieve(question.question)
            latencies.append((time.perf_counter() - started) * 1000)
            repeated = retrieve(question.question)
            if [item.model_dump() for item in results] == [item.model_dump() for item in repeated]:
                repeatable += 1
            expected_paths = {source.path for source in question.expected_sources}
            returned_paths = [item.normalized_path for item in results]
            relevant = [
                rank for rank, path in enumerate(returned_paths, start=1) if path in expected_paths
            ]
            found = set(returned_paths) & expected_paths
            if found:
                hits += 1
                path_hits += 1
            recalls.append(len(found) / len(expected_paths))
            reciprocal_ranks.append(1 / min(relevant) if relevant else 0.0)
            citation_ok = any(
                Phase2RetrievalEvaluator._citation_matches(item, question) for item in results
            )
            if citation_ok:
                citation_hits += 1
            else:
                failures.append(question.id)
        count = len(questions)
        ordered = sorted(latencies)
        p95_index = max(0, min(len(ordered) - 1, int(len(ordered) * 0.95) - 1))
        return (
            EvaluationMetrics(
                question_count=count,
                hit_rate_at_k=hits / count if count else 0,
                recall_at_k=statistics.fmean(recalls) if recalls else 0,
                mean_reciprocal_rank=(
                    statistics.fmean(reciprocal_ranks) if reciprocal_ranks else 0
                ),
                citation_correctness=citation_hits / count if count else 0,
                path_correctness=path_hits / count if count else 0,
                repeatability=repeatable / count if count else 0,
                mean_latency_ms=statistics.fmean(latencies) if latencies else 0,
                p95_latency_ms=ordered[p95_index] if ordered else 0,
                k=k,
            ),
            failures,
        )

    @staticmethod
    def _citation_matches(item: CitedResult, question: EvaluationQuestion) -> bool:
        for expected in question.expected_sources:
            actual_heading = item.citation.heading_path[-1] if item.citation.heading_path else None
            if (
                item.normalized_path == expected.path
                and (expected.heading is None or actual_heading == expected.heading)
                and (expected.block_id is None or item.citation.block_id == expected.block_id)
            ):
                return True
        return False
