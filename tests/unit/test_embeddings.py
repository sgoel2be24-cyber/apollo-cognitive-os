from __future__ import annotations

import math

import pytest

from apollo.core.config import EmbeddingSettings
from apollo.document.models import Citation, Span
from apollo.embeddings.chunker import DeterministicChunker
from apollo.embeddings.codec import decode_vector, encode_vector
from apollo.embeddings.models import EmbeddingVector
from apollo.embeddings.provider import FakeEmbeddingProvider


def fake_settings() -> EmbeddingSettings:
    return EmbeddingSettings(
        provider="fake",
        model_id="apollo/fake-v1",
        revision="v1",
        dimension=32,
        max_tokens=512,
    )


def citation() -> Citation:
    return Citation(
        id="citation_source",
        note_id="note_source",
        normalized_path="Notes/Source.md",
        heading_path=["Source"],
        internal_block_id="block_source",
        span=Span(
            character_start=100,
            character_end=3000,
            byte_start=100,
            byte_end=3000,
            line_start=10,
            line_end=60,
        ),
    )


def test_fake_provider_is_deterministic_normalized_and_token_sensitive() -> None:
    provider = FakeEmbeddingProvider(fake_settings())
    first = provider.embed_documents(["offline plant care"])[0].values
    second = provider.embed_documents(["offline plant care"])[0].values
    related = provider.embed_queries(["offline care"])[0].values
    unrelated = provider.embed_queries(["financial ledger"])[0].values
    assert first == second
    assert len(first) == 32
    assert math.isclose(sum(value * value for value in first), 1.0, rel_tol=1e-6)
    related_score = sum(a * b for a, b in zip(first, related, strict=True))
    unrelated_score = sum(a * b for a, b in zip(first, unrelated, strict=True))
    assert related_score > unrelated_score


def test_chunking_is_stable_overlapping_and_citation_aligned() -> None:
    text = "alpha " * 200 + "omega"
    chunker = DeterministicChunker(max_characters=200, overlap_characters=20)
    first = chunker.chunk_block(
        source_document_id="block_source",
        note_id="note_source",
        normalized_path="Notes/Source.md",
        text=text,
        citation=citation(),
    )
    second = chunker.chunk_block(
        source_document_id="block_source",
        note_id="note_source",
        normalized_path="Notes/Source.md",
        text=text,
        citation=citation(),
    )
    assert first == second
    assert len(first) > 1
    assert all(chunk.citation.span.character_start >= 100 for chunk in first)
    assert all(chunk.citation.normalized_path == "Notes/Source.md" for chunk in first)


def test_vector_codec_round_trip_and_validation() -> None:
    vector = EmbeddingVector(values=[0.25, -0.5, 0.75])
    blob, digest = encode_vector(vector, 3)
    assert len(blob) == 12
    assert len(digest) == 64
    decoded = decode_vector(blob, 3)
    assert all(
        math.isclose(actual, expected, rel_tol=1e-6)
        for actual, expected in zip(decoded, vector.values, strict=True)
    )
    with pytest.raises(ValueError, match="dimension"):
        encode_vector(vector, 2)
    with pytest.raises(ValueError, match="blob size"):
        decode_vector(blob, 4)


def test_embedding_configuration_rejects_downloads_and_incomplete_local_provider() -> None:
    with pytest.raises(ValueError, match="automatic"):
        EmbeddingSettings(allow_downloads=True)
    with pytest.raises(ValueError, match="requires"):
        EmbeddingSettings(provider="sentence_transformers")
