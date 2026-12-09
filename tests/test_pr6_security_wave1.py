import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from cw_adapters.os_tools import shell as shell_tools  # noqa: E402
from cw_adapters.os_tools.fs import MAX_READ_BYTES, register_fs_tools  # noqa: E402
from cw_app.bootstrap import Application  # noqa: E402
from cw_core.agent.registry import ToolContext, ToolRegistry  # noqa: E402
from cw_core.errors import Conflict, Invalid  # noqa: E402
from cw_core.policy.engine import ToolSpec  # noqa: E402
from cw_core.ports.clock import FixedClock  # noqa: E402
from cw_core.ports.host import HostPolicy  # noqa: E402

try:
    from fastapi.testclient import TestClient
except ImportError:  # pragma: no cover
    TestClient = None


class PolicySecurityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.clock = FixedClock()
        self.app = Application(
            self.tmp.name,
            clock=self.clock,
            host_policy=HostPolicy(maxRisk=3, allowedRoots=(self.tmp.name,)),
        )

    def tearDown(self):
        self.app.close()
        self.tmp.cleanup()

    def approval(self, *, risk=3, constraints=None):
        tool = ToolSpec(id="os.run_script" if risk == 3 else "test.write", version="1", risk=risk,
                        effect="process" if risk == 3 else "write_local")
        return self.app.approvals.request(
            subject="author:local",
            tool=tool,
            scope={"workspaceId": self.app.workspace_id, "rootIds": [self.tmp.name]},
            constraints=constraints or {"argsDigest": "approved-digest", "scriptSha256": "a" * 64},
        )

    def test_r3_approval_cannot_become_persistent_grant(self):
        approval = self.approval(risk=3)
        with self.assertRaises(Conflict):
            self.app.decide_approval(
                approval["approvalId"], decision="allow", scope_choice="book", author_channel=True,
            )
        self.assertEqual("pending", self.app.approvals.get(approval["approvalId"])["state"])
        self.assertEqual([], self.app.grants.for_subject("author:local"))

    def test_persistent_r2_grant_has_time_and_use_bounds(self):
        approval = self.approval(risk=2, constraints={"runMode": "interactive"})
        self.app.decide_approval(
            approval["approvalId"], decision="allow", scope_choice="book", author_channel=True,
        )
        grants = self.app.grants.for_subject("author:local")
        self.assertEqual(1, len(grants))
        self.assertIsNotNone(grants[0]["expiresAt"])
        self.assertIsNotNone(grants[0]["usesRemaining"])
        self.assertGreater(grants[0]["usesRemaining"], 0)

    def test_once_grant_keeps_argument_and_script_binding(self):
        constraints = {"argsDigest": "approved-digest", "scriptSha256": "a" * 64, "args": {"path": "approved.py"}}
        approval = self.approval(risk=3, constraints=constraints)
        self.app.decide_approval(
            approval["approvalId"], decision="allow", scope_choice="once", author_channel=True,
        )
        grant = self.app.grants.for_subject("author:local")[0]
        self.assertEqual(1, grant["usesRemaining"])
        self.assertEqual(constraints, grant["constraints"])
        tool = ToolSpec(id="os.run_script", version="1", risk=3, effect="process")
        changed = self.app.policy.decide(
            subject="author:local", tool=tool, scope=grant["scope"],
            constraints={**constraints, "argsDigest": "different-digest"},
        )
        self.assertNotEqual("allow", changed.outcome)

    def test_approval_dto_does_not_expose_server_nonce(self):
        approval = self.approval(risk=3)
        full = self.app.approvals.get(approval["approvalId"])
        dto = self.app._approval_dto(full, "msg_1")
        self.assertNotIn("nonce", dto)
        self.assertNotIn("nonce", str(dto))


class HostPolicyTests(unittest.TestCase):
    def test_empty_policy_is_fail_closed_and_caps_risk(self):
        with tempfile.TemporaryDirectory() as tmp:
            policy = HostPolicy()
            self.assertLessEqual(policy.maxRisk, 2)
            self.assertFalse(policy.allows_root(tmp))
            self.assertIsNotNone(policy.denies("os.run_script", 3))


@unittest.skipIf(TestClient is None, "fastapi is not installed")
class AuthorBootstrapTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.application = Application(self.tmp.name)
        from cw_adapters.api.server import create_app
        self.client = TestClient(
            create_app(self.application, author_token="test-author-token"),
            base_url="http://127.0.0.1",
        )

    def tearDown(self):
        self.application.close()
        self.tmp.cleanup()

    def test_auth_session_is_not_an_anonymous_token_oracle(self):
        response = self.client.get("/api/v1/auth/session")
        self.assertEqual(403, response.status_code)
        self.assertNotIn("token", response.json())

    def test_testserver_is_not_a_production_default_host(self):
        response = self.client.get(
            "/api/v1/capabilities",
            headers={"Host": "testserver"},
        )
        self.assertEqual(403, response.status_code)

    def test_one_time_bootstrap_code_is_consumed_and_expired_rejected(self):
        from cw_adapters.api.server import AUTHOR_HEADER, BOOTSTRAP_HEADER, create_app

        app = create_app(self.application, author_token="test-author-token")
        client = TestClient(app, base_url="http://127.0.0.1")
        code = app.state.bootstrap_code
        first = client.get("/api/v1/auth/session", headers={BOOTSTRAP_HEADER: code})
        self.assertEqual(200, first.status_code)
        self.assertEqual("test-author-token", first.json()["token"])
        self.assertEqual("one_time", first.json()["bootstrapMode"])

        # Replaying the same one-time code must fail.
        replay = client.get("/api/v1/auth/session", headers={BOOTSTRAP_HEADER: code})
        self.assertEqual(403, replay.status_code)
        self.assertNotIn("token", replay.json())

        # Expired code must fail.
        expired = app.state.issue_bootstrap_code(ttl_seconds=-1.0)
        expired_resp = client.get("/api/v1/auth/session", headers={BOOTSTRAP_HEADER: expired})
        self.assertEqual(403, expired_resp.status_code)

        # Verified author credential does not echo the raw token back.
        verified = client.get("/api/v1/auth/session", headers={AUTHOR_HEADER: "test-author-token"})
        self.assertEqual(200, verified.status_code)
        self.assertTrue(verified.json()["authenticated"])
        self.assertEqual("verified", verified.json()["bootstrapMode"])
        self.assertNotIn("token", verified.json())


class OsSafetyTests(unittest.TestCase):
    def test_windows_interpreter_suffixes_are_normalized(self):
        self.assertEqual("python", shell_tools._interpreter_name(Path("python.exe")))
        self.assertEqual("py", shell_tools._interpreter_name(Path("py.EXE")))
        self.assertEqual("node", shell_tools._interpreter_name(Path("node.exe")))
        self.assertEqual("malicious", shell_tools._interpreter_name(Path("malicious.exe")))

    def test_stat_rejects_oversized_file_before_hashing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            large = root / "large.bin"
            with large.open("wb") as handle:
                handle.truncate(MAX_READ_BYTES + 1)
            registry = ToolRegistry()
            register_fs_tools(registry)
            ctx = ToolContext(
                workspace_id="w", book_id=None, session_id="s", run_id="r",
                scope={"rootIds": [str(root)], "workspacePath": str(root)}, clock=FixedClock(),
                op_id="op-large",
            )
            with mock.patch("cw_adapters.os_tools.fs._sha256") as digest:
                with self.assertRaises(Invalid) as caught:
                    registry.get("fs.stat")({"path": str(large)}, ctx)
            self.assertEqual("file_too_large", caught.exception.code)
            digest.assert_not_called()

    def test_write_rejects_oversized_payload_before_creating_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            target = root / "large.txt"
            registry = ToolRegistry()
            register_fs_tools(registry)
            ctx = ToolContext(
                workspace_id="w", book_id=None, session_id="s", run_id="r",
                scope={"rootIds": [str(root)], "workspacePath": str(root)}, clock=FixedClock(),
                op_id="op-large-write",
            )
            with self.assertRaises(Invalid) as caught:
                registry.get("fs.write")({"path": str(target), "text": "x" * (MAX_READ_BYTES + 1)}, ctx)
            self.assertEqual("file_too_large", caught.exception.code)
            self.assertFalse(target.exists())

    def test_windows_termination_targets_the_process_tree(self):
        process = mock.Mock()
        process.poll.return_value = None
        process.pid = 123
        with mock.patch.object(shell_tools.os, "name", "nt"), \
                mock.patch.object(shell_tools.subprocess, "run") as taskkill:
            shell_tools._kill_group(process)
        taskkill.assert_called_once()
        self.assertEqual(["taskkill", "/PID", "123", "/T", "/F"], taskkill.call_args.args[0])
        process.kill.assert_called_once()


if __name__ == "__main__":
    unittest.main()
