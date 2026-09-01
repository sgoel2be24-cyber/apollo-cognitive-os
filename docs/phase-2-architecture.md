# Phase 2 Architecture: Local Embeddings and Hybrid Retrieval

Status: Implemented and verified

## Boundary

Phase 2 adds a fully local dense-retrieval projection beside Phase 1's canonical Markdown,
SQLite structural index, typed graph, citations, and FTS5 search.

```text
privacy-approved Markdown
  -> Phase 1 parser and exact citation blocks
  -> deterministic citation-aligned chunks
  -> provider-neutral embedding interface
       -> deterministic fake provider (tests)
       -> selected local Sentence Transformers provider (runtime)
  -> versioned SQLite vector projection
  -> exact cosine semantic ranking
  -> deterministic reciprocal-rank hybrid fusion with FTS5
  -> cited semantic/hybrid results and public evaluation
```

Markdown remains canonical. Embeddings, chunks, vector rows, model caches, and evaluation output
are rebuildable ignored artifacts outside the source vault.

## Core contracts

- `EmbeddingProvider`: model identity, dimension, maximum tokens, document/query batch encoding.
- `EmbeddingVector`: normalized finite float vector plus model/revision provenance.
- `EmbeddingChunk`: stable ID, source document/citation, deterministic text hash and chunk ordinal.
- `EmbeddingRun`: transactional counts, provider fingerprint, status, and rollback evidence.
- `SemanticResult` and `HybridResult`: ranked scores with exact Phase 1 citations.

## Determinism and incremental behavior

Chunks derive only from indexed Phase 1 body blocks and their citations. Chunk IDs include the
source block ID, chunker version, ordinal, and normalized text digest. Vector identity includes
the chunk ID plus provider fingerprint. Unchanged vectors are reused; changed/stale vectors are
replaced or removed in one SQLite transaction. Model calls occur before the write transaction,
then validated vectors are committed atomically.

## Search

Semantic search computes exact cosine similarity over locally stored normalized vectors. Stable
ties break by normalized path and chunk ID. Hybrid search uses weighted reciprocal-rank fusion
over independent lexical and semantic ranks; raw BM25 and cosine scales are never mixed directly.
Fusion occurs at the Phase 1 source-document ID, so multiple chunks cannot inflate a document's
rank. Defaults are lexical weight `0.6`, semantic weight `0.4`, and RRF constant `60`; stable ties
break by normalized path and source-document ID. A lexical citation is preferred when present,
otherwise the exact semantic subspan is returned.

## Privacy and safety

- No source content leaves the machine.
- Runtime loading is `local_files_only=True` from an explicit local snapshot path.
- Only one approved model snapshot is downloaded; no runtime automatic download exists.
- Model path, vector DB, file manifests, hashes, and real-vault evaluation stay ignored.
- No generative model, agent, vault writeback, API/UI, hosted inference, cloud vector store,
  telemetry, deployment, push, or merge is introduced.
