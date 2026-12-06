import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from cw_adapters.documents.text import register_document_tools  # noqa: E402
from cw_adapters.os_tools.fs import register_fs_tools  # noqa: E402
from cw_adapters.os_tools.shell import register_shell_tools  # noqa: E402
from cw_adapters.web.search import StaticSearchProvider  # noqa: E402
from cw_adapters.web.tools import register_web_tools  # noqa: E402
from cw_core.agent.registry import ToolContext, ToolRegistry  # noqa: E402
from cw_core.errors import CapabilityUnavailable, Forbidden, Invalid  # noqa: E402
from cw_core.ports.clock import FixedClock  # noqa: E402


class ToolTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "book"
        self.root.mkdir()
        self.registry = ToolRegistry()
        register_fs_tools(self.registry)
        register_document_tools(self.registry)
        register_shell_tools(self.registry)
        register_web_tools(self.registry)
        self.ctx = ToolContext(workspace_id="ws", book_id="bk", session_id="ses", run_id="run",
                               scope={"workspaceId": "ws", "bookId": "bk", "rootIds": [str(self.root)]},
                               clock=FixedClock(), services={"search": StaticSearchProvider([
                                   {"title": "网文节奏", "snippet": "开篇三章", "url": "https://example.test/a"},
                               ])},
                               op_id="op_1", call_id="call_1")

    def tearDown(self):
        self.tmp.cleanup()

    def test_write_then_read_roundtrip(self):
        target = str(self.root / "a.txt")
        self.registry.get("fs.write")({"path": target, "text": "正文"}, self.ctx)
        result = self.registry.get("fs.read")({"path": target}, self.ctx)
        self.assertEqual("正文", result["text"])

    def test_path_escape_is_forbidden(self):
        with self.assertRaises(Forbidden):
            self.registry.get("fs.read")({"path": str(self.root.parent / "secret.txt")}, self.ctx)
        with self.assertRaises(Invalid):
            self.registry.get("fs.read")({"path": "relative/path.txt"}, self.ctx)

    def test_trash_is_recoverable(self):
        target = self.root / "old.txt"
        target.write_text("x", encoding="utf-8")
        result = self.registry.get("fs.trash")({"path": str(target)}, self.ctx)
        self.assertFalse(target.exists())
        self.assertTrue(Path(result["recoverableAt"]).exists())

    def test_docx_export_and_import(self):
        path = str(self.root / "chapter.docx")
        self.registry.get("doc.export")({"path": path, "text": "第一段\n第二段 & 符号"}, self.ctx)
        imported = self.registry.get("doc.import")({"path": path}, self.ctx)
        self.assertIn("第一段", imported["text"])
        self.assertIn("& 符号", imported["text"])
        self.assertIn("paragraph", [block["type"] for block in imported["blocks"]])

    def test_script_hash_change_is_refused(self):
        script = self.root / "job.py"
        script.write_text("print('ok')", encoding="utf-8")
        import hashlib

        digest = hashlib.sha256(script.read_bytes()).hexdigest()
        out = self.registry.get("os.run_script")({"path": str(script), "argv": [sys.executable],
                                                  "sha256": digest}, self.ctx)
        self.assertEqual(0, out["exitCode"])
        script.write_text("print('changed')", encoding="utf-8")
        with self.assertRaises(Forbidden):
            self.registry.get("os.run_script")({"path": str(script), "argv": [sys.executable],
                                                "sha256": digest}, self.ctx)

    def test_shell_nonzero_and_timeout(self):
        out = self.registry.get("os.shell")({"command": "python3 -c \"import sys; sys.exit(3)\"",
                                             "cwd": str(self.root)}, self.ctx)
        self.assertEqual(3, out["exitCode"])
        slow = self.registry.get("os.shell")({"command": "python3 -c \"import time; time.sleep(5)\"",
                                              "cwd": str(self.root), "timeoutMs": 1000}, self.ctx)
        self.assertTrue(slow["timedOut"])

    def test_search_requires_provider_and_returns_sources(self):
        result = self.registry.get("web.search")({"query": "节奏"}, self.ctx)
        self.assertEqual("static-fixture", result["source"])
        self.assertEqual(1, len(result["results"]))
        ctx = ToolContext(workspace_id="ws", book_id="bk", session_id="s", run_id="r",
                          scope={"workspaceId": "ws", "rootIds": [str(self.root)]}, clock=FixedClock(),
                          services={})
        with self.assertRaises(CapabilityUnavailable):
            self.registry.get("web.search")({"query": "x"}, ctx)


if __name__ == "__main__":
    unittest.main()
