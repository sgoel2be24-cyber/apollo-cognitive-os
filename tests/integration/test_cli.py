from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from apollo.cli.app import app

runner = CliRunner()


def test_inventory_cli_json_dry_run(fixture_vault: Path, tmp_path: Path) -> None:
    config = tmp_path / "apollo.toml"
    config.write_text(
        f'vault_path = "{fixture_vault.as_posix()}"\n'
        f'data_path = "{(tmp_path / "data").as_posix()}"\n'
        "read_only = true\n"
        '[privacy]\nexcluded_paths = ["Excluded"]\n',
        encoding="utf-8",
    )
    result = runner.invoke(
        app, ["vault", "inventory", "--config", str(config), "--json", "--dry-run"]
    )
    assert result.exit_code == 2, result.output  # expected malformed-YAML finding
    assert '"schema_version": "1.0"' in result.output
    assert not (tmp_path / "data" / "vault-manifest.json").exists()
