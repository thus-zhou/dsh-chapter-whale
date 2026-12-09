"""Small sqlite3 wrapper: WAL, foreign keys, immediate transactions, migrations."""

from __future__ import annotations

import os
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional, Sequence


class Database:
    def __init__(self, path: os.PathLike[str] | str, *, readonly: bool = False) -> None:
        self.path = Path(path)
        self.readonly = readonly
        if not readonly:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        # sqlite3 objects are not safe to share across threads even with
        # check_same_thread=False: concurrent BEGIN/COMMIT pairs interleave and
        # one request can commit or roll back another's statements.  The local
        # app is small and serialising DB access is cheaper than a connection
        # pool, so every statement and every transaction holds this RLock.
        self._lock = threading.RLock()
        self._local = threading.local()
        self._conn = self._connect()

    def _connect(self) -> sqlite3.Connection:
        if self.readonly:
            uri = f"file:{self.path.as_posix()}?mode=ro"
            conn = sqlite3.connect(uri, uri=True, isolation_level=None, check_same_thread=False)
        else:
            conn = sqlite3.connect(str(self.path), isolation_level=None, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=5000")
        if not self.readonly:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=FULL")
        return conn

    @property
    def connection(self) -> sqlite3.Connection:
        return self._conn

    @property
    def in_transaction_this_thread(self) -> bool:
        return int(getattr(self._local, "depth", 0) or 0) > 0

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.close()
            except sqlite3.Error:
                pass

    def execute(self, sql: str, params: Sequence[Any] | Dict[str, Any] = ()) -> sqlite3.Cursor:
        with self._lock:
            return self._conn.execute(sql, params)

    def executescript(self, script: str) -> None:
        with self._lock:
            self._conn.executescript(script)

    def query(self, sql: str, params: Sequence[Any] | Dict[str, Any] = ()) -> List[sqlite3.Row]:
        with self._lock:
            return list(self._conn.execute(sql, params).fetchall())

    def one(self, sql: str, params: Sequence[Any] | Dict[str, Any] = ()) -> Optional[sqlite3.Row]:
        with self._lock:
            row = self._conn.execute(sql, params).fetchone()
            return row

    def scalar(self, sql: str, params: Sequence[Any] | Dict[str, Any] = (), default: Any = None) -> Any:
        row = self.one(sql, params)
        if row is None:
            return default
        return row[0]

    def create_aggregate(self, name: str, num_params: int, aggregate_class: Any) -> None:
        with self._lock:
            self._conn.create_aggregate(name, num_params, aggregate_class)

    @contextmanager
    def tx(self, *, immediate: bool = True) -> Iterator[sqlite3.Connection]:
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE" if immediate else "BEGIN")
            self._local.depth = int(getattr(self._local, "depth", 0) or 0) + 1
            try:
                yield self._conn
                self._conn.execute("COMMIT")
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise
            finally:
                self._local.depth = int(getattr(self._local, "depth", 0) or 0) - 1

    def migrate(self, target: int, migrations: Dict[int, str]) -> None:
        current = int(self.scalar("PRAGMA user_version", default=0) or 0)
        if current > target:
            raise RuntimeError(f"database schema {current} is newer than supported {target}")
        for version in range(current + 1, target + 1):
            script = migrations.get(version)
            if script is None:
                raise RuntimeError(f"missing migration for schema {version}")
            statements = [part.strip() for part in script.split(";") if part.strip()]
            with self.tx():
                for statement in statements:
                    self._conn.execute(statement)
                self._conn.execute(f"PRAGMA user_version={version}")

    def backup_to(self, destination: os.PathLike[str] | str) -> Dict[str, Any]:
        target = Path(destination)
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            target.unlink()
        out = sqlite3.connect(str(target))
        try:
            self._conn.backup(out)
            out.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            out.close()
        check_conn = sqlite3.connect(str(target))
        try:
            integrity = check_conn.execute("PRAGMA integrity_check").fetchone()[0]
            foreign = check_conn.execute("PRAGMA foreign_key_check").fetchall()
        finally:
            check_conn.close()
        return {"path": str(target), "integrity": integrity, "foreignKeyViolations": len(foreign)}
