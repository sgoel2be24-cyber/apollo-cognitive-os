# Embedding Storage and Retrieval

## Provider and chunk contracts

`EmbeddingProvider` exposes immutable identity plus document/query batch encoding. Identity covers
provider, model ID, revision, dimension, token limit, normalization, and query instruction; its
fingerprint prevents vectors from incompatible configurations being mixed. The fake provider is a
deterministic hashed token bag used only for tests. The Sentence Transformers provider loads an
explicit local directory, rejects downloads, disables remote custom code, and validates dimension.

The deterministic chunker splits Phase 1 body blocks at character boundaries with bounded overlap.
Every chunk carries its source-document ID, note/path provenance, ordinal, normalized text digest,
chunker version, and an exact citation subspan. Chunk IDs are stable functions of that state.

## SQLite projection

Schema version 2 adds model identities, embedding runs, chunks, float32 little-endian vector blobs,
and rollback backups. Vector hashes protect serialized bytes. A vector row is keyed by chunk ID and
provider fingerprint. Foreign keys remove stale vectors when their source notes disappear.

Embedding calls finish and validate before SQLite opens the write transaction. The transaction then
reuses unchanged rows, replaces changed rows, removes stale rows, records rollback state, and marks
the run complete atomically. A model or database failure cannot expose a partial new projection.
Rollback restores the exact pre-run chunk/vector state for the latest eligible completed run.

## Ranking

Semantic search embeds the instructed query and performs exact cosine comparison against the active
local provider's vectors. It uses deterministic path/chunk tie breaks and returns exact citations.

Hybrid search retrieves independent lexical and semantic lists, groups them by Phase 1
source-document ID, and computes weighted reciprocal-rank fusion:

`score(d) = 0.6 / (60 + lexical_rank(d)) + 0.4 / (60 + semantic_rank(d))`

A missing rank contributes zero. Results tie-break by path and source-document ID. This prevents
multiple chunks from giving one source document extra votes.
