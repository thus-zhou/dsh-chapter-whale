import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from cw_adapters.fanqie.transport import FixtureTransport, PlaywrightTransport  # noqa: E402
from cw_adapters.sqlite.workspace import WorkspaceDatabase  # noqa: E402
from cw_core.errors import Conflict, Invalid  # noqa: E402
from cw_core.ports.clock import FixedClock  # noqa: E402
from cw_domain.readers.service import ReaderService  # noqa: E402


class FanqieTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = WorkspaceDatabase(Path(self.tmp.name) / "ws.sqlite3")
        self.clock = FixedClock()
        self.service = ReaderService(self.db, self.clock)
        self.transport = FixtureTransport({"comments": [
            {"platformCommentId": "1", "chapterRef": "1", "body": "好看"},
            {"platformCommentId": "2", "chapterRef": "2", "body": "太水"},
            {"platformCommentId": "3", "chapterRef": "2", "body": "弃了"},
        ]})

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_cursor_pagination_is_stable(self):
        first = self.transport.read_comments("ac", "book", None)
        second = self.transport.read_comments("ac", "book", first["nextCursor"])
        self.assertNotEqual(first["items"][0]["platformCommentId"], second["items"][0]["platformCommentId"])
        self.assertTrue(second["coverage"]["complete"])

    def test_ingest_deduplicates_platform_ids(self):
        items = self.transport.read_comments("ac", "book")["items"]
        self.assertEqual(2, self.service.ingest_comments("bk", items)["inserted"])
        self.assertEqual(4, self.service.ingest_comments("bk", items + items)["updated"])

    def test_brief_unique_key_and_adoption(self):
        self.service.ingest_comments("bk", self.transport.read_comments("ac", "book")["items"])
        brief = self.service.create_brief(book_id="bk", window_start="2025-12-31T00:00:00Z",
                                          window_end="2026-01-02T00:00:00Z")
        again = self.service.create_brief(book_id="bk", window_start="2025-12-31T00:00:00Z",
                                          window_end="2026-01-02T00:00:00Z")
        self.assertEqual(brief["briefId"], again["briefId"])
        self.assertTrue(brief["suggestions"])
        adopted = self.service.adopt(brief["suggestions"][0]["suggestionId"], op_id="op_1")
        self.assertEqual("adopted", adopted["state"])
        with self.assertRaises(Conflict):
            self.service.adopt(brief["suggestions"][0]["suggestionId"], op_id="op_2")
        revoked = self.service.revoke(adopted["adoptionId"])
        self.assertEqual("revoked", revoked["state"])

    def test_fixture_transport_lost_response_is_reconcilable(self):
        transport = FixtureTransport({}, auto_publish=True)
        transport.fail_next_submit = "lost_response"
        with self.assertRaises(Exception):
            transport.submit({"key": "k", "bodySha256": "a" * 64, "mode": "now"})
        result = transport.verify({"key": "k"})
        self.assertEqual("published", result["remoteState"])

    def test_playwright_transport_reports_write_disabled(self):
        caps = PlaywrightTransport("/tmp/profile").capabilities()
        self.assertFalse(caps.submit_now)
        self.assertFalse(caps.read_comments)
        with self.assertRaises(Exception):
            PlaywrightTransport("/tmp/profile").submit({})


if __name__ == "__main__":
    unittest.main()
