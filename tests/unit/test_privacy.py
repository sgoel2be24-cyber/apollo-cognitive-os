from __future__ import annotations

from pathlib import Path

from apollo.core.config import PrivacySettings
from apollo.privacy import (
    contains_secret,
    has_excluded_frontmatter,
    looks_binary,
    normalize_relative_path,
    path_decision,
    redact_secrets,
)


def test_path_normalization_is_posix(tmp_path: Path) -> None:
    nested = tmp_path / "Folder" / "Note.md"
    nested.parent.mkdir()
    nested.touch()
    assert normalize_relative_path(nested, tmp_path) == "Folder/Note.md"


def test_excluded_path_is_case_insensitive() -> None:
    decision = path_decision("EXCLUDED/Note.md", PrivacySettings(excluded_paths=["Excluded"]))
    assert decision.excluded


def test_excluded_glob_is_case_insensitive() -> None:
    settings = PrivacySettings(excluded_paths=[], excluded_globs=["**/*.pem"])
    decision = path_decision("Keys/PRIVATE.PEM", settings)
    assert decision.excluded
    assert decision.reason == "excluded_glob:**/*.pem"


def test_excluded_frontmatter_marker() -> None:
    text = "---\napollo_exclude: true\n---\n# Hidden"
    assert has_excluded_frontmatter(text, ["apollo_exclude"]) == "apollo_exclude"


def test_binary_detection() -> None:
    assert looks_binary(b"hello\x00world")
    assert not looks_binary(b"plain markdown\n")


def test_secret_detection_and_redaction() -> None:
    text = "api_key = synthetic_secret_123456789"
    assert contains_secret(text)
    redacted = redact_secrets(text)
    assert "synthetic_secret" not in redacted
    assert "[REDACTED]" in redacted
