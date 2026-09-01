from __future__ import annotations

import json
import shutil
from pathlib import Path

from typer.testing import CliRunner

from apollo.cli.app import app

runner = CliRunner()


def phase2_config(fixture_vault: Path, tmp_path: Path) -> Path:
    vault = tmp_path / "vault"
    shutil.copytree(fixture_vault, vault)
    config = tmp_path / "apollo.toml"
    config.write_text(
        f'vault_path = "{vault.as_posix()}"\n'
        f'data_path = "{(tmp_path / "data").as_posix()}"\n'
        "read_only = true\n"
        '[privacy]\nexcluded_paths = ["Excluded", ".git", ".obsidian"]\n'
        "[embeddings]\n"
        'provider = "fake"\nmodel_id = "apollo/fake-v1"\nrevision = "v1"\n'
        "dimension = 384\nmax_tokens = 512\nallow_downloads = false\n",
        encoding="utf-8",
    )
    return config


def test_phase2_cli_build_search_evaluate_and_rollback(fixture_vault: Path, tmp_path: Path) -> None:
    config = phase2_config(fixture_vault, tmp_path)
    rebuild = runner.invoke(app, ["vault", "rebuild", "--config", str(config)])
    assert rebuild.exit_code == 2, rebuild.output

    build = runner.invoke(app, ["embeddings", "build", "--config", str(config), "--json"])
    assert build.exit_code == 0, build.output
    build_data = json.loads(build.output)
    assert build_data["embedded_chunks"] > 0

    status = runner.invoke(app, ["embeddings", "status", "--config", str(config), "--json"])
    assert status.exit_code == 0, status.output
    assert json.loads(status.output)["vector_count"] == build_data["scanned_chunks"]

    semantic = runner.invoke(
        app,
        ["semantic-search", "offline plant care", "--config", str(config), "--json"],
    )
    assert semantic.exit_code == 0, semantic.output
    assert json.loads(semantic.output)[0]["normalized_path"] == "Projects/Aurora Garden.md"

    hybrid = runner.invoke(
        app, ["hybrid-search", "offline plant care", "--config", str(config), "--json"]
    )
    assert hybrid.exit_code == 0, hybrid.output
    assert json.loads(hybrid.output)[0]["normalized_path"] == "Projects/Aurora Garden.md"

    corpus = Path(__file__).resolve().parents[2] / "evals" / "public" / "retrieval-v1.json"
    evaluation = runner.invoke(
        app,
        [
            "eval",
            "phase2",
            "--config",
            str(config),
            "--corpus",
            str(corpus),
            "--json",
        ],
    )
    assert evaluation.exit_code == 0, evaluation.output
    assert json.loads(evaluation.output)["hybrid"]["question_count"] == 20

    rollback = runner.invoke(
        app,
        [
            "embeddings",
            "rollback",
            "--config",
            str(config),
            "--run-id",
            build_data["id"],
            "--json",
        ],
    )
    assert rollback.exit_code == 0, rollback.output
    assert json.loads(rollback.output)["status"] == "rolled_back"
