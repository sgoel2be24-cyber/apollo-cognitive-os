from __future__ import annotations

import json
import shutil
from pathlib import Path

from typer.testing import CliRunner

from apollo.cli.app import app

runner = CliRunner()


def phase3_config(fixture_vault: Path, tmp_path: Path) -> Path:
    vault = tmp_path / "vault"
    shutil.copytree(fixture_vault, vault)
    config = tmp_path / "apollo.toml"
    config.write_text(
        f'vault_path = "{vault.as_posix()}"\n'
        f'data_path = "{(tmp_path / "data").as_posix()}"\n'
        "read_only = true\n"
        "existing_note_writes_enabled = false\n"
        "[privacy]\n"
        'excluded_paths = [".obsidian", ".git", "Excluded"]\n'
        "[generation]\n"
        "enabled = true\n"
        'provider = "fake"\n'
        "context_tokens = 1024\n"
        "max_output_tokens = 128\n"
        "total_evidence_tokens = 400\n"
        "per_source_tokens = 120\n",
        encoding="utf-8",
    )
    return config


def test_phase3_cli_answer_evidence_disable_and_rollback(
    fixture_vault: Path, tmp_path: Path
) -> None:
    config = phase3_config(fixture_vault, tmp_path)
    rebuild = runner.invoke(app, ["vault", "rebuild", "--config", str(config)])
    assert rebuild.exit_code == 2, rebuild.output  # malformed public-fixture finding

    inspected = runner.invoke(app, ["generation", "config", "--config", str(config), "--json"])
    assert inspected.exit_code == 0
    assert json.loads(inspected.output)["enabled"] is True

    status = runner.invoke(app, ["generation", "status", "--config", str(config), "--json"])
    assert status.exit_code == 0
    assert json.loads(status.output)["available"] is True

    answered = runner.invoke(
        app,
        [
            "generation",
            "ask",
            "offline plant care",
            "--config",
            str(config),
            "--retrieval",
            "lexical",
            "--json",
        ],
    )
    assert answered.exit_code == 0, answered.output
    payload = json.loads(answered.output)
    assert payload["status"] == "answered"
    assert payload["validation"]["status"] == "valid"

    evidence = runner.invoke(
        app,
        ["generation", "evidence", "offline plant care", "--config", str(config), "--json"],
    )
    assert evidence.exit_code == 0
    assert all(
        item["text"].startswith("[redacted") for item in json.loads(evidence.output)["items"]
    )

    disabled = runner.invoke(app, ["generation", "disable", "--config", str(config)])
    assert disabled.exit_code == 0
    blocked = runner.invoke(
        app, ["generation", "ask", "offline", "--config", str(config), "--json"]
    )
    assert blocked.exit_code == 1
    retrieval = runner.invoke(app, ["search", "offline", "--config", str(config), "--json"])
    assert retrieval.exit_code == 0

    enabled = runner.invoke(app, ["generation", "enable", "--config", str(config)])
    assert enabled.exit_code == 0
    evidence_only = runner.invoke(
        app,
        [
            "generation",
            "ask",
            "offline plant care",
            "--config",
            str(config),
            "--retrieval",
            "lexical",
            "--mode",
            "evidence_only",
            "--json",
        ],
    )
    assert evidence_only.exit_code == 0
    assert json.loads(evidence_only.output)["model_identity"] is None
