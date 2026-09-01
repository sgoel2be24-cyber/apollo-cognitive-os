# Phase 1 CLI

```powershell
apollo note parse <vault-relative-note.md> --config apollo.local.toml [--json]
apollo vault index --config apollo.local.toml [--json]
apollo vault rebuild --config apollo.local.toml [--json]
apollo vault status --config apollo.local.toml [--json]
apollo search <query> --config apollo.local.toml [--limit 10] [--path Projects/] [--field all]
apollo note inspect <vault-relative-note.md> --config apollo.local.toml [--json]
apollo graph neighbors <node-id-or-note-path> --config apollo.local.toml [--json]
apollo citations validate --config apollo.local.toml [--json]
apollo eval retrieval --config apollo.local.toml --corpus evals/public/retrieval-v1.json [--k 5]
```

Default output shows counts, paths, locations, graph labels, and scores without body excerpts.
Explicit `--json` inspection/search can expose indexed content and should be used only when the
operator intends it.

Exit codes: 0 success, 1 command/configuration/database failure, and 2 successful output with
intentional findings such as malformed notes, unresolved links, or invalid citations.
