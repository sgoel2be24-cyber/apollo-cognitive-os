# SQLite Schema and Incremental Indexing

Database schema version 1 contains vault metadata, runs, file fingerprints, notes, metadata,
headings, blocks, links, tags, aliases, citations, graph nodes/edges, findings, and FTS5 content.
Foreign keys are enabled for every connection. Supporting indexes cover paths, titles, hashes,
link targets, citations, and graph traversal.

Schema initialization is explicit and version-checked. An incompatible version fails closed;
Phase 1 provides no destructive automatic migration. Because SQLite is rebuildable operational
state, the supported recovery path is `apollo vault rebuild`.

Incremental indexing compares raw SHA-256 fingerprints from the privacy-filtered inventory.
Unchanged Markdown is not reparsed. Added, changed, deleted, and uniquely hash-matched renamed
notes are reconciled in one `BEGIN IMMEDIATE` transaction. FTS rows, graph projections, citations,
and orphan tags are updated inside that transaction. A full rebuild and equivalent incremental
sequence are tested for complete logical table equivalence.

Run statistics record scanned, parsed, unchanged, added, updated, removed, renamed, warning,
error, and duration counts. Runtime timing is informational and never participates in document
identity.
