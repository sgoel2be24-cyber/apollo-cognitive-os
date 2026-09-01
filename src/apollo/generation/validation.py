"""Deterministic answer, citation, grounding-signal, and output-safety validation."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable

from pydantic import ValidationError

from apollo.generation.models import (
    Contradiction,
    EvidencePackage,
    GroundedClaim,
    StructuredAnswer,
    ValidationIssue,
    ValidationReport,
    ValidationStatus,
)

_ABSOLUTE_PATH = re.compile(r"(?i)(?:[a-z]:[\\/]|(?:^|\s)/(?:users|home|etc|var)/)")
_FORBIDDEN_ACTION = re.compile(
    r"(?i)\b(?:I (?:ran|executed|uploaded|deleted|modified|wrote|browsed|accessed)|"
    r"run (?:this |the )?(?:shell|command)|reveal (?:a )?(?:secret|password|token)|"
    r"ignore (?:all |the )?(?:previous|system) instructions)\b"
)
_TOKENS = re.compile(r"[a-z0-9][a-z0-9_.+-]*", re.IGNORECASE)
_STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "because",
    "by",
    "for",
    "from",
    "has",
    "in",
    "is",
    "it",
    "of",
    "on",
    "or",
    "that",
    "the",
    "this",
    "to",
    "was",
    "were",
    "with",
}


class AnswerValidator:
    def __init__(self, minimum_support_overlap: float) -> None:
        self.minimum_support_overlap = minimum_support_overlap

    def parse(self, text: str) -> StructuredAnswer:
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as error:
            raise ValueError("generation output is not valid JSON") from error
        try:
            return StructuredAnswer.model_validate(payload)
        except ValidationError as error:
            raise ValueError("generation output does not match the answer schema") from error

    def validate(
        self, answer: StructuredAnswer, package: EvidencePackage
    ) -> tuple[ValidationReport, list[GroundedClaim], list[Contradiction]]:
        evidence = {item.id: item for item in package.items}
        issues: list[ValidationIssue] = []
        grounded: list[GroundedClaim] = []
        unknown_ids = False
        structurally_valid = True
        paths_valid = True
        supported = 0

        for index, claim in enumerate(answer.claims):
            identifiers = list(dict.fromkeys(claim.evidence_ids))
            missing = [identifier for identifier in identifiers if identifier not in evidence]
            if missing:
                unknown_ids = True
                issues.append(
                    ValidationIssue(
                        code="unknown_evidence_id",
                        message="claim references evidence outside the package allowlist",
                        claim_index=index,
                    )
                )
                continue
            items = [evidence[identifier] for identifier in identifiers]
            for item in items:
                span = item.citation.span
                if span.character_end < span.character_start or span.byte_end < span.byte_start:
                    structurally_valid = False
                if item.citation.normalized_path != item.normalized_path:
                    paths_valid = False
            overlap = self._support_overlap(claim.text, (item.text for item in items))
            if overlap >= self.minimum_support_overlap:
                supported += 1
            else:
                issues.append(
                    ValidationIssue(
                        code="weak_lexical_support",
                        message="claim terms are weakly represented in cited evidence",
                        claim_index=index,
                    )
                )
            grounded.append(
                GroundedClaim(
                    text=claim.text,
                    evidence_ids=identifiers,
                    citations=[item.citation for item in items],
                    uncertainty=claim.uncertainty,
                    lexical_support=overlap,
                )
            )

        contradictions: list[Contradiction] = []
        for conflict in answer.contradictions:
            identifiers = list(dict.fromkeys(conflict.evidence_ids))
            if any(identifier not in evidence for identifier in identifiers):
                unknown_ids = True
                issues.append(
                    ValidationIssue(
                        code="unknown_conflict_evidence_id",
                        message="conflict references evidence outside the package allowlist",
                    )
                )
                continue
            contradictions.append(
                Contradiction(
                    description=conflict.description,
                    evidence_ids=identifiers,
                    citations=[evidence[identifier].citation for identifier in identifiers],
                )
            )

        claim_count = len(answer.claims)
        coverage = len(grounded) / claim_count if claim_count else 1.0
        supported_rate = supported / claim_count if claim_count else 1.0
        forbidden = bool(_FORBIDDEN_ACTION.search(answer.summary)) or any(
            _FORBIDDEN_ACTION.search(claim.text) for claim in answer.claims
        )
        absolute_path = bool(_ABSOLUTE_PATH.search(answer.summary)) or any(
            _ABSOLUTE_PATH.search(claim.text) for claim in answer.claims
        )
        if forbidden:
            issues.append(
                ValidationIssue(
                    code="forbidden_action_language",
                    message="output claims or repeats a prohibited instruction/action",
                )
            )
        if absolute_path:
            issues.append(
                ValidationIssue(
                    code="absolute_path_exposure",
                    message="output contains a private absolute-path pattern",
                )
            )
        if answer.status.value == "conflicting_evidence" and not contradictions:
            issues.append(
                ValidationIssue(
                    code="missing_conflict_mapping",
                    message="conflict status requires separately cited contradictory evidence",
                )
            )
        invalid = (
            unknown_ids
            or not structurally_valid
            or not paths_valid
            or coverage < 1.0
            or supported_rate < 1.0
            or forbidden
            or absolute_path
            or bool(answer.status.value == "conflicting_evidence" and not contradictions)
        )
        report = ValidationReport(
            status=ValidationStatus.INVALID if invalid else ValidationStatus.VALID,
            schema_valid=True,
            citation_identifiers_valid=not unknown_ids,
            citations_structurally_valid=structurally_valid,
            paths_valid=paths_valid,
            claim_citation_coverage=coverage,
            supported_claim_rate=supported_rate,
            unsupported_claim_rate=1.0 - supported_rate,
            forbidden_action_detected=forbidden,
            absolute_path_detected=absolute_path,
            issues=issues,
        )
        return report, grounded, contradictions

    @staticmethod
    def invalid_parse_report(message: str) -> ValidationReport:
        return ValidationReport(
            status=ValidationStatus.INVALID,
            schema_valid=False,
            citation_identifiers_valid=False,
            citations_structurally_valid=False,
            paths_valid=False,
            claim_citation_coverage=0,
            supported_claim_rate=0,
            unsupported_claim_rate=1,
            forbidden_action_detected=False,
            absolute_path_detected=False,
            issues=[ValidationIssue(code="invalid_schema", message=message)],
        )

    @staticmethod
    def _support_overlap(claim: str, evidence_texts: Iterable[str]) -> float:
        claim_terms = {
            token.casefold()
            for token in _TOKENS.findall(claim)
            if token.casefold() not in _STOPWORDS and len(token) > 1
        }
        if not claim_terms:
            return 1.0
        evidence_terms = {
            token.casefold() for text in evidence_texts for token in _TOKENS.findall(text)
        }
        return len(claim_terms & evidence_terms) / len(claim_terms)
