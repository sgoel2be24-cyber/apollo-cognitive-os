# ADR 0009: Use SQLite Exact Vectors and Reciprocal-Rank Fusion

Status: Accepted  
Decision date: 2026-07-11

## Decision

Store normalized 384-dimensional float32 vectors in the existing ignored SQLite database and scan
them exactly for cosine ranking. Combine semantic and FTS5 lists using weighted reciprocal-rank
fusion at source-document granularity, with lexical weight 0.6, semantic weight 0.4, and `k=60`.

## Rationale

The current corpus is small enough that exact scan is simple, deterministic, inspectable, and fast
without a new native index or service. RRF combines ranks rather than incompatible BM25 and cosine
scales. Source-document fusion avoids chunk-count bias and retains precise Phase 1 citations.

## Consequences

SQLite remains a rebuildable projection and needs schema-versioned migrations, vector validation,
incremental maintenance, and rollback. Search cost grows linearly with active chunks; an approximate
local index may be considered only after measured scale requires it and would need a new ADR. This
decision adds no network, server, cloud database, or Phase 3 capability.
