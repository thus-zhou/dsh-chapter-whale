import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

try:
    from fastapi.testclient import TestClient
except ImportError:  # pragma: no cover
    TestClient = None

from cw_adapters.models.fake import FakeModel  # noqa: E402
from cw_app.bootstrap import Application  # noqa: E402
from cw_core.ports.clock import FixedClock  # noqa: E402


@unittest.skipIf(TestClient is None, "fastapi is not installed in this interpreter")
class ApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.app = Application(self.tmp.name, clock=FixedClock(), model=FakeModel([{"text": "好的，已记录。"}]))
        from cw_adapters.api.server import create_app

        self.client = TestClient(create_app(self.app, author_token="tok_test"), base_url="http://127.0.0.1")
        self.client.headers.update({"Authorization": "Bearer tok_test"})
        book = self.client.post("/api/v1/books", json={"title": "测试书"}).json()
        self.book_id = book["bookId"]
        session = self.client.post("/api/v1/sessions", json={"bookId": self.book_id}).json()
        self.session_id = session["sessionId"]

    def tearDown(self):
        self.app.close()
        self.tmp.cleanup()

    def wait_for_pending(self):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            snapshot = self.client.get(f"/api/v1/sessions/{self.session_id}/snapshot").json()
            if snapshot.get("approvals"):
                return snapshot
            time.sleep(0.01)
        self.fail("timed out waiting for an asynchronous approval")

    def test_capabilities_and_books(self):
        caps = self.client.get("/api/v1/capabilities").json()
        self.assertEqual(1, caps["contractMajor"])
        books = self.client.get("/api/v1/books").json()["books"]
        self.assertEqual("测试书", books[0]["title"])

    def test_tampered_book_root_is_rejected(self):
        book = self.client.post("/api/v1/books", json={"title": "被篡改的书"}).json()
        self.app._books.pop(book["bookId"]).close()
        self.app.db.execute("UPDATE books SET root_path=? WHERE book_id=?",
                            ("/tmp/not-the-book", book["bookId"]))
        response = self.client.get(f"/api/v1/books/{book['bookId']}/chapters")
        self.assertEqual(403, response.status_code, response.text)

    def test_create_chapter_unblocks_the_writing_chain(self):
        created = self.client.post(f"/api/v1/books/{self.book_id}/chapters",
                                   json={"number": 1, "title": "第一章", "text": "开篇正文。"})
        self.assertEqual(200, created.status_code, created.text)
        chapter = created.json()
        self.assertEqual(1, chapter["number"])
        self.assertEqual("第一章", chapter["title"])
        self.assertTrue(chapter["currentVersionId"])
        listed = self.client.get(f"/api/v1/books/{self.book_id}/chapters").json()["chapters"]
        self.assertEqual([1], [item["number"] for item in listed])
        duplicate = self.client.post(f"/api/v1/books/{self.book_id}/chapters",
                                     json={"number": 1, "title": "重复"})
        self.assertEqual(409, duplicate.status_code, duplicate.text)

    def test_turn_is_idempotent(self):
        body = {"clientMessageId": "m1", "text": "你好"}
        first = self.client.post(f"/api/v1/sessions/{self.session_id}/turns", json=body)
        self.assertEqual(202, first.status_code)
        second = self.client.post(f"/api/v1/sessions/{self.session_id}/turns", json=body).json()
        self.assertTrue(second.get("deduped"))
        snapshot = self.client.get(f"/api/v1/sessions/{self.session_id}/snapshot").json()
        self.assertEqual(1, len([m for m in snapshot["messages"] if m["role"] == "user"]))

    def test_approval_requires_author_channel(self):
        response = self.client.post("/api/v1/approvals/unknown/decision",
                                    json={"decision": "allow", "nonce": "x"},
                                    headers={"Authorization": "Bearer wrong"})
        self.assertEqual(403, response.status_code)

    def test_every_route_requires_author_token(self):
        anonymous = TestClient(self.client.app, base_url="http://127.0.0.1")
        self.assertEqual(403, anonymous.get("/api/v1/books").status_code)
        self.assertEqual(403, anonymous.post("/api/v1/books", json={"title": "x"}).status_code)
        self.assertEqual(403, anonymous.get("/api/v1/costs").status_code)
        self.assertEqual(403, anonymous.get(f"/api/v1/sessions/{self.session_id}/snapshot").status_code)
        self.assertEqual(200, anonymous.get("/api/v1/capabilities").status_code)
        self.assertEqual(403, anonymous.get("/api/v1/auth/session").status_code)
        self.assertNotIn("token", anonymous.get("/api/v1/auth/session").json())

    def test_host_header_must_be_loopback(self):
        response = self.client.get("/api/v1/books", headers={"Host": "attacker.example"})
        self.assertEqual(403, response.status_code)

    def test_price_upsert_and_costs(self):
        saved = self.client.put("/api/v1/providers/compat/prices", json={
            "modelId": "model-a", "expectedRev": 0, "currency": "CNY", "input": "2", "output": "8"}).json()
        self.assertEqual(1, saved["rev"])
        costs = self.client.get("/api/v1/costs", params={"bookId": self.book_id}).json()
        self.assertEqual("day", costs["groupBy"])

    def test_security_headers_on_api(self):
        response = self.client.get(f"/api/v1/sessions/{self.session_id}/snapshot")
        self.assertEqual("DENY", response.headers["x-frame-options"])
        self.assertIn("frame-ancestors 'none'", response.headers["content-security-policy"])
        self.assertEqual("no-store", response.headers["cache-control"])

    def test_pending_approval_is_in_snapshot_and_decision_needs_no_client_nonce(self):
        target = str(self.app._books[self.book_id].root / "note.txt")
        self.app.loop.model = FakeModel([
            {"toolCalls": [{"name": "fs.write", "args": {"path": target, "text": "hello"}}]},
            {"text": "完成"},
        ])
        turn = self.client.post(f"/api/v1/sessions/{self.session_id}/turns",
                                json={"clientMessageId": "approval-1", "text": "写文件"}).json()
        self.assertEqual("queued", turn["state"])
        snapshot = self.wait_for_pending()
        # The approval row can be visible a moment before its journal event.
        deadline = time.monotonic() + 3
        kinds = []
        while time.monotonic() < deadline and "approval.requested" not in kinds:
            kinds = [event["type"] for event in self.app.events(self.session_id, 0)]
            time.sleep(0.01)
        self.assertIn("approval.requested", kinds)
        self.assertNotIn("approval.required", kinds)
        self.assertEqual(1, len(snapshot["approvals"]))
        approval = snapshot["approvals"][0]
        self.assertEqual("pending", approval["status"])
        self.assertEqual("R1", approval["risk"])
        self.assertIsInstance(approval["scope"], str)
        self.assertNotIn("nonce", approval)
        self.assertIn("note.txt", approval["preview"])
        decided = self.client.post(f"/api/v1/approvals/{approval['approvalId']}/decision",
                                   json={"decision": "allow", "scopeChoice": "once",
                                         "expectedPolicyRev": approval["policyRev"]})
        self.assertEqual(200, decided.status_code, decided.text)
        self.assertEqual("allow", decided.json()["decision"])
        self.assertTrue(Path(target).exists())

    def test_deny_closes_the_waiting_run(self):
        target = str(self.app._books[self.book_id].root / "denied.txt")
        self.app.loop.model = FakeModel([
            {"toolCalls": [{"name": "fs.write", "args": {"path": target, "text": "no"}}]},
            {"text": "不会执行"},
        ])
        turn = self.client.post(f"/api/v1/sessions/{self.session_id}/turns",
                                json={"clientMessageId": "deny-1", "text": "写文件"}).json()
        self.assertEqual("queued", turn["state"])
        approval = self.wait_for_pending()["approvals"][0]
        decided = self.client.post(f"/api/v1/approvals/{approval['approvalId']}/decision",
                                   json={"decision": "deny", "scopeChoice": "once"})
        self.assertEqual(200, decided.status_code, decided.text)
        snapshot = self.client.get(f"/api/v1/sessions/{self.session_id}/snapshot").json()
        self.assertEqual("cancelled", snapshot["run"]["status"])
        self.assertEqual([], snapshot["approvals"])
        self.assertFalse(Path(target).exists())
        # The refusal stays in the conversation, so the next turn knows it.
        self.assertIn("没有同意", snapshot["messages"][-1]["text"])
        self.assertEqual("assistant", snapshot["messages"][-1]["role"])

    def test_pause_then_resume_continues_without_redoing_steps(self):
        target = self.app._books[self.book_id].root / "pause.txt"
        target.write_text("暂停测试", encoding="utf-8")
        app = self.app

        def first(request, requests):
            run_id = app.db.one("SELECT run_id FROM runs ORDER BY created_utc DESC, rowid DESC LIMIT 1")["run_id"]
            app.control_run(run_id, action="pause", op_id="op_pause")
            return {"toolCalls": [{"name": "fs.read", "args": {"path": str(target)}}]}

        self.app.loop.model = FakeModel([first, {"text": "继续完成"}])
        self.client.post(f"/api/v1/sessions/{self.session_id}/turns", json={"clientMessageId": "pause-1", "text": "读文件"})
        deadline = time.monotonic() + 3
        snapshot = {}
        while time.monotonic() < deadline:
            snapshot = self.client.get(f"/api/v1/sessions/{self.session_id}/snapshot").json()
            if snapshot["run"] and snapshot["run"]["status"] == "paused":
                break
            time.sleep(0.02)
        run_id = snapshot["run"]["runId"]
        self.assertEqual("paused", snapshot["run"]["status"])
        # Resume right away: the worker may still hold the run; resume must wait for it.
        resumed = self.client.post(f"/api/v1/runs/{run_id}/controls", json={"opId": "op_resume", "action": "resume"})
        self.assertEqual(200, resumed.status_code, resumed.text)
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            snapshot = self.client.get(f"/api/v1/sessions/{self.session_id}/snapshot").json()
            if snapshot["run"]["status"] == "completed":
                break
            time.sleep(0.02)
        self.assertEqual("completed", snapshot["run"]["status"])
        # The read ran once.  Either the original worker carried on (resume raced
        # it), or a new worker resumed and was told which steps already ran.
        reads = [c for c in self.app.store.calls(run_id) if c["toolId"] == "fs.read"]
        self.assertEqual(1, len(reads))
        last = self.app.loop.model.requests[-1].messages
        told = any("本任务已完成的步骤" in m["content"] for m in last if m["role"] == "system")
        self.assertTrue(told or any(m["role"] == "tool" for m in last))
        # Resume only applies to paused runs.
        again = self.client.post(f"/api/v1/runs/{run_id}/controls", json={"opId": "op_resume2", "action": "resume"})
        self.assertEqual(409, again.status_code)

    def test_allow_for_this_task_covers_the_run_only(self):
        root = self.app._books[self.book_id].root
        self.app.loop.model = FakeModel([
            {"toolCalls": [{"name": "fs.write", "args": {"path": str(root / "a.txt"), "text": "a"}}]},
            {"toolCalls": [{"name": "fs.write", "args": {"path": str(root / "b.txt"), "text": "b"}}]},
            {"text": "两个都写好了"},
            {"toolCalls": [{"name": "fs.write", "args": {"path": str(root / "c.txt"), "text": "c"}}]},
            {"text": "不该直接写"},
        ])
        self.client.post(f"/api/v1/sessions/{self.session_id}/turns", json={"clientMessageId": "task-1", "text": "写两个文件"})
        approval = self.wait_for_pending()["approvals"][0]
        decided = self.client.post(f"/api/v1/approvals/{approval['approvalId']}/decision",
                                   json={"decision": "allow", "scopeChoice": "task"})
        self.assertEqual(200, decided.status_code, decided.text)
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and not (root / "b.txt").exists():
            time.sleep(0.02)
        self.assertTrue((root / "b.txt").exists())  # second write in the same task: no new card
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            if self.client.get(f"/api/v1/sessions/{self.session_id}/snapshot").json()["run"]["status"] == "completed":
                break
            time.sleep(0.02)
        self.client.post(f"/api/v1/sessions/{self.session_id}/turns", json={"clientMessageId": "task-2", "text": "再写一个"})
        self.assertTrue(self.wait_for_pending()["approvals"])  # a new task asks again
        self.assertFalse((root / "c.txt").exists())

    def test_queue_after_steer_edit_and_delete(self):
        root = self.app._books[self.book_id].root
        seen = []

        def record(text):
            def step(request, requests):
                seen.append([m["content"] for m in request.messages if m["role"] == "user"][-1])
                return {"text": text}
            return step

        self.app.loop.model = FakeModel([
            {"toolCalls": [{"name": "fs.write", "args": {"path": str(root / "q.txt"), "text": "q"}}]},
            record("第一件完成"), record("第二件完成"), record("第三件完成"),
        ])
        self.client.post(f"/api/v1/sessions/{self.session_id}/turns", json={"clientMessageId": "q-1", "text": "先写文件"})
        approval = self.wait_for_pending()["approvals"][0]
        queued = self.client.post(f"/api/v1/sessions/{self.session_id}/turns",
                                  json={"clientMessageId": "q-2", "text": "然后总结", "queue": "after"}).json()
        self.assertTrue(queued["queued"])
        third = self.client.post(f"/api/v1/sessions/{self.session_id}/turns",
                                 json={"clientMessageId": "q-3", "text": "再列提纲", "queue": "after"}).json()
        snapshot = self.client.get(f"/api/v1/sessions/{self.session_id}/snapshot").json()
        self.assertEqual(["然后总结", "再列提纲"], [q["text"] for q in snapshot["queue"]])
        edited = self.client.put(f"/api/v1/queue/{queued['runId']}", json={"text": "然后简短总结"})
        self.assertEqual(200, edited.status_code, edited.text)
        self.assertEqual(200, self.client.delete(f"/api/v1/queue/{third['runId']}").status_code)
        self.client.post(f"/api/v1/approvals/{approval['approvalId']}/decision",
                         json={"decision": "allow", "scopeChoice": "once"})
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and len(seen) < 2:
            time.sleep(0.02)
        self.assertEqual("然后简短总结", seen[-1])
        self.assertEqual("cancelled", self.app.store.run(third["runId"])["state"])
        self.assertEqual([], self.client.get(f"/api/v1/sessions/{self.session_id}/queue").json()["queue"])

    def test_steer_folds_into_the_running_task(self):
        app = self.app
        steer = {}

        def first(request, requests):
            steer["r"] = self.client.post(f"/api/v1/sessions/{self.session_id}/turns",
                                          json={"clientMessageId": "s-2", "text": "改成写悬疑", "queue": "steer"}).json()
            target = app._books[self.book_id].root / "steer.txt"
            target.write_text("x", encoding="utf-8")
            return {"toolCalls": [{"name": "fs.read", "args": {"path": str(target)}}]}

        app.loop.model = FakeModel([first, {"text": "好，改成悬疑"}])
        self.client.post(f"/api/v1/sessions/{self.session_id}/turns", json={"clientMessageId": "s-1", "text": "写都市"})
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and len(app.loop.model.requests) < 2:
            time.sleep(0.02)
        self.assertTrue(steer["r"]["steered"])
        last = [m["content"] for m in app.loop.model.requests[1].messages if m["role"] == "user"][-1]
        self.assertIn("改成写悬疑", last)

    def test_ask_card_pauses_until_the_author_picks(self):
        seen = []

        def after(request, requests):
            seen.append([m["content"] for m in request.messages if m["role"] == "user"][-1])
            return {"text": "按你选的写"}

        self.app.loop.model = FakeModel([
            {"toolCalls": [{"name": "agent.ask_author", "args": {
                "question": "主角要不要背叛师门？", "options": ["背叛，走黑化线", "不背叛，暗中调查"], "recommended": 1}}]},
            after,
        ])
        self.client.post(f"/api/v1/sessions/{self.session_id}/turns", json={"clientMessageId": "ask-1", "text": "写下一段"})
        deadline = time.monotonic() + 3
        question = None
        while time.monotonic() < deadline and not question:
            question = self.client.get(f"/api/v1/sessions/{self.session_id}/snapshot").json().get("question")
            time.sleep(0.02)
        self.assertEqual(["背叛，走黑化线", "不背叛，暗中调查"], question["options"])
        self.assertEqual(1, question["recommended"])
        answered = self.client.post(f"/api/v1/questions/{question['questionId']}/answer", json={"choice": 1})
        self.assertEqual(200, answered.status_code, answered.text)
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and not seen:
            time.sleep(0.02)
        self.assertIn("不背叛，暗中调查", seen[-1])
        again = self.client.post(f"/api/v1/questions/{question['questionId']}/answer", json={"delegate": True})
        self.assertEqual(409, again.status_code)

    def test_task_limits_default_to_none_and_can_be_set_and_cleared(self):
        prefs = self.client.get("/api/v1/settings/preferences").json()
        self.assertIsNone(prefs["taskMaxMinutes"])
        self.assertEqual({"maxSeconds": None, "maxModelCalls": None}, self.app._task_limits())
        saved = self.client.put("/api/v1/settings/preferences", json={"taskMaxMinutes": 20, "taskMaxModelCalls": 50})
        self.assertEqual(200, saved.status_code, saved.text)
        self.assertEqual({"maxSeconds": 1200, "maxModelCalls": 50}, self.app._task_limits())
        cleared = self.client.put("/api/v1/settings/preferences", json={"taskMaxMinutes": None})
        self.assertIsNone(cleared.json()["taskMaxMinutes"])
        self.assertEqual(50, cleared.json()["taskMaxModelCalls"])
        self.assertEqual(422, self.client.put("/api/v1/settings/preferences", json={"taskMaxModelCalls": 2.5}).status_code)

    def test_snapshot_keeps_older_pending_approval(self):
        target = str(self.app._books[self.book_id].root / "pending.txt")
        self.app.loop.model = FakeModel([
            {"toolCalls": [{"name": "fs.write", "args": {"path": target, "text": "pending"}}]},
            {"text": "旧回合等待"},
            {"text": "新回合完成"},
        ])
        first = self.client.post(f"/api/v1/sessions/{self.session_id}/turns",
                                 json={"clientMessageId": "pending-1", "text": "先写文件"}).json()
        self.assertEqual("queued", first["state"])
        approval_id = self.wait_for_pending()["approvals"][0]["approvalId"]
        second = self.client.post(f"/api/v1/sessions/{self.session_id}/turns",
                                  json={"clientMessageId": "pending-2", "text": "再问一句"})
        self.assertEqual(202, second.status_code, second.text)
        snapshot = self.client.get(f"/api/v1/sessions/{self.session_id}/snapshot").json()
        self.assertEqual(1, len(snapshot["approvals"]))
        self.assertEqual(approval_id, snapshot["approvals"][0]["approvalId"])

    def test_persistent_approval_reports_its_actual_scope_choice(self):
        target = str(self.app._books[self.book_id].root / "persistent.txt")
        self.app.loop.model = FakeModel([
            {"toolCalls": [{"name": "fs.write", "args": {"path": target, "text": "ok"}}]},
            {"text": "完成"},
        ])
        self.client.post(f"/api/v1/sessions/{self.session_id}/turns",
                         json={"clientMessageId": "persistent-1", "text": "写文件"})
        approval = self.wait_for_pending()["approvals"][0]
        decided = self.client.post(f"/api/v1/approvals/{approval['approvalId']}/decision",
                                   json={"decision": "allow", "scopeChoice": "book"})
        self.assertEqual(200, decided.status_code, decided.text)
        full = self.app.approvals.get(approval["approvalId"])
        dto = self.app._approval_dto(full, approval["messageId"])
        self.assertEqual("book", dto["scopeChoice"])
        self.assertEqual("approve_always", dto["decision"])

    def test_turn_budget_is_enforced_before_model_call(self):
        response = self.client.post(f"/api/v1/sessions/{self.session_id}/turns", json={
            "clientMessageId": "budget-0", "text": "写一句",
            "budget": {"maxCny": "0", "maxCalls": 0},
        })
        self.assertEqual(402, response.status_code, response.text)
        attempts = self.app.db.query("SELECT * FROM model_attempts WHERE run_id IN"
                                     " (SELECT run_id FROM runs WHERE session_id=?)", (self.session_id,))
        self.assertEqual(0, len(attempts))
        run = self.app.db.one("SELECT state FROM runs WHERE session_id=? ORDER BY created_utc DESC LIMIT 1",
                              (self.session_id,))
        self.assertEqual("failed", run["state"])

    def _two_turns(self, session_id):
        self.app.loop.model = FakeModel([{"text": "第一段好了"}, {"text": "第二段好了"}, {"text": "重来好了"}])
        self.app.submit_turn(session_id, "写第一段")
        self.app.submit_turn(session_id, "写第二段")
        messages = self.client.get(f"/api/v1/sessions/{session_id}/snapshot").json()["messages"]
        return next(m for m in messages if m["text"] == "写第二段")

    def test_rewind_conversation_hides_later_messages_and_the_model_forgets_them(self):
        second = self._two_turns(self.session_id)
        preview = self.client.get(f"/api/v1/sessions/{self.session_id}/rewind",
                                  params={"messageId": second["messageId"]}).json()
        self.assertEqual(2, preview["conversation"]["messages"])
        self.assertIsNone(preview["content"])
        self.assertFalse(preview["modes"]["content"])
        done = self.client.post(f"/api/v1/sessions/{self.session_id}/rewind",
                                json={"messageId": second["messageId"], "mode": "conversation"})
        self.assertEqual(200, done.status_code, done.text)
        self.assertEqual("写第二段", done.json()["draft"])
        texts = [m["text"] for m in self.client.get(f"/api/v1/sessions/{self.session_id}/snapshot").json()["messages"]]
        self.assertEqual(["写第一段", "第一段好了"], texts)
        seen = []
        self.app.loop.model = FakeModel([lambda request, requests: seen.append(
            [m.get("content") for m in request.messages]) or {"text": "好"}])
        self.app.submit_turn(self.session_id, "换个写法")
        self.assertFalse(any("写第二段" in str(c) for c in seen[0]))
        again = self.client.post(f"/api/v1/sessions/{self.session_id}/rewind",
                                 json={"messageId": second["messageId"], "mode": "conversation"})
        self.assertEqual(409, again.status_code)
        assistant = self.client.get(f"/api/v1/sessions/{self.session_id}/snapshot").json()["messages"][1]
        refused = self.client.post(f"/api/v1/sessions/{self.session_id}/rewind",
                                   json={"messageId": assistant["messageId"], "mode": "conversation"})
        self.assertEqual(422, refused.status_code)

    def test_rewind_content_restores_chapters_and_skips_published_and_hand_edited(self):
        calls = []

        class Engine:
            def changes_since(self, project_id, at):
                return {"chapters": [
                    {"chapter": 1, "title": "开端", "action": "restore", "to_version": "ver_0001_aa",
                     "from_sha256": "x1", "changes": 1, "conflict": None, "blocked": None},
                    {"chapter": 2, "title": "雨夜", "action": "restore", "to_version": "ver_0001_bb",
                     "from_sha256": "x2", "changes": 2, "conflict": "author_edit", "blocked": None},
                    {"chapter": 3, "title": "发了", "action": "restore", "to_version": "ver_0001_cc",
                     "from_sha256": "x3", "changes": 1, "conflict": None, "blocked": "published"},
                    {"chapter": 4, "title": "新章", "action": "trash", "from_sha256": "x4", "changes": 1,
                     "conflict": None, "blocked": None},
                    {"chapter": 5, "title": "再新", "action": "trash", "from_sha256": "x5", "changes": 1,
                     "conflict": None, "blocked": None},
                ], "unknown": []}

            def restore_chapter(self, args, ctx=None):
                calls.append(("restore", args["chapter"], args["versionId"]))

            def trash_new_chapter(self, project_id, chapter, sha, op_id):
                calls.append(("trash", chapter, sha))

            def operation_active(self, op_id):
                return False

            def cancel_operation(self, op_id):
                calls.append(("cancel", op_id))

        self.app.engine = Engine()
        session = self.client.post("/api/v1/projects/p1/session", json={}).json()
        second = self._two_turns(session["sessionId"])
        preview = self.client.get(f"/api/v1/sessions/{session['sessionId']}/rewind",
                                  params={"messageId": second["messageId"]}).json()
        self.assertEqual(4, preview["content"]["willChange"])
        self.assertTrue(preview["modes"]["content"])
        self.assertEqual("已经发布，平台上的内容撤不回来", preview["content"]["chapters"][2]["blockedLabel"])
        self.assertNotIn("_to", preview["content"]["chapters"][0])
        done = self.client.post(f"/api/v1/sessions/{session['sessionId']}/rewind",
                                json={"messageId": second["messageId"], "mode": "content"}).json()
        self.assertEqual([("restore", 1, "ver_0001_aa"), ("trash", 5, "x5"), ("trash", 4, "x4")], calls)
        self.assertEqual({2, 3}, {row["chapter"] for row in done["content"]["skipped"]})
        texts = [m["text"] for m in self.client.get(f"/api/v1/sessions/{session['sessionId']}/snapshot").json()["messages"]]
        self.assertIn("写第二段", texts)  # content only: the conversation stays
        self.assertIn("第1章、第5章、第4章已退回", texts[-1])
        calls.clear()
        self.client.post(f"/api/v1/sessions/{session['sessionId']}/rewind",
                         json={"messageId": second["messageId"], "mode": "all", "includeEdited": True})
        self.assertIn(("restore", 2, "ver_0001_bb"), calls)
        self.assertNotIn(3, [c[1] for c in calls])

    def test_rewind_finds_the_book_a_home_chat_wrote_to(self):
        seen = []

        class Engine:
            def changes_since(self, project_id, at):
                seen.append(project_id)
                return {"chapters": [{"chapter": 1, "title": "新章", "action": "trash", "from_sha256": "x1",
                                      "changes": 1, "conflict": None, "blocked": None}], "unknown": []}

            def operation_active(self, op_id):
                return False

        self.app.engine = Engine()
        second = self._two_turns(self.session_id)
        run_id = self.app.db.one("SELECT run_id FROM runs WHERE session_id=? ORDER BY rowid DESC LIMIT 1",
                                 (self.session_id,))["run_id"]
        with self.app.db.tx():
            self.app.db.execute(
                "INSERT INTO tool_calls (call_id, run_id, step_id, tool_id, tool_version, op_id, input_digest,"
                " args_json, status, result_json, created_utc, updated_utc) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                ("call_x", run_id, "step_x", "novel.create_book", "1.0.0", "op_x", "d",
                 '{"title": "测试书"}', "succeeded", '{"book": {"id": "p9", "title": "测试书"}}',
                 "2026-01-01T00:00:00Z", "2026-01-01T00:00:00Z"))
        preview = self.client.get(f"/api/v1/sessions/{self.session_id}/rewind",
                                  params={"messageId": second["messageId"]}).json()
        self.assertEqual(["p9"], preview["content"]["projects"])
        self.assertEqual(["p9"], seen)
        self.assertTrue(preview["modes"]["content"])
        self.assertIn("新建的作品不会删除", preview["notUndone"])

    def test_listing_branches_creates_nothing_and_any_chat_can_be_activated(self):
        before = self.app.db.scalar("SELECT COUNT(*) FROM sessions")
        self.assertEqual([], self.client.get("/api/v1/projects/none/sessions").json()["sessions"])
        self.assertEqual(before, self.app.db.scalar("SELECT COUNT(*) FROM sessions"))
        self.assertEqual(200, self.client.post(f"/api/v1/sessions/{self.session_id}/activate").status_code)

    def test_fork_continues_in_a_copy_and_the_old_conversation_can_come_back(self):
        session = self.client.post("/api/v1/projects/p2/session", json={}).json()
        second = self._two_turns(session["sessionId"])
        fork = self.client.post(f"/api/v1/sessions/{session['sessionId']}/rewind",
                                json={"messageId": second["messageId"], "mode": "fork"}).json()
        new_id = fork["session"]["sessionId"]
        self.assertNotEqual(session["sessionId"], new_id)
        self.assertEqual(new_id, self.client.post("/api/v1/projects/p2/session", json={}).json()["sessionId"])
        texts = [m["text"] for m in self.client.get(f"/api/v1/sessions/{new_id}/snapshot").json()["messages"]]
        self.assertEqual(["写第一段", "第一段好了"], texts)
        old = [m["text"] for m in self.client.get(f"/api/v1/sessions/{session['sessionId']}/snapshot").json()["messages"]]
        self.assertEqual(4, len(old))
        listing = self.client.get("/api/v1/projects/p2/sessions").json()
        self.assertEqual(2, len(listing["sessions"]))
        self.assertEqual(new_id, listing["current"])
        self.assertEqual(200, self.client.post(f"/api/v1/sessions/{session['sessionId']}/activate").status_code)
        self.assertEqual(session["sessionId"],
                         self.client.post("/api/v1/projects/p2/session", json={}).json()["sessionId"])

    def test_events_after_turn(self):
        self.client.post(f"/api/v1/sessions/{self.session_id}/turns",
                         json={"clientMessageId": "m2", "text": "写一句"})
        events = self.app.events(self.session_id, 0)
        types = [event["type"] for event in events]
        self.assertIn("run.state", types)
        self.assertTrue(any(event["payload"].get("run") for event in events if event["type"] == "run.state"))
        self.assertNotIn("run.completed", types)


if __name__ == "__main__":
    unittest.main()
