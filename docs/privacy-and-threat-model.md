# Privacy and Threat Model

## Assets and boundaries

The private vault and its contents are trusted, sensitive inputs. The repository, public fixture,
and future portfolio artifacts are a separate public boundary. Runtime data remains local and
ignored by Git. Models are disabled by default.

## Threats and controls

| Threat | Control |
| --- | --- |
| Private note committed | real-vault patterns ignored; Git audit required |
| Secret copied into manifest/log | secret-like files excluded; values never serialized; redaction helper |
| Excluded note indexed | path, glob, frontmatter, size, binary, UTF-8, and secret checks precede record creation |
| Vault mutation during scan | inventory opens sources read-only; output inside vault is rejected; before/after hashes tested |
| Path ambiguity on Windows | normalized POSIX relative paths and case-folded collision detection |
| Silent partial scan | unreadable Markdown and case collisions produce findings and CLI exit code 2 |
| Model exfiltration/download | runtime `none`, no network assumptions, `allow_downloads=true` rejected |
| Symlink escape | filesystem walk does not follow directory symlinks; future hardening will classify file symlinks explicitly |

Excluded content must not enter prompts, embeddings, indexes, logs, evaluation fixtures, or audit
payloads. Phase 0 produces no prompts, embeddings, or model calls.

## Phase 1 additions

- SQLite databases are ignored runtime artifacts and are rejected when configured inside a vault.
- Only privacy-inventory-approved Markdown enters parsing, FTS5, graph, or citation tables.
- Default CLI output omits body excerpts; explicit JSON output is an operator disclosure action.
- Link findings store IDs and candidate counts, not private target candidates.
- Citation validation reads and hashes source bytes but writes nothing to the vault.
- No network, model, embedding, telemetry, or cloud path exists in Phase 1.

## Phase 2 additions

- Embedding is opt-in and provider-neutral; the default provider remains `none`.
- The runtime provider accepts only an explicit local path and uses `local_files_only=True` with
  remote custom code disabled. `allow_downloads=true` is rejected by configuration validation.
- The only downloader is an explicit operator-run script pinned to one immutable revision; normal
  indexing and search never invoke it.
- Chunk text, vectors, model snapshots, manifests, databases, private evaluations, and local
  configurations are ignored. The configured data directory is rejected inside the vault.
- Model output is validated as finite, nonzero, correctly dimensioned float32 data before a single
  SQLite transaction commits it. Failures leave the prior vector projection intact.
- Exact cosine search and RRF run in-process. There is no hosted inference, cloud vector store,
  telemetry, API, UI, generative model, agent, or note-write capability.
- Real-vault verification compares every file's SHA-256 and length before and after indexing; the
  committed report contains aggregate evidence only, never note text.
