# Phase 1 Verification Report

Date: 2026-07-11  
Python: 3.13.5  
uv: 0.11.28  
Database schema: 1  
Document/schema version: 1.0

## Mandated baseline

Before Phase 1 changes, the `main` worktree was clean and Phase 0 passed with 20 tests, Ruff
clean, strict Pyright at zero errors/warnings, and no generated-schema drift.

## Final quality gates

| Gate | Result |
| --- | --- |
| Fresh editable installation | Pass: 42 packages in isolated `.phase1-clean-venv` |
| Complete test suite | Pass: 42 tests |
| Ruff | Pass |
| Strict Pyright | Pass: 0 errors, 0 warnings |
| Generated JSON Schema drift | Pass |
| Database schema version | Pass: 1 |
| Full/incremental equivalence | Pass: complete logical rows across notes, structure, links, citations, graph, and FTS |
| Transaction rollback | Pass: injected parser failure leaves zero partially indexed notes |
| Rename inference | Pass: unique identical-content move detected without add/remove counts |

## Synthetic-vault evidence

| Metric | Result |
| --- | --- |
| Markdown notes scanned/parsed | 12 / 12 |
| Findings | 2 expected warnings, 0 errors |
| Citation validation | 82 / 82 valid |
| Graph | 86 nodes, 103 edges |
| Foreign-key validation | 0 failures |
| FTS documents | 82 |

The two expected warnings are the intentional malformed-frontmatter fixture and one unresolved
synthetic reference. Exit code 2 distinguishes these findings from a command failure.

## Public lexical retrieval evaluation

Frozen corpus: 20 human-authored questions, K=5.

| Metric | Result |
| --- | --- |
| Hit rate @ 5 | 1.000 |
| Recall @ 5 | 0.975 |
| Mean reciprocal rank | 0.935 |
| Citation correctness | 0.900 |
| Path correctness | 1.000 |
| Repeatability | 1.000 |
| Mean latency | 15.34 ms |
| p95 latency | 25.33 ms |

Citation failures were `q08` and `q18`. The former retrieved a relevant path but not the expected
heading citation within K=5; the latter is an abstention question whose evaluation shape still
expects a source citation. No generated expected answer was added or used for tuning.

## Real-vault read-only verification

| Metric | Result |
| --- | --- |
| Markdown notes scanned/parsed | 65 / 65 |
| Index findings | 0 warnings, 0 errors |
| Citation validation | 2,506 / 2,506 valid |
| Graph | 2,509 nodes, 3,268 edges |
| FTS documents | 2,506 |
| Foreign-key validation | 0 failures |
| Unchanged incremental rerun | 65 scanned, 0 parsed, 65 unchanged |
| Source files before/after | 739 / 739 |
| Added, changed, removed, or renamed source files | 0 |

The real database, aggregate command captures, private paths, hashes, note content, and filenames
remain ignored local runtime data. No private retrieval evaluation was run or committed.

## Commands

```powershell
python -m uv sync --extra dev
python -m uv run python scripts/generate_schemas.py
python -m uv run pytest -q
python -m uv run ruff check .
python -m uv run pyright

apollo vault rebuild --config apollo.example.toml --json
apollo citations validate --config apollo.example.toml --json
apollo eval retrieval --config apollo.example.toml --json

apollo vault rebuild --config apollo.local.toml --json
apollo citations validate --config apollo.local.toml --json
apollo vault index --config apollo.local.toml --json

python -m uv venv .phase1-clean-venv --python 3.13
python -m uv pip install --python .phase1-clean-venv\Scripts\python.exe --editable ".[dev]"
.phase1-clean-venv\Scripts\python.exe -m pytest -q
.phase1-clean-venv\Scripts\ruff.exe check .
.phase1-clean-venv\Scripts\pyright.exe
```

The real rebuild was wrapped by complete recursive SHA-256 snapshots. Only aggregate comparison
counts appear above.

## Deviations and conservative decisions

- Python 3.13.5 was retained because it is supported and already verified.
- `markdown-it-py` and `mdit-py-plugins` are direct dependencies for standards-aware parsing.
- A bounded regex recognizes Obsidian-only wikilinks, tags, callouts, block IDs, footnote
  definitions, and display-math delimiters; CommonMark structure is never regex-only.
- SQLite uses fail-closed schema versioning and rebuilds instead of attempting an automatic
  destructive migration.
- Sequential graph edges were omitted because containment and explicit relations provide useful
  structure without noise.

## Known limitations

- Lexical OR matching cannot bridge synonyms or conceptual vocabulary mismatch.
- Heading-fragment normalization handles case and hyphen/space equivalence, not every Obsidian
  slug edge case or percent-encoded URI form.
- Attachment nodes represent references; Phase 1 does not parse or verify attachment content.
- Rename inference requires one unambiguous removed file with the same raw hash.
- One database path represents one active rebuildable vault projection at a time.
- Explicit JSON CLI output can contain private indexed text and is an intentional operator action.
- Runtime duration is measured but intentionally excluded from stable identities.

## Prohibited-capability check

Phase 1 contains no model/LLM call, embedding, vector database, semantic retrieval, autonomous
agent, generative response, UI, API server, cloud service, telemetry, or source-vault write path.

## Next approval gate

Do not begin Phase 2 without explicit approval defining its exact scope. A future proposal may
consider benchmarked local embeddings and hybrid lexical/semantic retrieval, but approval must
specify model-download consent, privacy boundaries, evaluation thresholds, storage, and rollback.
Existing-note writeback, autonomous agents, UI/API work, and cloud services remain separately
prohibited unless explicitly approved.
