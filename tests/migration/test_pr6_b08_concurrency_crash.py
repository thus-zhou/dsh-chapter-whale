import hashlib
import json
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from cw_core.errors import Conflict  # noqa: E402
from cw_core.ports.clock import FixedClock  # noqa: E402
from cw_core.timeutil import iso_utc  # noqa: E402
from cw_migrate.cutover import GenerationManager, POINTER_NAME, resolve_generation  # noqa: E402


def _write_verify_marker(root: Path, source: str = "b08-test") -> None:
    manifest = {
        "schema": 1,
        "kind": "shadow",
        "generation": root.name,
        "sourceSignature": source,
        "books": {},
    }
    manifest_bytes = json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    (root / "shadow-manifest.json").write_bytes(manifest_bytes)
    database = (root / "workspace.sqlite3").read_bytes()
    marker = {
        "schema": 1,
        "state": "verified",
        "generation": root.name,
        "sourceSignature": source,
        "shadowManifestSha256": hashlib.sha256(manifest_bytes).hexdigest(),
        "workspaceDbSha256": hashlib.sha256(database).hexdigest(),
        "verifiedUtc": iso_utc(),
    }
    (root / "verify.json").write_text(json.dumps(marker), encoding="utf-8")


class B08ConcurrencyCrashTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ws = Path(self.tmp.name)
        self.clock = FixedClock()
        self.manager = GenerationManager(self.ws, self.clock)

    def _prep_gen(self, name: str, *, setup_db=None) -> Path:
        gen = self.manager.prepare(name)
        db_path = gen.root / "workspace.sqlite3"
        conn = sqlite3.connect(str(db_path))
        try:
            conn.execute("CREATE TABLE runs (run_id TEXT PRIMARY KEY, state TEXT NOT NULL)")
            conn.execute("INSERT INTO runs (run_id, state) VALUES ('r1', 'completed')")
            if setup_db is not None:
                setup_db(conn)
            conn.commit()
        finally:
            conn.close()
        book_dir = gen.root / "books" / "bk_1" / "正文"
        book_dir.mkdir(parents=True, exist_ok=True)
        (book_dir / "0001.md").write_text("第一章正文", encoding="utf-8")
        _write_verify_marker(gen.root)
        return gen.root

    def test_concurrent_switches_allow_only_one_winner(self):
        self._prep_gen("G1")
        self._prep_gen("G2")
        self._prep_gen("G3")
        first = self.manager.switch("G1")
        self.assertEqual(1, first["fence"])

        barrier = threading.Barrier(8)
        results = []
        errors = []
        guard = threading.Lock()

        def worker(idx: int) -> None:
            mgr = GenerationManager(self.ws, self.clock)
            target = "G2" if idx % 2 == 0 else "G3"
            barrier.wait()
            try:
                res = mgr.switch(target, expected_fence=1)
                with guard:
                    results.append(res)
            except Conflict as exc:
                with guard:
                    errors.append(exc)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=15)

        self.assertEqual(1, len(results))
        self.assertEqual(7, len(errors))
        current = self.manager.require_current()
        self.assertEqual(2, current["fence"])
        self.assertEqual(results[0]["generation"], current["generation"])
        temps = [p for p in self.manager.marker.parent.iterdir() if p.name.endswith(".tmp")]
        self.assertEqual([], temps)

    def test_shared_table_schema_evolution_and_nondefault_detection(self):
        self._prep_gen("G1")

        def setup_g2_default(conn: sqlite3.Connection) -> None:
            conn.execute("ALTER TABLE runs ADD COLUMN run_mode TEXT NOT NULL DEFAULT 'interactive'")
            conn.execute("CREATE TABLE outbox (outbox_id TEXT PRIMARY KEY, topic TEXT NOT NULL)")

        g2_root = self._prep_gen("G2", setup_db=setup_g2_default)
        self.manager.switch("G1")
        self.manager.switch("G2")

        # Pure schema evolution with default values + empty new table must roll back cleanly.
        rolled = self.manager.rollback()
        self.assertEqual("G1", rolled["generation"])

        # Switch back to G2, mutate run_mode to non-default and insert into approvals.
        self.manager.switch("G2")
        conn = sqlite3.connect(str(g2_root / "workspace.sqlite3"))
        try:
            conn.execute("UPDATE runs SET run_mode='scheduled' WHERE run_id='r1'")
            conn.execute("CREATE TABLE approvals (approval_id TEXT PRIMARY KEY, state TEXT)")
            conn.execute("INSERT INTO approvals VALUES ('ap_1', 'pending')")
            conn.commit()
        finally:
            conn.close()

        with self.assertRaises(Conflict) as ctx:
            self.manager.rollback()
        unmerged = ctx.exception.details["unmergedState"]
        self.assertIn("workspace.sqlite3:runs", unmerged)
        self.assertIn("workspace.sqlite3:approvals", unmerged)

    def test_hard_kill_mid_switch_preserves_pointer_and_recovers(self):
        self._prep_gen("G1")
        self._prep_gen("G2")
        self.manager.switch("G1")

        script = "\n".join([
            "import os, sys, time, tempfile",
            "from pathlib import Path",
            "sys.path.insert(0, sys.argv[1])",
            "from cw_migrate.cutover import _cutover_lock, POINTER_NAME",
            "ws = Path(sys.argv[2])",
            "with _cutover_lock(ws):",
            "    marker = ws / '.chapterwhale' / POINTER_NAME",
            "    fd, _tmp = tempfile.mkstemp(prefix=POINTER_NAME + '.', suffix='.tmp', dir=marker.parent)",
            "    os.write(fd, b'{\"partial\":')",
            "    os.close(fd)",
            "    print('READY', flush=True)",
            "    time.sleep(30)",
        ])
        backend_dir = str(Path(__file__).resolve().parents[2] / "backend")
        proc = subprocess.Popen(
            [sys.executable, "-c", script, backend_dir, str(self.ws)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            line = proc.stdout.readline().strip()
            if line != "READY":
                stderr = proc.stderr.read()
                self.fail(f"expected READY, got {line!r}, stderr={stderr!r}")
            proc.kill()
            proc.wait(timeout=5)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)
            if proc.stdout:
                proc.stdout.close()
            if proc.stderr:
                proc.stderr.close()

        # Pointer remains intact and readable; stale temp gets cleaned up; switch/rollback proceed.
        self.assertEqual("G1", resolve_generation(self.ws).generation_id)
        removed = self.manager.cleanup_stale_temps()
        self.assertGreaterEqual(removed, 1)
        switched = self.manager.switch("G2")
        self.assertEqual("G2", switched["generation"])
        rolled = self.manager.rollback()
        self.assertEqual("G1", rolled["generation"])


if __name__ == "__main__":
    unittest.main()
