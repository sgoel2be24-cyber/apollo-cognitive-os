from __future__ import annotations

import json
import shutil
from pathlib import Path

from typer.testing import CliRunner

from apollo.cli.app import app

runner = CliRunner()


def phase1_config(fixture_vault: Path, tmp_path: Path) -> tuple[Path, Path]:
    vault = tmp_path / "vault"
    shutil.copytree(fixture_vault, vault)
    config = tmp_path / "apollo.toml"
    config.write_text(
        f'vault_path = "{vault.as_posix()}"\n'
        f'data_path = "{(tmp_path / "data").as_posix()}"\n'
        "read_only = true\n"
        '[privacy]\nexcluded_paths = ["Excluded", ".git", ".obsidian"]\n',
        encoding="utf-8",
    )
    return config, vault


def test_phase1_cli_workflow(fixture_vault: Path, tmp_path: Path) -> None:
    config, _vault = phase1_config(fixture_vault, tmp_path)
    parse = runner.invoke(
        app,
        ["note", "parse", "Projects/Aurora Garden.md", "--config", str(config), "--json"],
    )
    assert parse.exit_code == 0, parse.output
    assert json.loads(parse.output)["note"]["title"] == "Aurora Garden"

    rebuild = runner.invoke(app, ["vault", "rebuild", "--config", str(config), "--json"])
    assert rebuild.exit_code == 2, rebuild.output  # malformed fixture finding
    assert json.loads(rebuild.output)["parsed_files"] > 0

    status = runner.invoke(app, ["vault", "status", "--config", str(config), "--json"])
    assert status.exit_code == 0, status.output
    assert json.loads(status.output)["counts"]["notes"] > 0

    search = runner.invoke(
        app, ["search", "offline reliability", "--config", str(config), "--json"]
    )
    assert search.exit_code == 0, search.output
    assert json.loads(search.output)[0]["normalized_path"] == "Projects/Aurora Garden.md"

    inspect = runner.invoke(
        app, ["note", "inspect", "Projects/Aurora Garden.md", "--config", str(config)]
    )
    assert inspect.exit_code == 0, inspect.output

    neighbors = runner.invoke(
        app,
        ["graph", "neighbors", "Projects/Aurora Garden.md", "--config", str(config), "--json"],
    )
    assert neighbors.exit_code == 0, neighbors.output
    assert json.loads(neighbors.output)

    citations = runner.invoke(app, ["citations", "validate", "--config", str(config), "--json"])
    assert citations.exit_code == 0, citations.output
    assert json.loads(citations.output)["invalid"] == 0


def test_public_evaluation_cli(fixture_vault: Path, tmp_path: Path) -> None:
    config, _vault = phase1_config(fixture_vault, tmp_path)
    runner.invoke(app, ["vault", "rebuild", "--config", str(config)])
    corpus = Path(__file__).resolve().parents[2] / "evals" / "public" / "retrieval-v1.json"
    result = runner.invoke(
        app,
        [
            "eval",
            "retrieval",
            "--config",
            str(config),
            "--corpus",
            str(corpus),
            "--json",
        ],
    )
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["metrics"]["question_count"] == 20
