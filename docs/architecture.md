# Architecture

## System boundary

APOLLO is a local-first cognitive control plane over Obsidian. Markdown is canonical.
Operational manifests, future SQLite indexes, embeddings, and graph projections are disposable
and rebuildable. The application repository and runtime data are siblings of, never children of,
the canonical vault.

```text
CLI / future API
       |
APOLLO Core (commands, policies, runs, approvals, audit)
       |
+------+----------------+------------------+
| MNEMOSYNE Memory      | Reasoning Engine |
| PROMETHEUS Discovery  | Reflection       |
+------+----------------+------------------+
       |
Vault parser -> sidecar registry -> typed graph -> hybrid retrieval
       |
Obsidian Markdown (canonical, human-readable, portable)
       |
SQLite / vectors / NetworkX (future rebuildable projections)
```

## Initial vertical slice

Evidence-grounded project-design intelligence will connect projects, decisions, failures,
lessons, goals, preferences, verification policies, loops, and workflows. Every material
conclusion must cite an exact note heading or block. Retrieval must surface conflicts and may
abstain when evidence is absent or weak.

## Contract layer

Versioned Pydantic models define sources, provenance, files, spans, memories, entities,
relations, cognitive runs, proposals, approval decisions, privacy classes, and evaluation
questions. Their checked-in JSON Schemas are generated deterministically and tested for drift.

## Privacy and write boundary

All vault operations default to read-only. Path, glob, frontmatter, file-size, binary, encoding,
symlink, and secret checks run before a file becomes a manifest record. Exclusion records contain
only one-way path fingerprints. Outputs inside the canonical vault are rejected.

Existing-note writes are deliberately absent in Phase 0. A future write implementation requires
a separate configuration switch, proposal, diff, source-hash verification, explicit approval,
atomic mutation, and audit event. New automatic artifacts will be restricted to a configured
sandbox directory.

## Models

Phase 0 and Phase 1 require no model. Configuration defaults to runtime `none` and rejects
automatic downloads. Later model interfaces will support Ollama as the preferred Windows runtime
and llama.cpp compatibility without coupling domain logic to either provider.

## Phase boundaries

- Phase 0: contracts, configuration, privacy, schemas, fixtures, evaluations, inventory.
- Phase 1: deterministic Markdown AST, incremental indexing, citations, graph construction, and
  lexical retrieval in no-model mode.
- Later phases: local semantic retrieval, grounded reasoning, governed reflection/writeback, and
  finally bounded discovery loops.

Phase 0 contains no model integration, database, semantic retrieval, autonomous agent, vector
store, or UI.
