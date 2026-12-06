"""Partition 3 (v6) security & reliability audit regression tests."""
from __future__ import annotations

import ast
import asyncio
import hashlib
import hmac
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from datetime import datetime, timezone
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = REPO_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

OWNED_FILES = [
    "backend/manager/app.py",
    "backend/manager/api_v08.py",
    "backend/manager/api_v085.py",
    "backend/manager/api_v09.py",
    "backend/manager/worker.py",
    "backend/manager/ai_tools.py",
    "backend/manager/device_access.py",
    "backend/manager/provider_api.py",
    "backend/manager/runtime_health.py",
    "backend/manager/job_progress.py",
    "backend/manager/upgrade.py",
    "backend/manager/role_checks.py",
    "backend/fanqie_auto_publish/login.py",
    "backend/fanqie_auto_publish/publish.py",
    "backend/fanqie_auto_publish/publication_safety.py",
]


class Partition3SyntaxAndHygieneTests(unittest.TestCase):
    def test_all_owned_files_parse_clean_utf8_lf_no_trailing_whitespace(self):
        for rel in OWNED_FILES:
            path = REPO_ROOT / rel
            raw = path.read_bytes()
            self.assertNotIn(b"\r", raw, f"CR found in {rel}")
            text = raw.decode("utf-8")
            ast.parse(text, filename=str(path))
            for idx, line in enumerate(text.splitlines(), start=1):
                self.assertEqual(
                    line,
                    line.rstrip(" \t"),
                    f"Trailing whitespace in {rel}:{idx}",
                )

    def test_non_get_api_routes_match_index_js_write_routes(self):
        """Ensure no unwhitelisted non-GET /api/* route was introduced."""
        index_text = (REPO_ROOT / "index.js").read_text(encoding="utf-8")
        route_files = [
            "backend/manager/app.py",
            "backend/manager/api_v08.py",
            "backend/manager/api_v085.py",
            "backend/manager/api_v09.py",
            "backend/manager/device_access.py",
            "backend/manager/provider_api.py",
            "backend/manager/role_checks.py",
        ]
        for rel in route_files:
            tree = ast.parse((REPO_ROOT / rel).read_text(encoding="utf-8"), filename=rel)
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    for dec in node.decorator_list:
                        if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute):
                            method = dec.func.attr.upper()
                            if method in {"POST", "PUT", "PATCH", "DELETE"} and dec.args:
                                arg0 = dec.args[0]
                                if isinstance(arg0, ast.Constant) and isinstance(arg0.value, str):
                                    route = arg0.value
                                    if route.startswith("/api/"):
                                        # Static prefix check against index.js
                                        prefix = route.split("{", 1)[0]
                                        self.assertIn(prefix, index_text, f"Route {method} {route} missing from index.js")


class P1SecurityAndEngineTests(unittest.TestCase):
    def test_health_proves_configured_author_channel_only_for_valid_local_challenge(self):
        from fastapi.testclient import TestClient
        from manager.app import create_app

        token = "isolated-credential"
        nonce = "7d" * 16
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {"CHAPTER_WHALE_AUTHOR_TOKEN": token}):
            app = create_app(db_path=Path(temp) / "manager.sqlite3", start_dispatcher=False)
            with TestClient(app) as client:
                self.assertNotIn("author_proof", client.get("/api/health").json())
                self.assertNotIn("author_proof", client.get("/api/health", params={"author_probe": "bad"}).json())
                declared = client.get("/api/health", params={"author_probe": nonce}).json()
                message = f"chapter-whale-author-probe-v1\n{declared['startup_id']}\n{nonce}".encode("utf-8")
                self.assertEqual(declared["author_proof"], hmac.new(token.encode("utf-8"), message, hashlib.sha256).hexdigest())
                self.assertNotIn(token, json.dumps(declared))

    def test_p3_c01_author_channel_loopback_and_token(self):
        from manager import api_v085

        self.assertTrue(api_v085.is_loopback_host("127.0.0.1"))
        self.assertTrue(api_v085.is_loopback_host("::1"))
        self.assertTrue(api_v085.is_loopback_host("testclient"))
        self.assertFalse(api_v085.is_loopback_host("192.168.1.50"))
        self.assertFalse(api_v085.is_loopback_host("100.64.0.5"))

        # Legacy static header allowed ONLY on loopback when token unset
        self.assertTrue(api_v085.verify_author_channel({"x-novel-author": "1"}, "127.0.0.1", expected_token=""))
        self.assertFalse(api_v085.verify_author_channel({"x-novel-author": "1"}, "192.168.1.50", expected_token=""))

        # High-entropy token mode rejects static header and enforces exact token
        self.assertFalse(
            api_v085.verify_author_channel({"x-novel-author": "1"}, "127.0.0.1", expected_token="secret-tok-xyz")
        )
        self.assertFalse(
            api_v085.verify_author_channel(
                {"x-novel-author-token": "wrong"}, "127.0.0.1", expected_token="secret-tok-xyz"
            )
        )
        self.assertTrue(
            api_v085.verify_author_channel(
                {"x-novel-author-token": "secret-tok-xyz"}, "127.0.0.1", expected_token="secret-tok-xyz"
            )
        )
        self.assertFalse(
            api_v085.verify_author_channel(
                {"x-novel-author-token": "secret-tok-xyz"}, "192.168.1.50", expected_token="secret-tok-xyz"
            )
        )

    def test_p3_c02_worker_consumes_task_queue_complete_and_fail(self):
        from integration import concurrent_engine
        from manager import worker

        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "book"
            (project / ".webnovel").mkdir(parents=True)
            t1 = concurrent_engine.submit(project, {"action": "noop"}, task_id="task-ok-1")
            t2 = concurrent_engine.submit(project, {"action": "unsupported_op"}, task_id="task-fail-1")
            self.assertEqual(t1["state"], "pending")
            self.assertEqual(t2["state"], "pending")

            res1 = worker.process_one_task(project, owner="worker-test")
            self.assertTrue(res1["claimed"])
            self.assertEqual(res1["task_id"], "task-ok-1")
            self.assertEqual(res1["status"], "completed")
            self.assertEqual(concurrent_engine.get(project, "task-ok-1")["state"], "completed")

            res2 = worker.process_one_task(project, owner="worker-test", max_attempts=1)
            self.assertTrue(res2["claimed"])
            self.assertEqual(res2["task_id"], "task-fail-1")
            self.assertEqual(res2["status"], "failed")
            self.assertIn(concurrent_engine.get(project, "task-fail-1")["state"], {"failed", "dead_letter", "pending"})

            idle = worker.process_one_task(project, owner="worker-test")
            self.assertFalse(idle["claimed"])
            self.assertEqual(idle["status"], "idle")

    def test_p3_c03_ai_tools_ssrf_port_and_dns_fail_closed(self):
        from manager import ai_tools

        # Remote caller blocked from probing loopback
        with self.assertRaises(ValueError):
            ai_tools._assert_no_ssrf("http://127.0.0.1:11434/v1", allow_loopback=False)

        # Arbitrary local port (e.g. SSH 22 or manager 8765) blocked for unregistered discovery
        with self.assertRaises(ValueError):
            ai_tools._assert_no_ssrf("http://127.0.0.1:22/v1", registered=False, allow_loopback=True)
        with self.assertRaises(ValueError):
            ai_tools._assert_no_ssrf("http://127.0.0.1:8765/v1", registered=False, allow_loopback=True)

        # Whitelisted local model port (Ollama 11434) allowed from loopback
        self.assertIsNone(ai_tools._assert_no_ssrf("http://127.0.0.1:11434/v1", registered=False, allow_loopback=True))

        # Fail-closed on DNS resolution error
        self.assertTrue(ai_tools._targets_private_network("nonexistent.invalid.domain.example.local"))

        # fake-ip 代理（Clash/mihomo）的 198.18.0.0/15 占位地址必须放行，否则远程模型接口全部被拒。
        import ipaddress
        self.assertFalse(ai_tools._is_private_or_special_ip(ipaddress.ip_address("198.18.0.7")))
        self.assertTrue(ai_tools._is_private_or_special_ip(ipaddress.ip_address("192.168.1.10")))
        self.assertTrue(ai_tools._is_private_or_special_ip(ipaddress.ip_address("169.254.169.254")))

    def test_p3_c04_artifact_still_valid_path_boundary_and_size(self):
        from manager import api_v085

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "project"
            root.mkdir()
            outside = Path(tmp) / "secret.txt"
            outside.write_text("top-secret", encoding="utf-8")

            inside = root / "chapter.txt"
            inside.write_bytes(b"hello world")
            sha = hashlib.sha256(b"hello world").hexdigest()

            # Valid in-project file with matching sha256
            self.assertTrue(
                api_v085.validate_artifact_file(
                    root,
                    {"artifact_path": "chapter.txt", "fingerprint_algo": "sha256", "artifact_sha256": sha},
                )
            )
            # Traversal outside project rejected
            self.assertFalse(api_v085.validate_artifact_file(root, {"artifact_path": "../secret.txt"}))
            self.assertFalse(api_v085.validate_artifact_file(root, {"artifact_path": str(outside)}))
            # Oversized file rejected
            self.assertFalse(api_v085.validate_artifact_file(root, {"artifact_path": "chapter.txt"}, max_bytes=4))
            # Symlink rejected
            link = root / "link.txt"
            try:
                link.symlink_to(inside)
            except (OSError, NotImplementedError) as error:
                if isinstance(error, OSError) and getattr(error, 'winerror', None) != 1314:
                    raise
                self.skipTest("当前环境不能创建符号链接")
            self.assertFalse(api_v085.validate_artifact_file(root, {"artifact_path": "link.txt"}))

    def test_p3_c05_cgnat_excluded_in_no_pairing_and_internal_notify_local(self):
        # Verify device_access logic via source/AST (since PairInput uses pydantic v2 pattern=)
        src = (REPO_ROOT / "backend/manager/device_access.py").read_text(encoding="utf-8")
        self.assertIn('CGNAT_NETWORK = ipaddress.ip_network("100.64.0.0/10")', src)
        self.assertIn("def __init__(self, hosts=(), port=8765, pairing_required=True):", src)
        self.assertIn("if is_cgnat(peer):", src)

        app_src = (REPO_ROOT / "backend/manager/app.py").read_text(encoding="utf-8")
        self.assertIn("device_pairing_required=True", app_src)
        idx = app_src.index("async def internal_events_notify")
        snippet = app_src[idx:idx + 400]
        self.assertIn("access.require_local(request)", snippet)


class P2AndP3FixTests(unittest.TestCase):
    def test_p3_c08_sse_connection_limiter(self):
        from manager import api_v085

        limiter = api_v085.SSEConnectionLimiter(max_total=3, max_per_ip=2)
        self.assertTrue(limiter.acquire("127.0.0.1"))
        self.assertTrue(limiter.acquire("127.0.0.1"))
        self.assertFalse(limiter.acquire("127.0.0.1"))  # per-IP limit hit
        self.assertTrue(limiter.acquire("192.168.1.2"))
        self.assertFalse(limiter.acquire("192.168.1.3"))  # total limit hit
        limiter.release("127.0.0.1")
        self.assertTrue(limiter.acquire("192.168.1.3"))

    def test_p3_c09_and_p3_c17_api_v09_idor_and_claim_bounds(self):
        from integration import concurrent_engine
        from manager import api_v09

        self.assertEqual(api_v09.parse_claim_bounds({"max_slots": 4, "max_attempts": 3}), (4, 3))
        self.assertEqual(api_v09.parse_claim_bounds({}), (4, concurrent_engine.MAX_ATTEMPTS))
        for bad in (
            {"max_slots": 0},
            {"max_slots": -1},
            {"max_slots": 33},
            {"max_slots": True},
            {"max_attempts": 0},
            {"max_attempts": 21},
            {"max_attempts": False},
        ):
            with self.assertRaises(concurrent_engine.SchedulerError):
                api_v09.parse_claim_bounds(bad)

        src = (REPO_ROOT / "backend/manager/api_v09.py").read_text(encoding="utf-8")
        idx = src.index("def directive_cost(")
        snippet = src[idx:idx + 500]
        self.assertIn("agent_room.get_directive", snippet)
        self.assertIn("directive_project_mismatch", snippet)

    def test_p3_c10_ai_tools_empty_key_redaction_no_corruption(self):
        from manager import ai_tools

        self.assertEqual(ai_tools._redact_secret("你好，世界！", ""), "你好，世界！")
        self.assertEqual(ai_tools._redact_secret("token sk-12345678 leaked", "sk-12345678"), "token [redacted] leaked")

    def test_p3_c11_provider_api_no_raw_exception_echo(self):
        src = (REPO_ROOT / "backend/manager/provider_api.py").read_text(encoding="utf-8")
        self.assertNotIn("str(exc)[:300]", src)
        self.assertIn("failure_info", src)

    def test_p3_c12_body_limit_middleware_disconnect_and_fast_reject(self):
        from manager.runtime_health import BodyLimitMiddleware

        async def dummy_app(scope, receive, send):
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b"ok", "more_body": False})

        mw = BodyLimitMiddleware(dummy_app, limit=10)

        # Case 1: http.disconnect sends BOTH start and body
        sent = []

        async def recv_disconnect():
            return {"type": "http.disconnect"}

        async def send_collect(msg):
            sent.append(msg)

        asyncio.run(mw({"type": "http", "method": "POST", "headers": []}, recv_disconnect, send_collect))
        types = [m["type"] for m in sent]
        self.assertEqual(types, ["http.response.start", "http.response.body"])
        self.assertEqual(sent[0]["status"], 499)

        # Case 2: oversized Content-Length fast-rejects 413 without calling receive()
        sent2 = []

        async def recv_should_not_run():
            raise AssertionError("receive should not be called when Content-Length exceeds limit")

        async def send_collect2(msg):
            sent2.append(msg)

        asyncio.run(
            mw(
                {"type": "http", "method": "POST", "headers": [(b"content-length", b"999")]},
                recv_should_not_run,
                send_collect2,
            )
        )
        self.assertEqual(sent2[0]["status"], 413)

    def test_p3_c13_job_progress_handles_empty_or_corrupt_db(self):
        from manager import job_progress

        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "proj"
            proj.mkdir()
            job = {"project": str(proj)}

            # 0-byte empty sqlite file
            empty_db = Path(tmp) / "empty.sqlite3"
            empty_db.write_bytes(b"")
            res1 = job_progress.read(job, empty_db, datetime.now(timezone.utc))
            self.assertNotIn("last_request", res1)

            # Corrupt JSON payload in usage_events
            bad_db = Path(tmp) / "bad.sqlite3"
            conn = sqlite3.connect(bad_db)
            conn.execute("CREATE TABLE usage_events (project TEXT, created_at TEXT, payload TEXT)")
            conn.execute("INSERT INTO usage_events VALUES (?, ?, ?)", (str(proj.resolve()), "2026-01-01", "{not-json"))
            conn.commit()
            conn.close()
            res2 = job_progress.read(job, bad_db, datetime.now(timezone.utc))
            self.assertNotIn("last_request", res2)

    def _playwright_stub(self):
        pw = ModuleType("playwright")
        pw_sync = ModuleType("playwright.sync_api")
        pw_sync.sync_playwright = lambda: None
        pw.sync_api = pw_sync
        return {"playwright": pw, "playwright.sync_api": pw_sync}

    def test_p3_c14_login_atomic_0600_and_cookie_validation(self):
        with patch.dict(sys.modules, self._playwright_stub()):
            from fanqie_auto_publish import login as login_mod

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "state.json"
            with self.assertRaises(RuntimeError):
                login_mod.save_storage_state_atomic(target, {"cookies": []})
            self.assertFalse(target.exists())

            login_mod.save_storage_state_atomic(target, {"cookies": [{"name": "sid", "value": "x"}]})
            self.assertTrue(target.is_file())
            if os.name != "nt":
                self.assertEqual(target.stat().st_mode & 0o777, 0o600)

    def test_p3_c15_publish_and_publication_safety(self):
        with patch.dict(sys.modules, self._playwright_stub()):
            from fanqie_auto_publish import publication_safety, publish

        dbg = publish._secure_debug_dir()
        self.assertTrue(dbg.is_absolute())
        self.assertEqual(publish._css_attr_escape('a"b\\c'), 'a\\"b\\\\c')

        with self.assertRaises(publication_safety.PublicationBlocked) as ctx:
            publication_safety.validate_origin_plan(
                {"schema": 1, "book": "b", "account": "a", "project": "   "},
                [],
                "b",
                "a",
            )
        self.assertEqual(str(ctx.exception), "origin_plan_project_missing")

        # Generalized qualification_contract_matches no longer hardcodes chapter != 51
        ps_src = (REPO_ROOT / "backend/fanqie_auto_publish/publication_safety.py").read_text(encoding="utf-8")
        self.assertNotIn("chapter!=51", ps_src)
        self.assertIn("f'{chapter:04d}.json'", ps_src)

    def test_p3_c16_upgrade_atomic_write_bytes(self):
        from manager import upgrade

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "maintenance.json"
            payload = b'{"state":"idle"}'
            upgrade._write_bytes_atomic(target, payload)
            self.assertEqual(target.read_bytes(), payload)

    def test_p3_c19_role_checks_resolves_each_candidate(self):
        src = (REPO_ROOT / "backend/manager/role_checks.py").read_text(encoding="utf-8")
        idx = src.index("for cand_model in probe_targets:")
        snippet = src[idx:idx + 400]
        self.assertIn("providers.resolve(cand_config, cand_config['default_binding'])", snippet)


if __name__ == "__main__":
    unittest.main()
