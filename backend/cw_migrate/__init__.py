"""ChapterWhale legacy migration kernel (Phase 1).

The package is standalone: it reads old workspaces through its own read-only
parsers, never imports ``backend.integration`` or ``backend.manager``, and
never starts a background thread.  Every durable write goes through
``atomic_write_bytes`` (same-directory temp file, fsync, ``os.replace``).
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from cw_core.ids import new_id
from cw_core.timeutil import iso_utc

MIGRATION_SCHEMA = 1
MIGRATION_JOURNAL_SCHEMA = 1
OUTPUT_KEYS = (
    "migrationId",
    "fromFingerprint",
    "manifestHash",
    "state",
    "bookResults",
    "unresolved",
    "excludedByReason",
)


class MigrationError(Exception):
    """A hard migration failure; the CLI reports ``state=failed``."""

    code = "migration_failed"

    def __init__(self, message: str, *, details: Optional[Dict[str, Any]] = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


class MigrationInterrupted(MigrationError):
    """Injected short-circuit used to prove resumability."""

    code = "migration_interrupted"


class DestinationInvalid(MigrationError):
    code = "destination_invalid"


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def sha256_file(path: os.PathLike[str] | str, chunk: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            block = handle.read(chunk)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def atomic_write_bytes(path: os.PathLike[str] | str, data: bytes, *, mode: int = 0o644) -> Path:
    """Write ``data`` atomically in the destination directory."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(f".{target.name}.tmp-{os.getpid()}-{new_id('tmp')}")
    try:
        with open(temp, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temp, mode)
        os.replace(temp, target)
        _fsync_dir(target.parent)
    except BaseException:
        try:
            temp.unlink()
        except OSError:
            pass
        raise
    return target


def atomic_write_json(path: os.PathLike[str] | str, value: Any, *, mode: int = 0o644) -> Path:
    return atomic_write_bytes(path, canonical_json(value).encode("utf-8"), mode=mode)


def _fsync_dir(directory: Path) -> None:
    if os.name == "nt":  # directory handles cannot be opened this way on Windows
        return
    try:
        fd = os.open(str(directory), os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def ensure_absolute(path: os.PathLike[str] | str, *, label: str) -> Path:
    text = os.path.expanduser(str(path))
    if not os.path.isabs(text):
        raise DestinationInvalid(f"{label} must be an absolute path: {text!r}")
    return Path(os.path.normpath(text))


def empty_result(*, fingerprint: str = "", migration_id: str = "", manifest_hash: str = "") -> Dict[str, Any]:
    return {
        "migrationId": migration_id,
        "fromFingerprint": fingerprint,
        "manifestHash": manifest_hash,
        "state": "failed",
        "bookResults": [],
        "unresolved": [],
        "excludedByReason": {},
    }


def normalize_result(result: Dict[str, Any]) -> Dict[str, Any]:
    """Guarantee the seven contract keys and deterministic nested ordering.

    Additional diagnostic keys (``inventory``, ``backup``, ``shadow``,
    ``verification``, ``restore``) are preserved after the contract keys.
    """
    body: Dict[str, Any] = {
        key: result[key] for key in sorted(result) if key not in OUTPUT_KEYS
    }
    for key in OUTPUT_KEYS:
        value = result.get(key)
        if key == "bookResults":
            body[key] = sorted(value or [], key=lambda row: str(row.get("bookId") or row.get("path") or ""))
        elif key == "unresolved":
            body[key] = sorted(
                value or [],
                key=lambda row: (str(row.get("code") or ""), str(row.get("path") or ""), str(row.get("detail") or "")),
            )
        elif key == "excludedByReason":
            body[key] = {
                str(reason): sorted(value[reason]) if isinstance(value[reason], list) else value[reason]
                for reason in sorted(value or {})
            }
        elif value is None:
            body[key] = "" if key in {"fromFingerprint", "manifestHash", "migrationId"} else value
        else:
            body[key] = value
    return body


def dedupe_records(rows: Iterable[Dict[str, Any]], keys: tuple[str, ...]) -> List[Dict[str, Any]]:
    seen: set[tuple[str, ...]] = set()
    ordered: List[Dict[str, Any]] = []
    for row in rows:
        marker = tuple(str(row.get(key) or "") for key in keys)
        if marker in seen:
            continue
        seen.add(marker)
        ordered.append(row)
    return ordered


def utc_stamp() -> str:
    return iso_utc()


def resolve_generation(workspace: os.PathLike[str] | str, generation: Optional[str] = None):
    """Resolve the active (or named) generation through the one shared layout.

    Re-exported here so the application bootstrap can import a single resolver
    from ``cw_migrate`` rather than rebuilding ``.chapterwhale`` paths locally.
    """

    from .cutover import resolve_generation as _resolve_generation

    return _resolve_generation(workspace, generation)


def generation_layout(workspace: os.PathLike[str] | str):
    """Return ``(generations_dir, current.json path)`` for a workspace."""

    from .cutover import generation_layout as _generation_layout

    return _generation_layout(workspace)
