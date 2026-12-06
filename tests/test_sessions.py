import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from cw_adapters.sqlite.workspace import WorkspaceDatabase  # noqa: E402
from cw_core.errors import IdempotencyConflict, ResyncRequired  # noqa: E402
from cw_core.ports.clock import FixedClock  # noqa: E402
from cw_core.sessions.journal import SessionJournal  # noqa: E402


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = WorkspaceDatabase(Path(self.tmp.name) / "ws.sqlite3")
        self.journal = SessionJournal(self.db, "ws_1", FixedClock())
        self.session = self.journal.create_session(book_id="bk_1")

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_dedupe_same_content_and_conflict_on_change(self):
        self.journal.add_message(self.session["sessionId"], role="user", text="你好",
                                 client_message_id="m1", request_digest="d1")
        found = self.journal.dedupe_turn(self.session["sessionId"], "m1", "d1")
        self.assertIsNotNone(found)
        with self.assertRaises(IdempotencyConflict):
            self.journal.dedupe_turn(self.session["sessionId"], "m1", "d2")

    def test_events_are_monotonic_and_filtered(self):
        self.journal.append("a", {}, session_id=self.session["sessionId"])
        self.journal.append("b", {}, session_id=self.session["sessionId"])
        other = self.journal.create_session(book_id="bk_2")
        self.journal.append("c", {}, session_id=other["sessionId"])
        events = self.journal.events_after(self.session["sessionId"], 0)
        self.assertEqual(["session.created", "a", "b"], [event["type"] for event in events])
        seqs = [event["seq"] for event in events]
        self.assertEqual(seqs, sorted(seqs))

    def test_expired_cursor_requires_resync(self):
        for _ in range(5):
            self.journal.append("x", {}, session_id=self.session["sessionId"])
        with self.db.tx():
            self.db.execute("DELETE FROM events WHERE session_id=? AND seq=("
                            "SELECT MIN(seq) FROM events WHERE session_id=?)",
                            (self.session["sessionId"], self.session["sessionId"]))
        with self.assertRaises(ResyncRequired):
            self.journal.events_after(self.session["sessionId"], 0)

    def test_snapshot_reports_as_of_seq(self):
        self.journal.add_message(self.session["sessionId"], role="user", text="hi")
        snapshot = self.journal.snapshot(self.session["sessionId"])
        self.assertEqual(1, len(snapshot["messages"]))
        self.assertGreaterEqual(snapshot["asOfSeq"], 1)


if __name__ == "__main__":
    unittest.main()
