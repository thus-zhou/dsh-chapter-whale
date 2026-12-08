import json
import os
import stat
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from cw_adapters.models.openai_compatible import OpenAICompatibleModel  # noqa: E402
from cw_adapters.models.profiles import build_openai_compatible, catalog_from_db  # noqa: E402
from cw_adapters.models.usage_normalize import dsh_split_usage, openai_usage  # noqa: E402
from cw_adapters.secrets.dpapi import DPAPICodec  # noqa: E402
from cw_adapters.secrets.keychain import KeychainCodec  # noqa: E402
from cw_adapters.secrets.vault import (  # noqa: E402
    ScryptCodec,
    ScryptFileCodec,
    SecretResolver,
    SecretVault,
    bind_provider_secret,
    build_secret_vault,
    provider_secret_ref,
)
from cw_adapters.sqlite.workspace import WorkspaceDatabase  # noqa: E402
from cw_core.errors import CapabilityUnavailable, Forbidden, Invalid  # noqa: E402
from cw_core.models.pricing import Price, Usage, usage_charge  # noqa: E402
from cw_core.ports.clock import FixedClock  # noqa: E402
from cw_core.ports.model import Binding, ModelRequest  # noqa: E402


class _StreamHandler(BaseHTTPRequestHandler):
    last_body = None
    last_auth = None

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length))
        type(self).last_body = body
        type(self).last_auth = self.headers.get("Authorization")
        assert body["stream"] is True
        chunks = [
            {"choices": [{"delta": {"content": "你好"}}]},
            {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "call_1",
                                                    "function": {"name": "fs__read", "arguments": "{\"path\":"}}]}}]},
            {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": "\"/tmp/x\"}"}}]}}]},
            {"choices": [{"delta": {}}], "usage": {"prompt_tokens": 100, "completion_tokens": 20,
                                                    "prompt_tokens_details": {"cached_tokens": 30},
                                                    "completion_tokens_details": {"reasoning_tokens": 5}}},
        ]
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for chunk in chunks:
            self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
        self.wfile.write(b"data: [DONE]\n\n")

    def log_message(self, *args):
        pass


class AdapterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), _StreamHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def setUp(self):
        _StreamHandler.last_body = None
        _StreamHandler.last_auth = None

    def test_stream_text_tool_calls_and_usage(self):
        model = OpenAICompatibleModel(provider_id="compat", base_url=self.base, api_key="test-key",
                                      model_catalog=[{"modelId": "m1"}])
        request = ModelRequest(binding=Binding("compat", "m1"), messages=[{"role": "user", "content": "hi"}],
                               tools=[{"type": "function", "function": {"name": "fs__read"}}])
        events = list(model.stream(request))
        text = "".join(event.text for event in events if event.type == "text_delta")
        self.assertEqual("你好", text)
        calls = [event.tool_call for event in events if event.type == "tool_call_delta"]
        self.assertEqual("call_1", calls[0]["id"])
        self.assertEqual({"path": "/tmp/x"}, json.loads(calls[0]["arguments"]))
        usage = next(event.usage for event in events if event.type == "usage")
        self.assertEqual(70, usage["uncachedInput"])
        self.assertEqual(30, usage["cacheRead"])
        self.assertEqual(20, usage["outputTotal"])
        self.assertEqual(5, usage["reasoning"])
        self.assertIs(True, usage["reasoningIncludedInOutput"])
        self.assertEqual("Bearer test-key", _StreamHandler.last_auth)

    def test_effort_is_sent_to_the_provider_and_auto_is_omitted(self):
        model = OpenAICompatibleModel(provider_id="compat", base_url=self.base, api_key="test-key",
                                      model_catalog=[{"modelId": "m1"}])
        list(model.stream(ModelRequest(binding=Binding("compat", "m1"), messages=[], effort="high")))
        self.assertEqual("high", _StreamHandler.last_body["reasoning_effort"])
        list(model.stream(ModelRequest(binding=Binding("compat", "m1"), messages=[], effort="auto")))
        self.assertNotIn("reasoning_effort", _StreamHandler.last_body)

    def test_capabilities_only_claim_efforts_the_adapter_can_send(self):
        model = OpenAICompatibleModel(provider_id="compat", base_url=self.base, api_key="k",
                                      model_catalog=[{"modelId": "m1"}])
        self.assertEqual(["auto", "low", "medium", "high"], model.capabilities(Binding("compat", "m1"))["efforts"])
        profiled = OpenAICompatibleModel(
            provider_id="compat", base_url=self.base, api_key="k",
            model_catalog=[{"modelId": "m2", "efforts": ["auto", "medium"]}],
        )
        self.assertEqual(["auto", "medium"], profiled.capabilities(Binding("compat", "m2"))["efforts"])
        plain = OpenAICompatibleModel(provider_id="compat", base_url=self.base, api_key="k",
                                      model_catalog=[{"modelId": "m1"}], effort_field=None)
        self.assertEqual(["auto"], plain.capabilities(Binding("compat", "m1"))["efforts"])

    def test_model_profile_controls_reasoning_inclusion(self):
        model = OpenAICompatibleModel(provider_id="compat", base_url=self.base, api_key="k",
                                      model_catalog=[{"modelId": "m1"}],
                                      reasoning_included_in_output=False)
        events = list(model.stream(ModelRequest(binding=Binding("compat", "m1"), messages=[])))
        usage = next(event.usage for event in events if event.type == "usage")
        self.assertIs(False, usage["reasoningIncludedInOutput"])

    def test_dsh_usage_does_not_double_count_cache(self):
        parts = dsh_split_usage({"inputTokens": 100, "cacheReadTokens": 40, "outputTokens": 20})
        self.assertEqual(100, parts["uncachedInput"])

    def test_deepseek_cache_hits_count_as_cache_reads(self):
        parts = openai_usage({"prompt_tokens": 100, "completion_tokens": 20,
                              "prompt_cache_hit_tokens": 60, "prompt_cache_miss_tokens": 40})
        self.assertEqual((40, 60), (parts["uncachedInput"], parts["cacheRead"]))

    def test_openai_usage_without_cache_defaults_to_inclusive_reasoning(self):
        parts = openai_usage({"prompt_tokens": 50, "completion_tokens": 10})
        self.assertEqual(50, parts["uncachedInput"])
        self.assertIsNone(parts["cacheRead"])
        self.assertIs(True, parts["reasoningIncludedInOutput"])
        explicit = openai_usage({"prompt_tokens": 50, "completion_tokens": 10}, reasoning_included=False)
        self.assertIs(False, explicit["reasoningIncludedInOutput"])

    def test_negative_provider_counters_become_unknown_not_negative(self):
        parts = openai_usage({"prompt_tokens": -1, "completion_tokens": 10,
                              "completion_tokens_details": {"reasoning_tokens": -3}})
        self.assertIsNone(parts["uncachedInput"])
        self.assertIsNone(parts["reasoning"])

    def test_reasoning_usage_is_rated_without_a_separate_reasoning_rate(self):
        price = Price("p1", "compat", "m1", "2025-01-01T00:00:00.000000Z", None, "CNY", 1000000,
                      "2", "8", "0.5", None, None, (), None, 1)
        usage = openai_usage({"prompt_tokens": 1000, "completion_tokens": 100,
                              "prompt_tokens_details": {"cached_tokens": 200},
                              "completion_tokens_details": {"reasoning_tokens": 40}})
        charge = usage_charge(Usage(
            uncached_input=usage["uncachedInput"], cache_read=usage["cacheRead"], cache_write=None,
            output_total=usage["outputTotal"], reasoning=usage["reasoning"],
            reasoning_included_in_output=usage["reasoningIncludedInOutput"], source="reported",
        ), price)
        self.assertEqual("rated", charge["chargeKind"])
        self.assertEqual("0.0025", charge["amount"])

    def test_secret_vault_roundtrip_authorization_and_audit(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db = WorkspaceDatabase(Path(tmp.name) / "ws.sqlite3")
        self.addCleanup(db.close)
        vault = SecretVault(db, FixedClock(), codec=ScryptCodec("pass", b"salt" * 4))
        ref = vault.put("sk-test-value")
        self.assertEqual("sk-test-value", vault.reveal(ref, subject="author:local", scope="provider"))
        with self.assertRaises(Forbidden):
            vault.reveal(ref)
        self.assertEqual("denied", vault.audit_log[-1]["outcome"])
        self.assertEqual("allowed", vault.audit_log[-2]["outcome"])
        self.assertNotIn("sk-test-value", json.dumps(vault.audit_log))
        self.assertTrue(vault.redacted(ref)["present"])
        self.assertFalse(vault.redacted("sec_missing")["present"])
        row = db.one("SELECT * FROM secrets WHERE secret_ref=?", (ref,))
        self.assertNotIn("sk-test-value", row["cipher"])
        tampered = row["cipher"][:-4] + "AAAA"
        db.execute("UPDATE secrets SET cipher=? WHERE secret_ref=?", (tampered, ref))
        with self.assertRaises(Invalid):
            vault.reveal(ref, subject="author:local")

    def test_secret_vault_authorizer_can_deny_and_denial_is_audited(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db = WorkspaceDatabase(Path(tmp.name) / "ws.sqlite3")
        self.addCleanup(db.close)
        vault = SecretVault(db, FixedClock(), codec=ScryptCodec("pass", b"salt" * 4),
                            authorizer=lambda **kwargs: kwargs["subject"] == "author:local")
        ref = vault.put("sk-test-value")
        with self.assertRaises(Forbidden):
            vault.reveal(ref, subject="tool:model")
        self.assertEqual("denied", vault.audit_log[-1]["outcome"])

    def test_scrypt_file_codec_creates_a_0600_file_and_rejects_loose_permissions(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "secrets.key"
        if os.name == "nt":
            with self.assertRaises(CapabilityUnavailable):
                ScryptFileCodec(path)
            self.assertFalse(path.exists())
            return
        codec = ScryptFileCodec(path)
        self.assertEqual(0o600, stat.S_IMODE(path.stat().st_mode))
        cipher, nonce = codec.protect(b"payload")
        self.assertEqual(b"payload", codec.unprotect(cipher, nonce))
        os.chmod(path, 0o644)
        with self.assertRaises(Invalid):
            ScryptFileCodec(path)

    def test_platform_codecs_fail_closed_when_unavailable(self):
        if sys.platform.startswith("win") or sys.platform == "darwin":
            self.skipTest("platform-specific codec is available here")
        with self.assertRaises(CapabilityUnavailable):
            DPAPICodec()
        with self.assertRaises(CapabilityUnavailable):
            KeychainCodec()

    def test_build_vault_provider_binding_and_resolver(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db = WorkspaceDatabase(Path(tmp.name) / "ws.sqlite3")
        self.addCleanup(db.close)
        db.execute("INSERT INTO providers (provider_id, protocol, display_name) VALUES (?,?,?)",
                   ("compat", "openai-chat", "Compat"))
        vault = build_secret_vault(db, FixedClock(), tmp.name)
        ref = bind_provider_secret(db, vault, "compat", "sk-test-value")
        self.assertEqual(ref, provider_secret_ref(db, "compat"))
        self.assertNotIn("sk-test-value", json.dumps(dict(db.one(
            "SELECT * FROM providers WHERE provider_id='compat'"))))
        resolver = SecretResolver(vault)
        self.assertEqual("sk-test-value", resolver.resolve(ref))
        model = OpenAICompatibleModel(provider_id="compat", base_url=self.base, secret_ref=ref,
                                      secret_resolver=resolver, model_catalog=[{"modelId": "m1"}])
        list(model.stream(ModelRequest(binding=Binding("compat", "m1"), messages=[])))
        self.assertEqual("Bearer sk-test-value", _StreamHandler.last_auth)
        self.assertNotIn("sk-test-value", repr(model))

    def test_provider_and_model_profiles_drive_the_adapter(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db = WorkspaceDatabase(Path(tmp.name) / "ws.sqlite3")
        self.addCleanup(db.close)
        db.execute(
            "INSERT INTO providers (provider_id, protocol, display_name, base_url) VALUES (?,?,?,?)",
            ("compat", "openai-chat", "Compat", self.base),
        )
        db.execute(
            "INSERT INTO model_profiles (provider_id, model_id, efforts_json,"
            " reasoning_included_in_output) VALUES (?,?,?,?)",
            ("compat", "m1", '["auto","medium"]', 0),
        )
        catalog = catalog_from_db(db, "compat")
        self.assertEqual(["auto", "medium"], catalog[0]["efforts"])
        self.assertIs(False, catalog[0]["reasoningIncludedInOutput"])
        vault = build_secret_vault(db, FixedClock(), tmp.name)
        ref = bind_provider_secret(db, vault, "compat", "sk-test-value")
        model = build_openai_compatible(db, "compat", secret_resolver=SecretResolver(vault))
        self.assertEqual(ref, model.secret_ref)
        self.assertEqual(["auto", "medium"], model.capabilities(Binding("compat", "m1"))["efforts"])
        events = list(model.stream(ModelRequest(binding=Binding("compat", "m1"), messages=[])))
        usage = next(event.usage for event in events if event.type == "usage")
        self.assertIs(False, usage["reasoningIncludedInOutput"])
        self.assertEqual("Bearer sk-test-value", _StreamHandler.last_auth)

    def test_adapter_without_key_or_secret_ref_fails_closed(self):
        model = OpenAICompatibleModel(provider_id="compat", base_url=self.base,
                                      model_catalog=[{"modelId": "m1"}])
        with self.assertRaises(CapabilityUnavailable):
            list(model.stream(ModelRequest(binding=Binding("compat", "m1"), messages=[])))


if __name__ == "__main__":
    unittest.main()
