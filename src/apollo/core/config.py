"""Typed TOML and environment configuration."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class PrivacySettings(BaseModel):
    excluded_paths: list[str] = Field(default_factory=lambda: [".git", ".obsidian"])
    excluded_globs: list[str] = Field(
        default_factory=lambda: ["**/*.key", "**/*.pem", "**/.env", "**/.env.*"]
    )
    excluded_frontmatter_markers: list[str] = Field(
        default_factory=lambda: ["private", "apollo_exclude"]
    )
    detect_secrets: bool = True
    max_file_size_bytes: int = Field(default=5 * 1024 * 1024, gt=0)
    reject_binary: bool = True


class LoggingSettings(BaseModel):
    level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    file_enabled: bool = False
    redact_secrets: bool = True


class ModelSettings(BaseModel):
    runtime: Literal["none", "ollama", "llama_cpp"] = "none"
    endpoint: str = "http://127.0.0.1:11434"
    model: str = ""
    allow_downloads: bool = False


class EmbeddingSettings(BaseModel):
    provider: Literal["none", "fake", "sentence_transformers"] = "none"
    model_id: str = ""
    revision: str = ""
    local_path: Path | None = None
    dimension: int = Field(default=384, ge=1)
    max_tokens: int = Field(default=512, ge=8)
    batch_size: int = Field(default=32, ge=1, le=512)
    normalize: bool = True
    query_instruction: str = ""
    allow_downloads: bool = False
    chunk_max_characters: int = Field(default=1600, ge=100)
    chunk_overlap_characters: int = Field(default=160, ge=0)

    @model_validator(mode="after")
    def validate_embedding_provider(self) -> EmbeddingSettings:
        if self.allow_downloads:
            raise ValueError("automatic embedding model downloads are not supported")
        if self.chunk_overlap_characters >= self.chunk_max_characters:
            raise ValueError("chunk overlap must be smaller than chunk maximum")
        if self.provider == "sentence_transformers":
            if not self.model_id or not self.revision or self.local_path is None:
                raise ValueError(
                    "sentence_transformers requires model_id, revision, and local_path"
                )
        return self


class RetrievalSettings(BaseModel):
    max_files: int = Field(default=100, ge=1)
    max_spans: int = Field(default=40, ge=1)
    max_context_characters: int = Field(default=60_000, ge=1)
    semantic_candidates: int = Field(default=50, ge=1)
    hybrid_rrf_k: int = Field(default=60, ge=1)
    lexical_weight: float = Field(default=0.6, ge=0)
    semantic_weight: float = Field(default=0.4, ge=0)

    @model_validator(mode="after")
    def nonzero_hybrid_weights(self) -> RetrievalSettings:
        if self.lexical_weight + self.semantic_weight <= 0:
            raise ValueError("at least one hybrid weight must be positive")
        return self


class GenerationSettings(BaseModel):
    enabled: bool = False
    provider: Literal["none", "fake", "llama_cpp"] = "none"
    model_id: str = ""
    publisher: str = ""
    revision: str = ""
    artifact: str = ""
    artifact_sha256: str = ""
    model_path: Path | None = None
    runtime_path: Path | None = None
    runtime_version: str = ""
    tokenizer_id: str = ""
    quantization: str = ""
    device: Literal["cpu"] = "cpu"
    context_tokens: int = Field(default=4096, ge=512)
    max_output_tokens: int = Field(default=512, ge=32, le=8192)
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    top_p: float = Field(default=0.9, gt=0.0, le=1.0)
    seed: int = 42
    stop_sequences: list[str] = Field(default_factory=list[str])
    timeout_seconds: int = Field(default=180, ge=1, le=3600)
    threads: int = Field(default=4, ge=1, le=64)
    retrieval_mode: Literal["lexical", "semantic", "hybrid", "lexical_first"] = "lexical_first"
    evidence_candidates: int = Field(default=10, ge=1, le=100)
    evidence_source_limit: int = Field(default=4, ge=1, le=20)
    total_evidence_tokens: int = Field(default=2200, ge=64)
    per_source_tokens: int = Field(default=800, ge=32)
    repair_enabled: bool = True
    max_repair_attempts: int = Field(default=1, ge=0, le=1)
    answer_mode: Literal["concise", "detailed"] = "concise"
    offline: bool = True
    persist_history: bool = False
    history_path: Path | None = None
    allow_downloads: bool = False
    citation_validation_mandatory: bool = True
    minimum_claim_support_overlap: float = Field(default=0.2, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def enforce_generation_boundary(self) -> GenerationSettings:
        if self.allow_downloads:
            raise ValueError("automatic generation model downloads are not supported")
        if self.persist_history:
            raise ValueError("private answer history is not implemented and must remain disabled")
        if self.max_output_tokens + self.total_evidence_tokens >= self.context_tokens:
            raise ValueError("generation context must reserve tokens for instructions and query")
        if self.enabled and self.provider == "none":
            raise ValueError("enabled generation requires an explicit local provider")
        if self.provider == "llama_cpp":
            required = (
                self.model_id,
                self.publisher,
                self.revision,
                self.artifact,
                self.artifact_sha256,
                self.runtime_version,
                self.tokenizer_id,
                self.quantization,
            )
            if not all(required) or self.model_path is None or self.runtime_path is None:
                raise ValueError("llama_cpp requires complete pinned model and runtime identity")
            if len(self.artifact_sha256) != 64:
                raise ValueError("generation artifact SHA-256 must contain 64 hex characters")
        return self


class ApolloSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="APOLLO_", env_nested_delimiter="__", extra="forbid"
    )

    schema_version: Literal["1.0"] = "1.0"
    vault_path: Path
    data_path: Path = Path(".apollo/data")
    sandbox_path: Path = Path(".apollo/sandbox")
    read_only: bool = True
    existing_note_writes_enabled: bool = False
    privacy: PrivacySettings = Field(default_factory=PrivacySettings)
    logging: LoggingSettings = Field(default_factory=LoggingSettings)
    models: ModelSettings = Field(default_factory=ModelSettings)
    embeddings: EmbeddingSettings = Field(default_factory=EmbeddingSettings)
    retrieval: RetrievalSettings = Field(default_factory=RetrievalSettings)
    generation: GenerationSettings = Field(default_factory=GenerationSettings)

    @model_validator(mode="after")
    def enforce_safe_defaults(self) -> ApolloSettings:
        if self.existing_note_writes_enabled and self.read_only:
            raise ValueError("existing-note writes cannot be enabled while read_only is true")
        if self.models.allow_downloads:
            raise ValueError("automatic model downloads are not supported")
        return self

    @classmethod
    def from_toml(cls, path: Path) -> ApolloSettings:
        with path.open("rb") as handle:
            raw = tomllib.load(handle)
        settings = cls.model_validate(raw)
        base = path.resolve().parent
        updates: dict[str, object] = {}
        for field_name in ("vault_path", "data_path", "sandbox_path"):
            value = getattr(settings, field_name)
            if not value.is_absolute():
                updates[field_name] = (base / value).resolve()
        if (
            settings.embeddings.local_path is not None
            and not settings.embeddings.local_path.is_absolute()
        ):
            updates["embeddings"] = settings.embeddings.model_copy(
                update={"local_path": (base / settings.embeddings.local_path).resolve()}
            )
        generation_updates: dict[str, Path] = {}
        for field_name in ("model_path", "runtime_path", "history_path"):
            value = getattr(settings.generation, field_name)
            if value is not None and not value.is_absolute():
                generation_updates[field_name] = (base / value).resolve()
        if generation_updates:
            updates["generation"] = settings.generation.model_copy(update=generation_updates)
        return settings.model_copy(update=updates)
