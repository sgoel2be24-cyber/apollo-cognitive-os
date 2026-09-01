"""Generate checked-in JSON Schemas from APOLLO contracts."""

from __future__ import annotations

import json
from pathlib import Path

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

MODELS = {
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


def main() -> None:
    target = Path(__file__).resolve().parents[1] / "schemas"
    target.mkdir(exist_ok=True)
    for name, model in MODELS.items():
        output = target / f"{name}.schema.json"
        output.write_text(
            json.dumps(model.model_json_schema(), indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
            newline="\n",
        )


if __name__ == "__main__":
    main()
