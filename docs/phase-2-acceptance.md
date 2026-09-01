# Phase 2 Acceptance Checklist

- [x] Provider-neutral typed embedding contracts and configuration.
- [x] Deterministic fake provider and explicit offline Sentence Transformers provider.
- [x] One compact open-weight model selected from official metadata, pinned to an immutable revision,
  downloaded explicitly, hash-verified, and loaded offline.
- [x] Stable citation-aligned chunks and versioned float32 SQLite vector storage.
- [x] Transactional full/incremental generation, stale cleanup, failure atomicity, and rollback.
- [x] Deterministic exact-cosine semantic results with exact citations.
- [x] Deterministic source-document weighted-RRF hybrid results with exact citations.
- [x] CLI for model verification, build/status/rollback, semantic/hybrid search, and evaluation.
- [x] Frozen public lexical/semantic/hybrid evaluation with repeatability evidence.
- [x] Synthetic and real-vault gates; real vault unchanged byte-for-byte.
- [x] Fresh locked install, full tests, schemas, Ruff, strict Pyright, and pre-commit verification.
- [x] Model/cache/database/private artifacts ignored and absent from Git.
- [x] No Phase 3, generative model, agent, note write, API/UI, hosted inference, cloud vectors,
  telemetry, deployment, push, or merge.

Detailed command evidence and measured results are in `verification-report-phase-2.md`.
