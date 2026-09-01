"""Versioned, stable contracts shared by APOLLO modules."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = "1.0"
Score = Annotated[float, Field(ge=0.0, le=1.0)]


class StableModel(BaseModel):
    """Base model with deterministic JSON serialization and strict validation."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True, use_enum_values=False)
    schema_version: Literal["1.0"] = SCHEMA_VERSION

    def stable_json(self) -> str:
        return self.model_dump_json(indent=2, exclude_none=False)


class SourceKind(StrEnum):
    VAULT_NOTE = "vault_note"
    CONVERSATION = "conversation"
    TOOL = "tool"
    EXPERIMENT = "experiment"
    IMPORT = "import"


class MemoryType(StrEnum):
    SEMANTIC = "semantic"
    EPISODIC = "episodic"
    PROCEDURAL = "procedural"
    DECISION = "decision"


class EntityType(StrEnum):
    PROJECT = "project"
    TECHNOLOGY = "technology"
    SKILL = "skill"
    CONCEPT = "concept"
    DECISION = "decision"
    GOAL = "goal"
    EXPERIMENT = "experiment"
    FAILURE = "failure"
    LESSON = "lesson"
    PERSON = "person"
    SOURCE = "source"
    WORKFLOW = "workflow"
    ARTIFACT = "artifact"


class RelationType(StrEnum):
    USES = "uses"
    AFFECTS = "affects"
    SUPPORTS = "supports"
    CONTRADICTS = "contradicts"
    DEPENDS_ON = "depends_on"
    DERIVED_FROM = "derived_from"
    TESTED_BY = "tested_by"
    PRODUCED = "produced"
    TEACHES = "teaches"
    IMPLEMENTS = "implements"
    RELATED_TO = "related_to"
    SUPERSEDES = "supersedes"
    TARGETS = "targets"
    OWNED_BY = "owned_by"


class RunStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ProposalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    DEFERRED = "deferred"


class ApprovalDecision(StrEnum):
    ACCEPT = "accept"
    EDIT = "edit"
    REJECT = "reject"
    DEFER = "defer"


class PrivacyClassification(StrEnum):
    PUBLIC = "public"
    INTERNAL = "internal"
    PRIVATE = "private"
    SENSITIVE = "sensitive"
    EXCLUDED = "excluded"


class SourceLocator(StableModel):
    path: str
    heading: str | None = None
    block_id: str | None = None
    line_start: int | None = Field(default=None, ge=1)
    line_end: int | None = Field(default=None, ge=1)


class Provenance(StableModel):
    source_kind: SourceKind
    locator: SourceLocator
    content_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    observed_at: datetime
    extraction_method: str = "deterministic"
    confidence: Score = 1.0


class VaultFileRecord(StableModel):
    normalized_path: str
    size_bytes: int = Field(ge=0)
    modified_at_ns: int = Field(ge=0)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    is_markdown: bool
    privacy: PrivacyClassification = PrivacyClassification.INTERNAL


class ContentSpan(StableModel):
    source: SourceLocator
    text_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    character_start: int = Field(ge=0)
    character_end: int = Field(ge=0)


class MemoryRecord(StableModel):
    id: str
    memory_type: MemoryType
    statement: str
    provenance: list[Provenance] = Field(min_length=1)
    confidence: Score
    importance: Score
    relation_ids: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)


class EntityRecord(StableModel):
    id: str
    entity_type: EntityType
    canonical_name: str
    aliases: list[str] = Field(default_factory=list)
    provenance: list[Provenance] = Field(min_length=1)
    confidence: Score


class RelationRecord(StableModel):
    id: str
    source_entity_id: str
    relation_type: RelationType
    target_entity_id: str
    provenance: list[Provenance] = Field(min_length=1)
    confidence: Score
    confirmed: bool = False


class CognitiveRun(StableModel):
    id: str
    command: str
    status: RunStatus = RunStatus.PENDING
    started_at: datetime
    completed_at: datetime | None = None
    max_iterations: int = Field(default=1, ge=1)
    metadata: dict[str, Any] = Field(default_factory=dict)


class Proposal(StableModel):
    id: str
    target: SourceLocator
    source_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    unified_diff: str
    rationale: str
    status: ProposalStatus = ProposalStatus.PENDING
    created_at: datetime


class EvaluationQuestion(StableModel):
    id: str
    question: str
    reasoning_mode: str
    expected_sources: list[SourceLocator] = Field(min_length=1)
    required_evidence: list[str] = Field(min_length=1)
    acceptable_abstention_conditions: list[str] = Field(default_factory=list)
    hard_negatives: list[SourceLocator] = Field(default_factory=list[SourceLocator])
    privacy: PrivacyClassification
