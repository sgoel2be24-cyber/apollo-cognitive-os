# ADR 0008: Select BAAI/bge-small-en-v1.5

Status: Accepted  
Decision date: 2026-07-11

## Decision

Use exactly this embedding model snapshot:

| Field | Value |
| --- | --- |
| Repository | `BAAI/bge-small-en-v1.5` |
| Immutable revision | `5c38ec7c405ec4b44b94cc5a9bb96e735b38267a` |
| License | MIT |
| Language | English |
| Parameters | 33,360,512 |
| Dimensions | 384 |
| Maximum sequence length | 512 tokens |
| Safetensors weight | 133,466,304 bytes |
| Full repository listed storage | 401,109,346 bytes, including alternate ONNX formats |
| Runtime | Python, PyTorch, Sentence Transformers, CPU-compatible |
| Query instruction | `Represent this sentence for searching relevant passages: ` |
| Authoritative model card | <https://huggingface.co/BAAI/bge-small-en-v1.5> |
| Authoritative immutable tree | <https://huggingface.co/BAAI/bge-small-en-v1.5/tree/5c38ec7c405ec4b44b94cc5a9bb96e735b38267a> |

The local snapshot will download only Sentence Transformers/safetensors runtime files, not
duplicate ONNX or PyTorch weight formats. A generated local SHA-256 manifest will verify the
download and remain ignored.

## Alternatives

### sentence-transformers/all-MiniLM-L6-v2

Apache-2.0, 22.7M parameters, 384 dimensions, 256 word-piece truncation, and a 90.9 MB
safetensors weight. It is smaller and widely used, but the BGE model card reports stronger
retrieval-focused performance at a still-compact local size. Official model card:
<https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2>.

### nomic-ai/nomic-embed-text-v1.5

Apache-2.0, 0.1B parameters, 768 dimensions by default, long context, and a 547 MB safetensors
weight. It is rejected for Phase 2 because it is materially larger and its documented Python
path requires `trust_remote_code=True`, expanding the executable-code trust boundary. Official
model card: <https://huggingface.co/nomic-ai/nomic-embed-text-v1.5>.

## Rationale

BGE-small is retrieval-oriented, compact enough for local Windows CPU operation, uses standard
Sentence Transformers loading without remote custom code, has a clear MIT license, provides a
512-token window suitable for citation-sized chunks, and exposes 384-dimensional vectors that
keep SQLite storage and exact search practical at the current vault scale.

## Operational constraints

- Pin the immutable revision above for download provenance.
- Load only from the downloaded local directory with network-disabled/cache-only semantics.
- Normalize all embeddings for cosine search.
- Prefix queries with the documented retrieval instruction; do not prefix documents.
- Never automatically download a model during normal indexing or search.
- A second full model download requires explicit approval.
