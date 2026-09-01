"""Privacy-safe, read-only vault inventory."""

from __future__ import annotations

import hashlib
import json
import os
from collections import defaultdict
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

from apollo.core.config import ApolloSettings
from apollo.core.contracts import SCHEMA_VERSION, PrivacyClassification, VaultFileRecord
from apollo.privacy import (
    contains_secret,
    has_excluded_frontmatter,
    looks_binary,
    normalize_relative_path,
    path_decision,
)


class InventoryExitCode(StrEnum):
    SUCCESS = "success"
    FINDINGS = "findings"
    ERROR = "error"


class ExclusionRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path_fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    reason: str


class InventoryManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: str = SCHEMA_VERSION
    generated_at: datetime
    vault_root_sha256: str
    records: list[VaultFileRecord] = Field(default_factory=list[VaultFileRecord])
    exclusions: list[ExclusionRecord] = Field(default_factory=list[ExclusionRecord])
    duplicate_hashes: dict[str, list[str]] = Field(default_factory=dict)
    case_collisions: list[list[str]] = Field(default_factory=list[list[str]])
    unreadable_markdown: list[str] = Field(default_factory=list)
    malformed_markdown: list[str] = Field(default_factory=list)

    def to_stable_json(self) -> str:
        return json.dumps(self.model_dump(mode="json"), indent=2, sort_keys=True) + "\n"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _root_fingerprint(root: Path) -> str:
    return hashlib.sha256(str(root.resolve()).casefold().encode()).hexdigest()


def _exclusion(relative_path: str, reason: str) -> ExclusionRecord:
    """Record an exclusion without persisting the excluded path itself."""
    fingerprint = hashlib.sha256(relative_path.casefold().encode()).hexdigest()
    return ExclusionRecord(path_fingerprint=fingerprint, reason=reason)


def _frontmatter_is_malformed(text: str) -> bool:
    if not text.startswith("---"):
        return False
    end = text.find("\n---", 3)
    if end == -1:
        return True
    try:
        parsed = yaml.safe_load(text[3:end])
    except yaml.YAMLError:
        return True
    return parsed is not None and not isinstance(parsed, dict)


def inventory_vault(settings: ApolloSettings) -> InventoryManifest:
    root = settings.vault_path.resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"Vault path is not a directory: {root}")

    records: list[VaultFileRecord] = []
    exclusions: list[ExclusionRecord] = []
    unreadable: list[str] = []
    malformed: list[str] = []
    paths_by_fold: dict[str, list[str]] = defaultdict(list)
    paths_by_hash: dict[str, list[str]] = defaultdict(list)

    for directory, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
        directory_path = Path(directory)
        kept_dirs: list[str] = []
        for dirname in sorted(dirnames, key=str.casefold):
            candidate = directory_path / dirname
            relative = normalize_relative_path(candidate, root)
            decision = path_decision(relative, settings.privacy)
            if decision.excluded:
                exclusions.append(_exclusion(relative, decision.reason or "excluded"))
            else:
                kept_dirs.append(dirname)
        dirnames[:] = kept_dirs

        for filename in sorted(filenames, key=str.casefold):
            path = directory_path / filename
            relative = normalize_relative_path(path, root)
            if path.is_symlink():
                exclusions.append(_exclusion(relative, "symlink"))
                continue
            decision = path_decision(relative, settings.privacy)
            if decision.excluded:
                exclusions.append(_exclusion(relative, decision.reason or "excluded"))
                continue
            try:
                stat = path.stat()
                if stat.st_size > settings.privacy.max_file_size_bytes:
                    exclusions.append(_exclusion(relative, "max_file_size"))
                    continue
                with path.open("rb") as handle:
                    sample = handle.read(8192)
                if settings.privacy.reject_binary and looks_binary(sample):
                    exclusions.append(_exclusion(relative, "binary"))
                    continue

                is_markdown = path.suffix.casefold() in {".md", ".markdown"}
                raw = path.read_bytes()
                if is_markdown:
                    try:
                        text = raw.decode("utf-8", errors="strict")
                    except UnicodeDecodeError:
                        unreadable.append(relative)
                        exclusions.append(_exclusion(relative, "invalid_utf8"))
                        continue
                    marker = has_excluded_frontmatter(
                        text, settings.privacy.excluded_frontmatter_markers
                    )
                    if marker:
                        exclusions.append(_exclusion(relative, f"frontmatter:{marker}"))
                        continue
                    if _frontmatter_is_malformed(text):
                        malformed.append(relative)
                else:
                    text = raw.decode("utf-8", errors="ignore")
                if settings.privacy.detect_secrets and contains_secret(text):
                    exclusions.append(_exclusion(relative, "secret_like"))
                    continue

                digest = _sha256(path)
                record = VaultFileRecord(
                    normalized_path=relative,
                    size_bytes=stat.st_size,
                    modified_at_ns=stat.st_mtime_ns,
                    sha256=digest,
                    is_markdown=is_markdown,
                    privacy=PrivacyClassification.INTERNAL,
                )
                records.append(record)
                paths_by_fold[relative.casefold()].append(relative)
                paths_by_hash[digest].append(relative)
            except (OSError, PermissionError):
                if path.suffix.casefold() in {".md", ".markdown"}:
                    unreadable.append(relative)
                exclusions.append(_exclusion(relative, "unreadable"))

    duplicates = {
        digest: sorted(paths, key=str.casefold)
        for digest, paths in paths_by_hash.items()
        if len(paths) > 1
    }
    collisions = [sorted(paths) for paths in paths_by_fold.values() if len(paths) > 1]
    return InventoryManifest(
        generated_at=datetime.now(UTC),
        vault_root_sha256=_root_fingerprint(root),
        records=sorted(records, key=lambda item: item.normalized_path.casefold()),
        exclusions=sorted(exclusions, key=lambda item: item.path_fingerprint),
        duplicate_hashes=duplicates,
        case_collisions=collisions,
        unreadable_markdown=sorted(set(unreadable), key=str.casefold),
        malformed_markdown=sorted(set(malformed), key=str.casefold),
    )


def write_manifest(manifest: InventoryManifest, destination: Path, vault_root: Path) -> None:
    resolved_destination = destination.resolve()
    try:
        resolved_destination.relative_to(vault_root.resolve())
    except ValueError:
        pass
    else:
        raise ValueError("Manifest destination must be outside the canonical vault")
    resolved_destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = resolved_destination.with_suffix(f"{resolved_destination.suffix}.tmp")
    temporary.write_text(manifest.to_stable_json(), encoding="utf-8", newline="\n")
    temporary.replace(resolved_destination)
