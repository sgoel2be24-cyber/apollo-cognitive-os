"""Explicitly download the one approved Phase 2 embedding snapshot.

This script is never called by indexing or search. Running it is the explicit download action.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

MODEL_ID = "BAAI/bge-small-en-v1.5"
REVISION = "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a"
EXPECTED_WEIGHT_BYTES = 133_466_304
EXPECTED_WEIGHT_SHA256 = "3c9f31665447c8911517620762200d2245a2518d6e7208acc78cd9db317e21ad"
RUNTIME_FILES = [
    "1_Pooling/config.json",
    "README.md",
    "config.json",
    "config_sentence_transformers.json",
    "model.safetensors",
    "modules.json",
    "sentence_bert_config.json",
    "special_tokens_map.json",
    "tokenizer.json",
    "tokenizer_config.json",
    "vocab.txt",
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--destination", type=Path, required=True)
    args = parser.parse_args()
    destination = args.destination.resolve()
    from huggingface_hub import snapshot_download

    snapshot_download(
        repo_id=MODEL_ID,
        revision=REVISION,
        local_dir=destination,
        allow_patterns=RUNTIME_FILES,
    )
    weight = destination / "model.safetensors"
    if weight.stat().st_size != EXPECTED_WEIGHT_BYTES:
        raise RuntimeError("downloaded model weight size does not match the approved artifact")
    if sha256(weight) != EXPECTED_WEIGHT_SHA256:
        raise RuntimeError("downloaded model weight hash does not match the approved artifact")
    manifest = [
        {
            "path": path.relative_to(destination).as_posix(),
            "size": path.stat().st_size,
            "sha256": sha256(path),
        }
        for path in sorted(destination.rglob("*"))
        if path.is_file() and ".cache" not in path.parts
    ]
    output = destination.parent / "bge-small-en-v1.5-manifest.json"
    output.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"Verified {len(manifest)} files at revision {REVISION}")


if __name__ == "__main__":
    main()
