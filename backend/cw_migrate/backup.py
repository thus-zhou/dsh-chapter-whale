"""Full-workspace backup with a machine-readable manifest.

Copy rules:

* every regular file is copied byte-for-byte and hashed;
* every SQLite database goes through the SQLite backup API, then
  ``integrity_check``/``foreign_key_check`` are run on the copy;
* ``-wal``/``-shm``/``-journal`` sidecars are preserved byte-for-byte in a
  separate ``sidecars/`` tree so restoring a snapshot never replays stale WAL
  pages into it;
* symlinks are recorded and skipped, and links escaping their scope are marked;
* credential material is encrypted with a passphrase-derived keystream.

The encryption here exists so backup/restore drills are real, not to replace
the platform vault.  Production must wrap the backup key with Windows DPAPI or
the macOS Keychain; the generated ``backup.key`` file is a test/dev fallback
and is documented as such in the manifest.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import shutil
import sqlite3
import stat
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from cw_adapters.workspace.locator import stable_token
from cw_core.paths import is_within, real

from . import (
    DestinationInvalid,
    MigrationError,
    _fsync_dir,
    atomic_write_bytes,
    atomic_write_json,
    canonical_json,
    empty_result,
    ensure_absolute,
    normalize_result,
    sha256_bytes,
    sha256_file,
    sha256_text,
    utc_stamp,
)
from . import inventory, legacy

MAGIC = b"CWENC1"
KDF_NAME = "scrypt"
SCRYPT_N = 2 ** 14
SCRYPT_R = 8
SCRYPT_P = 1
MANIFEST_NAME = "backup-manifest.json"
MANIFEST_HASH_NAME = "backup-manifest.sha256"
KEY_NAME = "backup.key"
FILES_DIR = "files"
SIDECARS_DIR = "sidecars"
FREE_SPACE_MARGIN = 1024 * 1024


class BackupError(MigrationError):
    code = "backup_failed"


def _derive_key(passphrase: bytes, salt: bytes) -> Tuple[bytes, bytes]:
    material = hashlib.scrypt(
        passphrase, salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=64
    )
    return material[:32], material[32:]


def _keystream(key: bytes, nonce: bytes, length: int) -> bytes:
    blocks: List[bytes] = []
    counter = 0
    while sum(len(block) for block in blocks) < length:
        blocks.append(hmac.new(key, nonce + counter.to_bytes(4, "big"), hashlib.sha256).digest())
        counter += 1
    return b"".join(blocks)[:length]


def encrypt_bytes(data: bytes, enc_key: bytes, mac_key: bytes) -> bytes:
    digest = hashlib.sha256(data).digest()
    nonce = hmac.new(enc_key, b"cwenc-nonce:" + digest, hashlib.sha256).digest()[:16]
    stream = _keystream(enc_key, nonce, len(data))
    cipher = bytes(left ^ right for left, right in zip(data, stream))
    tag = hmac.new(mac_key, MAGIC + nonce + cipher, hashlib.sha256).digest()
    return MAGIC + nonce + tag + cipher


def decrypt_bytes(blob: bytes, enc_key: bytes, mac_key: bytes) -> bytes:
    if not blob.startswith(MAGIC) or len(blob) < len(MAGIC) + 48:
        raise BackupError("encrypted payload has an unknown header")
    offset = len(MAGIC)
    nonce = blob[offset : offset + 16]
    tag = blob[offset + 16 : offset + 48]
    cipher = blob[offset + 48 :]
    expected = hmac.new(mac_key, MAGIC + nonce + cipher, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected):
        raise BackupError("encrypted payload failed authentication")
    stream = _keystream(enc_key, nonce, len(cipher))
    return bytes(left ^ right for left, right in zip(cipher, stream))


class BackupKey:
    def __init__(self, material: bytes, *, source: str, key_file: Optional[Path]) -> None:
        self.material = material
        self.source = source
        self.key_file = key_file
        self.salt = hashlib.sha256(b"cwenc-salt:" + material).digest()[:16]
        self.enc_key, self.mac_key = _derive_key(material, self.salt)

    def kdf_record(self) -> Dict[str, Any]:
        return {
            "name": KDF_NAME,
            "salt": self.salt.hex(),
            "n": SCRYPT_N,
            "r": SCRYPT_R,
            "p": SCRYPT_P,
            "dklen": 64,
            "cipher": "hmac-sha256-keystream-xor+hmac-tag",
            "warning": "test/dev fallback key; production must wrap it with DPAPI or Keychain",
        }


def load_or_create_key(
    destination: Path,
    *,
    passphrase_file: Optional[os.PathLike[str] | str] = None,
) -> BackupKey:
    if passphrase_file is not None:
        path = Path(passphrase_file)
        try:
            material = path.read_bytes().rstrip(b"\r\n")
        except OSError as exc:
            raise BackupError(f"cannot read passphrase file: {exc}") from exc
        if not material:
            raise BackupError("passphrase file is empty")
        return BackupKey(material, source="passphrase-file", key_file=path)
    key_path = destination / KEY_NAME
    if key_path.is_file():
        material = key_path.read_bytes()
        if len(material) < 16:
            raise BackupError("backup key file is too short")
        return BackupKey(material, source="generated-keyfile", key_file=key_path)
    material = secrets.token_bytes(32)
    atomic_write_bytes(key_path, material, mode=0o600)
    return BackupKey(material, source="generated-keyfile", key_file=key_path)


def key_from_manifest(
    manifest: Dict[str, Any],
    backup_dir: Path,
    *,
    passphrase_file: Optional[os.PathLike[str] | str] = None,
) -> BackupKey:
    source = str(manifest.get("passphraseSource") or "generated-keyfile")
    if passphrase_file is not None:
        path = Path(passphrase_file)
        try:
            material = path.read_bytes().rstrip(b"\r\n")
        except OSError as exc:
            raise BackupError(f"cannot read passphrase file: {exc}") from exc
        if not material:
            raise BackupError("passphrase file is empty")
        key = BackupKey(material, source="passphrase-file", key_file=path)
    else:
        key_file = manifest.get("keyFile")
        if not key_file:
            raise BackupError("this backup needs its original passphrase file")
        try:
            relative = legacy.safe_relpath(str(key_file))
        except legacy.LegacyReadError as exc:
            raise BackupError(f"backup keyFile is not a safe relative path: {key_file!r}") from exc
        if Path(relative).name != relative:
            raise BackupError(f"backup keyFile must be a single file name: {key_file!r}")
        path = backup_dir / relative
        if not is_within(path, backup_dir):
            raise BackupError(f"backup keyFile escapes the backup directory: {path}")
        if not path.is_file():
            raise BackupError(f"backup key file missing: {path}")
        material = path.read_bytes()
        key = BackupKey(material, source=source, key_file=path)
    kdf = manifest.get("kdf") or {}
    if kdf.get("salt") and str(kdf["salt"]) != key.salt.hex():
        raise BackupError("backup key does not match the manifest salt")
    return key


def _assert_destination(source: Path, destination: Path, books: Sequence[Any]) -> None:
    source_real = real(source)
    dest_real = real(destination)
    if dest_real == source_real:
        raise DestinationInvalid("destination must differ from the source workspace")
    if is_within(dest_real, source_real):
        raise DestinationInvalid("destination must not be nested inside the source workspace")
    if is_within(source_real, dest_real):
        raise DestinationInvalid("destination must not contain the source workspace")
    for book in books:
        book_real = real(book.path)
        if dest_real == book_real or is_within(dest_real, book_real) or is_within(book_real, dest_real):
            raise DestinationInvalid(f"destination overlaps the book root: {book.path}")
    if destination.exists() and not destination.is_dir():
        raise DestinationInvalid("destination exists and is not a directory")


def _destination_state(destination: Path) -> None:
    if not destination.exists():
        return
    entries = [entry for entry in destination.iterdir() if entry.name not in {".DS_Store"}]
    if not entries:
        return
    if (destination / MANIFEST_NAME).is_file():
        return
    raise DestinationInvalid("destination is not empty and has no backup manifest")


def _staging_path(destination: Path) -> Path:
    return destination.parent / (
        f".{destination.name}.staging-{os.getpid()}-{secrets.token_hex(8)}"
    )


def _publish_snapshot(staging: Path, destination: Path) -> None:
    """Swap a fully written snapshot into place without touching the old one.

    The previous snapshot is renamed aside first.  If the final rename fails it
    is restored, so an interrupted refresh cannot corrupt the last known-good
    backup (the caller removes ``staging`` on failure).
    """

    previous: Optional[Path] = None
    if destination.exists():
        if not destination.is_dir():
            raise DestinationInvalid("destination exists and is not a directory")
        entries = [entry for entry in destination.iterdir() if entry.name not in {".DS_Store"}]
        if entries:
            if not (destination / MANIFEST_NAME).is_file():
                raise DestinationInvalid("destination is not empty and has no backup manifest")
            previous = destination.parent / (
                f".{destination.name}.previous-{os.getpid()}-{secrets.token_hex(6)}"
            )
            os.replace(destination, previous)
        else:
            shutil.rmtree(destination)
    try:
        os.replace(staging, destination)
    except BaseException:
        if previous is not None and not destination.exists():
            try:
                os.replace(previous, destination)
            except OSError:
                pass
        raise
    if previous is not None:
        shutil.rmtree(previous, ignore_errors=True)
    _fsync_dir(destination.parent)


def _required_bytes(plan: inventory.Plan) -> int:
    total = 0
    for entry in plan.files:
        if entry.type == "symlink" or entry.excluded_reason:
            continue
        total += entry.length
        if entry.type == "sqlite":
            total += 4096  # page/temp overhead
    return total + FREE_SPACE_MARGIN


def _check_free_space(destination: Path, required: int) -> None:
    probe = destination
    while not probe.exists() and probe.parent != probe:
        probe = probe.parent
    try:
        free = shutil.disk_usage(probe).free
    except OSError as exc:
        raise BackupError(f"cannot determine free space: {exc}") from exc
    if free < required:
        raise BackupError(
            f"insufficient free space: need {required} bytes, {free} available",
            details={"required": required, "available": free},
        )


def _stored_relpath(entry: inventory.PlannedFile) -> str:
    if entry.type in {"sqlite-wal", "sqlite-shm", "sqlite-journal"}:
        return f"{SIDECARS_DIR}/{entry.archive_path}"
    suffix = ".cwenc" if entry.encrypted else ""
    return f"{FILES_DIR}/{entry.archive_path}{suffix}"


def _sqlite_backup(source: Path, target: Path) -> Dict[str, Any]:
    """Snapshot ``source`` with the SQLite backup API and verify the copy."""
    try:
        conn = legacy.connect_ro(source)
    except legacy.LegacyReadError as exc:
        raise BackupError(f"sqlite source unreadable: {exc.message}") from exc
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(f".{target.name}.tmp-{os.getpid()}")
    if temp.exists():
        temp.unlink()
    out = sqlite3.connect(str(temp))
    try:
        conn.backup(out)
        out.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        out.close()
        conn.close()
    check = sqlite3.connect(str(temp))
    try:
        integrity = str(check.execute("PRAGMA integrity_check").fetchone()[0])
        foreign = len(check.execute("PRAGMA foreign_key_check").fetchall())
        tables = [
            str(row[0])
            for row in check.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]
        counts = {table: int(check.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]) for table in tables}
    finally:
        check.close()
    if integrity != "ok":
        try:
            temp.unlink()
        except OSError:
            pass
        raise BackupError(f"sqlite backup of {source} failed integrity_check: {integrity}")
    os.replace(temp, target)
    _fsync_file(target)
    return {
        "ok": True,
        "integrity": integrity,
        "foreignKeyViolations": foreign,
        "tables": tables,
        "counts": counts,
        "userVersion": _read_user_version(target),
    }


def _read_user_version(path: Path) -> int:
    conn = sqlite3.connect(str(path))
    try:
        return int(conn.execute("PRAGMA user_version").fetchone()[0] or 0)
    finally:
        conn.close()


def _fsync_file(path: Path) -> None:
    # Windows FlushFileBuffers requires a writable handle.
    with path.open("r+b") as handle:
        os.fsync(handle.fileno())


def _copy_regular(entry: inventory.PlannedFile, backup_dir: Path, key: BackupKey) -> None:
    data = entry.source_path.read_bytes()
    digest = sha256_bytes(data)
    if entry.source_sha256 and digest != entry.source_sha256:
        raise BackupError(f"source changed during backup: {entry.source_path}")
    stored = backup_dir / _stored_relpath(entry)
    if entry.encrypted:
        payload = encrypt_bytes(data, key.enc_key, key.mac_key)
    else:
        payload = data
    atomic_write_bytes(stored, payload, mode=0o600 if entry.encrypted else (stat.S_IMODE(entry.mode) if entry.mode else 0o644))
    entry.sha256 = digest
    entry.source_sha256 = digest
    entry.stored_path = _stored_relpath(entry)
    entry.stored_length = len(payload)
    entry.stored_sha256 = sha256_bytes(payload)


def _copy_sidecar(entry: inventory.PlannedFile, backup_dir: Path) -> None:
    data = entry.source_path.read_bytes()
    digest = sha256_bytes(data)
    stored = backup_dir / _stored_relpath(entry)
    atomic_write_bytes(stored, data, mode=stat.S_IMODE(entry.mode) if entry.mode else 0o600)
    entry.sha256 = digest
    entry.source_sha256 = digest
    entry.stored_path = _stored_relpath(entry)
    entry.stored_length = len(data)
    entry.stored_sha256 = digest


def _copy_sqlite(entry: inventory.PlannedFile, backup_dir: Path) -> Optional[Dict[str, Any]]:
    stored = backup_dir / _stored_relpath(entry)
    try:
        summary = _sqlite_backup(entry.source_path, stored)
    except (BackupError, sqlite3.Error, OSError) as exc:
        # Preserve a raw recovery copy of the database plus sidecars.
        try:
            raw = entry.source_path.read_bytes()
        except OSError as read_exc:
            raise BackupError(f"sqlite backup and raw copy failed: {read_exc}") from read_exc
        atomic_write_bytes(stored, raw, mode=stat.S_IMODE(entry.mode) if entry.mode else 0o600)
        entry.sha256 = sha256_bytes(raw)
        entry.source_sha256 = sha256_bytes(raw)
        entry.stored_path = _stored_relpath(entry)
        entry.stored_length = len(raw)
        entry.stored_sha256 = entry.sha256
        return {"ok": False, "error": str(exc), "recoveryCopy": True}
    entry.stored_path = _stored_relpath(entry)
    entry.stored_length = stored.stat().st_size
    entry.stored_sha256 = sha256_file(stored)
    entry.sha256 = entry.stored_sha256
    entry.source_sha256 = entry.stored_sha256
    return summary


def build_manifest(
    plan: inventory.Plan,
    *,
    key: BackupKey,
    migration_id: str,
    unresolved: List[Dict[str, Any]],
    hard_problems: List[Dict[str, Any]],
) -> Dict[str, Any]:
    entries: List[Dict[str, Any]] = []
    for entry in plan.entries():
        row = entry.manifest_entry()
        row.update(
            {
                "storedPath": getattr(entry, "stored_path", None),
                "storedLength": getattr(entry, "stored_length", None),
                "storedSha256": getattr(entry, "stored_sha256", None),
            }
        )
        if entry.type == "symlink":
            row["sha256"] = None
            row["sourceSha256"] = None
        entries.append(row)
    manifest: Dict[str, Any] = {
        "schema": 1,
        "kind": "backup",
        "unresolved": unresolved,
        "hardProblems": hard_problems,
        "createdAt": utc_stamp(),
        "migrationId": migration_id,
        "fromFingerprint": str(plan.fingerprint),
        "workspace": str(plan.workspace),
        "workspaceId": plan.workspace_id,
        "sourceSignature": plan.source_signature,
        "fingerprint": plan.fingerprint.to_dict(),
        "books": [book.to_dict() for book in plan.books],
        "kdf": key.kdf_record(),
        "keyFile": KEY_NAME if key.source == "generated-keyfile" else None,
        "passphraseSource": key.source,
        "files": entries,
        "excludedByReason": inventory.excluded_counts(plan),
    }
    manifest["manifestHash"] = manifest_hash(manifest)
    return manifest


def manifest_hash(manifest: Dict[str, Any]) -> str:
    stable = {
        key: value
        for key, value in manifest.items()
        if key not in {"createdAt", "manifestHash"}
    }
    return sha256_text(canonical_json(stable))


def completeness_issues(manifest: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Retain recoverable bytes while distinguishing unproven inventory coverage."""
    issues = []
    for field in ("hardProblems", "unresolved"):
        if not isinstance(manifest.get(field), list):
            issues.append({"code": "backup_coverage_unknown", "detail": field})
        else:
            issues.extend(manifest[field])
    for entry in manifest.get("files", []):
        if entry.get("error"):
            issues.append({"code": "backup_entry_error", "path": entry["archivePath"],
                           "detail": entry["error"]})
    return issues


def write_manifest(backup_dir: Path, manifest: Dict[str, Any]) -> str:
    digest = manifest_hash(manifest)
    if manifest.get("manifestHash") != digest:
        manifest = dict(manifest)
        manifest["manifestHash"] = digest
    atomic_write_json(backup_dir / MANIFEST_NAME, manifest)
    atomic_write_bytes(backup_dir / MANIFEST_HASH_NAME, (digest + "\n").encode("ascii"), mode=0o644)
    return digest


def load_manifest(backup_dir: os.PathLike[str] | str) -> Dict[str, Any]:
    path = Path(backup_dir) / MANIFEST_NAME
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BackupError(f"cannot read backup manifest: {exc}") from exc
    if not isinstance(data, dict) or data.get("kind") != "backup":
        raise BackupError("not a ChapterWhale backup manifest")
    return data


def verify_manifest(backup_dir: Path, manifest: Dict[str, Any]) -> None:
    digest = manifest_hash(manifest)
    if manifest.get("manifestHash") != digest:
        raise BackupError("backup manifest hash does not match its content")
    recorded = backup_dir / MANIFEST_HASH_NAME
    if recorded.is_file():
        expected = recorded.read_text(encoding="ascii").strip()
        if expected != digest:
            raise BackupError("backup manifest hash file does not match")


def _migration_id(plan: inventory.Plan) -> str:
    return stable_token(
        "migrate", plan.workspace_id, plan.fingerprint.shape_id, plan.source_signature, length=24
    )


def run_backup(
    workspace: os.PathLike[str] | str,
    destination: os.PathLike[str] | str,
    *,
    passphrase_file: Optional[os.PathLike[str] | str] = None,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    workspace_path = ensure_absolute(workspace, label="--workspace")
    destination_path = ensure_absolute(destination, label="--destination")
    plan = inventory.build_plan(workspace_path)
    _assert_destination(workspace_path, destination_path, plan.books)
    _destination_state(destination_path)
    _check_free_space(destination_path, _required_bytes(plan))
    destination_path.parent.mkdir(parents=True, exist_ok=True)

    staging = _staging_path(destination_path)
    staging.mkdir(parents=True, exist_ok=False)
    try:
        key = load_or_create_key(staging, passphrase_file=passphrase_file)
        migration_id = _migration_id(plan)
        problems: List[Dict[str, Any]] = list(plan.hard_problems)
        unresolved: List[Dict[str, Any]] = list(plan.unresolved)

        for entry in plan.entries():
            if entry.type == "symlink":
                continue
            if entry.excluded_reason:
                continue
            try:
                if entry.type == "sqlite":
                    summary = _copy_sqlite(entry, staging)
                    entry.sqlite = summary
                    if summary and summary.get("ok") is False:
                        problems.append(
                            {
                                "code": "sqlite_backup_failed",
                                "path": str(entry.source_path),
                                "detail": str(summary.get("error") or ""),
                            }
                        )
                        unresolved.append(
                            {
                                "code": "sqlite_backup_failed",
                                "path": str(entry.source_path),
                                "detail": str(summary.get("error") or ""),
                            }
                        )
                elif entry.type in {"sqlite-wal", "sqlite-shm", "sqlite-journal"}:
                    _copy_sidecar(entry, staging)
                else:
                    _copy_regular(entry, staging, key)
            except (OSError, BackupError) as exc:
                unresolved.append(
                    {"code": "backup_copy_failed", "path": str(entry.source_path), "detail": str(exc)}
                )
                problems.append(
                    {"code": "backup_copy_failed", "path": str(entry.source_path), "detail": str(exc)}
                )
                entry.error = str(exc)

        manifest = build_manifest(plan, key=key, migration_id=migration_id,
                                  unresolved=unresolved, hard_problems=problems)
        digest = write_manifest(staging, manifest)
        verify_manifest(staging, manifest)
        if (problems or unresolved) and (destination_path / MANIFEST_NAME).is_file():
            # Never replace a verified snapshot with a partial one: a refresh
            # that loses a directory must fail loudly and leave the last good
            # backup intact.
            raise BackupError("backup incomplete; the previous verified snapshot was preserved")
        _publish_snapshot(staging, destination_path)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise

    result = empty_result(
        fingerprint=str(plan.fingerprint), migration_id=migration_id, manifest_hash=digest
    )
    if problems:
        result["state"] = "failed"
    elif unresolved:
        result["state"] = "backup-partial"
    else:
        result["state"] = "backup-complete"
    result["bookResults"] = [plan.book_result(book) for book in plan.books]
    result["unresolved"] = unresolved
    result["excludedByReason"] = inventory.excluded_counts(plan)
    result["backup"] = {
        "destination": str(destination_path),
        "manifestPath": str(destination_path / MANIFEST_NAME),
        "files": sum(1 for item in plan.files if item.stored_path),
        "bytes": sum(item.stored_length or 0 for item in plan.files),
        "encryptedFiles": sum(1 for item in plan.files if item.encrypted and item.stored_path),
        "passphraseSource": key.source,
        "keyFile": (
            str(destination_path / KEY_NAME)
            if key.source == "generated-keyfile"
            else (str(key.key_file) if key.key_file else None)
        ),
    }
    return normalize_result(result), manifest
