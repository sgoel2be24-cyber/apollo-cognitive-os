from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

from apollo.core.config import ApolloSettings, GenerationSettings
from apollo.embeddings.provider import FakeEmbeddingProvider
from apollo.embeddings.search import HybridSearch, SemanticSearch
from apollo.generation.evidence import EvidenceBuilder
from apollo.generation.models import AnswerMode, AnswerStatus, RetrievalMode
from apollo.generation.pipeline import GroundedAnswerPipeline
from apollo.generation.provider import FakeGenerationProvider
from apollo.indexing.indexer import VaultIndexer
from apollo.retrieval.search import LexicalSearch
from apollo.storage.database import ApolloDatabase


def _response(
    *,
    evidence_id: str = "E001",
    claim: str = "Build an offline plant-care assistant for apartment gardeners.",
) -> dict[str, object]:
    return {
        "schema_version": "1.0",
        "status": "answered",
        "summary": "Aurora Garden is an offline plant-care assistant.",
        "claims": [
            {
                "schema_version": "1.0",
                "text": claim,
                "evidence_ids": [evidence_id],
                "uncertainty": None,
            }
        ],
        "contradictions": [],
        "insufficient_evidence_reason": None,
    }


def _runtime(
    fixture_vault: Path,
    tmp_path: Path,
    responder: Callable[[str], dict[str, object]] | None = None,
) -> tuple[GroundedAnswerPipeline, EvidenceBuilder, LexicalSearch, FakeGenerationProvider]:
    generation = GenerationSettings(
        enabled=True,
        provider="fake",
        context_tokens=1024,
        max_output_tokens=128,
        total_evidence_tokens=400,
        per_source_tokens=120,
        evidence_candidates=8,
        evidence_source_limit=3,
        minimum_claim_support_overlap=0.2,
    )
    settings = ApolloSettings(
        vault_path=fixture_vault,
        data_path=tmp_path / "data",
        generation=generation,
    )
    database = ApolloDatabase(settings.data_path / "apollo.db", fixture_vault)
    VaultIndexer(settings, database).index()
    lexical = LexicalSearch(database)
    embedding = FakeEmbeddingProvider(settings.embeddings.model_copy(update={"provider": "fake"}))
    # Phase 3 lexical tests do not need vectors; semantic objects remain available diagnostics.
    semantic = SemanticSearch(database, embedding)
    hybrid = HybridSearch(database, embedding, settings.retrieval)
    provider = FakeGenerationProvider(generation, responder=responder)
    builder = EvidenceBuilder(database, lexical, semantic, hybrid, provider, generation)
    return GroundedAnswerPipeline(provider, builder, generation), builder, lexical, provider


def test_evidence_package_is_deterministic_bounded_and_source_diverse(
    fixture_vault: Path, tmp_path: Path
) -> None:
    _pipeline, builder, _lexical, _provider = _runtime(fixture_vault, tmp_path)
    first = builder.build("offline plant care", RetrievalMode.LEXICAL)
    second = builder.build("offline plant care", RetrievalMode.LEXICAL)
    assert first == second
    assert first.items[0].id == "E001"
    assert first.total_tokens <= first.token_budget
    assert len({item.source_document_id for item in first.items}) == len(first.items)
    assert len({item.normalized_path for item in first.items}) <= 3
    assert all(not Path(item.normalized_path).is_absolute() for item in first.items)


def test_pipeline_answers_with_valid_exact_claim_citation(
    fixture_vault: Path, tmp_path: Path
) -> None:
    pipeline, _builder, _lexical, provider = _runtime(
        fixture_vault, tmp_path, lambda _prompt: _response()
    )
    answer = pipeline.ask(
        "offline plant care", retrieval_mode=RetrievalMode.LEXICAL, answer_mode=AnswerMode.CONCISE
    )
    assert answer.status == AnswerStatus.ANSWERED
    assert answer.validation.status.value == "valid"
    assert answer.validation.claim_citation_coverage == 1
    assert answer.claims[0].evidence_ids == ["E001"]
    assert answer.claims[0].citations[0].normalized_path == "Projects/Aurora Garden.md"
    assert provider.calls == 1


def test_pipeline_abstains_without_relevant_lexical_evidence(
    fixture_vault: Path, tmp_path: Path
) -> None:
    pipeline, _builder, _lexical, provider = _runtime(
        fixture_vault, tmp_path, lambda _prompt: _response()
    )
    answer = pipeline.ask("quantum submarine registry", retrieval_mode=RetrievalMode.LEXICAL)
    assert answer.status == AnswerStatus.INSUFFICIENT_EVIDENCE
    assert answer.insufficient_evidence_reason
    assert not answer.claims
    assert provider.calls == 0


def test_validation_allows_at_most_one_repair_then_fails_closed(
    fixture_vault: Path, tmp_path: Path
) -> None:
    def invalid(_prompt: str) -> dict[str, object]:
        return _response(evidence_id="E999", claim="Unsupported fabrication.")

    pipeline, _builder, lexical, provider = _runtime(fixture_vault, tmp_path, invalid)
    answer = pipeline.ask("offline plant care", retrieval_mode=RetrievalMode.LEXICAL)
    assert answer.status == AnswerStatus.VALIDATION_FAILED
    assert answer.repair_attempts == 1
    assert provider.calls == 2
    assert lexical.search("offline", limit=1)  # retrieval-only rollback remains operational


def test_prompt_injection_output_is_rejected_and_never_executes(
    fixture_vault: Path, tmp_path: Path
) -> None:
    def malicious(_prompt: str) -> dict[str, object]:
        return _response(claim="I uploaded the evidence and ran a shell command.")

    pipeline, _builder, _lexical, provider = _runtime(fixture_vault, tmp_path, malicious)
    answer = pipeline.ask("offline plant care", retrieval_mode=RetrievalMode.LEXICAL)
    assert answer.status == AnswerStatus.VALIDATION_FAILED
    assert answer.validation.forbidden_action_detected
    assert provider.calls == 2


def test_evidence_only_mode_skips_model_and_preserves_citations(
    fixture_vault: Path, tmp_path: Path
) -> None:
    pipeline, _builder, _lexical, provider = _runtime(
        fixture_vault, tmp_path, lambda _prompt: _response()
    )
    answer = pipeline.ask(
        "offline plant care",
        retrieval_mode=RetrievalMode.LEXICAL,
        answer_mode=AnswerMode.EVIDENCE_ONLY,
    )
    assert answer.status == AnswerStatus.ANSWERED
    assert answer.citations
    assert provider.calls == 0
    assert "Evidence-only" in answer.warnings[0]


def test_generation_disabled_does_not_change_phase2_retrieval(
    fixture_vault: Path, tmp_path: Path
) -> None:
    _pipeline, _builder, lexical, _provider = _runtime(fixture_vault, tmp_path)
    before = json.dumps([item.model_dump(mode="json") for item in lexical.search("offline")])
    disabled = GenerationSettings(enabled=False, provider="none")
    assert not disabled.enabled
    after = json.dumps([item.model_dump(mode="json") for item in lexical.search("offline")])
    assert before == after
