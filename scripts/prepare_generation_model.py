"""Explicitly prepare the one approved Phase 3 model and pinned local runtime.

This script is never imported or called by ordinary answer generation.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import tempfile
import urllib.request
import zipfile
from pathlib import Path

from huggingface_hub import hf_hub_download  # pyright: ignore[reportUnknownVariableType]

MODEL_REPO = "Qwen/Qwen2.5-1.5B-Instruct-GGUF"
MODEL_REVISION = "91cad51170dc346986eccefdc2dd33a9da36ead9"
MODEL_FILE = "qwen2.5-1.5b-instruct-q4_k_m.gguf"
MODEL_BYTES = 1_117_320_736
MODEL_SHA256 = "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e"

RUNTIME_TAG = "b9964"
RUNTIME_COMMIT = "22b69b6e92e831442fdd287901816ce3aa8a2b43"
RUNTIME_ARCHIVE = "llama-b9964-bin-win-cpu-x64.zip"
RUNTIME_BYTES = 18_209_948
RUNTIME_SHA256 = "0898a593facafc314eaa7fb7f81a343b039f09a7bd133ad8fa884b994a1931c1"
RUNTIME_URL = (
    f"https://github.com/ggml-org/llama.cpp/releases/download/{RUNTIME_TAG}/{RUNTIME_ARCHIVE}"
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def verify(path: Path, expected_bytes: int, expected_sha256: str) -> None:
    if path.stat().st_size != expected_bytes:
        raise RuntimeError(f"unexpected size for {path.name}")
    if sha256(path) != expected_sha256:
        raise RuntimeError(f"unexpected SHA-256 for {path.name}")


def safe_extract(archive: Path, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    root = destination.resolve()
    with zipfile.ZipFile(archive) as bundle:
        for item in bundle.infolist():
            target = (destination / item.filename).resolve()
            if not target.is_relative_to(root):
                raise RuntimeError("runtime archive contains an unsafe path")
        bundle.extractall(destination)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--runtime-dir", type=Path, required=True)
    args = parser.parse_args()
    model_dir = args.model_dir.resolve()
    runtime_dir = args.runtime_dir.resolve()
    model_dir.mkdir(parents=True, exist_ok=True)

    downloaded = Path(
        hf_hub_download(
            repo_id=MODEL_REPO,
            filename=MODEL_FILE,
            revision=MODEL_REVISION,
            local_dir=model_dir,
        )
    )
    verify(downloaded, MODEL_BYTES, MODEL_SHA256)

    with tempfile.TemporaryDirectory(prefix="apollo-llama-runtime-") as temporary:
        archive = Path(temporary) / RUNTIME_ARCHIVE
        with (
            urllib.request.urlopen(RUNTIME_URL, timeout=120) as response,
            archive.open("wb") as out,
        ):
            shutil.copyfileobj(response, out)
        verify(archive, RUNTIME_BYTES, RUNTIME_SHA256)
        safe_extract(archive, runtime_dir)

    cli = runtime_dir / "llama-cli.exe"
    if not cli.is_file():
        raise RuntimeError("pinned runtime archive did not contain llama-cli.exe")
    manifest = {
        "model": {
            "repo": MODEL_REPO,
            "revision": MODEL_REVISION,
            "file": MODEL_FILE,
            "bytes": downloaded.stat().st_size,
            "sha256": sha256(downloaded),
        },
        "runtime": {
            "tag": RUNTIME_TAG,
            "commit": RUNTIME_COMMIT,
            "archive": RUNTIME_ARCHIVE,
            "archive_bytes": RUNTIME_BYTES,
            "archive_sha256": RUNTIME_SHA256,
            "files": [
                {
                    "path": path.relative_to(runtime_dir).as_posix(),
                    "bytes": path.stat().st_size,
                    "sha256": sha256(path),
                }
                for path in sorted(runtime_dir.rglob("*"))
                if path.is_file()
            ],
        },
    }
    output = model_dir.parent / "phase-3-generation-manifest.json"
    output.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(
        f"Verified {MODEL_FILE} at {MODEL_REVISION} and llama.cpp {RUNTIME_TAG}; manifest: {output}"
    )


if __name__ == "__main__":
    main()
