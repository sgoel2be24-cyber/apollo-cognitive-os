# Phase 0 Verification Report

Date: 2026-07-11  
Python: 3.13.5  
uv: 0.11.28  
Repository: local `apollo-cognitive-os` checkout  
Vault: configured locally and intentionally omitted from tracked configuration

## Results

| Check | Result |
| --- | --- |
| Clean environment installation | Pass: 41 packages installed from `.[dev]` |
| Tests | Pass: 20 |
| Ruff | Pass |
| Pyright strict | Pass: 0 errors, 0 warnings |
| JSON Schema validation/drift | Pass: six Draft 2020-12 schemas |
| Synthetic inventory | Completed with expected exit 2: 12 included, 2 exclusions, 1 intentional malformed frontmatter finding |
| Synthetic privacy sentinels | Pass: excluded filenames and secret value absent from manifest |
| Real inventory | Pass: exit 0, 67 included records, 65 Markdown files, 2 exclusions |
| Real path/encoding findings | 0 case collisions, 0 unreadable Markdown, 0 malformed Markdown |
| Real duplicate finding | 1 duplicate-content group; paths retained only in ignored local manifest |
| Vault immutability | Pass: 739 before, 739 after, 0 changed/removed, 0 added |
| Output boundary | Pass: manifest stored outside the vault under ignored `.apollo/data` |

## Commands executed

```powershell
python -m pip install --user uv
git init -b main
python -m uv sync --extra dev
python -m uv run python scripts/generate_schemas.py
python -m uv run pytest -q
python -m uv run ruff check .
python -m uv run pyright

.venv\Scripts\apollo.exe vault inventory `
  --config apollo.example.toml `
  --output .apollo\data\synthetic-vault-manifest.json

.venv\Scripts\apollo.exe vault inventory `
  --config apollo.local.toml `
  --output .apollo\data\real-vault-manifest.json

python -m uv venv .phase0-clean-venv --python 3.13
python -m uv pip install `
  --python .phase0-clean-venv\Scripts\python.exe `
  --editable ".[dev]"
.phase0-clean-venv\Scripts\python.exe -m pytest -q
.phase0-clean-venv\Scripts\ruff.exe check .
.phase0-clean-venv\Scripts\pyright.exe
```

The real-vault verification wrapped inventory between complete recursive SHA-256 snapshots and
compared counts, additions, removals, and changed hashes. Snapshot details and the real manifest
remain ignored local runtime data and are not included in this report.

## Privacy assertions

- Local absolute paths exist only in ignored `apollo.local.toml` and runtime output.
- Exclusion records persist a SHA-256 path fingerprint and reason, never the excluded path.
- Secret-like content is rejected before hashing into an included file record.
- Directory symlinks are not followed and file symlinks are excluded.
- Models are disabled and automatic model downloads are rejected by configuration validation.
- No prompts, embeddings, indexes, databases, agents, network calls, or UI exist in Phase 0.

## Deviations

- Python 3.13.5 was used because it is the installed interpreter; it satisfies Python 3.12+.
- PyYAML was added as the smallest reliable dependency for safe malformed-frontmatter detection.
- The synthetic inventory returns exit 2, rather than 0, because its intentionally malformed YAML
  is a required positive test fixture. The manifest is still produced successfully.

## Next approval gate

Do not begin Phase 1 without explicit approval to implement deterministic, no-model Markdown AST
parsing, incremental SQLite/FTS5 indexing, exact heading/block citations, typed graph construction,
and lexical retrieval. Existing-note writes, models, semantic retrieval, agents, vectors, and UI
remain out of scope.
