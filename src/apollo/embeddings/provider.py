"""Embedding provider interface, deterministic fake, and offline local runtime."""

from __future__ import annotations

import hashlib
import importlib
import math
import re
from abc import ABC, abstractmethod
from typing import Any

from apollo.core.config import EmbeddingSettings
from apollo.document.identifiers import stable_id
from apollo.embeddings.models import EmbeddingVector, ProviderIdentity


class EmbeddingProvider(ABC):
    @property
    @abstractmethod
    def identity(self) -> ProviderIdentity: ...

    @abstractmethod
    def embed_documents(self, texts: list[str]) -> list[EmbeddingVector]: ...

    @abstractmethod
    def embed_queries(self, texts: list[str]) -> list[EmbeddingVector]: ...


def _identity(settings: EmbeddingSettings) -> ProviderIdentity:
    fingerprint = stable_id(
        "embedding_provider",
        settings.provider,
        settings.model_id,
        settings.revision,
        str(settings.dimension),
        str(settings.max_tokens),
        str(settings.normalize),
        settings.query_instruction,
    )
    return ProviderIdentity(
        provider=settings.provider,
        model_id=settings.model_id,
        revision=settings.revision,
        dimension=settings.dimension,
        max_tokens=settings.max_tokens,
        normalize=settings.normalize,
        query_instruction=settings.query_instruction,
        fingerprint=fingerprint,
    )


class FakeEmbeddingProvider(EmbeddingProvider):
    """Deterministic test backend with no network, model, or global state."""

    def __init__(self, settings: EmbeddingSettings) -> None:
        self._identity = _identity(settings)

    @property
    def identity(self) -> ProviderIdentity:
        return self._identity

    def _embed(self, text: str) -> EmbeddingVector:
        values = [0.0] * self.identity.dimension
        tokens = re.findall(r"\w+", text.casefold())
        for token in tokens or [text.casefold()]:
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            index = int.from_bytes(digest[:4], "big") % self.identity.dimension
            sign = 1.0 if digest[4] & 1 else -1.0
            values[index] += sign
        norm = math.sqrt(sum(value * value for value in values))
        if norm == 0:
            values[0] = 1.0
            norm = 1.0
        return EmbeddingVector(values=[value / norm for value in values])

    def embed_documents(self, texts: list[str]) -> list[EmbeddingVector]:
        return [self._embed(text) for text in texts]

    def embed_queries(self, texts: list[str]) -> list[EmbeddingVector]:
        return [self._embed(text) for text in texts]


class SentenceTransformersProvider(EmbeddingProvider):
    """Load a pinned snapshot exclusively from a local directory."""

    def __init__(self, settings: EmbeddingSettings) -> None:
        if settings.local_path is None:
            raise ValueError("local_path is required")
        path = settings.local_path.resolve()
        if not path.is_dir():
            raise FileNotFoundError(f"embedding model directory not found: {path}")
        self._settings = settings
        self._identity = _identity(settings)
        module: Any = importlib.import_module("sentence_transformers")
        transformer: Any = module.SentenceTransformer
        self._model: Any = transformer(
            str(path), local_files_only=True, device="cpu", trust_remote_code=False
        )
        actual_dimension = int(self._model.get_embedding_dimension())
        if actual_dimension != settings.dimension:
            raise ValueError(
                f"model dimension {actual_dimension} does not match configured {settings.dimension}"
            )
        if int(self._model.max_seq_length) != settings.max_tokens:
            raise ValueError("model maximum sequence length does not match configuration")

    @property
    def identity(self) -> ProviderIdentity:
        return self._identity

    def _encode(self, texts: list[str]) -> list[EmbeddingVector]:
        if not texts:
            return []
        matrix = self._model.encode(
            texts,
            batch_size=self._settings.batch_size,
            normalize_embeddings=self._settings.normalize,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        rows: list[list[float]] = matrix.tolist()
        return [EmbeddingVector(values=[float(value) for value in row]) for row in rows]

    def embed_documents(self, texts: list[str]) -> list[EmbeddingVector]:
        return self._encode(texts)

    def embed_queries(self, texts: list[str]) -> list[EmbeddingVector]:
        prefix = self._settings.query_instruction
        return self._encode([f"{prefix}{text}" for text in texts])


def create_embedding_provider(settings: EmbeddingSettings) -> EmbeddingProvider:
    if settings.provider == "fake":
        return FakeEmbeddingProvider(settings)
    if settings.provider == "sentence_transformers":
        return SentenceTransformersProvider(settings)
    raise ValueError("embedding provider is disabled")
