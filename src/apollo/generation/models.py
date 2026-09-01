"""Versioned contracts for Phase 3 generation, evidence, and validation."""

from __future__ import annotations

import hashlib
from enum import StrEnum
from typing import Literal

from pydantic import Field, model_validator

from apollo.core.contracts import StableModel
from apollo.document.models import Citation


class AnswerStatus(StrEnum):
    ANSWERED = "answered"
    PARTIALLY_ANSWERED = "partially_answered"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    CONFLICTING_EVIDENCE = "conflicting_evidence"
    GENERATION_FAILED = "generation_failed"
    VALIDATION_FAILED = "validation_failed"


class RetrievalMode(StrEnum):
    LEXICAL = "lexical"
    SEMANTIC = "semantic"
    HYBRID = "hybrid"
    LEXICAL_FIRST = "lexical_first"
    COMPARISON = "comparison"


class AnswerMode(StrEnum):
    CONCISE = "concise"
    DETAILED = "detailed"
    EVIDENCE_ONLY = "evidence_only"
    COMPARISON = "comparison"


class TrustClassification(StrEnum):
    UNTRUSTED_VAULT_CONTENT = "untrusted_vault_content"


class ValidationStatus(StrEnum):
    VALID = "valid"
    INVALID = "invalid"
    NOT_RUN = "not_run"


class GenerationIdentity(StableModel):
    provider: Literal["fake", "llama_cpp"]
    publisher: str
    model_id: str
    revision: str
    artifact: str
    artifact_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    tokenizer_id: str
    runtime: str
    runtime_version: str
    quantization: str
    context_tokens: int = Field(ge=512)
    max_output_tokens: int = Field(ge=1)
    device: Literal["cpu"] = "cpu"
    fingerprint: str = ""

    @model_validator(mode="after")
    def set_fingerprint(self) -> GenerationIdentity:
        payload = "|".join(
            (
                self.provider,
                self.publisher,
                self.model_id,
                self.revision,
                self.artifact,
                self.artifact_sha256,
                self.tokenizer_id,
                self.runtime,
                self.runtime_version,
                self.quantization,
                str(self.context_tokens),
                str(self.max_output_tokens),
                self.device,
            )
        )
        expected = "generation_provider_" + hashlib.sha256(payload.encode()).hexdigest()[:24]
        if self.fingerprint and self.fingerprint != expected:
            raise ValueError("generation identity fingerprint does not match identity")
        object.__setattr__(self, "fingerprint", expected)
        return self


class GenerationControls(StableModel):
    temperature: float = Field(ge=0, le=2)
    top_p: float = Field(gt=0, le=1)
    seed: int
    max_output_tokens: int = Field(ge=1)
    stop_sequences: list[str] = Field(default_factory=list[str])
    timeout_seconds: int = Field(ge=1)
    structured: bool = True


class GenerationResult(StableModel):
    text: str
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    latency_ms: int = Field(ge=0)
    finish_reason: Literal["stop", "length", "error"]
    identity: GenerationIdentity


class EvidenceItem(StableModel):
    id: str = Field(pattern=r"^E[0-9]{3}$")
    source_document_id: str
    normalized_path: str
    heading_path: list[str] = Field(default_factory=list[str])
    citation: Citation
    text: str
    retrieval_mode: RetrievalMode
    rank: int = Field(ge=1)
    score: float
    source_fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    trust: TrustClassification = TrustClassification.UNTRUSTED_VAULT_CONTENT
    token_count: int = Field(ge=0)
    truncated: bool = False


class EvidencePackage(StableModel):
    id: str
    query: str
    normalized_query: str
    retrieval_mode: RetrievalMode
    items: list[EvidenceItem]
    omitted_evidence_ids: list[str] = Field(default_factory=list[str])
    total_tokens: int = Field(ge=0)
    token_budget: int = Field(ge=1)
    prompt_version: str


class RawClaim(StableModel):
    text: str = Field(min_length=1)
    evidence_ids: list[str] = Field(min_length=1)
    uncertainty: str | None = None


class RawContradiction(StableModel):
    description: str
    evidence_ids: list[str] = Field(min_length=2)


class StructuredAnswer(StableModel):
    status: AnswerStatus
    summary: str
    claims: list[RawClaim] = Field(default_factory=list[RawClaim])
    contradictions: list[RawContradiction] = Field(default_factory=list[RawContradiction])
    insufficient_evidence_reason: str | None = None

    @model_validator(mode="after")
    def status_consistency(self) -> StructuredAnswer:
        if self.status == AnswerStatus.INSUFFICIENT_EVIDENCE:
            if not self.insufficient_evidence_reason:
                raise ValueError("insufficient evidence answers require a reason")
            if self.claims:
                raise ValueError("insufficient evidence answers cannot contain factual claims")
        if self.status == AnswerStatus.CONFLICTING_EVIDENCE and not self.contradictions:
            raise ValueError("conflicting evidence answers require contradictions")
        return self


class GroundedClaim(StableModel):
    text: str
    evidence_ids: list[str] = Field(min_length=1)
    citations: list[Citation] = Field(min_length=1)
    uncertainty: str | None = None
    lexical_support: float = Field(ge=0, le=1)


class Contradiction(StableModel):
    description: str
    evidence_ids: list[str] = Field(min_length=2)
    citations: list[Citation] = Field(min_length=2)


class ValidationIssue(StableModel):
    code: str
    message: str
    claim_index: int | None = Field(default=None, ge=0)


class ValidationReport(StableModel):
    status: ValidationStatus
    schema_valid: bool
    citation_identifiers_valid: bool
    citations_structurally_valid: bool
    paths_valid: bool
    claim_citation_coverage: float = Field(ge=0, le=1)
    supported_claim_rate: float = Field(ge=0, le=1)
    unsupported_claim_rate: float = Field(ge=0, le=1)
    forbidden_action_detected: bool
    absolute_path_detected: bool
    issues: list[ValidationIssue] = Field(default_factory=list[ValidationIssue])


class GroundedAnswer(StableModel):
    original_query: str
    normalized_query: str
    status: AnswerStatus
    answer_text: str
    claims: list[GroundedClaim] = Field(default_factory=list[GroundedClaim])
    citations: list[Citation] = Field(default_factory=list[Citation])
    retrieval_mode: RetrievalMode
    retrieved_evidence_ids: list[str] = Field(default_factory=list[str])
    warnings: list[str] = Field(default_factory=list[str])
    contradictions: list[Contradiction] = Field(default_factory=list[Contradiction])
    insufficient_evidence_reason: str | None = None
    model_identity: GenerationIdentity | None = None
    generation_controls: GenerationControls | None = None
    validation: ValidationReport
    latency_ms: int = Field(ge=0)
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    prompt_version: str
    pipeline_version: str
    repair_attempts: int = Field(ge=0, le=1)

    @model_validator(mode="after")
    def status_consistency(self) -> GroundedAnswer:
        if self.status == AnswerStatus.INSUFFICIENT_EVIDENCE:
            if not self.insufficient_evidence_reason:
                raise ValueError("insufficient evidence answers require a reason")
            if self.claims:
                raise ValueError("insufficient evidence answers cannot contain factual claims")
        if self.status == AnswerStatus.CONFLICTING_EVIDENCE and not self.contradictions:
            raise ValueError("conflicting evidence answers require contradictions")
        return self
