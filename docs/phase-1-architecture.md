# Phase 1 Architecture

Status: Implemented

Phase 1 adds a deterministic representation and lexical retrieval pipeline while preserving
Markdown sovereignty and the read-only vault boundary:

```text
privacy inventory
  -> standards-aware Markdown parser
  -> canonical typed note model + exact spans
  -> transactional incremental SQLite index
  -> deterministic link resolver + typed graph projection
  -> SQLite FTS5 lexical search
  -> exact citations + public retrieval evaluation
```

Runtime databases and manifests are created only under the configured APOLLO data directory.
The canonical vault is opened for reads only. No model, embedding, vector store, generative
response, agent, API, UI, cloud service, or telemetry was introduced.

## Components

- `apollo.document`: parser, typed models, and content-derived identifiers.
- `apollo.storage`: SQLite schema version 1 and transaction boundaries.
- `apollo.indexing`: inventory-driven full and incremental reconciliation.
- `apollo.knowledge`: deterministic resolution and graph projection.
- `apollo.retrieval`: FTS5 query interpretation, ranking, and structured results.
- `apollo.citations`: source-byte and span validation.
- `apollo.evaluation`: frozen public retrieval/citation metrics.
- `apollo.cli`: privacy-minimal operational commands.

## Failure behavior

Malformed frontmatter becomes a warning and does not stop indexing. Ambiguous and unresolved
links become findings and explicit graph nodes. Any unexpected parser or database failure rolls
back the complete indexing transaction.
