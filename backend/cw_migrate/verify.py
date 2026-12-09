"""Verify a backup or a shadow generation without writing to either side."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from cw_core.errors import CwError
from cw_core.paths import is_within, real

from . import (
    MigrationError,
    atomic_write_json,
    empty_result,
    ensure_absolute,
    normalize_result,
    sha256_bytes,
    sha256_file,
    utc_stamp,
)
from . import backup, inventory, legacy, shadow
from .cutover import (
    SHADOW_MANIFEST,
    VERIFY_MARKER,
    Generation,
    generation_layout,
    resolve_generation,
)

GENERATION = "G1"


class VerifyError(MigrationError):
    code = "verify_failed"


def _safe_relpath(base: Path, rel: str) -> Optional[Path]:
    try:
        normalized = legacy.safe_relpath(rel)
    except legacy.LegacyReadError:
        return None
    target = base / normalized
    if not is_within(target, base):
        return None
    return target


def _failure(code: str, path: Any, detail: str = "") -> Dict[str, Any]:
    return {"code": code, "path": str(path), "detail": detail}


def _compare_sqlite(source_path: Path, backup_path: Path) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    failures: List[Dict[str, Any]] = []
    detail: Dict[str, Any] = {}
    if not source_path.is_file():
        return [_failure("source_missing", source_path)], detail
    try:
        source = legacy.connect_ro(source_path)
    except legacy.LegacyReadError as exc:
        return [_failure("source_unreadable", source_path, exc.message)], detail
    try:
        detail["source"] = {
            "tables": legacy.table_counts(source),
            **legacy.integrity(source),
        }
    except Exception as exc:
        failures.append(_failure("source_unreadable", source_path, str(exc)))
        source.close()
        return failures, detail
    try:
        target = legacy.connect_ro(backup_path)
    except legacy.LegacyReadError as exc:
        source.close()
        return [_failure("backup_database_unreadable", backup_path, exc.message)], detail
    try:
        detail["backup"] = {
            "tables": legacy.table_counts(target),
            **legacy.integrity(target),
        }
    except Exception as exc:
        failures.append(_failure("backup_database_unreadable", backup_path, str(exc)))
        target.close()
        source.close()
        return failures, detail
    finally:
        try:
            target.close()
        except Exception:
            pass
    source.close()
    if detail.get("backup", {}).get("integrity") != "ok":
        failures.append(_failure("backup_integrity", backup_path, str(detail["backup"].get("integrity"))))
    if detail.get("backup", {}).get("foreignKeyViolations") not in (0, None):
        failures.append(
            _failure(
                "backup_foreign_key_violation",
                backup_path,
                str(detail["backup"].get("foreignKeyViolations")),
            )
        )
    if detail.get("source", {}).get("tables") != detail.get("backup", {}).get("tables"):
        failures.append(
            _failure(
                "sqlite_table_counts_differ",
                backup_path,
                f"source={detail.get('source', {}).get('tables')} backup={detail.get('backup', {}).get('tables')}",
            )
        )
    return failures, detail


def _verify_backup(
    workspace: Path,
    backup_dir: Path,
    *,
    passphrase_file: Optional[os.PathLike[str] | str] = None,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Any]]:
    failures: List[Dict[str, Any]] = []
    book_rows: List[Dict[str, Any]] = []
    detail: Dict[str, Any] = {"kind": "backup", "path": str(backup_dir)}
    manifest = backup.load_manifest(backup_dir)
    try:
        backup.verify_manifest(backup_dir, manifest)
    except backup.BackupError as exc:
        failures.append(_failure("manifest_invalid", backup_dir / backup.MANIFEST_NAME, str(exc)))
        return failures, book_rows, detail
    failures.extend(backup.completeness_issues(manifest))
    detail["manifestHash"] = manifest.get("manifestHash")
    detail["fromFingerprint"] = manifest.get("fromFingerprint")
    detail["migrationId"] = manifest.get("migrationId")

    key = None
    if any(entry.get("encrypted") for entry in manifest.get("files") or []):
        try:
            key = backup.key_from_manifest(manifest, backup_dir, passphrase_file=passphrase_file)
        except backup.BackupError as exc:
            failures.append(_failure("backup_key_unavailable", backup_dir, str(exc)))
            return failures, book_rows, detail

    current = inventory.build_plan(workspace)
    if manifest.get("sourceSignature") and manifest["sourceSignature"] != current.source_signature:
        failures.append(
            _failure(
                "source_changed_since_backup",
                workspace,
                f"backup={manifest['sourceSignature']} current={current.source_signature}",
            )
        )
    manifest_paths = {
        entry.get("archivePath")
        for entry in manifest.get("files") or []
        if entry.get("archivePath") and not entry.get("excludedReason")
    }
    current_paths = {
        entry.archive_path
        for entry in current.files
        if not entry.excluded_reason
    }
    for missing in sorted(current_paths - manifest_paths):
        failures.append(_failure("source_file_not_backed_up", missing))
    for extra in sorted(manifest_paths - current_paths):
        failures.append(_failure("backed_up_file_no_longer_in_source", extra))

    sqlite_detail: Dict[str, Any] = {}
    for entry in manifest.get("files") or []:
        archive_path = str(entry.get("archivePath") or "")
        if entry.get("type") == "symlink" or entry.get("excludedReason"):
            continue
        stored_path = entry.get("storedPath")
        if not stored_path:
            failures.append(_failure("manifest_entry_without_stored_path", archive_path))
            continue
        stored = _safe_relpath(backup_dir, str(stored_path))
        if stored is None or not stored.is_file():
            failures.append(_failure("backup_file_missing", archive_path, str(stored_path)))
            continue
        actual_stored_sha = sha256_file(stored)
        if entry.get("storedSha256") and actual_stored_sha != entry["storedSha256"]:
            failures.append(_failure("backup_file_corrupt", archive_path, "stored sha256 differs"))
            continue
        source_path = Path(str(entry.get("sourcePath") or ""))
        if entry.get("type") == "sqlite":
            found, sqlite_summary = _compare_sqlite(source_path, stored)
            failures.extend(found)
            sqlite_detail[archive_path] = sqlite_summary
            continue
        if entry.get("type") in {"sqlite-wal", "sqlite-shm", "sqlite-journal"}:
            if source_path.is_file():
                source_bytes = source_path.read_bytes()
            else:
                failures.append(_failure("source_missing", source_path))
                continue
            if sha256_bytes(source_bytes) != entry.get("sourceSha256"):
                failures.append(_failure("source_changed", source_path, "sidecar bytes changed"))
            if stored.read_bytes() != source_bytes:
                failures.append(_failure("backup_file_differs", archive_path, "sidecar bytes differ"))
            continue
        if not source_path.is_file():
            failures.append(_failure("source_missing", source_path))
            continue
        source_bytes = source_path.read_bytes()
        source_sha = sha256_bytes(source_bytes)
        if source_sha != entry.get("sourceSha256"):
            failures.append(_failure("source_changed", source_path, "source bytes changed since backup"))
        if entry.get("encrypted"):
            try:
                restored = backup.decrypt_bytes(stored.read_bytes(), key.enc_key, key.mac_key)
            except backup.BackupError as exc:
                failures.append(_failure("backup_decrypt_failed", archive_path, str(exc)))
                continue
        else:
            restored = stored.read_bytes()
        if sha256_bytes(restored) != entry.get("sha256"):
            failures.append(_failure("backup_content_mismatch", archive_path, "plaintext sha256 differs"))
        if restored != source_bytes:
            failures.append(_failure("source_and_backup_bytes_differ", archive_path))

    for book in current.books:
        row = {
            "bookId": book.book_id,
            "legacyProjectId": book.legacy_project_id,
            "path": str(book.path),
            "status": "verified",
        }
        book_rows.append(row)
    detail["sqlite"] = sqlite_detail
    detail["filesVerified"] = sum(
        1
        for entry in manifest.get("files") or []
        if not entry.get("excludedReason") and entry.get("type") != "symlink"
    )
    return failures, book_rows, detail


def _shadow_generation(destination: Path) -> Optional[Generation]:
    """Resolve the shadow generation the pointer names (fallback: G1)."""

    current = shadow.read_current(destination)
    generation_id = str((current or {}).get("generation") or GENERATION)
    try:
        return resolve_generation(destination, generation_id)
    except CwError:
        return None


def _shadow_generation_root(destination: Path) -> Optional[Path]:
    generation = _shadow_generation(destination)
    if generation is None:
        return None
    if not (generation.root / "workspace.sqlite3").is_file():
        return None
    return generation.root


def _verify_shadow(workspace: Path, destination: Path) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Any]]:
    failures: List[Dict[str, Any]] = []
    book_rows: List[Dict[str, Any]] = []
    _generations, pointer_path = generation_layout(destination)
    current = shadow.read_current(destination)
    generation_id = str((current or {}).get("generation") or GENERATION)
    try:
        generation = resolve_generation(destination, generation_id)
    except CwError:
        failures.append(_failure("generation_pointer_missing", pointer_path))
        detail = {"kind": "shadow", "path": str(generation_layout(destination)[0] / generation_id)}
        return failures, book_rows, detail
    gen_root = generation.root
    workspace_db = gen_root / "workspace.sqlite3"
    detail: Dict[str, Any] = {
        "kind": "shadow",
        "path": str(gen_root),
        "generation": generation.generation_id,
    }
    if not current or current.get("generation") != generation.generation_id:
        failures.append(_failure("generation_pointer_missing", pointer_path))
    elif current.get("books"):
        detail["pointerBooks"] = len(current["books"])
    if not workspace_db.is_file():
        failures.append(_failure("shadow_workspace_database_missing", workspace_db))
        return failures, book_rows, detail
    manifest_path = gen_root / SHADOW_MANIFEST
    if not manifest_path.is_file():
        failures.append(_failure("shadow_manifest_missing", manifest_path))
    try:
        wdb = legacy.connect_ro(workspace_db)
    except legacy.LegacyReadError as exc:
        failures.append(_failure("shadow_workspace_database_unreadable", workspace_db, exc.message))
        return failures, book_rows, detail
    plan = inventory.build_plan(workspace)
    try:
        for key, _, path, payload, _ in shadow._receipt_sources(plan):
            if not isinstance(payload, dict):
                failures.append(_failure("invalid_publication_receipt", path, key))
                continue
            row = wdb.execute("SELECT payload_json, source_digest FROM publication_receipts WHERE receipt_key=?",
                              (key,)).fetchone()
            expected = shadow.canonical_json(payload)
            if row is None or row[0] != expected or row[1] != shadow.sha256_text(expected):
                failures.append(_failure("receipt_not_migrated", path, key))
        books = [dict(row) for row in wdb.execute("SELECT book_id, legacy_project_id, root, source FROM books ORDER BY book_id")]
        integrity = legacy.integrity(wdb)
        if integrity.get("integrity") != "ok":
            failures.append(_failure("shadow_integrity", workspace_db, str(integrity.get("integrity"))))
        runnable = int(wdb.execute("SELECT COUNT(*) FROM jobs WHERE runnable=1").fetchone()[0])
        if runnable:
            failures.append(_failure("imported_job_runnable", workspace_db, str(runnable)))
        detail["jobsRunnable"] = runnable
        detail["jobs"] = int(wdb.execute("SELECT COUNT(*) FROM jobs").fetchone()[0])
        detail["accounts"] = int(wdb.execute("SELECT COUNT(*) FROM accounts").fetchone()[0])
        detail["costs"] = int(wdb.execute("SELECT COUNT(*) FROM costs").fetchone()[0])
        detail["receipts"] = int(wdb.execute("SELECT COUNT(*) FROM publication_receipts").fetchone()[0])
        source_signature = wdb.execute("SELECT value FROM migration_meta WHERE key='source_signature'").fetchone()
        if source_signature:
            detail["sourceSignature"] = source_signature[0]
    finally:
        wdb.close()

    if manifest_path.is_file():
        manifest_doc = legacy.try_read_json(manifest_path) or {}
        manifest_generation = str(manifest_doc.get("generation") or "")
        manifest_signature = str(manifest_doc.get("sourceSignature") or "")
        detail["manifestSourceSignature"] = manifest_signature
        if manifest_generation and manifest_generation != generation.generation_id:
            failures.append(
                _failure(
                    "shadow_manifest_generation_mismatch",
                    manifest_path,
                    f"manifest={manifest_generation} pointer={generation.generation_id}",
                )
            )
        if (
            manifest_signature
            and detail.get("sourceSignature")
            and manifest_signature != detail["sourceSignature"]
        ):
            failures.append(
                _failure(
                    "shadow_manifest_signature_mismatch",
                    manifest_path,
                    f"manifest={manifest_signature} database={detail['sourceSignature']}",
                )
            )
    if detail.get("sourceSignature") and detail["sourceSignature"] != plan.source_signature:
        failures.append(
            _failure(
                "source_changed_since_shadow",
                workspace,
                f"shadow={detail['sourceSignature']} current={plan.source_signature}",
            )
        )
    source_books = {book.book_id: book for book in plan.books}
    for row in books:
        book_id = str(row["book_id"])
        book_row = {
            "bookId": book_id,
            "legacyProjectId": row.get("legacy_project_id"),
            "path": str(row.get("root") or ""),
            "status": "verified",
            "chapters": 0,
            "resources": 0,
            "facts": 0,
        }
        book_db_path = gen_root / "books" / book_id / "book.sqlite3"
        if not book_db_path.is_file():
            failures.append(_failure("book_database_missing", book_db_path, book_id))
            book_row["status"] = "failed"
            book_rows.append(book_row)
            continue
        try:
            bdb = legacy.connect_ro(book_db_path)
        except legacy.LegacyReadError as exc:
            failures.append(_failure("book_database_unreadable", book_db_path, exc.message))
            book_row["status"] = "failed"
            book_rows.append(book_row)
            continue
        try:
            book_integrity = legacy.integrity(bdb)
            if book_integrity.get("integrity") != "ok":
                failures.append(
                    _failure("book_integrity", book_db_path, str(book_integrity.get("integrity")))
                )
                book_row["status"] = "failed"
            chapters = [dict(item) for item in bdb.execute("SELECT * FROM chapters ORDER BY chapter_number, rel_path")]
            resources = [dict(item) for item in bdb.execute("SELECT * FROM resources ORDER BY rel_path")]
            facts = [dict(item) for item in bdb.execute("SELECT * FROM facts ORDER BY kind, natural_key")]
            book_row["chapters"] = len(chapters)
            book_row["resources"] = len(resources)
            book_row["facts"] = len(facts)
            for chapter in chapters:
                source_path = Path(str(chapter["source_path"]))
                if not source_path.is_file():
                    failures.append(_failure("chapter_source_missing", source_path, chapter["rel_path"]))
                    book_row["status"] = "failed"
                    continue
                source_sha = sha256_file(source_path)
                if source_sha != chapter["sha256"]:
                    failures.append(_failure("chapter_sha_mismatch", source_path, chapter["rel_path"]))
                    book_row["status"] = "failed"
                object_path = _safe_relpath(gen_root, str(chapter["object_path"]))
                if object_path is None or not object_path.is_file():
                    failures.append(_failure("chapter_object_missing", chapter["object_path"], chapter["rel_path"]))
                    book_row["status"] = "failed"
                    continue
                if sha256_file(object_path) != chapter["sha256"]:
                    failures.append(_failure("chapter_object_sha_mismatch", chapter["object_path"], chapter["rel_path"]))
                    book_row["status"] = "failed"
                shape = legacy.text_shape(object_path.read_bytes())
                if int(chapter.get("bom") or 0) != int(shape["bom"]) or int(chapter.get("crlf") or 0) != int(shape["crlf"]):
                    failures.append(_failure("chapter_encoding_flags_mismatch", source_path, chapter["rel_path"]))
                    book_row["status"] = "failed"
            for resource in resources:
                object_path = _safe_relpath(gen_root, str(resource["object_path"]))
                if object_path is None or not object_path.is_file():
                    failures.append(_failure("resource_object_missing", resource["object_path"], resource["rel_path"]))
                    book_row["status"] = "failed"
                    continue
                if sha256_file(object_path) != resource["sha256"]:
                    failures.append(_failure("resource_object_sha_mismatch", resource["object_path"], resource["rel_path"]))
                    book_row["status"] = "failed"
                source_path = Path(str(resource["source_path"]))
                if source_path.is_file():
                    if sha256_file(source_path) != resource["sha256"]:
                        failures.append(_failure("resource_source_changed", source_path, resource["rel_path"]))
                        book_row["status"] = "failed"
                else:
                    failures.append(_failure("resource_source_missing", source_path, resource["rel_path"]))
                    book_row["status"] = "failed"
            for fact in facts:
                source_path = Path(str(fact["source_path"]))
                if not source_path.is_file():
                    failures.append(_failure("fact_source_missing", source_path, fact["natural_key"]))
                    book_row["status"] = "failed"
            rows = bdb.execute("SELECT source_path, object_path, sha256 FROM legacy_databases").fetchall()
            for legacy_db in rows:
                # ``object_path`` is relative to this book's directory, because
                # every book owns its own legacy snapshot.
                object_path = _safe_relpath(book_db_path.parent, str(legacy_db[1]))
                if object_path is None or not object_path.is_file():
                    failures.append(_failure("legacy_database_snapshot_missing", str(legacy_db[1])))
                    book_row["status"] = "failed"
                elif sha256_file(object_path) != legacy_db[2]:
                    failures.append(_failure("legacy_database_snapshot_sha_mismatch", str(legacy_db[1])))
                    book_row["status"] = "failed"
        finally:
            bdb.close()
        book_rows.append(book_row)
    for book_id in sorted(set(source_books) - {str(row["book_id"]) for row in books}):
        failures.append(_failure("book_not_migrated", source_books[book_id].path, book_id))
    accounts_rows = []
    try:
        wdb = legacy.connect_ro(workspace_db)
        accounts_rows = [dict(row) for row in wdb.execute("SELECT account_id, cipher_sha256, object_path FROM accounts ORDER BY account_id")]
    finally:
        try:
            wdb.close()
        except Exception:
            pass
    for account in accounts_rows:
        object_path = _safe_relpath(gen_root, str(account["object_path"]))
        if object_path is None or not object_path.is_file():
            failures.append(_failure("account_object_missing", str(account["object_path"]), str(account["account_id"])))
        elif sha256_file(object_path) != account["cipher_sha256"]:
            failures.append(_failure("account_cipher_sha_mismatch", str(account["object_path"]), str(account["account_id"])))
    detail["chapters"] = sum(row.get("chapters", 0) for row in book_rows)
    detail["resources"] = sum(row.get("resources", 0) for row in book_rows)
    detail["facts"] = sum(row.get("facts", 0) for row in book_rows)
    detail["books"] = len(book_rows)
    return failures, book_rows, detail


def _write_shadow_marker(
    gen_root: Path,
    detail: Dict[str, Any],
    source_signature: str,
) -> Dict[str, Any]:
    """Write ``verify.json`` bound to the exact bytes that were verified."""

    marker = {
        "schema": 1,
        "state": "shadow-verified",
        "generation": detail.get("generation"),
        "sourceSignature": str(source_signature),
        "shadowManifestSha256": sha256_file(gen_root / SHADOW_MANIFEST),
        "workspaceDbSha256": sha256_file(gen_root / "workspace.sqlite3"),
        "verifiedUtc": utc_stamp(),
        "books": int(detail.get("books") or 0),
        "chapters": int(detail.get("chapters") or 0),
        "resources": int(detail.get("resources") or 0),
        "facts": int(detail.get("facts") or 0),
        "allowEmpty": int(detail.get("books") or 0) == 0,
    }
    atomic_write_json(gen_root / VERIFY_MARKER, marker)
    return marker


def run_verify(
    workspace: os.PathLike[str] | str,
    destination: os.PathLike[str] | str,
    *,
    backup_dir: Optional[os.PathLike[str] | str] = None,
    passphrase_file: Optional[os.PathLike[str] | str] = None,
) -> Dict[str, Any]:
    workspace_path = ensure_absolute(workspace, label="--workspace")
    destination_path = ensure_absolute(destination, label="--destination")
    failures: List[Dict[str, Any]] = []
    book_rows: List[Dict[str, Any]] = []
    details: Dict[str, Any] = {}
    fingerprint = ""
    migration_id = ""
    manifest_hash = ""

    targets: List[Tuple[str, Path]] = []
    if (destination_path / backup.MANIFEST_NAME).is_file():
        targets.append(("backup", destination_path))
    if _shadow_generation_root(destination_path) is not None:
        targets.append(("shadow", destination_path))
    if backup_dir is not None:
        backup_path = ensure_absolute(backup_dir, label="--backup")
        if (backup_path / backup.MANIFEST_NAME).is_file() and ("backup", backup_path) not in targets:
            targets.append(("backup", backup_path))
    if not targets:
        raise VerifyError("destination is neither a backup nor a shadow generation")

    for kind, path in targets:
        if kind == "backup":
            found, rows, detail = _verify_backup(workspace_path, path, passphrase_file=passphrase_file)
            manifest = backup.load_manifest(path)
            fingerprint = str(manifest.get("fromFingerprint") or "")
            migration_id = str(manifest.get("migrationId") or "")
            manifest_hash = str(manifest.get("manifestHash") or "")
        else:
            found, rows, detail = _verify_shadow(workspace_path, path)
            plan = inventory.build_plan(workspace_path)
            fingerprint = str(plan.fingerprint)
            migration_id = stable_migration_id(plan)
            manifest_path = gen_root_manifest(path)
            manifest_hash = sha256_bytes(
                (manifest_path.read_bytes() if manifest_path.is_file() else b"")
            )
            if not found and manifest_path.is_file():
                marker = _write_shadow_marker(
                    Path(detail["path"]), detail, plan.source_signature
                )
                detail["verifyMarker"] = str(Path(detail["path"]) / VERIFY_MARKER)
                detail["verifiedUtc"] = marker["verifiedUtc"]
        failures.extend(found)
        details[kind] = detail
        if not book_rows:
            book_rows = rows
        else:
            merged = {row["bookId"]: row for row in book_rows}
            for row in rows:
                merged.setdefault(row["bookId"], row)
            book_rows = list(merged.values())

    plan = inventory.build_plan(workspace_path)
    result = empty_result(fingerprint=fingerprint, migration_id=migration_id, manifest_hash=manifest_hash)
    result["state"] = "verified" if not failures else "verify-failed"
    result["bookResults"] = [
        {
            **plan.book_result(book),
            **next((row for row in book_rows if row["bookId"] == book.book_id), {}),
            "status": next(
                (row.get("status", "verified") for row in book_rows if row["bookId"] == book.book_id),
                "verified",
            ),
        }
        for book in plan.books
    ]
    result["unresolved"] = list(plan.unresolved) + failures
    result["excludedByReason"] = inventory.excluded_counts(plan)
    result["verification"] = details
    return normalize_result(result)


def stable_migration_id(plan: inventory.Plan) -> str:
    from cw_adapters.workspace.locator import stable_token

    return stable_token(
        "migrate", plan.workspace_id, plan.fingerprint.shape_id, plan.source_signature, length=24
    )


def gen_root_manifest(destination: Path) -> Path:
    generation = _shadow_generation(destination)
    if generation is not None:
        return generation.root / SHADOW_MANIFEST
    generations, _marker = generation_layout(destination)
    return generations / GENERATION / SHADOW_MANIFEST
