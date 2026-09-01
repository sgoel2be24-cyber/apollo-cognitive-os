# ADR 0010: Select Qwen2.5-1.5B-Instruct Q4_K_M and llama.cpp

Status: Accepted  
Decision date: 2026-07-12

## Decision

Use exactly one generation-model artifact:

| Field | Value |
| --- | --- |
| Publisher/repository | `Qwen/Qwen2.5-1.5B-Instruct-GGUF` |
| Immutable repository revision | `91cad51170dc346986eccefdc2dd33a9da36ead9` |
| Artifact | `qwen2.5-1.5b-instruct-q4_k_m.gguf` |
| Artifact SHA-256 | `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e` |
| Artifact size | 1,117,320,736 bytes |
| License | Apache-2.0 |
| Parameters | 1.54B total; 1.31B non-embedding |
| Quantization/format | Q4_K_M / GGUF |
| Model context | 32,768 tokens; generation capability up to 8,192 tokens |
| APOLLO initial runtime cap | 4,096 context tokens and 512 output tokens |
| Authoritative source | <https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF> |
| Immutable tree | <https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/tree/91cad51170dc346986eccefdc2dd33a9da36ead9> |

Use the pinned llama.cpp Windows CPU runtime release `b9964`, commit
`22b69b6e92e831442fdd287901816ce3aa8a2b43`. Its official
`llama-b9964-bin-win-cpu-x64.zip` is 18,209,948 bytes with release SHA-256
`0898a593facafc314eaa7fb7f81a343b039f09a7bd133ad8fa884b994a1931c1`.
Runtime binaries live in the ignored local cache. APOLLO invokes `llama-cli` directly with a JSON
schema grammar, no local server, no network, no tools, a timeout, and conservative sampling.

## Hardware basis

Selection was measured on an Intel i5-8250U (4 cores/8 threads), 8 GB system RAM, Intel UHD 620
integrated graphics without a supported discrete accelerator, and approximately 40.8 GB free disk.
A CPU GGUF runtime avoids the multi-gigabyte Python/PyTorch resident overhead of full-precision
generation and leaves room for APOLLO's database, embedding model, KV cache, and operating system.
Expected model/runtime disk is about 1.14 GB; expected generation working memory is approximately
1.5–3 GB at the APOLLO context cap. Measured disk, peak RAM, load latency, and throughput will replace
these expectations in the verification report.

## Alternatives

- `Qwen2.5-0.5B-Instruct-GGUF`: smaller and faster, but rejected before download because the 1.5B
  model provides materially more capacity for instruction adherence, grounded synthesis, and JSON
  while remaining comfortable under the storage/RAM limits.
- `HuggingFaceTB/SmolLM2-1.7B-Instruct`: Apache-2.0 and compact, but official publisher GGUF
  provenance is less direct; Qwen publishes its own quantized repository and emphasizes structured
  JSON instruction following.
- `google/gemma-3-1b-it`: compact with a 32K context, but gated by custom Gemma terms rather than the
  simpler Apache-2.0 grant and requires access acceptance.
- Unquantized Transformers models: simpler Python integration but materially worse RAM fit on this
  machine. Hosted runtimes are prohibited.

## Operational constraints

- Download only the artifact above after this ADR is committed. A second full model needs approval.
- Verify size and SHA-256 before first load and during lifecycle verification.
- Ordinary answering never downloads or prepares anything and fails safely if files are absent.
- Keep runtime/model paths, manifests, prompts, private answers, and measurements ignored.
- The model is accepted only if the fixed public evaluation meets thresholds; otherwise Phase 3 is
  documented as experimental without weakening cases or downloading another model.

The official Qwen card documents the Apache-2.0 license, 1.54B parameters, 32,768-token context,
available Q4_K_M quantization, llama.cpp use, and improved structured/JSON output. llama.cpp's
official grammar documentation supports constraining CLI output from JSON Schema.
