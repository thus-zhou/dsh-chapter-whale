"""Opaque, sortable identifiers.  Chapter numbers are never identities."""

from __future__ import annotations

import os
import time
from typing import Final

_ALPHABET: Final = "0123456789abcdefghjkmnpqrstvwxyz"


def _encode(number: int, length: int) -> str:
    out = []
    for _ in range(length):
        out.append(_ALPHABET[number & 31])
        number >>= 5
    return "".join(reversed(out))


def new_id(prefix: str) -> str:
    """Return ``<prefix>_<26-char time-sortable id>``."""
    if not prefix or not prefix.replace("_", "").isalnum():
        raise ValueError("invalid id prefix")
    millis = int(time.time() * 1000)
    entropy = int.from_bytes(os.urandom(10), "big")
    return f"{prefix}_{_encode(millis, 10)}{_encode(entropy, 16)}"


def is_id(value: str, prefix: str | None = None) -> bool:
    if not isinstance(value, str) or len(value) < 4 or "_" not in value:
        return False
    head, _, tail = value.partition("_")
    if prefix is not None and head != prefix:
        return False
    return bool(head) and all(ch in _ALPHABET for ch in tail)
