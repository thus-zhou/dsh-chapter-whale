"""Resolve the ChapterWhale workspace and the books registered inside it.

The locator is deliberately read-only.  It never creates a workspace, never
runs a legacy initialiser and never infers a book identity from a path hash or
from matching names/content.  A book is one registered project row or one
directory under ``books/``; equal names, equal bytes and equal paths are kept
as separate records when the registry says they are separate.

Registry rows are data, not authorization: a row outside the workspace is
reported as unresolved unless the author explicitly confirmed its containing
root (see :meth:`WorkspaceLocator.external_roots`), so a workspace received
from someone else cannot make the locator read or plan to copy host files.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence
from urllib.parse import quote

from cw_core.errors import CwError
from cw_core.paths import is_within, real

WORKSPACE_ENV = "CHAPTERWHALE_WORKSPACE"
EXTERNAL_ROOTS_ENV = "CHAPTERWHALE_EXTERNAL_ROOTS"
EXTERNAL_CONFIRMATION_FILE = Path(".chapterwhale") / "external-roots.json"

_ALPHABET = "0123456789abcdefghjkmnpqrstvwxyz"


class WorkspaceInvalid(CwError):
    code = "workspace_invalid"
    status = 422


def stable_token(prefix: str, *parts: str, length: int = 20) -> str:
    """Build an opaque, deterministic identifier with the cw_core alphabet.

    Only opaque identifiers are derived here.  The inputs always include the
    evidence that established the entity (workspace identity plus registry id
    or directory entry), never a content hash used as proof of identity.
    """
    digest = hashlib.sha256(("cw:v1:" + "|".join(parts)).encode("utf-8")).digest()
    number = int.from_bytes(digest, "big")
    chars: List[str] = []
    for _ in range(length):
        chars.append(_ALPHABET[number & 31])
        number >>= 5
    return prefix + "_" + "".join(reversed(chars))


def default_workspace_root(
    *,
    platform: Optional[str] = None,
    environ: Optional[Mapping[str, str]] = None,
    home: Optional[os.PathLike[str] | str] = None,
) -> Path:
    """Return the platform default workspace root (never created)."""
    env = os.environ if environ is None else environ
    system = (platform or os.sys.platform).lower()
    home_path = Path(home) if home is not None else Path(env.get("HOME") or Path.home())
    if system.startswith("win"):
        base = env.get("LOCALAPPDATA")
        root = Path(base) if base else home_path / "AppData" / "Local"
        return root / "ChapterWhale" / "workspace"
    if system == "darwin":
        return home_path / "Library" / "Application Support" / "ChapterWhale" / "workspace"
    return home_path / ".local" / "share" / "ChapterWhale" / "workspace"


def _absolute(value: str | os.PathLike[str], *, label: str) -> Path:
    text = os.path.expanduser(str(value))
    if not os.path.isabs(text):
        raise WorkspaceInvalid(f"{label} must be an absolute path: {text!r}")
    return Path(os.path.normpath(text))


def _read_json(path: Path) -> Dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _title_for(root: Path) -> str:
    state = _read_json(root / ".webnovel" / "state.json")
    info = state.get("project_info")
    if isinstance(info, dict) and isinstance(info.get("title"), str) and info["title"].strip():
        return info["title"].strip()
    if isinstance(state.get("title"), str) and state["title"].strip():
        return state["title"].strip()
    return root.name


@dataclass(frozen=True)
class BookRecord:
    """One stable book identity plus every path observed for it.

    ``legacy_project_id`` is the registry key (``projects.id``) when the book
    came from the manager database.  ``source`` is ``db`` for registry rows and
    ``books-dir`` for directories that exist only on disk.  A ``books-dir``
    record is provisional: it is not merged with anything else.
    """

    book_id: str
    path: Path
    legacy_project_id: Optional[str]
    source: str
    aliases: Sequence[Path] = field(default_factory=tuple)
    external: bool = False
    title: str = ""
    exists: bool = True
    identity_basis: str = "registry"
    notes: Sequence[str] = field(default_factory=tuple)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bookId": self.book_id,
            "legacyProjectId": self.legacy_project_id,
            "path": str(self.path),
            "aliases": [str(p) for p in self.aliases],
            "source": self.source,
            "external": self.external,
            "title": self.title,
            "exists": self.exists,
            "identityBasis": self.identity_basis,
            "notes": list(self.notes),
        }


class WorkspaceLocator:
    """Resolve a workspace root and enumerate its registered books."""

    def __init__(
        self,
        root: os.PathLike[str] | str,
        *,
        environ: Optional[Mapping[str, str]] = None,
        platform: Optional[str] = None,
        home: Optional[os.PathLike[str] | str] = None,
        external_roots: Optional[Sequence[os.PathLike[str] | str]] = None,
    ) -> None:
        self.root = _absolute(root, label="workspace root")
        self._environ = os.environ if environ is None else environ
        self._platform = platform
        self._home = home
        self._real_root = real(self.root)
        self._external_roots = tuple(external_roots or ())
        self._confirmations: Optional[List[Path]] = None

    # -- resolution -----------------------------------------------------

    @classmethod
    def resolve(
        cls,
        explicit: Optional[os.PathLike[str] | str] = None,
        *,
        environ: Optional[Mapping[str, str]] = None,
        platform: Optional[str] = None,
        home: Optional[os.PathLike[str] | str] = None,
        external_roots: Optional[Sequence[os.PathLike[str] | str]] = None,
    ) -> "WorkspaceLocator":
        """Resolve ``explicit`` > ``CHAPTERWHALE_WORKSPACE`` > platform default."""
        env = os.environ if environ is None else environ
        if explicit is not None and str(explicit).strip():
            root = _absolute(explicit, label="--workspace")
        else:
            override = env.get(WORKSPACE_ENV)
            if override is not None and str(override).strip():
                root = _absolute(override, label=WORKSPACE_ENV)
            else:
                root = default_workspace_root(platform=platform, environ=env, home=home)
                if not root.is_absolute():  # pragma: no cover - defensive
                    raise WorkspaceInvalid("platform default workspace is not absolute")
        return cls(root, environ=env, platform=platform, home=home, external_roots=external_roots)

    @property
    def workspace_id(self) -> str:
        return stable_token("ws", str(self._real_root))

    @property
    def exists(self) -> bool:
        return self.root.is_dir()

    def is_within_workspace(self, path: os.PathLike[str] | str) -> bool:
        return is_within(path, self.root)

    # -- external path confirmation -------------------------------------

    def external_roots(self) -> List[Path]:
        """Author-confirmed roots that may contain registry books outside the workspace.

        Registry rows are data, not authorization: a workspace received from
        someone else can point a row at ``/etc`` or any host directory.  A row
        outside the workspace is honoured only when the author explicitly
        confirmed the containing root through ``external_roots=``, the
        ``CHAPTERWHALE_EXTERNAL_ROOTS`` environment variable (``os.pathsep``
        separated), or ``<workspace>/.chapterwhale/external-roots.json``
        (``{"externalRoots": [...]}``).
        """

        if self._confirmations is not None:
            return list(self._confirmations)
        candidates: List[str] = [str(item) for item in self._external_roots]
        env = self._environ.get(EXTERNAL_ROOTS_ENV)
        if env:
            candidates.extend(part for part in str(env).split(os.pathsep) if part.strip())
        state = _read_json(self.root / EXTERNAL_CONFIRMATION_FILE)
        declared = state.get("externalRoots", state.get("roots"))
        if isinstance(declared, str):
            candidates.append(declared)
        elif isinstance(declared, list):
            candidates.extend(str(item) for item in declared if isinstance(item, str))
        confirmed: List[Path] = []
        for entry in candidates:
            text = os.path.expanduser(str(entry).strip())
            if not text or not os.path.isabs(text):
                continue
            resolved = real(text)
            if resolved not in confirmed:
                confirmed.append(resolved)
        self._confirmations = confirmed
        return list(confirmed)

    def _external_confirmed(self, path: Path) -> bool:
        return any(is_within(path, allowed) or path == allowed for allowed in self.external_roots())

    # -- book discovery -------------------------------------------------

    def manager_database(self) -> Optional[Path]:
        for candidate in (
            self.root / "integration_data" / "manager.sqlite3",
            self.root / "manager.sqlite3",
        ):
            if candidate.is_file():
                return candidate
        return None

    def _registry_rows(self) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """Read ``projects`` without running any legacy initialiser.

        A missing manager database is normal for a fresh or books-only
        workspace.  An unreadable one is reported, never repaired here.
        """
        rows: List[Dict[str, Any]] = []
        unresolved: List[Dict[str, Any]] = []
        path = self.manager_database()
        if path is None:
            return rows, unresolved
        wal = path.with_name(path.name + "-wal")
        temporary: Optional[str] = None
        conn: Optional[sqlite3.Connection] = None
        try:
            if wal.exists():
                # Copy the WAL family so opening it cannot write a reader mark
                # into the author's -shm file.  The locator is read-only.
                temporary = tempfile.mkdtemp(prefix="cw-locator-")
                copy = Path(temporary) / path.name
                shutil.copy2(path, copy)
                shutil.copy2(wal, Path(temporary) / (path.name + "-wal"))
                shm = path.with_name(path.name + "-shm")
                if shm.exists():
                    shutil.copy2(shm, Path(temporary) / (path.name + "-shm"))
                uri = f"file:{quote(copy.as_posix(), safe='/:')}?mode=ro"
            else:
                uri = f"file:{quote(path.as_posix(), safe='/:')}?mode=ro&immutable=1"
            conn = sqlite3.connect(uri, uri=True, timeout=5)
        except (sqlite3.Error, OSError) as exc:  # pragma: no cover - platform dependent
            return rows, [{"code": "manager_unreadable", "path": str(path), "detail": str(exc)}]
        try:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA query_only=ON")
            tables = {
                str(row[0])
                for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
            }
            if "projects" not in tables:
                unresolved.append(
                    {"code": "manager_projects_missing", "path": str(path), "detail": "no projects table"}
                )
                return rows, unresolved
            columns = [str(row[1]) for row in conn.execute("PRAGMA table_info(projects)")]
            if "id" not in columns or "path" not in columns:
                unresolved.append(
                    {
                        "code": "manager_projects_schema_unknown",
                        "path": str(path),
                        "detail": ",".join(columns),
                    }
                )
                return rows, unresolved
            for row in conn.execute("SELECT id, path FROM projects ORDER BY rowid"):
                rows.append({"id": str(row[0]), "path": str(row[1])})
        except sqlite3.Error as exc:
            unresolved.append({"code": "manager_unreadable", "path": str(path), "detail": str(exc)})
        finally:
            if conn is not None:
                conn.close()
            if temporary:
                shutil.rmtree(temporary, ignore_errors=True)
        return rows, unresolved

    def _scan_books_dir(self) -> List[Path]:
        directory = self.root / "books"
        if not directory.is_dir():
            return []
        found: List[Path] = []
        try:
            for entry in sorted(directory.iterdir(), key=lambda p: p.name.casefold()):
                if entry.is_dir() and not entry.is_symlink():
                    found.append(Path(os.path.normpath(os.path.abspath(entry))))
        except OSError:
            return found
        return found

    @staticmethod
    def _key(path: os.PathLike[str] | str) -> str:
        return os.path.normcase(str(real(path)))

    def books(self) -> List[BookRecord]:
        """Return stable records for registry books plus ``books/`` directories.

        Registry rows are never merged with each other.  A ``books/`` directory
        joins a registry row only when the registry path resolves to the same
        real location; everything else stays a separate provisional record.
        """
        registry, unresolved = self._registry_rows()
        records: List[BookRecord] = []
        by_key: Dict[str, BookRecord] = {}
        claimed_dirs: set[str] = set()

        for row in registry:
            raw = row["path"]
            path = Path(os.path.expanduser(raw))
            notes: List[str] = []
            if not path.is_absolute():
                path = self.root / path
                notes.append("registry_path_relative")
            path = Path(os.path.normpath(os.path.abspath(path)))
            inside = is_within(path, self.root) or path == self._real_root
            confirmed = inside or self._external_confirmed(path)
            if not confirmed:
                if path.is_dir():
                    # An existing path outside the workspace is only readable
                    # with an explicit author confirmation; never trust a
                    # registry row on its own.
                    unresolved.append(
                        {
                            "code": "registry_path_outside_workspace",
                            "path": str(path),
                            "detail": row["id"],
                        }
                    )
                    continue
                # A missing path cannot leak anything: keep a placeholder so
                # the author still sees that the registered folder vanished.
                notes.append("external_path_unconfirmed")
            key = self._key(path)
            if key in by_key:
                # Two registry rows resolving to one location: keep both
                # identities, flag the conflict instead of merging them.
                notes.append("duplicate_registry_path")
            record = BookRecord(
                book_id=stable_token("book", self.workspace_id, "registry", row["id"]),
                path=path,
                legacy_project_id=row["id"],
                source="db",
                aliases=(path,),
                external=not inside,
                title=_title_for(path) if confirmed and path.is_dir() else path.name,
                exists=path.is_dir(),
                identity_basis="registry",
                notes=tuple(notes),
            )
            by_key.setdefault(key, record)
            records.append(record)

        for directory in self._scan_books_dir():
            key = self._key(directory)
            claimed_dirs.add(key)
            existing = by_key.get(key)
            if existing is not None:
                # Same real location: the registry row keeps its identity and
                # the directory becomes an alias, not a second book.
                index = records.index(existing)
                records[index] = BookRecord(
                    book_id=existing.book_id,
                    path=existing.path,
                    legacy_project_id=existing.legacy_project_id,
                    source=existing.source,
                    aliases=tuple(sorted({*existing.aliases, directory}, key=str)),
                    external=existing.external,
                    title=existing.title,
                    exists=existing.exists,
                    identity_basis=existing.identity_basis,
                    notes=existing.notes,
                )
                continue
            record = BookRecord(
                book_id=stable_token("book", self.workspace_id, "books-dir", str(real(directory))),
                path=directory,
                legacy_project_id=None,
                source="books-dir",
                aliases=(directory,),
                external=not is_within(directory, self.root),
                title=_title_for(directory),
                exists=True,
                identity_basis="books-dir-path",
                notes=("provisional_unregistered",),
            )
            by_key[key] = record
            records.append(record)

        # Registry books whose folder also lives under books/ but was not
        # matched by realpath are still distinct records; that is intentional.
        records.sort(key=lambda r: (r.source, str(r.path).casefold(), r.book_id))
        self._last_unresolved = unresolved
        return records

    # -- aliases --------------------------------------------------------

    def alias_table(self) -> Dict[str, str]:
        """Return ``legacyProjectId -> bookId`` for every registry row.

        Only registry ids are permanent identities.  A ``books-dir`` record has
        no legacy id and therefore never appears here; it must be confirmed by
        the author before it can be merged with a registered book.
        """
        table: Dict[str, str] = {}
        for record in self.books():
            if record.legacy_project_id:
                table[record.legacy_project_id] = record.book_id
        return table

    def book_for_path(self, path: os.PathLike[str] | str) -> Optional[BookRecord]:
        key = self._key(path)
        for record in self.books():
            if self._key(record.path) == key:
                return record
            for alias in record.aliases:
                if self._key(alias) == key:
                    return record
        return None

    def unresolved(self) -> List[Dict[str, Any]]:
        self.books()
        return list(getattr(self, "_last_unresolved", []))


def list_books(root: os.PathLike[str] | str) -> List[BookRecord]:
    return WorkspaceLocator(root).books()
