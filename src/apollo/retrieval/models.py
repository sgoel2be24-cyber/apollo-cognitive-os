"""Structured lexical retrieval results and evaluation metrics."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from apollo.document.models import Citation


class RetrievalModel(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal["1.0"] = "1.0"


class IndexedDocument(RetrievalModel):
    document_id: str
    note_id: str
    normalized_path: str
    title: str
    heading: str = ""
    body: str = ""
    tags: list[str] = Field(default_factory=list[str])
    aliases: list[str] = Field(default_factory=list[str])
    citation: Citation


class RetrievalResult(RetrievalModel):
    note_id: str
    document_id: str
    normalized_path: str
    title: str
    excerpt: str
    matched_field: Literal["title", "heading", "body", "tags", "aliases", "path"]
    lexical_score: float
    citation: Citation
    metadata: dict[str, str] = Field(default_factory=dict[str, str])


class EvaluationMetrics(RetrievalModel):
    question_count: int = Field(ge=0)
    hit_rate_at_k: float = Field(ge=0, le=1)
    recall_at_k: float = Field(ge=0, le=1)
    mean_reciprocal_rank: float = Field(ge=0, le=1)
    citation_correctness: float = Field(ge=0, le=1)
    path_correctness: float = Field(ge=0, le=1)
    repeatability: float = Field(ge=0, le=1)
    mean_latency_ms: float = Field(ge=0)
    p95_latency_ms: float = Field(ge=0)
    k: int = Field(ge=1)
