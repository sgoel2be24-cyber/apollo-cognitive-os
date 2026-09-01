# ADR 0007: Versioned SQLite and FTS5

Status: Accepted

Use built-in SQLite with schema version 1, foreign keys, explicit transactions, and FTS5. A
separate search server or graph database would violate the local, free, rebuildable Phase 1
boundary. Incompatible databases fail closed and are rebuilt rather than silently migrated.
