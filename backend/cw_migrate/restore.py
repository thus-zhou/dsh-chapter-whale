"""Standalone restore drill.

A restore reads only ``backup-manifest.json`` and the archived bytes; it never
consults the shadow generation database or any new-DB mapping.  That is the
property the drill exists to prove: the backup alone is sufficient to rebuild
the author's files.
"""

from __future__ import annotations

import os
import stat
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from cw_core.paths import is_within, real

from . import (
    DestinationInvalid,
    MigrationError,
    atomic_write_bytes,
    atomic_write_json,
    empty_result,
    ensure_absolute,
    normalize_result,
    sha256_bytes,
    sha256_file,
    utc_stamp,
)
from . import backup, legacy


class RestoreError(MigrationError):
    code = "restore_failed"


def _check_destination(destination: Path, source_workspace: Path, backup_dir: Path) -> None:
    dest_real = real(destination)
    if destination.exists():
        if not destination.is_dir():
            raise DestinationInvalid("restore destination exists and is not a directory")
        if any(destination.iterdir()):
            raise DestinationInvalid("restore destination must be empty")
    if str(source_workspace) not in ("", "."):
        source_real = real(source_workspace)
        if dest_real == source_real or is_within(dest_real, source_real) or is_within(source_real, dest_real):
            raise DestinationInvalid("restore destination overlaps the source workspace")
    backup_real = real(backup_dir)
    if dest_real == backup_real or is_within(dest_real, backup_real) or is_within(backup_real, dest_real):
        raise DestinationInvalid("restore destination overlaps the backup directory")


def _restore_path(destination: Path, rel: str) -> Path:
    normalized = legacy.safe_relpath(rel)
    target = destination / normalized
    if not is_within(target, destination):
        raise RestoreError(f"restore path escapes destination: {rel!r}")
    return target


def _expected_dir(mode: int) -> int:
    return 0o700 if mode & 0o700 else 0o755


def run_restore(
    backup_dir: os.PathLike[str] | str,
    destination: os.PathLike[str] | str,
    *,
    passphrase_file: Optional[os.PathLike[str] | str] = None,
    workspace: Optional[os.PathLike[str] | str] = None,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    backup_path = ensure_absolute(backup_dir, label="--backup")
    destination_path = ensure_absolute(destination, label="--destination")
    manifest = backup.load_manifest(backup_path)
    backup.verify_manifest(backup_path, manifest)
    source_workspace = Path(str(manifest.get("workspace") or ""))
    if workspace is not None:
        # The drill only proves recovery for the workspace the backup was
        # taken from; a mismatched --workspace must fail loudly.
        expected = real(Path(os.path.expanduser(str(workspace))))
        recorded = real(source_workspace) if str(source_workspace) else None
        if recorded is None:
            raise RestoreError("backup manifest does not record a workspace")
        if expected != recorded:
            raise RestoreError(
                "restore --workspace does not match the backup",
                details={"manifest": str(recorded), "requested": str(expected)},
            )
    _check_destination(destination_path, source_workspace, backup_path)

    key = None
    if any(entry.get("encrypted") for entry in manifest.get("files") or []):
        key = backup.key_from_manifest(manifest, backup_path, passphrase_file=passphrase_file)

    destination_path.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(destination_path, 0o700)
    except OSError:
        pass

    differences: List[Dict[str, Any]] = []
    restored_files = 0
    restored_bytes = 0
    skipped_symlinks: List[str] = []
    db_checks: List[Dict[str, Any]] = []

    for entry in manifest.get("files") or []:
        archive_path = str(entry.get("archivePath") or "")
        if entry.get("type") == "symlink":
            skipped_symlinks.append(archive_path)
            continue
        if entry.get("excludedReason"):
            continue
        stored_rel = entry.get("storedPath")
        if not stored_rel:
            differences.append({"archivePath": archive_path, "kind": "missing_stored_path"})
            continue
        stored = backup_path / legacy.safe_relpath(str(stored_rel))
        if not stored.is_file():
            differences.append({"archivePath": archive_path, "kind": "backup_file_missing", "stored": str(stored)})
            continue
        restore_rel = str(entry.get("restorePath") or archive_path)
        if entry.get("type") in {"sqlite-wal", "sqlite-shm", "sqlite-journal"}:
            target = _restore_path(destination_path, f"sidecars/{restore_rel}")
        else:
            target = _restore_path(destination_path, restore_rel)
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(target.parent, 0o700)
        except OSError:
            pass
        payload = stored.read_bytes()
        if entry.get("encrypted"):
            if key is None:
                raise RestoreError("encrypted entry without a restore key")
            try:
                payload = backup.decrypt_bytes(payload, key.enc_key, key.mac_key)
            except backup.BackupError as exc:
                differences.append(
                    {"archivePath": archive_path, "kind": "decrypt_failed", "detail": str(exc)}
                )
                continue
        expected_sha = entry.get("sha256")
        if expected_sha and sha256_bytes(payload) != expected_sha:
            differences.append(
                {
                    "archivePath": archive_path,
                    "kind": "backup_plaintext_sha_mismatch",
                    "expected": expected_sha,
                    "actual": sha256_bytes(payload),
                }
            )
            continue
        mode = int(entry.get("mode") or 0o644) & 0o777
        if entry.get("encrypted"):
            mode = 0o600
        atomic_write_bytes(target, payload, mode=mode or 0o600)
        restored_files += 1
        restored_bytes += len(payload)

        if entry.get("type") == "sqlite":
            check = _check_database(target, entry)
            db_checks.append({"archivePath": archive_path, **check})
            if check.get("status") != "ok":
                differences.append(
                    {"archivePath": archive_path, "kind": "sqlite_semantic_mismatch", "detail": check}
                )

    # Compare every restored file with the manifest, byte for byte.
    for entry in manifest.get("files") or []:
        if entry.get("type") == "symlink" or entry.get("excludedReason"):
            continue
        restore_rel = str(entry.get("restorePath") or entry.get("archivePath"))
        if entry.get("type") in {"sqlite-wal", "sqlite-shm", "sqlite-journal"}:
            restore_rel = f"sidecars/{restore_rel}"
        target = _restore_path(destination_path, restore_rel)
        if not target.is_file():
            differences.append({"archivePath": entry.get("archivePath"), "kind": "restored_file_missing"})
            continue
        actual = sha256_file(target)
        expected = entry.get("sha256")
        if expected and actual != expected:
            differences.append(
                {
                    "archivePath": entry.get("archivePath"),
                    "kind": "restored_file_differs",
                    "expected": expected,
                    "actual": actual,
                }
            )

    workspace_target = destination_path / "workspace"
    if workspace_target.is_dir():
        try:
            os.chmod(workspace_target, 0o700)
        except OSError:
            pass
    restore_map = {
        "schema": 1,
        "workspace": {"source": str(source_workspace), "restored": str(workspace_target)},
        "books": [
            {
                "bookId": book.get("bookId"),
                "legacyProjectId": book.get("legacyProjectId"),
                "source": book.get("path"),
                "restored": str(destination_path / "books" / str(book.get("bookId"))),
                "external": book.get("external"),
            }
            for book in manifest.get("books") or []
        ],
        "sidecars": str(destination_path / "sidecars"),
        "restoredAt": utc_stamp(),
    }
    atomic_write_json(destination_path / "restore-map.json", restore_map)

    total_entries = sum(
        1
        for entry in manifest.get("files") or []
        if entry.get("type") != "symlink" and not entry.get("excludedReason")
    )
    result = empty_result(
        fingerprint=str(manifest.get("fromFingerprint") or ""),
        migration_id=str(manifest.get("migrationId") or ""),
        manifest_hash=str(manifest.get("manifestHash") or ""),
    )
    issues = backup.completeness_issues(manifest)
    result["state"] = "restore-failed" if differences or issues else "restore-verified"
    result["bookResults"] = [
        {
            "bookId": book.get("bookId"),
            "legacyProjectId": book.get("legacyProjectId"),
            "path": book.get("path"),
            "source": book.get("source"),
            "external": book.get("external"),
            "title": book.get("title"),
            "status": "differences" if differences or issues else "restored",
        }
        for book in manifest.get("books") or []
    ]
    result["unresolved"] = issues + [
        {"code": "restore_difference", "path": item.get("archivePath"), "detail": item.get("kind")}
        for item in differences
    ]
    result["excludedByReason"] = manifest.get("excludedByReason") or {}
    result["restore"] = {
        "backup": str(backup_path),
        "destination": str(destination_path),
        "filesExpected": total_entries,
        "filesRestored": restored_files,
        "bytesRestored": restored_bytes,
        "perFileDifferences": differences,
        "sqliteChecks": db_checks,
        "skippedSymlinks": skipped_symlinks,
        "restoreMap": str(destination_path / "restore-map.json"),
    }
    return normalize_result(result), restore_map


def _check_database(target: Path, entry: Dict[str, Any]) -> Dict[str, Any]:
    recorded = entry.get("sqlite") or {}
    try:
        conn = legacy.connect_ro(target)
    except legacy.LegacyReadError as exc:
        return {"status": "error", "error": exc.message}
    try:
        integrity = legacy.integrity(conn)
        counts = legacy.table_counts(conn)
    finally:
        conn.close()
    if integrity.get("integrity") != "ok":
        return {"status": "error", "integrity": integrity}
    if recorded.get("ok") is False:
        return {"status": "ok", "integrity": integrity, "counts": counts, "note": "raw recovery copy"}
    expected_counts = recorded.get("counts")
    if expected_counts is not None and expected_counts != counts:
        return {
            "status": "mismatch",
            "integrity": integrity,
            "expected": expected_counts,
            "actual": counts,
        }
    return {"status": "ok", "integrity": integrity, "counts": counts}
