"""Stable identifiers derived only from public structural inputs."""

from __future__ import annotations

import hashlib
import unicodedata


def normalize_identifier_part(value: str) -> str:
    """Normalize separators and Unicode without erasing case-significant display data."""
    return unicodedata.normalize("NFC", value.replace("\\", "/").strip())


def stable_id(kind: str, *parts: str) -> str:
    """Return a compact deterministic ID independent of time, order, and absolute paths."""
    payload = "\x1f".join([kind, *(normalize_identifier_part(part) for part in parts)])
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]
    return f"{kind}_{digest}"
