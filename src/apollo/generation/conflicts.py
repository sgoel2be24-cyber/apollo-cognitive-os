"""Conservative deterministic conflict signals over separate evidence records."""

from __future__ import annotations

import re
from itertools import combinations

from apollo.generation.models import EvidenceItem, EvidencePackage

_NUMBER = re.compile(r"(?<!\w)(?:\d{4}-\d{2}-\d{2}|\d+(?:\.\d+)?%?)(?!\w)")
_STATUS = re.compile(
    r"(?i)\b(active|inactive|complete|completed|pending|failed|cancelled|approved|rejected|"
    r"mandatory|optional|enabled|disabled|open|closed)\b"
)
_NEGATION = re.compile(r"(?i)\b(?:not|never|no longer|rejected|must not|cannot|can't)\b")
_EXPLICIT = re.compile(r"(?i)\b(?:conflict(?:s|ing)? with|contradict(?:s|ed|ory)?|unresolved)\b")
_WORD = re.compile(r"[a-z][a-z0-9_-]+", re.IGNORECASE)
_STOP = {"and", "are", "for", "from", "is", "it", "of", "on", "the", "this", "to", "was"}


def detect_conflict_pairs(package: EvidencePackage) -> list[tuple[EvidenceItem, EvidenceItem]]:
    pairs: list[tuple[EvidenceItem, EvidenceItem]] = []
    query_terms = {word.casefold() for word in _WORD.findall(package.normalized_query)} - _STOP
    for left, right in combinations(package.items, 2):
        if left.normalized_path == right.normalized_path:
            continue
        left_numbers, right_numbers = (
            set(_NUMBER.findall(left.text)),
            set(_NUMBER.findall(right.text)),
        )
        left_status, right_status = (
            set(_STATUS.findall(left.text)),
            set(_STATUS.findall(right.text)),
        )
        left_terms = {word.casefold() for word in _WORD.findall(left.text)} - _STOP
        right_terms = {word.casefold() for word in _WORD.findall(right.text)} - _STOP
        shared_terms = left_terms & right_terms
        both_query_relevant = bool(left_terms & query_terms) and bool(right_terms & query_terms)
        numeric_conflict = bool(
            len(shared_terms) >= 2
            and left_numbers
            and right_numbers
            and left_numbers.isdisjoint(right_numbers)
        )
        status_conflict = bool(
            len(shared_terms) >= 2
            and left_status
            and right_status
            and left_status.isdisjoint(right_status)
        )
        negation_conflict = len(shared_terms) >= 3 and (
            bool(_NEGATION.search(left.text)) != bool(_NEGATION.search(right.text))
        )
        explicit = both_query_relevant and bool(
            _EXPLICIT.search(left.text) or _EXPLICIT.search(right.text)
        )
        if explicit or numeric_conflict or status_conflict or negation_conflict:
            pairs.append((left, right))
    return pairs
