from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from apollo.core.contracts import (
    MemoryRecord,
    MemoryType,
    Provenance,
    SourceKind,
    SourceLocator,
)


def provenance() -> Provenance:
    return Provenance(
        source_kind=SourceKind.VAULT_NOTE,
        locator=SourceLocator(path="Projects/Aurora.md", heading="Goal"),
        content_sha256="a" * 64,
        observed_at=datetime(2026, 1, 1, tzinfo=UTC),
    )


def test_contracts_forbid_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        SourceLocator(path="note.md", unknown=True)  # type: ignore[call-arg]


def test_memory_scores_are_bounded() -> None:
    with pytest.raises(ValidationError):
        MemoryRecord(
            id="mem_1",
            memory_type=MemoryType.SEMANTIC,
            statement="Evidence-backed claim",
            provenance=[provenance()],
            confidence=1.1,
            importance=0.5,
        )


@given(st.text(min_size=1).filter(lambda value: "\x00" not in value))
def test_source_locator_stable_serialization_round_trip(path: str) -> None:
    original = SourceLocator(path=path)
    restored = SourceLocator.model_validate_json(original.stable_json())
    assert restored == original
    assert json.loads(original.stable_json())["schema_version"] == "1.0"
