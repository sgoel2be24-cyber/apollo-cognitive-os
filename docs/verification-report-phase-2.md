# Phase 2 Verification Report

Date: 2026-07-11  
Platform: Windows, CPython 3.13.5  
Result: PASS

## Model provenance and offline gate

The single selected model is `BAAI/bge-small-en-v1.5` at immutable revision
`5c38ec7c405ec4b44b94cc5a9bb96e735b38267a`, MIT licensed, 384 dimensions, 512 tokens, and
33,360,512 parameters. The restricted 11-file runtime snapshot is 134,505,940 bytes. Its
`model.safetensors` is 133,466,304 bytes with local SHA-256
`3c9f31665447c8911517620762200d2245a2518d6e7208acc78cd9db317e21ad`.

With `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`, and local-only loading, both the working and
fresh environments reported the pinned identity, 384-dimensional finite vectors, a 512-token limit,
and an existing local path. The snapshot and its complete local hash manifest are ignored.

## Automated and clean-install gates

- Full suite: 53 passed.
- Ruff: all checks passed.
- Strict Pyright: 0 errors, 0 warnings, 0 information messages.
- Checked-in JSON Schemas were regenerated and contract-equality tests passed.
- A fresh `.phase2-clean-venv` installed the locked `dev` and `embeddings` extras, repeated all
  tests/static checks, and loaded the selected model offline.
- Pre-commit hooks passed on all files during final verification.

Tests cover fake vectors, dimension/config rejection, stable chunks, codec round trips, schema
migration, unchanged reuse, incremental/full equivalence, stale removal, rollback restoration,
failure atomicity, semantic/hybrid ranking and citations, CLI workflows, and repeatable evaluation.

## Synthetic selected-model gate

The synthetic index produced 35 chunks and 82/82 valid citations with no invalid vector sizes or
foreign-key failures. The frozen 20-question evaluation at `k=5` produced the metrics recorded in
`phase-2-evaluation.md`; all three modes were exactly repeatable, and hybrid citation correctness was
0.95 while retaining lexical hit rate and recall.

## Private read-only gate

Only aggregate evidence is committed. The real-vault Phase 1 rebuild scanned and parsed 65 Markdown
files with zero warnings and errors. The selected offline model built 2,048 vectors; an immediate
incremental run embedded zero and reused all 2,048. All 2,506 citations validated, every vector blob
was exactly `384 * 4` bytes, SQLite foreign-key checks returned zero failures, and schema version was
2. Before/after SHA-256 plus length manifests covered 72 total vault files and reported zero changed,
added, or removed entries. Semantic and hybrid smoke searches returned ranked exact citations.

The database, manifests, search output, model snapshot, and private runtime results remain ignored.

## Privacy, capability, and Git audit

The runtime has no automatic model download, hosted inference, cloud vector database, telemetry,
generative LLM, autonomous agent, vault write, API, UI, or deployment surface. Source scanning is
read-only and rejects output paths inside the vault. Git ignore checks cover local configs, `.apollo/`,
models, databases, and private evaluations; tracked-file scans found no model weights, vector stores,
private manifests, or private note content. No push or merge was performed.
