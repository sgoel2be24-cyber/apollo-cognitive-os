# Phase 2 CLI

Install the optional local runtime with `python -m uv sync --extra embeddings`. Copy the example
configuration to an ignored local file and set the explicit approved snapshot path. No command below
downloads a model.

```powershell
$env:HF_HUB_OFFLINE = "1"
$env:TRANSFORMERS_OFFLINE = "1"
python -m uv run apollo embeddings verify-model --config apollo.local.toml --json
python -m uv run apollo embeddings build --config apollo.local.toml --json
python -m uv run apollo embeddings status --config apollo.local.toml --json
python -m uv run apollo semantic-search "query" --config apollo.local.toml --json
python -m uv run apollo hybrid-search "query" --config apollo.local.toml --json
python -m uv run apollo eval phase2 --config apollo.local.toml --corpus evals/public/retrieval-v1.json --json
python -m uv run apollo embeddings rollback --config apollo.local.toml --json
```

`build` is incremental and transactional. `rollback` restores the latest eligible completed run, or
the run supplied with `--run-id`. JSON search output intentionally includes indexed source excerpts;
treat it as private when using a private vault. Runtime files belong under ignored `.apollo/`.
