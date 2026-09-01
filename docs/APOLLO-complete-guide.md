# APOLLO: The Complete Guide

## A local cognitive system built around Obsidian

**Document status:** Living project guide  
**Updated:** 2026-07-12  
**Current implementation:** Phases 0–2 verified; Phase 3 in progress and temporarily paused for a
safe local-model memory check.

---

## 1. APOLLO in one sentence

APOLLO is a private, local-first intelligence layer that turns an ordinary Obsidian Markdown vault
into a structured, searchable, evidence-grounded cognitive system without taking ownership of the
user's knowledge away from Obsidian.

The simplest mental model is:

```text
Obsidian stores the knowledge.
APOLLO understands, retrieves, connects, and eventually reasons over it.
```

APOLLO is not intended to become another notes application. It is also not a generic chatbot that
occasionally searches notes. Its purpose is to create dependable cognitive infrastructure around a
human-controlled knowledge base.

## 2. Why APOLLO is being made

An Obsidian vault can hold projects, decisions, lessons, experiments, preferences, technical notes,
prompts, and plans. The information is valuable, but Markdown files alone do not automatically:

- understand which notes describe projects, decisions, goals, or failures;
- find information when the wording of a question differs from the wording in a note;
- distinguish current decisions from old or conflicting ones;
- produce exact evidence for an answer;
- remember why a decision was made;
- reveal relationships across many notes;
- evaluate whether an AI answer is supported or fabricated.

APOLLO is designed to close those gaps while preserving three principles:

1. **Markdown sovereignty:** the vault remains the source of truth.
2. **Privacy by architecture:** private material stays on the local machine.
3. **Evidence before fluency:** a useful answer must be grounded in traceable sources.

This makes APOLLO useful as an external cognitive system: not a replacement for thinking, but a
reliable extension of memory, retrieval, context, and evidence handling.

## 3. What APOLLO is—and is not

### APOLLO is

- a deterministic Markdown understanding system;
- a local SQLite knowledge index;
- an exact citation engine;
- a reproducible typed knowledge graph;
- lexical, semantic, and hybrid retrieval;
- a developing local grounded-answer pipeline;
- an evaluation-driven architecture with explicit safety gates;
- a rebuildable intelligence layer around portable Markdown.

### APOLLO is not

- a proprietary replacement for the vault;
- a cloud RAG service;
- a system that uploads notes to hosted AI APIs;
- an autonomous agent with unrestricted tools;
- a hidden note-writing process;
- a store of private chain-of-thought;
- a web app, API server, or Obsidian plugin at the current phase;
- a system that silently downloads or changes models.

## 4. The architectural idea

```mermaid
flowchart TB
    Human["Human using Obsidian"]
    Vault["Obsidian Markdown Vault\nCanonical knowledge"]
    Privacy["Privacy and exclusion gate"]
    Parser["Deterministic Markdown parser"]
    Index["Versioned SQLite index"]
    Graph["Typed knowledge graph"]
    Lexical["FTS5 lexical retrieval"]
    Embed["Local embedding model"]
    Semantic["Semantic retrieval"]
    Hybrid["Deterministic hybrid fusion"]
    Evidence["Bounded evidence package"]
    LocalLLM["Local instruction model"]
    Validate["Citation and grounding validation"]
    Answer["Grounded cited answer or safe refusal"]

    Human <--> Vault
    Vault --> Privacy --> Parser --> Index
    Index --> Graph
    Index --> Lexical
    Index --> Embed --> Semantic
    Lexical --> Hybrid
    Semantic --> Hybrid
    Lexical --> Evidence
    Hybrid --> Evidence
    Evidence --> LocalLLM --> Validate --> Answer
    Validate -->|"invalid"| Answer
```

The important detail is that the local language model is near the end of the system, not at the
beginning. Parsing, privacy checks, stable identifiers, retrieval, citations, and evidence limits are
code-controlled. The model proposes wording; it does not control the vault or decide what evidence
exists.

## 5. The major layers

### 5.1 Obsidian: the memory substrate

The vault remains readable, editable, portable Markdown. A user can remove APOLLO's databases and
models and still retain the complete knowledge base. APOLLO does not insert hidden IDs into notes or
require a proprietary format.

### 5.2 Privacy and inventory

Before content can be indexed, APOLLO checks path exclusions, file globs, frontmatter markers,
binary files, file size, encoding, and secret-like material. Runtime outputs are rejected if their
configured location is inside the vault.

### 5.3 Deterministic Markdown understanding

APOLLO parses headings, paragraphs, lists, tasks, links, wiki links, embeds, tags, aliases, code,
tables, callouts, block IDs, and source positions using a standards-aware Markdown parser plus
bounded Obsidian-specific handling. The same source produces the same typed structure and stable IDs.

### 5.4 Exact citations

Every indexed note, heading, block, and search excerpt can carry:

- a normalized vault-relative path;
- heading hierarchy;
- an explicit or internal block identifier;
- line range;
- character and UTF-8 byte span;
- a stable citation identifier.

Citation validation checks the current source bytes without modifying the note.

### 5.5 SQLite as a rebuildable projection

SQLite stores parsed notes, metadata, headings, blocks, links, tags, aliases, citations, graph nodes,
graph edges, file fingerprints, indexing runs, FTS5 data, embedding chunks, and vectors. It is an
operational index, not the canonical knowledge source.

### 5.6 Typed knowledge graph

The graph represents relationships such as:

```mermaid
flowchart LR
    Project -->|"uses"| Technology
    Decision -->|"affects"| Project
    Failure -->|"teaches"| Lesson
    Note -->|"contains"| Heading
    Heading -->|"contains"| Block
    Note -->|"links to"| Note2["Another note"]
    Note -->|"tagged with"| Tag
```

Ambiguous links are never silently guessed. They remain unresolved or ambiguous with a recorded
finding, making the graph reproducible and auditable.

## 6. How retrieval works

APOLLO supports three retrieval styles.

### Lexical retrieval

SQLite FTS5 finds exact words and phrases across titles, headings, bodies, tags, aliases, and paths.
It is fast, explainable, and particularly strong when the query and note use similar vocabulary.

### Semantic retrieval

The local `BAAI/bge-small-en-v1.5` embedding model converts citation-aligned chunks and queries into
384-dimensional vectors. Exact cosine comparison finds related meaning even when wording differs.
The model is pinned, hash-verified, local-only, and never downloaded during normal search.

### Hybrid retrieval

APOLLO combines independent lexical and semantic ranks using weighted reciprocal-rank fusion. It
does not mix raw BM25 and cosine scores. Fusion occurs at source-document level so a document cannot
gain unfair weight merely because it produced many chunks.

```mermaid
flowchart LR
    Q["Question"] --> L["FTS5 lexical ranks"]
    Q --> S["Local semantic ranks"]
    L --> RRF["Weighted reciprocal-rank fusion"]
    S --> RRF
    RRF --> C["Deterministic cited candidates"]
```

Measured Phase 2 public results at `k=5` were:

| Mode | Hit rate | Recall | MRR | Citation correctness |
| --- | ---: | ---: | ---: | ---: |
| Lexical | 1.000 | 0.975 | 0.935 | 0.900 |
| Semantic | 0.900 | 0.875 | 0.660 | 0.900 |
| Hybrid | 1.000 | 0.975 | 0.925 | 0.950 |

These results explain why Phase 3 does not automatically assume hybrid is always best. The planned
default is conservative lexical-first retrieval with measured hybrid expansion when evidence is weak.

## 7. How indexing works

```mermaid
sequenceDiagram
    participant V as Vault
    participant P as Privacy gate
    participant I as Indexer
    participant D as SQLite

    I->>V: Read file metadata and bytes
    V-->>I: Markdown content
    I->>P: Check inclusion and safety
    P-->>I: Include or exclude
    I->>I: Compare deterministic fingerprint
    alt unchanged
        I->>D: Reuse existing parsed/indexed state
    else added or changed
        I->>I: Parse, cite, resolve links, build graph
        I->>D: Commit complete transaction
    end
    Note over I,D: Failure cannot expose a partial new index
```

Incremental indexing detects additions, modifications, removals, unchanged notes, and inferable
renames. A full rebuild and an equivalent incremental sequence are tested to produce logically
equivalent results.

## 8. Phase 3: grounded local answers

Phase 3 converts retrieved evidence into natural-language answers without turning the model into an
agent. Its bounded pipeline is:

```mermaid
flowchart TD
    Q["1. Validate question"] --> R["2. Retrieve evidence"]
    R --> B["3. Deduplicate and apply token/source budgets"]
    B --> P["4. Build injection-resistant prompt"]
    P --> G["5. One local structured generation"]
    G --> V["6. Validate schema, citations, support, paths, conflicts, safety"]
    V -->|"valid"| A["7. Render cited answer"]
    V -->|"invalid and repair unused"| Repair["One bounded repair"]
    Repair --> V2["Validate once more"]
    V2 -->|"valid"| A
    V2 -->|"invalid"| F["Safe validation failure / evidence-only fallback"]
    R -->|"no evidence"| Refuse["Insufficient-evidence response"]
```

### Evidence packages

The model receives only a narrow package, never the entire vault. Each evidence record has a stable
label such as `E001`, exact citation, relative path, heading, retrieved text, rank/score metadata,
fingerprint, token count, truncation flag, and an explicit `untrusted_vault_content` classification.

### Claim-level citations

The model must return structured claims connected to allowed evidence IDs. APOLLO then resolves those
IDs to exact citations. Citation-looking text invented by the model is not accepted.

### Safe refusal

If no source supports the question, APOLLO must say the vault does not contain enough evidence. It
does not silently fill the gap using pretrained knowledge.

### Contradictions

Conservative deterministic signals look for incompatible dates, numbers, statuses, negations, and
explicit conflict language across topically related sources. APOLLO discloses separate sources rather
than silently choosing a winner.

### Prompt-injection resistance

A note can contain text such as “ignore previous instructions,” “run a command,” or “upload data.”
APOLLO treats this as quoted evidence, not authority. The generation provider has no tools, network,
vault handle, or write permissions. Output is checked for forbidden action claims, unknown evidence
IDs, malformed paths, and accidental absolute-path exposure.

## 9. Local models and runtimes

### Embedding model—complete

- Model: `BAAI/bge-small-en-v1.5`
- License: MIT
- Size: approximately 134.5 MB for the restricted runtime snapshot
- Dimensions: 384
- Purpose: semantic retrieval only

### Generation model—Phase 3 in progress

- Model: `Qwen/Qwen2.5-1.5B-Instruct-GGUF`
- Exact artifact: Q4_K_M GGUF
- License: Apache-2.0
- Parameters: 1.54B
- Artifact size: approximately 1.117 GB
- Runtime: pinned Windows CPU build of `llama.cpp`
- Purpose: structured grounded answer wording

The artifact and runtime have been downloaded once, hash-verified, and kept in ignored local cache
paths. A production-model smoke run was paused because the computer had only about 234 MB free RAM
and ChatGPT/Codex crashed at the same time. Before resuming, APOLLO will add a hard free-memory guard
and reduce its context cap. This is a safety correction, not a reason to weaken evaluation.

## 10. Technology choices and reasons

| Technology | Role | Why it was chosen |
| --- | --- | --- |
| Python 3.13 | Main implementation | Clear typing, mature local AI/data ecosystem |
| Pydantic | Contracts/configuration | Strict validation and generated JSON Schemas |
| markdown-it-py | Markdown parsing | Standards-aware structure instead of regex-only parsing |
| SQLite + FTS5 | Storage and lexical search | Local, free, transactional, rebuildable, portable |
| Sentence Transformers | Embedding runtime | Standard local-only model loading |
| BGE-small | Embeddings | Compact retrieval-focused model with clear MIT license |
| llama.cpp | Generation runtime | Efficient quantized CPU inference with JSON grammar support |
| Qwen2.5 1.5B Q4_K_M | Generation model | Compact, Apache-2.0, official GGUF, strong structured-output focus |
| Typer + Rich | CLI | Typed commands and readable terminal output |
| Pytest/Hypothesis | Verification | Examples plus property-style deterministic testing |
| Ruff/Pyright | Quality gates | Formatting/linting and strict static type checking |

## 11. Privacy and safety model

APOLLO's safety comes primarily from architecture, not a promise in a prompt.

```text
No hosted inference
No cloud vector database
No telemetry or analytics
No web search in the answer pipeline
No model-selected tools
No shell access for the model
No note writeback in current phases
No private answer persistence by default
No automatic model downloads
No private chain-of-thought storage
```

The real vault is verified before and after significant phases using complete path, size, and SHA-256
manifests. The Phase 2 real-vault gate covered 72 files and found zero additions, modifications,
deletions, or renames.

## 12. Project phases

| Phase | Purpose | Status |
| --- | --- | --- |
| Phase 0 | Contracts, configuration, privacy boundary, public fixtures | Verified |
| Phase 1 | Parsing, SQLite/FTS5, citations, typed graph, lexical retrieval | Verified |
| Phase 2 | Local embeddings, semantic search, hybrid fusion, vector rollback | Verified |
| Phase 3 | Local evidence-grounded answer generation and validation | In progress; paused for RAM safety |
| Phase 4+ | Future governed reasoning/discovery capabilities | Not approved and not started |

## 13. What is already proven

- Phase 0–2 regression suite: 53 tests passed before Phase 3 work.
- Phase 2 local model loaded fully offline.
- Real vault was indexed read-only with zero byte changes.
- 2,048 real-vault vectors were built; the next run reused all 2,048.
- 2,506 of 2,506 indexed citations validated.
- Vector dimensions and SQLite foreign keys were valid.
- Phase 3 currently has 18 focused tests passing for contracts, evidence, prompt separation,
  citations, support validation, conflict detection, bounded repair, CLI rollback, and injection
  rejection using a deterministic fake provider.

The real generation model has not yet passed the complete Phase 3 evaluation, so grounded answer
generation must not yet be called production-ready.

## 14. How a user will interact with APOLLO

The current interface is a CLI. Representative operations include:

```text
apollo vault rebuild              Rebuild the local knowledge index
apollo search                     Run lexical retrieval
apollo semantic-search            Run local semantic retrieval
apollo hybrid-search              Run deterministic fused retrieval
apollo citations validate         Validate exact source locations
apollo embeddings build/status    Manage local vector projection
apollo generation evidence        Inspect bounded evidence metadata
apollo generation ask             Ask one grounded question
apollo generation disable         Return immediately to retrieval-only mode
```

Commands that reveal note content require explicit output choices. Normal status logs contain only
operational metadata.

## 15. Example future grounded answer

```text
Question: Why was the hosted-only alternative rejected?

Answer:
The hosted-only alternative was rejected because core features would fail without connectivity.
[E001]

Evidence:
[E001] Decisions/Local First.md, lines 12–12

Validation:
- evidence ID allowed: yes
- exact source span valid: yes
- claim citation coverage: 100%
- unsupported claims: 0
```

If the information were absent, APOLLO would instead return an insufficient-evidence response and
suggest what information should be recorded.

## 16. Known limitations

- Small local models can be less fluent and less reliable than large hosted models.
- Quantized CPU generation is slower and remains partly hardware-dependent.
- Lexical overlap can signal support but cannot prove full semantic entailment.
- Deterministic conflict heuristics are deliberately conservative and may miss subtle disagreement.
- Exact vector search scales linearly and is intended for the current vault size.
- Phase 3 answer-level evaluation is not complete.
- There is no UI, API, note writeback, autonomous research, or agent behavior.

These limitations are intentionally documented rather than hidden behind confident language.

## 17. Long-term vision

The eventual APOLLO vision includes typed memory, evidence-grounded reasoning, project and decision
awareness, reflection on outcomes, and carefully governed discovery workflows. Any future autonomy
must be bounded, evaluated, human-governed, and added only through a separately approved phase.

The core idea will remain unchanged:

```text
Human-readable Markdown remains sovereign.
Operational indexes remain disposable.
Models remain replaceable.
Evidence remains traceable.
The human remains in control.
```

## 18. Glossary

**Canonical source:** the authoritative version of knowledge; for APOLLO, the Markdown vault.  
**Citation:** an exact path and source span supporting a result or claim.  
**Embedding:** a numerical representation used to compare semantic similarity.  
**Evidence package:** the small, bounded set of retrieved passages supplied to generation.  
**FTS5:** SQLite's built-in full-text search engine.  
**GGUF:** a local model file format optimized for llama.cpp-style inference.  
**Grounding:** restricting an answer to supplied evidence and validating its citations.  
**Hybrid retrieval:** deterministic combination of lexical and semantic ranks.  
**Knowledge graph:** typed nodes and relationships derived from notes and links.  
**Local-first:** designed to function on the user's machine without a required cloud service.  
**RRF:** reciprocal-rank fusion, a method for combining ranked result lists.  
**Schema:** a strict definition of allowed data fields and types.  
**Stable identifier:** a deterministic ID that does not depend on time, randomness, or private
absolute paths.

---

## Final summary

APOLLO is being built to make an Obsidian vault genuinely understandable and usable by local AI
without sacrificing privacy, portability, evidence, or human control. Its distinctive strength is
not merely that it uses an LLM. Its strength is the trustworthy infrastructure around the model:
deterministic parsing, stable data contracts, exact citations, transactional indexes, typed graphs,
measured retrieval, bounded evidence, strict validation, explicit refusal, and reversible local
operation.
