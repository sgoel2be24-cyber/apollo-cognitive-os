"""Provider-neutral bounded local text generation."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import tempfile
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Protocol

from apollo.core.config import GenerationSettings
from apollo.generation.models import (
    GenerationControls,
    GenerationIdentity,
    GenerationResult,
)


class GenerationError(RuntimeError):
    """Safe structured generation failure without prompt contents."""


class ModelUnavailableError(GenerationError):
    """The explicitly configured local model or runtime is unavailable."""


class GenerationTimeoutError(GenerationError):
    """The bounded local subprocess exceeded its deadline."""


class GenerationProvider(Protocol):
    @property
    def identity(self) -> GenerationIdentity: ...

    def is_available(self) -> bool: ...

    def prepare(self) -> None: ...

    def verify_integrity(self) -> bool: ...

    def count_tokens(self, text: str) -> int: ...

    def generate(
        self, prompt: str, controls: GenerationControls, json_schema: dict[str, object]
    ) -> GenerationResult: ...

    def generate_batch(
        self,
        prompts: Sequence[str],
        controls: GenerationControls,
        json_schema: dict[str, object],
    ) -> list[GenerationResult]: ...


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _identity(settings: GenerationSettings, provider: str) -> GenerationIdentity:
    artifact_sha = settings.artifact_sha256 or ("0" * 64)
    return GenerationIdentity(
        provider=provider,  # type: ignore[arg-type]
        publisher=settings.publisher or "APOLLO",
        model_id=settings.model_id or "deterministic-fake",
        revision=settings.revision or "v1",
        artifact=settings.artifact or "in-memory",
        artifact_sha256=artifact_sha,
        tokenizer_id=settings.tokenizer_id or "regex-v1",
        runtime="fake" if provider == "fake" else "llama.cpp",
        runtime_version=settings.runtime_version or "v1",
        quantization=settings.quantization or "none",
        context_tokens=settings.context_tokens,
        max_output_tokens=settings.max_output_tokens,
        device="cpu",
    )


class FakeGenerationProvider:
    """Deterministic test provider with injectable structured response behavior."""

    def __init__(
        self,
        settings: GenerationSettings,
        responder: Callable[[str], dict[str, object]] | None = None,
    ) -> None:
        self._identity = _identity(settings, "fake")
        self._responder = responder or self._default_response
        self.calls = 0

    @property
    def identity(self) -> GenerationIdentity:
        return self._identity

    def is_available(self) -> bool:
        return True

    def prepare(self) -> None:
        return None

    def verify_integrity(self) -> bool:
        return True

    def count_tokens(self, text: str) -> int:
        return len(re.findall(r"\w+|[^\w\s]", text, flags=re.UNICODE))

    def generate(
        self, prompt: str, controls: GenerationControls, json_schema: dict[str, object]
    ) -> GenerationResult:
        del json_schema
        started = time.perf_counter()
        self.calls += 1
        text = json.dumps(self._responder(prompt), separators=(",", ":"), sort_keys=True)
        return GenerationResult(
            text=text,
            input_tokens=self.count_tokens(prompt),
            output_tokens=self.count_tokens(text),
            latency_ms=max(0, int((time.perf_counter() - started) * 1000)),
            finish_reason="stop",
            identity=self.identity,
        )

    def generate_batch(
        self,
        prompts: Sequence[str],
        controls: GenerationControls,
        json_schema: dict[str, object],
    ) -> list[GenerationResult]:
        return [self.generate(prompt, controls, json_schema) for prompt in prompts]

    @staticmethod
    def _default_response(prompt: str) -> dict[str, object]:
        labels = re.findall(r'<evidence id="(E\d{3})"', prompt)
        if not labels:
            return {
                "schema_version": "1.0",
                "status": "insufficient_evidence",
                "summary": "The vault does not provide enough evidence to answer this question.",
                "claims": [],
                "contradictions": [],
                "insufficient_evidence_reason": "No relevant evidence was supplied.",
            }
        match = re.search(
            rf'<evidence id="{labels[0]}"[^>]*>\s*(.*?)\s*</evidence>',
            prompt,
            flags=re.DOTALL,
        )
        evidence_text = match.group(1).strip() if match else "The supplied evidence is relevant."
        claim_text = evidence_text.splitlines()[0].strip()[:500]
        return {
            "schema_version": "1.0",
            "status": "answered",
            "summary": claim_text,
            "claims": [
                {
                    "schema_version": "1.0",
                    "text": claim_text,
                    "evidence_ids": [labels[0]],
                    "uncertainty": None,
                }
            ],
            "contradictions": [],
            "insufficient_evidence_reason": None,
        }


class LlamaCppGenerationProvider:
    """Pinned offline llama.cpp CLI provider; never downloads or starts a server."""

    def __init__(self, settings: GenerationSettings, temporary_directory: Path) -> None:
        if settings.model_path is None or settings.runtime_path is None:
            raise ValueError("llama.cpp requires explicit model and runtime paths")
        self.settings = settings
        self.model_path = settings.model_path.resolve()
        runtime = settings.runtime_path.resolve()
        self.cli_path = runtime if runtime.is_file() else runtime / "llama-cli.exe"
        self.tokenizer_path = (
            runtime.parent / "llama-tokenize.exe"
            if runtime.is_file()
            else (runtime / "llama-tokenize.exe")
        )
        self.temporary_directory = temporary_directory.resolve()
        self._identity = _identity(settings, "llama_cpp")

    @property
    def identity(self) -> GenerationIdentity:
        return self._identity

    def is_available(self) -> bool:
        return self.model_path.is_file() and self.cli_path.is_file()

    def prepare(self) -> None:
        raise GenerationError(
            "model preparation is an explicit lifecycle action; run the approved preparation script"
        )

    def verify_integrity(self) -> bool:
        return self.is_available() and _sha256(self.model_path) == self.identity.artifact_sha256

    def count_tokens(self, text: str) -> int:
        if not self.tokenizer_path.is_file():
            return len(re.findall(r"\w+|[^\w\s]", text, flags=re.UNICODE))
        try:
            result = subprocess.run(
                [
                    str(self.tokenizer_path),
                    "-m",
                    str(self.model_path),
                    "--stdin",
                    "--no-bos",
                    "--ids",
                    "--log-disable",
                ],
                input=text,
                capture_output=True,
                text=True,
                timeout=min(30, self.settings.timeout_seconds),
                check=True,
            )
        except (OSError, subprocess.SubprocessError) as error:
            raise GenerationError("local tokenizer failed") from error
        return len(re.findall(r"-?\d+", result.stdout))

    def generate(
        self, prompt: str, controls: GenerationControls, json_schema: dict[str, object]
    ) -> GenerationResult:
        if not self.is_available():
            raise ModelUnavailableError("configured local generation model/runtime is unavailable")
        self.temporary_directory.mkdir(parents=True, exist_ok=True)
        started = time.perf_counter()
        prompt_file: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                suffix=".prompt.txt",
                prefix="apollo-",
                dir=self.temporary_directory,
                delete=False,
            ) as handle:
                handle.write(prompt)
                prompt_file = Path(handle.name)
            command = [
                str(self.cli_path),
                "-m",
                str(self.model_path),
                "-f",
                str(prompt_file),
                "-n",
                str(controls.max_output_tokens),
                "-c",
                str(self.identity.context_tokens),
                "--temp",
                str(controls.temperature),
                "--top-p",
                str(controls.top_p),
                "--seed",
                str(controls.seed),
                "--threads",
                str(self.settings.threads),
                "--no-display-prompt",
                "-no-cnv",
                "--simple-io",
                "--log-disable",
                "-j",
                json.dumps(json_schema, separators=(",", ":")),
            ]
            for stop in controls.stop_sequences:
                command.extend(("--reverse-prompt", stop))
            completed = subprocess.run(
                command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=controls.timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired as error:
            raise GenerationTimeoutError("local generation exceeded its timeout") from error
        except OSError as error:
            raise GenerationError("local generation runtime could not start") from error
        finally:
            if prompt_file is not None:
                prompt_file.unlink(missing_ok=True)
        if completed.returncode != 0:
            raise GenerationError(f"local generation failed with exit code {completed.returncode}")
        text = self._extract_json(completed.stdout)
        return GenerationResult(
            text=text,
            input_tokens=self.count_tokens(prompt),
            output_tokens=self.count_tokens(text),
            latency_ms=int((time.perf_counter() - started) * 1000),
            finish_reason="stop",
            identity=self.identity,
        )

    def generate_batch(
        self,
        prompts: Sequence[str],
        controls: GenerationControls,
        json_schema: dict[str, object],
    ) -> list[GenerationResult]:
        return [self.generate(prompt, controls, json_schema) for prompt in prompts]

    @staticmethod
    def _extract_json(output: str) -> str:
        decoder = json.JSONDecoder()
        for position, character in enumerate(output):
            if character != "{":
                continue
            try:
                _value, end = decoder.raw_decode(output[position:])
            except json.JSONDecodeError:
                continue
            return output[position : position + end]
        raise GenerationError("local model did not return a JSON object")


def create_generation_provider(
    settings: GenerationSettings, temporary_directory: Path
) -> GenerationProvider:
    if settings.provider == "fake":
        return FakeGenerationProvider(settings)
    if settings.provider == "llama_cpp":
        return LlamaCppGenerationProvider(settings, temporary_directory)
    raise ModelUnavailableError("generation is disabled or no local provider is configured")
