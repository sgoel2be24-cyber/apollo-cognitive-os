"""Portable little-endian float32 vector encoding for SQLite."""

from __future__ import annotations

import hashlib
import math
import struct

from apollo.embeddings.models import EmbeddingVector


def encode_vector(vector: EmbeddingVector, dimension: int) -> tuple[bytes, str]:
    if len(vector.values) != dimension:
        raise ValueError(f"vector dimension {len(vector.values)} does not match {dimension}")
    blob = struct.pack(f"<{dimension}f", *vector.values)
    return blob, hashlib.sha256(blob).hexdigest()


def decode_vector(blob: bytes, dimension: int) -> list[float]:
    expected = dimension * 4
    if len(blob) != expected:
        raise ValueError(f"vector blob size {len(blob)} does not match expected {expected}")
    values = list(struct.unpack(f"<{dimension}f", blob))
    if not all(math.isfinite(value) for value in values):
        raise ValueError("stored vector contains non-finite values")
    return values
