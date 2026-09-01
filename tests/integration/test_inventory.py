from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from apollo.core.config import ApolloSettings
from apollo.vault.inventory import inventory_vault, write_manifest


def tree_hashes(root: Path) -> dict[str, str]:
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in root.rglob("*")
        if path.is_file()
    }


def test_inventory_excludes_private_and_secret_files(fixture_settings: ApolloSettings) -> None:
    manifest = inventory_vault(fixture_settings)
    included = {record.normalized_path for record in manifest.records}
    assert "Excluded/Private Example.md" not in included
    assert "Secrets/Synthetic Token.md" not in included
    reasons = {item.reason for item in manifest.exclusions}
    assert any(reason.startswith("excluded_path") for reason in reasons)
    assert "secret_like" in reasons
    assert manifest.malformed_markdown == ["Malformed/Broken Frontmatter.md"]


def test_inventory_does_not_mutate_vault(fixture_settings: ApolloSettings) -> None:
    before = tree_hashes(fixture_settings.vault_path)
    inventory_vault(fixture_settings)
    after = tree_hashes(fixture_settings.vault_path)
    assert after == before


def test_duplicate_detection(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "one.md").write_text("same", encoding="utf-8")
    (vault / "two.md").write_text("same", encoding="utf-8")
    settings = ApolloSettings(vault_path=vault, data_path=tmp_path / "data")
    manifest = inventory_vault(settings)
    assert list(manifest.duplicate_hashes.values()) == [["one.md", "two.md"]]


def test_secret_detection_applies_to_non_markdown_text(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "credentials.txt").write_text("password = synthetic_password_123456", encoding="utf-8")
    manifest = inventory_vault(ApolloSettings(vault_path=vault))
    assert manifest.records == []
    assert [item.reason for item in manifest.exclusions] == ["secret_like"]


def test_invalid_utf8_markdown_is_reported(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "bad.md").write_bytes(b"\xff\xfe\xfa")
    manifest = inventory_vault(ApolloSettings(vault_path=vault))
    assert manifest.unreadable_markdown == ["bad.md"]


def test_manifest_cannot_be_written_inside_vault(
    fixture_settings: ApolloSettings,
) -> None:
    manifest = inventory_vault(fixture_settings)
    with pytest.raises(ValueError, match="outside"):
        write_manifest(
            manifest,
            fixture_settings.vault_path / "manifest.json",
            fixture_settings.vault_path,
        )


def test_manifest_is_written_outside_vault(
    fixture_settings: ApolloSettings, tmp_path: Path
) -> None:
    manifest = inventory_vault(fixture_settings)
    destination = tmp_path / "manifest.json"
    write_manifest(manifest, destination, fixture_settings.vault_path)
    assert destination.is_file()
    assert "Synthetic Token" not in destination.read_text(encoding="utf-8")
