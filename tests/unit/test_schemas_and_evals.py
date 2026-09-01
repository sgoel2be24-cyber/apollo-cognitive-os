from __future__ import annotations

import json
from pathlib import Path

from jsonschema.validators import Draft202012Validator

from apollo.core.contracts import (
    EntityRecord,
    EvaluationQuestion,
    MemoryRecord,
    Proposal,
    Provenance,
    RelationRecord,
)
from apollo.document.models import Citation, ParsedNote
from apollo.embeddings.models import (
    EmbeddingChunk,
    EmbeddingRun,
    EmbeddingVector,
    HybridResult,
    ProviderIdentity,
    SemanticResult,
)
from apollo.generation.models import (
    EvidencePackage,
    GenerationIdentity,
    GroundedAnswer,
    StructuredAnswer,
    ValidationReport,
)
from apollo.knowledge.models import GraphEdge, GraphNode
from apollo.retrieval.models import IndexedDocument, RetrievalResult


def test_checked_in_schemas_are_valid_json() -> None:
    schema_dir = Path(__file__).resolve().parents[2] / "schemas"
    expected = {
        "memory",
        "entity",
        "relation",
        "provenance",
        "proposal",
        "evaluation-question",
        "parsed-note",
        "citation",
        "graph-node",
        "graph-edge",
        "retrieval-result",
        "indexed-document",
        "embedding-provider",
        "embedding-vector",
        "embedding-chunk",
        "embedding-run",
        "semantic-result",
        "hybrid-result",
        "generation-identity",
        "evidence-package",
        "structured-answer",
        "grounded-answer",
        "answer-validation",
    }
    actual = {path.name.removesuffix(".schema.json") for path in schema_dir.glob("*.schema.json")}
    assert actual == expected
    for path in schema_dir.glob("*.schema.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data["type"] == "object"
        Draft202012Validator.check_schema(data)


def test_checked_in_schemas_match_contracts() -> None:
    root = Path(__file__).resolve().parents[2]
    models = {
        "memory": MemoryRecord,
        "entity": EntityRecord,
        "relation": RelationRecord,
        "provenance": Provenance,
        "proposal": Proposal,
        "evaluation-question": EvaluationQuestion,
        "parsed-note": ParsedNote,
        "citation": Citation,
        "graph-node": GraphNode,
        "graph-edge": GraphEdge,
        "retrieval-result": RetrievalResult,
        "indexed-document": IndexedDocument,
        "embedding-provider": ProviderIdentity,
        "embedding-vector": EmbeddingVector,
        "embedding-chunk": EmbeddingChunk,
        "embedding-run": EmbeddingRun,
        "semantic-result": SemanticResult,
        "hybrid-result": HybridResult,
        "generation-identity": GenerationIdentity,
        "evidence-package": EvidencePackage,
        "structured-answer": StructuredAnswer,
        "grounded-answer": GroundedAnswer,
        "answer-validation": ValidationReport,
    }
    for name, model in models.items():
        checked_in = json.loads((root / "schemas" / f"{name}.schema.json").read_text())
        assert checked_in == model.model_json_schema()


def test_public_evaluation_baseline_is_frozen_and_valid() -> None:
    path = Path(__file__).resolve().parents[2] / "evals" / "public" / "retrieval-v1.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["frozen"] is True
    assert 20 <= len(data["questions"]) <= 30
    questions = [EvaluationQuestion.model_validate(item) for item in data["questions"]]
    assert len({question.id for question in questions}) == len(questions)
