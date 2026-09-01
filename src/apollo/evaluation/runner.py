"""Measure lexical retrieval against the frozen public evaluation corpus."""

from __future__ import annotations

import json
import statistics
import time
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from apollo.core.contracts import EvaluationQuestion
from apollo.retrieval.models import EvaluationMetrics
from apollo.retrieval.search import LexicalSearch


class EvaluationReport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    metrics: EvaluationMetrics
    failures: list[str]


class RetrievalEvaluator:
    def __init__(self, search: LexicalSearch) -> None:
        self.search = search

    def run(self, corpus_path: Path, *, k: int = 5) -> EvaluationReport:
        raw = json.loads(corpus_path.read_text(encoding="utf-8"))
        questions = [EvaluationQuestion.model_validate(item) for item in raw["questions"]]
        hit_count = 0
        recalls: list[float] = []
        reciprocal_ranks: list[float] = []
        citation_hits = 0
        path_hits = 0
        repeatable = 0
        latencies: list[float] = []
        failures: list[str] = []
        for question in questions:
            started = time.perf_counter()
            results = self.search.search(question.question, limit=k)
            latencies.append((time.perf_counter() - started) * 1000)
            repeated = self.search.search(question.question, limit=k)
            if [item.model_dump() for item in results] == [item.model_dump() for item in repeated]:
                repeatable += 1
            expected_paths = {source.path for source in question.expected_sources}
            returned_paths = [result.normalized_path for result in results]
            relevant_indices = [
                index
                for index, path in enumerate(returned_paths, start=1)
                if path in expected_paths
            ]
            found_paths = set(returned_paths) & expected_paths
            if found_paths:
                hit_count += 1
                path_hits += 1
            recalls.append(len(found_paths) / len(expected_paths))
            reciprocal_ranks.append(1 / min(relevant_indices) if relevant_indices else 0.0)
            citation_ok = False
            for result in results:
                for expected in question.expected_sources:
                    expected_heading = expected.heading
                    actual_heading = (
                        result.citation.heading_path[-1] if result.citation.heading_path else None
                    )
                    if (
                        result.normalized_path == expected.path
                        and (expected_heading is None or actual_heading == expected_heading)
                        and (
                            expected.block_id is None
                            or result.citation.block_id == expected.block_id
                        )
                    ):
                        citation_ok = True
            if citation_ok:
                citation_hits += 1
            else:
                failures.append(question.id)
        count = len(questions)
        sorted_latencies = sorted(latencies)
        p95_index = max(0, min(len(sorted_latencies) - 1, int(len(sorted_latencies) * 0.95) - 1))
        metrics = EvaluationMetrics(
            question_count=count,
            hit_rate_at_k=hit_count / count if count else 0,
            recall_at_k=statistics.fmean(recalls) if recalls else 0,
            mean_reciprocal_rank=statistics.fmean(reciprocal_ranks) if reciprocal_ranks else 0,
            citation_correctness=citation_hits / count if count else 0,
            path_correctness=path_hits / count if count else 0,
            repeatability=repeatable / count if count else 0,
            mean_latency_ms=statistics.fmean(latencies) if latencies else 0,
            p95_latency_ms=sorted_latencies[p95_index] if sorted_latencies else 0,
            k=k,
        )
        return EvaluationReport(metrics=metrics, failures=failures)
