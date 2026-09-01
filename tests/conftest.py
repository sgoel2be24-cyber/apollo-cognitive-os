from __future__ import annotations

from pathlib import Path

import pytest

from apollo.core.config import ApolloSettings, PrivacySettings


@pytest.fixture
def fixture_vault() -> Path:
    return Path(__file__).resolve().parents[1] / "fixtures" / "synthetic-vault"


@pytest.fixture
def fixture_settings(tmp_path: Path, fixture_vault: Path) -> ApolloSettings:
    return ApolloSettings(
        vault_path=fixture_vault,
        data_path=tmp_path / "data",
        sandbox_path=tmp_path / "sandbox",
        privacy=PrivacySettings(excluded_paths=[".git", ".obsidian", "Excluded"]),
    )
