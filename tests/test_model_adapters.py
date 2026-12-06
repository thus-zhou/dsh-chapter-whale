import json
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from cw_adapters.models.openai_compatible import OpenAICompatibleModel  # noqa: E402
from cw_adapters.models.usage_normalize import dsh_split_usage, openai_usage  # noqa: E402
from cw_adapters.secrets.vault import ScryptCodec, SecretVault  # noqa: E402
from cw_adapters.sqlite.workspace import WorkspaceDatabase  # noqa: E402
from cw_core.ports.clock import FixedClock  # noqa: E402
from cw_core.ports.model import Binding, ModelRequest  # noqa: E402


class _StreamHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length))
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

    def test_stream_text_tool_calls_and_usage(self):
        model = OpenAICompatibleModel(provider_id="compat", base_url=self.base, api_key="sk-test",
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

    def test_dsh_usage_does_not_double_count_cache(self):
        parts = dsh_split_usage({"inputTokens": 100, "cacheReadTokens": 40, "outputTokens": 20})
        self.assertEqual(100, parts["uncachedInput"])

    def test_openai_usage_without_cache(self):
        parts = openai_usage({"prompt_tokens": 50, "completion_tokens": 10})
        self.assertEqual(50, parts["uncachedInput"])
        self.assertIsNone(parts["cacheRead"])

    def test_secret_vault_roundtrip_and_tamper(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db = WorkspaceDatabase(Path(tmp.name) / "ws.sqlite3")
        self.addCleanup(db.close)
        vault = SecretVault(db, FixedClock(), codec=ScryptCodec("pass", b"salt" * 4))
        ref = vault.put("sk-secret-value")
        self.assertEqual("sk-secret-value", vault.reveal(ref))
        row = db.one("SELECT * FROM secrets WHERE secret_ref=?", (ref,))
        self.assertNotIn("sk-secret-value", row["cipher"])
        tampered = row["cipher"][:-4] + "AAAA"
        db.execute("UPDATE secrets SET cipher=? WHERE secret_ref=?", (tampered, ref))
        with self.assertRaises(Exception):
            vault.reveal(ref)


if __name__ == "__main__":
    unittest.main()
