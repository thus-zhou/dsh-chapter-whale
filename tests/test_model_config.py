import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from cw_adapters.sqlite.workspace import WorkspaceDatabase  # noqa: E402
from cw_core.errors import Conflict  # noqa: E402
from cw_core.models.config import ConfigService  # noqa: E402
from cw_core.ports.clock import FixedClock  # noqa: E402


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = WorkspaceDatabase(Path(self.tmp.name) / "ws.sqlite3")
        self.service = ConfigService(self.db, FixedClock())
        self.service.ensure_default({"providerId": "host", "modelId": "default"})

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_propose_then_apply_cas(self):
        proposal = self.service.propose(diff={"scenes": {"draft": {"effort": "high"}}}, expected_rev=1)
        applied = self.service.apply(proposal["proposalId"])
        self.assertEqual("applied", applied["state"])
        self.assertEqual(2, applied["config"]["revision"])
        self.assertEqual("high", applied["config"]["scenes"]["draft"]["effort"])

    def test_stale_revision_conflicts(self):
        self.service.propose(diff={"defaultEffort": "high"}, expected_rev=1)
        with self.assertRaises(Conflict):
            self.service.propose(diff={"defaultEffort": "low"}, expected_rev=0)

    def test_secrets_cannot_enter_config_proposals(self):
        from cw_core.errors import Invalid

        with self.assertRaises(Invalid):
            self.service.propose(diff={"apiKey": "sk-should-not-appear"}, expected_rev=1)
        stored = self.db.scalar("SELECT COUNT(*) FROM config_proposals")
        self.assertEqual(0, stored)


if __name__ == "__main__":
    unittest.main()
