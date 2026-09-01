# APOLLO Cognitive OS

APOLLO is a local-first cognitive intelligence layer for Obsidian. Markdown remains the
canonical source of truth; APOLLO's manifests, indexes, and future graph projections are
rebuildable operational data.

Phase 0 provides versioned contracts, privacy-safe typed configuration, JSON Schemas, a
synthetic public fixture vault, a frozen retrieval/citation evaluation baseline, and a
strictly read-only vault inventory command.

Phase 1 adds deterministic Markdown parsing, exact citations, transactional incremental SQLite
indexing, a reproducible typed graph, SQLite FTS5 lexical search, and public retrieval evaluation.
It remains fully no-model and read-only with respect to the source vault.

Phase 2 adds an optional, fully local embedding provider, deterministic citation-aligned chunks,
transactional incremental vectors, exact cosine semantic search, and weighted reciprocal-rank
hybrid fusion. It introduces no generative model, agent, server, UI, telemetry, cloud service, or
vault write path.

## Development setup

```powershell
python -m uv sync --extra dev --extra embeddings
Copy-Item apollo.example.toml apollo.local.toml
python -m uv run apollo vault inventory --config apollo.local.toml --dry-run
python -m uv run pytest
python -m uv run ruff check .
python -m uv run pyright
```

`apollo.local.toml`, runtime manifests, logs, databases, model files, and private evaluation
data are ignored by Git. APOLLO never downloads models automatically.

Inventory exits with code `0` for a completed scan without structural findings, `1` for a
configuration or I/O failure, and `2` when a manifest was produced but contains case-collision,
unreadable-Markdown, or malformed-frontmatter findings. `--dry-run` suppresses manifest writes;
`--json` emits the machine-readable manifest to standard output.

See [docs/phase-0-acceptance.md](docs/phase-0-acceptance.md) for commands and acceptance evidence.
See [docs/phase-1-acceptance.md](docs/phase-1-acceptance.md) and
[docs/cli-phase-1.md](docs/cli-phase-1.md) for the implemented Phase 1 surface.
See [docs/phase-2-acceptance.md](docs/phase-2-acceptance.md),
[docs/cli-phase-2.md](docs/cli-phase-2.md), and
[docs/verification-report-phase-2.md](docs/verification-report-phase-2.md) for Phase 2.
