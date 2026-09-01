# APOLLO Phase 3 Continuation State

## Objective

Implement private, fully local, bounded answer generation over Phase 1–2 retrieval. Every important
factual claim must resolve to exact APOLLO evidence, with safe refusal, conflict disclosure,
prompt-injection resistance, mandatory validation, and immediate retrieval-only rollback.

## Accepted Baseline

- Phase 0–2 are complete on `main`; the Phase 3 baseline has a clean tree and 53 passing tests.
- Ruff, strict Pyright, pre-commit, lexical search, semantic search, and hybrid search pass.
- SQLite schema version 2, stable IDs, citations, graph, retrieval, vector rollback, and the
  read-only vault boundary are preserved.
- Hardware: Intel i5-8250U (4C/8T), 8 GB RAM, Intel UHD 620 (no supported discrete GPU), and
  approximately 40.8 GB free disk at selection time.

## Implementation Stages

1. Phase 3 architecture, hardware-aware model comparison, immutable model/runtime decision.
2. Provider-neutral generation and answer contracts plus safe typed configuration.
3. Deterministic evidence packaging, token budgeting, retrieval policy, and prompt construction.
4. Citation/grounding validation, refusal, conflict heuristics, injection defenses, bounded repair.
5. Pinned local llama.cpp provider, explicit lifecycle, CLI, and retrieval-only rollback.
6. Public 40–60 case answer corpus, deterministic fake evaluation, then selected-model evaluation.
7. Offline, clean-install, regression, privacy, artifact, real-vault immutability, and docs gates.

## Immediate Next Action

Phase 3 is temporarily paused at the user's request while device memory/storage is freed. Do not run
the production Qwen model again until a hard free-memory preflight is implemented and the machine
has safe headroom. Resume by adding that preflight, lowering the local context cap, then rerunning a
single lightweight offline smoke test before continuing CLI/evaluation work.

Current implementation state: architecture/model ADR committed; the one approved model and pinned
llama.cpp runtime are downloaded, hash-verified, and ignored; provider/contracts/evidence/prompt/
validation/bounded-pipeline commits exist; 18 focused tests pass; CLI/schema/config work is present
but uncommitted. The first production-model answer attempt coincided with a ChatGPT/Codex crash while
Windows had only about 234 MB free RAM. No llama.cpp process remains. Preserve all current changes.

## Acceptance Criteria

- One sub-5 GB open-weight instruction artifact is pinned, hash-verified, and works offline.
- Generation sees only bounded deterministic evidence and cannot select tools, network, or writes.
- Structured claims use an evidence-ID allowlist; validation and at most one repair are mandatory.
- Refusal, partial answer, conflict disclosure, and injection resistance meet the public thresholds.
- Lexical, semantic, hybrid, configured, comparison, concise, detailed, and evidence-only modes work.
- Generation can be disabled and its artifacts removed without touching Phase 1–2 indexes or vault.
- Full tests/static/schema/clean-install/model/real-vault/privacy/Git gates pass, or the feature is
  honestly classified experimental if fixed public model evaluation misses a threshold.

## Safety Restrictions

- Never modify, add, delete, rename, or reformat anything in the source vault.
- Never transmit vault data, queries, evidence, prompts, outputs, metadata, hashes, or telemetry.
- Download exactly one generation model; a second model or artifact above ~5 GB needs approval.
- No hosted inference, model-selected tools, shell/network access, agents, loops, UI/API, note writes,
  training, private history by default, deployment, push, merge, tag, or Phase 4 capability.
- Keep model/runtime caches, prompts, answers, private evaluations, logs, and real-vault artifacts
  ignored and outside the vault. Do not persist hidden reasoning traces.
