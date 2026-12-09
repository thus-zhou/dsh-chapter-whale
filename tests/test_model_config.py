import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from cw_adapters.sqlite.workspace import WorkspaceDatabase  # noqa: E402
from cw_core.errors import Conflict, Invalid  # noqa: E402
from cw_core.models.config import ConfigService, redact  # noqa: E402
from cw_core.ports.clock import FixedClock  # noqa: E402


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "ws.sqlite3"
        self.db = WorkspaceDatabase(self.path)
        self.service = ConfigService(self.db, FixedClock())
        self.service.ensure_default({"providerId": "host", "modelId": "default"})

    def tearDown(self):
        self.db.close()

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
        with self.assertRaises(Invalid):
            self.service.propose(diff={"apiKey": "secret-value"}, expected_rev=1)
        stored = self.db.scalar("SELECT COUNT(*) FROM config_proposals")
        self.assertEqual(0, stored)

    def test_nested_and_alternate_secret_keys_are_rejected_at_any_depth(self):
        payloads = [
            {"scenes": {"draft": {"apiKey": "secret-value"}}},
            {"scenes": {"draft": {"api_key": "secret-value"}}},
            {"scenes": {"draft": {"authorization": "secret-value"}}},
            {"scenes": {"draft": {"nested": {"refreshToken": "secret-value"}}}},
            {"scenes": {"draft": {"providerId": "p", "modelId": "m", "token": "secret-value"}}},
        ]
        for payload in payloads:
            with self.assertRaises(Invalid, msg=str(payload)):
                self.service.propose(diff=payload, expected_rev=1)
        self.assertEqual(0, self.db.scalar("SELECT COUNT(*) FROM config_proposals"))

    def test_redact_normalizes_case_separators_and_nested_objects(self):
        payload = {
            "scenes": {
                "draft": {
                    "api_key": "secret-value",
                    "Authorization": "secret-value",
                    "nested": {"refresh-token": "secret-value", "safe": 1},
                }
            }
        }
        redacted = redact(payload)
        self.assertEqual("***", redacted["scenes"]["draft"]["api_key"])
        self.assertEqual("***", redacted["scenes"]["draft"]["Authorization"])
        self.assertEqual("***", redacted["scenes"]["draft"]["nested"]["refresh-token"])
        self.assertEqual(1, redacted["scenes"]["draft"]["nested"]["safe"])

    def test_scene_diff_deep_merges_and_keeps_unrelated_fields(self):
        first = self.service.propose(diff={"scenes": {"draft": {
            "providerId": "custom", "modelId": "model-b", "effort": "low"}}}, expected_rev=1)
        self.service.apply(first["proposalId"])
        second = self.service.propose(diff={"scenes": {"draft": {"effort": "high"}}}, expected_rev=2)
        applied = self.service.apply(second["proposalId"])
        self.assertEqual({"providerId": "custom", "modelId": "model-b", "effort": "high"},
                         applied["config"]["scenes"]["draft"])

    def test_partial_default_binding_and_unknown_values_are_rejected(self):
        with self.assertRaises(Invalid):
            self.service.propose(diff={"defaultBinding": {"providerId": "only"}}, expected_rev=1)
        with self.assertRaises(Invalid):
            self.service.propose(diff={"defaultEffort": "ultra"}, expected_rev=1)
        with self.assertRaises(Invalid):
            self.service.propose(diff={"scenes": {"draft": {"effort": "ultra"}}}, expected_rev=1)
        with self.assertRaises(Invalid):
            self.service.propose(diff={"scenes": {"not_a_scene": {"effort": "low"}}}, expected_rev=1)
        with self.assertRaises(Invalid):
            self.service.propose(diff={"scenes": {"draft": {"providerId": "p"}}}, expected_rev=1)

    def test_propose_returns_redacted_current_and_no_raw_secret_is_stored(self):
        proposal = self.service.propose(diff={"defaultEffort": "high"}, expected_rev=1)
        self.assertEqual("***", redact({"apiKey": "secret-value"})["apiKey"])
        stored = self.db.one("SELECT diff_json, redacted_json FROM config_proposals WHERE proposal_id=?",
                             (proposal["proposalId"],))
        self.assertNotIn("secret-value", stored["diff_json"])
        self.assertNotIn("secret-value", stored["redacted_json"])

    def test_apply_refuses_a_legacy_proposal_that_contains_a_raw_secret(self):
        self.db.execute(
            "INSERT INTO config_proposals (proposal_id, op_id, diff_json, redacted_json, state,"
            " expected_rev, created_utc) VALUES (?,?,?,?,?,?,?)",
            ("cfg_legacy", "op_legacy", '{"scenes":{"draft":{"apiKey":"secret-value"}}}',
             '{"scenes":{"draft":{"apiKey":"***"}}}', "proposed", 1, "2026-01-01T00:00:00.000000Z"),
        )
        with self.assertRaises(Invalid):
            self.service.apply("cfg_legacy")
        self.assertEqual(1, self.service.snapshot()["revision"])
        self.assertEqual("proposed",
                         self.db.scalar("SELECT state FROM config_proposals WHERE proposal_id='cfg_legacy'"))

    def test_apply_twice_is_idempotent(self):
        proposal = self.service.propose(diff={"defaultEffort": "high"}, expected_rev=1)
        first = self.service.apply(proposal["proposalId"])
        second = self.service.apply(proposal["proposalId"])
        self.assertEqual(first["state"], second["state"])
        self.assertEqual(2, second["config"]["revision"])

    def test_concurrent_applies_only_one_wins(self):
        p1 = self.service.propose(diff={"defaultEffort": "high"}, expected_rev=1)
        p2 = self.service.propose(diff={"defaultEffort": "low"}, expected_rev=1)
        other = WorkspaceDatabase(self.path)
        self.addCleanup(other.close)
        barrier = threading.Barrier(2)
        results = {}

        def apply(name, db, proposal_id):
            service = ConfigService(db, FixedClock())
            barrier.wait()
            try:
                results[name] = service.apply(proposal_id)["state"]
            except Conflict as exc:
                results[name] = exc

        threads = [
            threading.Thread(target=apply, args=("one", self.db, p1["proposalId"])),
            threading.Thread(target=apply, args=("two", other, p2["proposalId"])),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(1, sum(value == "applied" for value in results.values()))
        self.assertEqual(1, sum(isinstance(value, Conflict) for value in results.values()))
        self.assertEqual(2, self.service.snapshot()["revision"])
        states = self.db.query("SELECT state FROM config_proposals ORDER BY proposal_id")
        self.assertEqual(["applied", "proposed"], sorted(row["state"] for row in states))


if __name__ == "__main__":
    unittest.main()


class ProviderDetachTests(unittest.TestCase):
    def test_deleting_the_default_moves_or_clears_it(self):
        import sys
        from pathlib import Path

        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
        from integration import providers

        doc = {"providers": {
            "ds": {"id": "ds", "base_url": "https://api.deepseek.com/v1", "api_key": "sk-123456789",
                   "protocol": "openai_compatible", "enabled": True, "models": ["deepseek-flash"]},
            "legacy": {"id": "legacy", "base_url": "https://api.openai.com/v1", "api_key": "",
                       "protocol": "openai_compatible", "enabled": True, "models": []}},
            "default_binding": {"provider_id": "ds", "model_id": "deepseek-flash", "fallbacks": []},
            "roles": {"B": {"reasoning_effort": "high"}}}
        providers.detach(doc, "ds")
        self.assertFalse(providers.referenced(doc, "ds"))
        self.assertEqual(doc["default_binding"]["provider_id"], "")
        self.assertEqual(doc["roles"]["B"], {"reasoning_effort": "high"})
