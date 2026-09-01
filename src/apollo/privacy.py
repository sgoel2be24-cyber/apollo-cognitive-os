"""Privacy exclusions, binary detection, and secret redaction."""

from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from apollo.core.config import PrivacySettings

SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)(api[_-]?key|secret|token|password)\s*[:=]\s*['\"]?([^\s'\"]{8,})"),
    re.compile(r"\b(?:sk|ghp|github_pat)_[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
)


@dataclass(frozen=True)
class PrivacyDecision:
    excluded: bool
    reason: str | None = None


def normalize_relative_path(path: Path, root: Path) -> str:
    relative = path.resolve().relative_to(root.resolve())
    return PurePosixPath(*relative.parts).as_posix()


def path_decision(relative_path: str, settings: PrivacySettings) -> PrivacyDecision:
    folded = relative_path.casefold()
    for excluded in settings.excluded_paths:
        normalized = excluded.replace("\\", "/").strip("/").casefold()
        if folded == normalized or folded.startswith(f"{normalized}/"):
            return PrivacyDecision(True, f"excluded_path:{excluded}")
    for pattern in settings.excluded_globs:
        normalized_pattern = pattern.replace("\\", "/").casefold()
        if fnmatch.fnmatch(folded, normalized_pattern):
            return PrivacyDecision(True, f"excluded_glob:{pattern}")
    return PrivacyDecision(False)


def looks_binary(sample: bytes) -> bool:
    if b"\x00" in sample:
        return True
    if not sample:
        return False
    text_controls = {7, 8, 9, 10, 12, 13, 27}
    suspicious = sum(byte < 32 and byte not in text_controls for byte in sample)
    return suspicious / len(sample) > 0.05


def has_excluded_frontmatter(text: str, markers: list[str]) -> str | None:
    if not text.startswith("---"):
        return None
    end = text.find("\n---", 3)
    if end == -1:
        return None
    frontmatter = text[3:end].casefold()
    for marker in markers:
        pattern = rf"(?m)^\s*{re.escape(marker.casefold())}\s*:\s*(true|yes|1|excluded)\s*$"
        if re.search(pattern, frontmatter):
            return marker
    return None


def contains_secret(text: str) -> bool:
    return any(pattern.search(text) for pattern in SECRET_PATTERNS)


def redact_secrets(text: str) -> str:
    redacted = text
    for pattern in SECRET_PATTERNS:
        if pattern.groups >= 2:
            redacted = pattern.sub(lambda match: f"{match.group(1)}=[REDACTED]", redacted)
        else:
            redacted = pattern.sub("[REDACTED_SECRET]", redacted)
    return redacted
