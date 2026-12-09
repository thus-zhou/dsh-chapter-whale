import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from cw_adapters.sqlite.workspace import WorkspaceDatabase  # noqa: E402
from cw_core.policy.approvals import ApprovalService  # noqa: E402
from cw_core.policy.engine import PolicyEngine, ToolSpec  # noqa: E402
from cw_core.policy.grants import GrantStore  # noqa: E402
from cw_core.ports.clock import FixedClock  # noqa: E402
from cw_core.timeutil import iso_utc  # noqa: E402


def tool(risk=1, tool_id="fs.write"):
    return ToolSpec(id=tool_id, version="1", risk=risk, effect="write_local", scope_fields=("bookId", "rootIds"))


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = WorkspaceDatabase(Path(self.tmp.name) / "ws.sqlite3")
        self.clock = FixedClock()
        self.grants = GrantStore(self.db, self.clock)
        self.approvals = ApprovalService(self.db, self.clock)
        self.engine = PolicyEngine(self.grants, self.approvals, self.clock)
        self.scope = {"workspaceId": "ws_1", "bookId": "bk_1", "rootIds": ["/tmp/book"]}

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_r0_reads_are_allowed_without_grant(self):
        decision = self.engine.decide(subject="author:local", tool=tool(0, "fs.read"), scope=self.scope)
        self.assertEqual("allow", decision.outcome)

    def test_r1_asks_then_grant_allows_once(self):
        first = self.engine.decide(subject="author:local", tool=tool(), scope=self.scope)
        self.assertEqual("ask", first.outcome)
        self.grants.add(subject="author:local", tool_pattern="fs.write", risk_ceiling=1, scope=self.scope,
                        uses_remaining=1)
        second = self.engine.decide(subject="author:local", tool=tool(), scope=self.scope)
        self.assertEqual("allow", second.outcome)
        third = self.engine.decide(subject="author:local", tool=tool(), scope=self.scope)
        self.assertEqual("ask", third.outcome)

    def test_cross_book_grant_does_not_match(self):
        self.grants.add(subject="author:local", tool_pattern="fs.write", risk_ceiling=1,
                        scope={"workspaceId": "ws_1", "bookId": "bk_2", "rootIds": ["/tmp/book"]})
        decision = self.engine.decide(subject="author:local", tool=tool(), scope=self.scope)
        self.assertEqual("ask", decision.outcome)

    def test_expired_and_revoked_grants_fail(self):
        grant = self.grants.add(subject="author:local", tool_pattern="fs.write", risk_ceiling=1,
                                scope=self.scope, expires_at=iso_utc(self.clock.now() + timedelta(seconds=5)))
        self.assertEqual("allow", self.engine.decide(subject="author:local", tool=tool(),
                                                     scope=self.scope).outcome)
        self.clock.advance(10)
        self.assertEqual("ask", self.engine.decide(subject="author:local", tool=tool(),
                                                   scope=self.scope).outcome)
        self.grants.revoke(grant["grantId"])
        self.assertEqual("ask", self.engine.decide(subject="author:local", tool=tool(),
                                                   scope=self.scope).outcome)

    def test_explicit_deny_wins_over_allow(self):
        self.grants.add(subject="author:local", tool_pattern="fs.write", risk_ceiling=1, scope=self.scope)
        self.grants.add(subject="author:local", tool_pattern="fs.write", risk_ceiling=1, scope=self.scope,
                        effect="deny")
        decision = self.engine.decide(subject="author:local", tool=tool(), scope=self.scope)
        self.assertEqual("deny", decision.outcome)

    def test_risk_ceiling_blocks_higher_risk(self):
        self.grants.add(subject="author:local", tool_pattern="os.shell", risk_ceiling=1, scope=self.scope)
        decision = self.engine.decide(subject="author:local", tool=tool(3, "os.shell"), scope=self.scope)
        self.assertEqual("ask", decision.outcome)

    def test_approval_nonce_is_one_time(self):
        card = self.approvals.request(subject="author:local", tool=tool(), scope=self.scope, constraints={})
        self.approvals.decide(card["approvalId"], decision="allow", nonce=self.approvals.get(card["approvalId"])["nonce"])
        with self.assertRaises(Exception):
            self.approvals.decide(card["approvalId"], decision="allow", nonce=self.approvals.get(card["approvalId"])["nonce"])


if __name__ == "__main__":
    unittest.main()
