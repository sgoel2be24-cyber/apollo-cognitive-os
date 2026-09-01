"""Versioned Phase 2 embedding, chunk, and retrieval contracts."""

from __future__ import annotations

import math
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from apollo.document.models import Citation


class EmbeddingModel(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)
    schema_version: Literal["1.0"] = "1.0"


class ProviderIdentity(EmbeddingModel):
    provider: str
    model_id: str
    revision: str
    dimension: int = Field(ge=1)
    max_tokens: int = Field(ge=1)
    normalize: bool
    query_instruction: str = ""
    fingerprint: str


class EmbeddingVector(EmbeddingModel):
    values: list[float] = Field(min_length=1)

    @model_validator(mode="after")
    def finite_and_nonzero(self) -> EmbeddingVector:
        if not all(math.isfinite(value) for value in self.values):
            raise ValueError("embedding values must be finite")
        if not any(value != 0 for value in self.values):
            raise ValueError("embedding vector must be nonzero")
        return self


class EmbeddingChunk(EmbeddingModel):
    id: str
    source_document_id: str
    note_id: str
    normalized_path: str
    ordinal: int = Field(ge=0)
    text: str
    text_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    chunker_version: str
    citation: Citation


class EmbeddingRun(EmbeddingModel):
    id: str
    provider_fingerprint: str
    status: Literal["completed", "failed", "rolled_back"]
    scanned_chunks: int = Field(ge=0)
    embedded_chunks: int = Field(ge=0)
    reused_chunks: int = Field(ge=0)
    removed_chunks: int = Field(ge=0)
    errors: int = Field(ge=0)
    duration_ms: int = Field(ge=0)


class SemanticResult(EmbeddingModel):
    chunk_id: str
    source_document_id: str
    note_id: str
    normalized_path: str
    text: str
    cosine_score: float = Field(ge=-1, le=1)
    rank: int = Field(ge=1)
    citation: Citation
    provider_fingerprint: str


class HybridResult(EmbeddingModel):
    source_document_id: str
    note_id: str
    normalized_path: str
    title: str
    fused_score: float = Field(ge=0)
    rank: int = Field(ge=1)
    lexical_rank: int | None = Field(default=None, ge=1)
    semantic_rank: int | None = Field(default=None, ge=1)
    lexical_score: float | None = None
    semantic_score: float | None = Field(default=None, ge=-1, le=1)
    excerpt: str
    citation: Citation
