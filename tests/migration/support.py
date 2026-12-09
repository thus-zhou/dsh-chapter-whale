"""Shared helpers for the migration test package."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional, Sequence, Tuple

REPO = Path(__file__).resolve().parents[2]
BACKEND = REPO / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))


def tree_hashes(root: os.PathLike[str] | str) -> Dict[str, str]:
    base = Path(root)
    result: Dict[str, str] = {}
    for path in sorted(base.rglob("*")):
        if path.is_file() and not path.is_symlink():
            rel = path.relative_to(base).as_posix()
            result[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


@contextmanager
def fixture(tag: str) -> Iterator[Any]:
    from tests.fixtures.make_legacy import build_fixture

    previous = os.environ.get("CHAPTERWHALE_EXTERNAL_ROOTS")
    with tempfile.TemporaryDirectory() as tmp:
        built = build_fixture(tag, Path(tmp) / "fixture")
        try:
            confirm_external_roots(built)
            yield built
        finally:
            if previous is None:
                os.environ.pop("CHAPTERWHALE_EXTERNAL_ROOTS", None)
            else:
                os.environ["CHAPTERWHALE_EXTERNAL_ROOTS"] = previous
            built.close()


def confirm_external_roots(built: Any) -> None:
    """Register the fixture's external book root the way an author would.

    Explicit environment confirmation is a local process decision; a file
    inside the workspace is untrusted input and is deliberately ignored by the
    locator.
    """

    external = getattr(built, "external_book", None)
    if external is None:
        return
    os.environ["CHAPTERWHALE_EXTERNAL_ROOTS"] = str(Path(external.path).parent)


def run_cli(args: Sequence[str], *, env: Optional[Dict[str, str]] = None) -> subprocess.CompletedProcess:
    environment = dict(os.environ)
    environment["PYTHONPATH"] = str(BACKEND)
    # Chinese Windows defaults to GBK; the CLI prints UTF-8 text.
    environment["PYTHONUTF8"] = "1"
    if env:
        environment.update(env)
    return subprocess.run(
        [sys.executable, "-B", "-m", "cw_migrate", *args],
        cwd=str(REPO),
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
    )


def cli_json(process: subprocess.CompletedProcess) -> Dict[str, Any]:
    lines = [line for line in process.stdout.splitlines() if line.strip()]
    if len(lines) != 1:
        raise AssertionError(f"expected one JSON line, got {len(lines)}: {process.stdout!r} stderr={process.stderr!r}")
    return json.loads(lines[0])


def database_counts(path: os.PathLike[str] | str) -> Dict[str, int]:
    import sqlite3

    conn = sqlite3.connect(str(path))
    try:
        tables = [
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]
        return {table: int(conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]) for table in tables}
    finally:
        conn.close()


def shadow_generation(destination: os.PathLike[str] | str, generation: str = "G1") -> Path:
    return Path(destination) / ".chapterwhale" / "generations" / generation


def shadow_counts(destination: os.PathLike[str] | str) -> Dict[str, Any]:
    import sqlite3

    gen = shadow_generation(destination)
    conn = sqlite3.connect(str(gen / "workspace.sqlite3"))
    try:
        books = [row[0] for row in conn.execute("SELECT book_id FROM books ORDER BY book_id")]
        counts: Dict[str, Any] = {
            "jobs": conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0],
            "accounts": conn.execute("SELECT COUNT(*) FROM accounts").fetchone()[0],
            "costs": conn.execute("SELECT COUNT(*) FROM costs").fetchone()[0],
            "receipts": conn.execute("SELECT COUNT(*) FROM publication_receipts").fetchone()[0],
            "books": {},
        }
    finally:
        conn.close()
    for book_id in books:
        bdb = sqlite3.connect(str(gen / "books" / book_id / "book.sqlite3"))
        try:
            counts["books"][book_id] = {
                "chapters": bdb.execute("SELECT COUNT(*) FROM chapters").fetchone()[0],
                "resources": bdb.execute("SELECT COUNT(*) FROM resources").fetchone()[0],
                "facts": bdb.execute("SELECT COUNT(*) FROM facts").fetchone()[0],
                "drafts": bdb.execute("SELECT COUNT(*) FROM drafts").fetchone()[0],
                "annotations": bdb.execute("SELECT COUNT(*) FROM annotations").fetchone()[0],
            }
        finally:
            bdb.close()
    return counts


def find_entry(manifest: Dict[str, Any], suffix: str) -> Dict[str, Any]:
    matches = [entry for entry in manifest["files"] if entry["archivePath"].endswith(suffix)]
    if len(matches) != 1:
        raise AssertionError(f"expected one entry ending with {suffix}, got {len(matches)}")
    return matches[0]


def assert_contract_keys(testcase: unittest.TestCase, payload: Dict[str, Any]) -> None:
    expected = {
        "migrationId",
        "fromFingerprint",
        "manifestHash",
        "state",
        "bookResults",
        "unresolved",
        "excludedByReason",
    }
    testcase.assertTrue(expected.issubset(payload.keys()), payload.keys())
    testcase.assertIsInstance(payload["bookResults"], list)
    testcase.assertIsInstance(payload["unresolved"], list)
    testcase.assertIsInstance(payload["excludedByReason"], dict)


def assert_owner_only(case: unittest.TestCase, path: Path) -> None:
    if os.name != "nt":
        import stat
        case.assertEqual(0o600, stat.S_IMODE(path.stat().st_mode))
        return
    # Inspect the actual NTFS ACL, including inheritance and explicit ACEs.
    command = ("$acl = [System.IO.File]::GetAccessControl($env:CW_TEST_ACL_FILE); "
               "$acl.GetSecurityDescriptorSddlForm([System.Security.AccessControl.AccessControlSections]::Access)")
    result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                            capture_output=True, text=True, check=True, env={**os.environ, "CW_TEST_ACL_FILE": str(path)})
    case.assertRegex(result.stdout.strip(), r"^D:P(?:AI)?\(A;;FA;;;OW\)$")
