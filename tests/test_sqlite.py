import sqlite3
import tempfile
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from cw_adapters.sqlite.db import Database  # noqa: E402


class DatabaseTests(unittest.TestCase):
    def test_transaction_rolls_back_on_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "x.db")
            db.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, name TEXT)")
            with self.assertRaises(RuntimeError):
                with db.tx():
                    db.execute("INSERT INTO t (name) VALUES ('a')")
                    raise RuntimeError("stop")
            self.assertEqual(0, db.scalar("SELECT COUNT(*) FROM t"))
            db.close()

    def test_backup_reports_integrity_and_detaches_from_wal(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "x.db")
            db.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, name TEXT)")
            db.execute("INSERT INTO t (name) VALUES ('a')")
            target = Path(tmp) / "backup" / "x.db"
            report = db.backup_to(target)
            self.assertEqual("ok", report["integrity"])
            self.assertEqual(0, report["foreignKeyViolations"])
            copy = sqlite3.connect(str(target))
            try:
                self.assertEqual("a", copy.execute("SELECT name FROM t").fetchone()[0])
            finally:
                copy.close()
            db.close()

    def test_migration_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "x.db")
            migrations = {1: "CREATE TABLE a (id INTEGER);", 2: "CREATE TABLE b (id INTEGER);"}
            db.migrate(2, migrations)
            db.migrate(2, migrations)
            self.assertEqual(2, db.scalar("PRAGMA user_version"))
            db.close()


if __name__ == "__main__":
    unittest.main()
