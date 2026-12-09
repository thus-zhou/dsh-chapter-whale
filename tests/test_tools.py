import hashlib
import json
import os
import shutil
import socket
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from cw_adapters.documents import text as document_tools  # noqa: E402
from cw_adapters.documents.text import register_document_tools  # noqa: E402
from cw_adapters.os_tools import shell as shell_tools  # noqa: E402
from cw_adapters.os_tools.fs import register_fs_tools  # noqa: E402
from cw_adapters.os_tools.shell import register_shell_tools  # noqa: E402
from cw_adapters.web import tools as web_tools  # noqa: E402
from cw_adapters.web.search import StaticSearchProvider  # noqa: E402
from cw_adapters.web.tools import register_web_tools  # noqa: E402
from cw_adapters.workspace.locator import WorkspaceLocator  # noqa: E402
from cw_core.agent.registry import ToolContext, ToolRegistry  # noqa: E402
from cw_core.errors import CapabilityUnavailable, Forbidden, Invalid, ScopeUnenforceable  # noqa: E402
from cw_core.ports.clock import FixedClock  # noqa: E402

POSIX = os.name == "posix"


def _context(root, **overrides):
    values = {
        "workspace_id": "ws",
        "book_id": "bk",
        "session_id": "ses",
        "run_id": "run",
        "scope": {"workspaceId": "ws", "bookId": "bk", "rootIds": [str(root)]},
        "clock": FixedClock(),
        "services": {},
        "op_id": "op_1",
        "call_id": "call_1",
    }
    values.update(overrides)
    return ToolContext(**values)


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
        self.ctx = _context(self.root, services={"search": StaticSearchProvider([
            {"title": "网文节奏", "snippet": "开篇三章", "url": "https://example.test/a"},
        ])})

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
        digest = hashlib.sha256(script.read_bytes()).hexdigest()
        out = self.registry.get("os.run_script")({"path": str(script), "argv": [sys.executable],
                                                  "sha256": digest}, self.ctx)
        self.assertEqual(0, out["exitCode"])
        script.write_text("print('changed')", encoding="utf-8")
        with self.assertRaises(Forbidden):
            self.registry.get("os.run_script")({"path": str(script), "argv": [sys.executable],
                                                "sha256": digest}, self.ctx)

    def test_shell_nonzero_and_timeout(self):
        out = self.registry.get("os.shell")({"command": f"{sys.executable} -c \"import sys; sys.exit(3)\"",
                                             "cwd": str(self.root)}, self.ctx)
        self.assertEqual(3, out["exitCode"])
        slow = self.registry.get("os.shell")({"command": f"{sys.executable} -c \"import time; time.sleep(5)\"",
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


class ArgumentValidationTests(unittest.TestCase):
    """F12: malformed model args must raise ``Invalid``, never a bare Python error."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "book"
        self.root.mkdir()
        self.registry = ToolRegistry()
        register_fs_tools(self.registry)
        register_document_tools(self.registry)
        register_shell_tools(self.registry)
        register_web_tools(self.registry)
        self.ctx = _context(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_non_object_and_wrong_typed_arguments_become_invalid(self):
        with self.assertRaises(Invalid):
            self.registry.get("fs.read")({"path": 123}, self.ctx)
        with self.assertRaises(Invalid):
            self.registry.get("fs.read")(["not", "a", "dict"], self.ctx)
        with self.assertRaises(Invalid):
            self.registry.get("os.shell")({"command": 12345, "cwd": str(self.root)}, self.ctx)
        with self.assertRaises(Invalid):
            self.registry.get("doc.import")({"path": 7}, self.ctx)
        with self.assertRaises(Invalid):
            self.registry.get("web.fetch")({"url": 7}, _context(self.root, scope={"domainIds": ["example.com"]}))

    def test_web_fetch_scope_check_survives_bad_domain_ids_type(self):
        ctx = _context(self.root, scope={"rootIds": [str(self.root)], "domainIds": 42})
        with self.assertRaises(Forbidden):
            self.registry.get("web.fetch")({"url": "http://example.com/"}, ctx)


class FileToolHardeningTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.root = self.base / "book"
        self.root.mkdir()
        self.outside = self.base / "outside"
        self.outside.mkdir()
        self.registry = ToolRegistry()
        register_fs_tools(self.registry)
        register_document_tools(self.registry)
        self.ctx = _context(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_engine_state_is_read_only_for_file_tools(self):
        state = self.root / ".webnovel" / "batches"
        state.mkdir(parents=True)
        batch = state / "b.json"
        batch.write_text('{"status": "partial"}', encoding="utf-8")
        self.assertIn("partial", self.registry.get("fs.read")({"path": str(batch)}, self.ctx)["text"])
        attempts = [
            ("fs.write", {"path": str(batch), "text": "{}", "overwrite": True}),
            ("fs.write", {"path": str(state / "new.json"), "text": "{}"}),
            ("fs.mkdir", {"path": str(state / "x")}),
            ("fs.trash", {"path": str(batch)}),
            ("fs.move", {"source": str(batch), "destination": str(self.root / "b.json")}),
            ("fs.copy", {"source": str(self.root), "destination": str(state / "copy")}),
        ]
        for tool, args in attempts:
            with self.subTest(tool=tool), self.assertRaises(Forbidden):
                self.registry.get(tool)(args, self.ctx)
        self.assertEqual('{"status": "partial"}', batch.read_text(encoding="utf-8"))

    @unittest.skipUnless(POSIX, "posix symlink semantics")
    def test_write_does_not_follow_planted_temp_symlink(self):
        victim = self.outside / "pwn.txt"
        victim.write_text("ORIGINAL", encoding="utf-8")
        target = self.root / "victim.txt"
        os.symlink(victim, Path(str(target) + ".cwtmp"))
        self.registry.get("fs.write")({"path": str(target), "text": "SAFE", "overwrite": True}, self.ctx)
        self.assertEqual("ORIGINAL", victim.read_text(encoding="utf-8"))
        self.assertEqual("SAFE", target.read_text(encoding="utf-8"))

    @unittest.skipUnless(POSIX, "posix symlink semantics")
    def test_copy_refuses_symlink_that_escapes_the_root(self):
        source = self.root / "tree"
        (source / "sub").mkdir(parents=True)
        (source / "a.txt").write_text("A", encoding="utf-8")
        os.symlink(self.outside / "secret.txt", source / "escape.txt")
        (self.outside / "secret.txt").write_text("HOST-SECRET", encoding="utf-8")
        with self.assertRaises(Forbidden):
            self.registry.get("fs.copy")({"source": str(source), "destination": str(self.root / "copy")},
                                         self.ctx)
        self.assertFalse((self.root / "copy").exists())

    def test_directory_copy_is_manifest_verified(self):
        source = self.root / "tree"
        (source / "sub").mkdir(parents=True)
        (source / "a.txt").write_text("A", encoding="utf-8")
        (source / "sub" / "b.txt").write_text("B", encoding="utf-8")
        result = self.registry.get("fs.copy")({"source": str(source), "destination": str(self.root / "copy")},
                                              self.ctx)
        self.assertTrue(result["manifestVerified"])
        self.assertEqual(3, result["entries"])  # sub/, a.txt, sub/b.txt
        self.assertEqual("B", (self.root / "copy" / "sub" / "b.txt").read_text(encoding="utf-8"))

    def test_file_copy_reports_matching_digest(self):
        source = self.root / "a.txt"
        source.write_text("payload", encoding="utf-8")
        result = self.registry.get("fs.copy")({"source": str(source), "destination": str(self.root / "b.txt")},
                                              self.ctx)
        self.assertEqual(hashlib.sha256(b"payload").hexdigest(), result["sha256"])

    def test_copy_cannot_recurse_into_itself(self):
        source = self.root / "tree"
        source.mkdir()
        (source / "a.txt").write_text("A", encoding="utf-8")
        with self.assertRaises(Invalid):
            self.registry.get("fs.copy")({"source": str(source),
                                          "destination": str(source / "nested")}, self.ctx)

    def test_document_import_rejects_corrupt_docx(self):
        bad = self.root / "bad.docx"
        bad.write_bytes(b"not a zip")
        with self.assertRaises(Invalid):
            self.registry.get("doc.import")({"path": str(bad)}, self.ctx)

    def test_document_import_caps_declared_docx_expansion(self):
        big = self.root / "big.docx"
        with zipfile.ZipFile(big, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("word/document.xml",
                             "<w:document xmlns:w='x'><w:body/></w:document>" + "x" * (2 * 1024 * 1024))
        with mock.patch.object(document_tools, "MAX_EXPANDED", 1024 * 1024):
            with self.assertRaises(Invalid):
                self.registry.get("doc.import")({"path": str(big)}, self.ctx)

    def test_document_import_does_not_trust_forged_zip_sizes(self):
        forged = self.root / "forged.docx"
        with zipfile.ZipFile(forged, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("word/document.xml", "<a>" + "y" * 5000 + "</a>")
        data = bytearray(forged.read_bytes())
        central = data.find(b"PK\x01\x02")
        self.assertGreaterEqual(central, 0)
        data[central + 24:central + 28] = (100).to_bytes(4, "little")  # lie about the size
        forged.write_bytes(bytes(data))
        with self.assertRaises(Invalid):
            self.registry.get("doc.import")({"path": str(forged)}, self.ctx)

    def test_document_import_caps_text_reads(self):
        big = self.root / "big.txt"
        big.write_text("a" * (2 * 1024 * 1024), encoding="utf-8")
        with mock.patch.object(document_tools, "MAX_TEXT_BYTES", 1024 * 1024):
            with self.assertRaises(Invalid) as caught:
                self.registry.get("doc.import")({"path": str(big)}, self.ctx)
        self.assertEqual("file_too_large", caught.exception.code)

    def test_export_never_overwrites_internal_state(self):
        internal = self.root / ".chapterwhale"
        internal.mkdir()
        target = internal / "secrets.key"
        target.write_bytes(b"ORIGINAL-KEY")
        with self.assertRaises(Forbidden):
            self.registry.get("doc.export")({"path": str(target), "text": "覆盖"}, self.ctx)
        self.assertEqual(b"ORIGINAL-KEY", target.read_bytes())

    @unittest.skipUnless(POSIX, "posix symlink semantics")
    def test_export_does_not_follow_planted_temp_symlink(self):
        victim = self.outside / "export.txt"
        victim.write_text("ORIGINAL", encoding="utf-8")
        target = self.root / "chapter.txt"
        os.symlink(victim, Path(str(target) + ".cwtmp"))
        self.registry.get("doc.export")({"path": str(target), "text": "正文"}, self.ctx)
        self.assertEqual("ORIGINAL", victim.read_text(encoding="utf-8"))
        self.assertEqual("正文", target.read_text(encoding="utf-8"))


class ShellHardeningTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "book"
        self.root.mkdir()
        self.registry = ToolRegistry()
        register_shell_tools(self.registry)
        self.ctx = _context(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_timeout_is_clamped_to_the_spec_budget(self):
        self.assertEqual(60.0, shell_tools._timeout_seconds(999999999, 60000))
        self.assertEqual(1.0, shell_tools._timeout_seconds(10, 60000))
        self.assertEqual(60.0, shell_tools._timeout_seconds(None, 60000))
        with self.assertRaises(Invalid):
            shell_tools._timeout_seconds("soon", 60000)

    def test_shell_marks_itself_host_wide_and_refuses_root_enforcement(self):
        result = self.registry.get("os.shell")({"command": f"{sys.executable} -c \"print('x')\"",
                                                "cwd": str(self.root)}, self.ctx)
        self.assertTrue(result["hostWide"])
        self.assertFalse(result["scopeEnforced"])
        strict = _context(self.root, scope={"rootIds": [str(self.root)], "enforceRoots": True})
        with self.assertRaises(ScopeUnenforceable):
            self.registry.get("os.shell")({"command": f"{sys.executable} -c \"print('x')\"",
                                           "cwd": str(self.root)}, strict)

    def test_run_script_requires_a_hash(self):
        script = self.root / "job.py"
        script.write_text("print('ok')", encoding="utf-8")
        with self.assertRaises(Invalid):
            self.registry.get("os.run_script")({"path": str(script), "argv": [sys.executable]}, self.ctx)
        with self.assertRaises(Invalid):
            self.registry.get("os.run_script")({"path": str(script), "argv": [sys.executable],
                                                "sha256": "not-a-digest"}, self.ctx)

    def test_run_script_rejects_eval_style_argv(self):
        script = self.root / "job.py"
        script.write_text("print('ok')", encoding="utf-8")
        digest = hashlib.sha256(script.read_bytes()).hexdigest()
        for argv in ([sys.executable, "-c", "print('pwned')"], ["/bin/sh", "-c", "id"],
                     ["relative-interpreter"]):
            with self.assertRaises(Invalid):
                self.registry.get("os.run_script")({"path": str(script), "argv": argv, "sha256": digest},
                                                   self.ctx)

    @unittest.skipUnless(POSIX, "posix process groups")
    def test_timeout_kills_the_whole_process_group(self):
        ticker = self.root / "ticker.py"
        helper = self.root / "helper.py"
        tick = self.root / "tick.txt"
        ticker.write_text(
            "import time\n"
            f"while True:\n    open({str(tick)!r}, 'a').write('x')\n    time.sleep(0.05)\n",
            encoding="utf-8",
        )
        helper.write_text(
            "import subprocess, sys, time\n"
            f"subprocess.Popen([sys.executable, {str(ticker)!r}])\n"
            "time.sleep(60)\n",
            encoding="utf-8",
        )
        result = self.registry.get("os.shell")({"command": f"{sys.executable} {helper}",
                                                "cwd": str(self.root), "timeoutMs": 1000}, self.ctx)
        self.assertTrue(result["timedOut"])
        self.assertTrue(tick.exists())
        time.sleep(0.2)
        settled = tick.stat().st_size
        time.sleep(0.4)
        self.assertEqual(settled, tick.stat().st_size, "grandchild survived the process-group kill")

    def test_cancel_stops_a_running_command(self):
        class Token:
            def __init__(self):
                self.cancelled = False

        token = Token()
        timer = threading.Timer(0.4, setattr, args=(token, "cancelled", True))
        timer.start()
        try:
            started = time.monotonic()
            result = self.registry.get("os.shell")(
                {"command": f"{sys.executable} -c \"import time; time.sleep(30)\"", "cwd": str(self.root)},
                _context(self.root, cancel=token),
            )
            elapsed = time.monotonic() - started
        finally:
            timer.cancel()
        self.assertTrue(result["cancelled"])
        self.assertEqual(130, result["exitCode"])
        self.assertLess(elapsed, 5)


class WebFetchHardeningTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "book"
        self.root.mkdir()
        self.registry = ToolRegistry()
        register_web_tools(self.registry)
        self.fetch = self.registry.get("web.fetch")
        self._real_getaddrinfo = socket.getaddrinfo

    def tearDown(self):
        self.tmp.cleanup()

    def _ctx(self, domains=None):
        scope = {"rootIds": [str(self.root)]}
        if domains is not None:
            scope["domainIds"] = domains
        return _context(self.root, scope=scope)

    def _public_dns(self, host, port, *args, **kwargs):
        if host == "public.example":
            return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "",
                     ("8.8.8.8", port or 80))]
        return self._real_getaddrinfo(host, port, *args, **kwargs)

    def test_fetch_requires_an_explicit_allowlist(self):
        with self.assertRaises(Forbidden) as caught:
            self.fetch({"url": "https://example.com/"}, self._ctx())
        self.assertEqual("forbidden", caught.exception.code)
        with self.assertRaises(Forbidden):
            self.fetch({"url": "https://example.com/"}, self._ctx(["other.example"]))

    def test_fetch_blocks_loopback_even_when_allowlisted(self):
        requests = {"count": 0}

        from http.server import BaseHTTPRequestHandler, HTTPServer

        class Local(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                requests["count"] += 1
                self.send_response(200)
                self.send_header("Content-Length", "7")
                self.end_headers()
                self.wfile.write(b"SECRET!")

        server = HTTPServer(("127.0.0.1", 0), Local)
        port = server.server_port
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with self.assertRaises(Forbidden) as caught:
                self.fetch({"url": f"http://127.0.0.1:{port}/secret"}, self._ctx([f"127.0.0.1:{port}"]))
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)
        self.assertEqual("127.0.0.1", caught.exception.details.get("address"))
        self.assertEqual(0, requests["count"], "the SSRF request must never reach the socket")

    def test_fetch_blocks_the_metadata_address(self):
        with self.assertRaises(Forbidden) as caught:
            self.fetch({"url": "http://169.254.169.254/latest/meta-data/"},
                       self._ctx(["169.254.169.254"]))
        self.assertEqual("169.254.169.254", caught.exception.details.get("address"))

    def test_fetch_rejects_names_that_resolve_to_loopback(self):
        def rebinding(host, port, *args, **kwargs):
            if host == "evil.example":
                return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "",
                         ("127.0.0.1", port or 80))]
            return self._real_getaddrinfo(host, port, *args, **kwargs)

        with mock.patch.object(web_tools.socket, "getaddrinfo", rebinding):
            with self.assertRaises(Forbidden) as caught:
                self.fetch({"url": "http://evil.example/x"}, self._ctx(["evil.example"]))
        self.assertEqual("127.0.0.1", caught.exception.details.get("address"))

    def test_each_redirect_hop_is_validated(self):
        def redirect_once(url, host, port, addresses, timeout):
            raise web_tools._Redirect("http://169.254.169.254/latest/meta-data/", 302)

        with mock.patch.object(web_tools.socket, "getaddrinfo", self._public_dns), \
                mock.patch.object(web_tools, "_request_once", redirect_once):
            with self.assertRaises(Forbidden) as caught:
                self.fetch({"url": "http://public.example/page"},
                           self._ctx(["public.example", "169.254.169.254"]))
        self.assertEqual("169.254.169.254", caught.exception.details.get("host"))

    def test_redirect_is_turned_into_a_validatable_hop(self):
        from http.server import BaseHTTPRequestHandler, HTTPServer

        class Local(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                self.send_response(302)
                self.send_header("Location", "/next")
                self.send_header("Content-Length", "0")
                self.end_headers()

        server = HTTPServer(("127.0.0.1", 0), Local)
        port = server.server_port
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with self.assertRaises(web_tools._Redirect) as caught:
                web_tools._request_once(f"http://127.0.0.1:{port}/start", "127.0.0.1", port,
                                        ["127.0.0.1"], 5)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)
        self.assertEqual("/next", caught.exception.location)
        self.assertEqual(302, caught.exception.status)

    def test_allowed_redirect_is_followed(self):
        calls = {"n": 0}

        def redirect_then_body(url, host, port, addresses, timeout):
            calls["n"] += 1
            if calls["n"] == 1:
                raise web_tools._Redirect("http://public.example/next", 302)
            return {"status": 200, "body": b"<html><title>Hello</title><body>World</body></html>",
                    "url": "http://public.example/next"}

        with mock.patch.object(web_tools.socket, "getaddrinfo", self._public_dns), \
                mock.patch.object(web_tools, "_request_once", redirect_then_body):
            result = self.fetch({"url": "http://public.example/page"}, self._ctx(["public.example"]))
        self.assertEqual("http://public.example/next", result["url"])
        self.assertEqual("Hello", result["title"])
        self.assertIn("World", result["text"])
        self.assertEqual(2, calls["n"])


class WorkspaceLocatorTests(unittest.TestCase):
    def _workspace_with_registry(self, rows):
        base = Path(tempfile.mkdtemp(prefix="cw-locator-test-"))
        self.addCleanup(shutil.rmtree, base, True)
        workspace = base / "workspace"
        workspace.mkdir()
        outside = base / "outside"
        (outside / ".webnovel").mkdir(parents=True)
        (outside / ".webnovel" / "state.json").write_text(json.dumps({"title": "OUTSIDE-BOOK"}),
                                                          encoding="utf-8")
        missing = base / "missing-book"
        database = workspace / "integration_data" / "manager.sqlite3"
        database.parent.mkdir()
        connection = sqlite3.connect(database)
        try:
            connection.execute("CREATE TABLE projects (id TEXT PRIMARY KEY, path TEXT)")
            connection.executemany("INSERT INTO projects VALUES (?, ?)", rows(workspace, outside, missing))
            connection.commit()
        finally:
            connection.close()
        return base, workspace, outside, missing

    def test_registry_paths_outside_the_workspace_are_rejected(self):
        base, workspace, outside, missing = self._workspace_with_registry(lambda ws, out, miss: [
            ("p1", "../outside"),
            ("p2", str(out)),
            ("p3", str(miss)),
        ])
        locator = WorkspaceLocator(workspace, environ={})
        books = locator.books()
        self.assertEqual(["p3"], [book.legacy_project_id for book in books])
        self.assertTrue(books[0].external)
        self.assertFalse(books[0].exists)
        self.assertNotIn("OUTSIDE-BOOK", {book.title for book in books})
        codes = [item["code"] for item in locator.unresolved()]
        self.assertEqual(2, codes.count("registry_path_outside_workspace"))

    def test_confirmed_external_root_is_honoured(self):
        base, workspace, outside, missing = self._workspace_with_registry(lambda ws, out, miss: [
            ("p1", str(out)),
        ])
        locator = WorkspaceLocator(workspace, environ={}, external_roots=[base])
        books = locator.books()
        self.assertEqual(1, len(books))
        self.assertTrue(books[0].external)
        self.assertEqual("OUTSIDE-BOOK", books[0].title)
        self.assertEqual([], locator.unresolved())

    def test_confirmation_file_inside_the_workspace_is_not_author_consent(self):
        base, workspace, outside, missing = self._workspace_with_registry(lambda ws, out, miss: [
            ("p1", str(out)),
        ])
        confirmation = workspace / ".chapterwhale" / "external-roots.json"
        confirmation.parent.mkdir()
        confirmation.write_text(json.dumps({"externalRoots": [str(base)]}), encoding="utf-8")
        locator = WorkspaceLocator(workspace, environ={})
        self.assertEqual([], locator.books())
        self.assertEqual(["registry_path_outside_workspace"],
                         [item["code"] for item in locator.unresolved()])


if __name__ == "__main__":
    unittest.main()
