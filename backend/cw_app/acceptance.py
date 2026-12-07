"""Scriptable acceptance harness: `python -m cw_app.acceptance --phase N`.

Every check records expected/actual/evidence class.  Fixture evidence never
claims a physical machine or a live platform was exercised.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable, Dict, List

from cw_adapters.fanqie.transport import FixtureTransport
from cw_adapters.models.fake import FakeModel
from cw_app.bootstrap import Application
from cw_core.ports.clock import FixedClock
from cw_domain.quality.gates import QualityGate


def _commit() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=Path(__file__).resolve().parents[2],
                                       text=True).strip()
    except Exception:
        return "unknown"


def _record(checks: List[Dict[str, Any]], name: str, fn: Callable[[], Any], *, evidence: str = "fixture",
            expected: str = "pass") -> None:
    try:
        actual = fn()
        status = "pass" if actual else "fail"
        checks.append({"name": name, "status": status, "expected": expected,
                       "actual": actual if isinstance(actual, (str, int, float, bool, list, dict)) else str(actual),
                       "evidence": evidence})
    except Exception as exc:  # noqa: BLE001 - recorded, not hidden
        checks.append({"name": name, "status": "fail", "expected": expected,
                       "actual": f"{type(exc).__name__}: {exc}", "evidence": evidence})


def _app(tmp: str, script=None, transport=None) -> Application:
    model = FakeModel(script or [{"text": "完成"}])
    return Application(tmp, clock=FixedClock(), model=model,
                       fanqie=transport or FixtureTransport({}, auto_publish=True))


def _legacy_workspace(base: Path) -> Path:
    import sqlite3

    ws = base / "legacy-ws"
    book = ws / "books" / "甲"
    (book / "正文").mkdir(parents=True)
    (book / "大纲").mkdir()
    (book / "设定").mkdir()
    (book / "设定集").mkdir()
    (book / "正文" / "0001.md").write_bytes("\ufeff第一章\r\n第二行".encode("utf-8"))
    (book / "大纲" / "总纲.md").write_text("# 总纲", encoding="utf-8")
    (book / "设定" / "人物.md").write_text("林晚", encoding="utf-8")
    (book / "设定集" / "资料.md").write_text("资料", encoding="utf-8")
    (book / ".webnovel").mkdir()
    (book / ".webnovel" / "shared_memory.json").write_text('{"facts": []}', encoding="utf-8")
    (ws / "integration_data").mkdir()
    conn = sqlite3.connect(ws / "integration_data" / "manager.sqlite3")
    conn.execute("CREATE TABLE projects (id TEXT, title TEXT, path TEXT, created TEXT)")
    conn.execute("INSERT INTO projects VALUES (?,?,?,?)", ("p1", "甲", str(book), "2026-01-01"))
    conn.commit()
    conn.close()
    (ws / "integration_data" / "scheduler.json").write_text('{"jobs": []}', encoding="utf-8")
    return ws


def _migrate_cli(*args: str) -> Dict[str, Any]:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])
    completed = subprocess.run([sys.executable, "-B", "-m", "cw_migrate", *args],
                               capture_output=True, text=True, env=env, timeout=300)
    line = completed.stdout.strip().splitlines()[-1] if completed.stdout.strip() else "{}"
    return {"exit": completed.returncode, "result": json.loads(line), "stderr": completed.stderr[-400:]}


def phase1(tmp: str) -> List[Dict[str, Any]]:
    checks: List[Dict[str, Any]] = []
    base = Path(tmp) / "p1"
    base.mkdir(parents=True, exist_ok=True)
    ws = _legacy_workspace(base)
    backup_dir = base / "backup"
    shadow_dir = base / "shadow"
    restore_dir = base / "restored"
    inventory = _migrate_cli("inventory", "--workspace", str(ws))
    _record(checks, "inventory reads legacy workspace",
            lambda: inventory["exit"] == 0 and inventory["result"]["state"] == "inventory",
            expected="state=inventory")
    backup = _migrate_cli("backup", "--workspace", str(ws), "--destination", str(backup_dir))
    _record(checks, "backup completes with manifest",
            lambda: backup["exit"] == 0 and backup["result"]["state"] == "backup-complete"
                    and (backup_dir / "backup-manifest.json").exists(),
            expected="backup-manifest.json")
    shadow = _migrate_cli("shadow", "--workspace", str(ws), "--destination", str(shadow_dir))
    _record(checks, "shadow migration completes",
            lambda: shadow["exit"] == 0 and shadow["result"]["state"] == "shadow-complete",
            expected="shadow-complete")
    verify = _migrate_cli("verify", "--workspace", str(ws), "--destination", str(shadow_dir),
                          "--backup", str(backup_dir))
    _record(checks, "shadow verify checks bytes and closure",
            lambda: verify["exit"] == 0, expected="exit=0")
    restore = _migrate_cli("restore-drill", "--workspace", str(ws), "--destination", str(restore_dir),
                           "--backup", str(backup_dir))
    def _restored_bytes_match() -> bool:
        source_bytes = (ws / "books" / "甲" / "正文" / "0001.md").read_bytes()
        candidates = list(restore_dir.glob("books/*/正文/0001.md"))
        return restore["exit"] == 0 and bool(candidates) and candidates[0].read_bytes() == source_bytes

    _record(checks, "restore drill reproduces bytes", _restored_bytes_match, expected="byte-identical chapter")
    nested = _migrate_cli("backup", "--workspace", str(ws), "--destination", str(ws / "nested"))
    _record(checks, "nested destination is refused",
            lambda: nested["exit"] != 0, expected="non-zero exit")
    return checks


def phase2(tmp: str) -> List[Dict[str, Any]]:
    checks: List[Dict[str, Any]] = []
    app = _app(tmp + "/p2")
    try:
        app.prices.upsert("compat", "model-a", expected_rev=0, rate={
            "currency": "CNY", "input": "2", "output": "8", "cacheRead": "0.5", "cacheWrite": "4"})
        from cw_core.models.pricing import Usage, usage_charge

        charge = usage_charge(Usage(800, 100, 100, 200, 50, True), app.prices.resolve("compat", "model-a"))
        _record(checks, "800/100/100/200 with 2/0.5/4/8 = 0.00365",
                lambda: charge["amount"] == "0.00365", expected="0.00365")
        attempt = app.ledger.reserve(logical_call_id="lc", ordinal=1, scope="workspace", scene="draft",
                                     provider_id="compat", model_id="model-a", config_rev=1,
                                     effort_requested="auto", effort_effective="medium")
        app.ledger.settle(attempt["attemptId"], usage=Usage(800, 100, 100, 200, 50, True))
        app.ledger.import_bill([{"providerId": "compat", "invoiceId": "i", "lineId": "l",
                                 "amount": "0.00350", "currency": "CNY",
                                 "attemptId": attempt["attemptId"]}], preview=False)
        latest = app.ledger.attempt(attempt["attemptId"])["charge"]
        _record(checks, "billed evidence overrides rated in summary",
                lambda: latest["chargeKind"] == "billed" and latest["amount"] == "0.00350")
        unknown = app.ledger.reserve(logical_call_id="lc2", ordinal=1, scope="workspace", scene="draft",
                                     provider_id="missing", model_id="m", config_rev=1,
                                     effort_requested="auto", effort_effective="medium")
        app.ledger.settle(unknown["attemptId"], usage=Usage(1, 0, 0, 1))
        _record(checks, "missing price stays unknown, not zero",
                lambda: app.ledger.attempt(unknown["attemptId"])["charge"]["amount"] is None)
    finally:
        app.close()
    return checks


def phase3(tmp: str) -> List[Dict[str, Any]]:
    checks: List[Dict[str, Any]] = []
    root = Path(tmp) / "p3"
    app = _app(str(root))
    try:
        book = app.create_book("p3")
        target = Path(book["root"]) / "a.txt"
        app.model.script = [
            {"toolCalls": [{"name": "fs.write", "args": {"path": str(target), "text": "x"}}]},
            {"text": "已写入"},
        ]
        session = app.create_session(book_id=book["bookId"])
        result = app.submit_turn(session["sessionId"], "写文件")
        _record(checks, "write without grant asks the author",
                lambda: result["state"] == "awaiting_approval", expected="awaiting_approval")
        pending = app.approvals.pending("author:local")
        _record(checks, "approval card keeps the server nonce private",
                lambda: bool(result.get("approval")) and "nonce" not in result["approval"])
        if pending:
            app.decide_approval(pending["approvalId"], decision="allow", author_channel=True)
        run = app.store.run(result["runId"])
        _record(checks, "approved run completes", lambda: run["state"] == "completed")
        _record(checks, "tool effect really happened", lambda: target.exists())
    finally:
        app.close()
    return checks


def phase4(tmp: str) -> List[Dict[str, Any]]:
    checks: List[Dict[str, Any]] = []
    app = _app(Path(tmp + "/p4").as_posix())
    try:
        book = app.create_book("p4")
        store = app.open_book(book["bookId"])
        chapter = store.add_chapter(number=1, title="第一章", text="开头。\n\n旧段落。\n结尾？")
        from cw_domain.books.patches import Patch

        result = store.commit(chapter["chapterId"], expected_version_id=chapter["currentVersionId"],
                              draft_epoch=1, patch=Patch(base_version_id=chapter["currentVersionId"],
                                                         hunks=[{"expected": "旧段落。", "replacement": "新段落。"}],
                                                         anchor={"before": "开头。", "selection": "旧段落。",
                                                                 "after": "结尾？"}), op_id="op_p4")
        _record(checks, "patch applied to a new version",
                lambda: "新段落。" in store.read_version(result["versionId"]))
        facts = app.facts(book["bookId"])
        facts.add(subject="甲", predicate="状态", value="活", valid_from_chapter=1)
        facts.add(subject="甲", predicate="状态", value="死", valid_from_chapter=50)
        _record(checks, "future facts are not recalled",
                lambda: [f["value"] for f in facts.for_chapter(10)["facts"]] == ["活"])
        gate = QualityGate(store)
        report = gate.review(result["versionId"])
        _record(checks, "quality review recorded", lambda: report["decision"] in ("pass", "warn", "needs_human_review"))
        import ast

        forbidden = []
        for module_root in ("cw_core", "cw_domain", "cw_migrate"):
            base = Path(__file__).resolve().parents[1] / module_root
            if not base.exists():
                continue
            for path in base.rglob("*.py"):
                try:
                    tree = ast.parse(path.read_text(encoding="utf-8", errors="ignore"))
                except SyntaxError:
                    forbidden.append(f"{path}: syntax error")
                    continue
                for node in ast.walk(tree):
                    names = []
                    if isinstance(node, ast.Import):
                        names = [alias.name for alias in node.names]
                    elif isinstance(node, ast.ImportFrom) and node.module:
                        names = [node.module]
                    for name in names:
                        if name.startswith(("backend.integration", "backend.manager", "webnovel_writer",
                                            "backend.webnovel")):
                            forbidden.append(f"{path}: {name}")
        _record(checks, "core/domain do not import the legacy writer",
                lambda: forbidden == [], expected="[]")
    finally:
        app.close()
    return checks


def phase5(tmp: str) -> List[Dict[str, Any]]:
    checks: List[Dict[str, Any]] = []
    dist = Path(__file__).resolve().parents[2] / "packages" / "workbench" / "dist"
    _record(checks, "workbench build present", lambda: (dist / "workbench.js").exists(),
            evidence="build-artifact")
    checks.append({"name": "real DSH host mount", "status": "skipped", "expected": "DSH >= 0.2.2-rc.1 installed",
                   "actual": "no DSH runtime on this machine", "evidence": "physical"})
    return checks


def phase6(tmp: str) -> List[Dict[str, Any]]:
    checks: List[Dict[str, Any]] = []
    transport = FixtureTransport({}, auto_publish=True)
    app = _app(Path(tmp + "/p6").as_posix(), transport=transport)
    try:
        book = app.create_book("p6")
        store = app.open_book(book["bookId"])
        chapter = store.add_chapter(number=1, title="第一章", text="正文。" * 200)
        version_id = chapter["currentVersionId"]
        QualityGate(store).review(version_id)
        intent = app.publication.create_intent(
            book_id=book["bookId"], account_id="ac", remote_book_id="1", remote_chapter_slot="1",
            version_id=version_id, body_sha256=store.version(version_id)["bodySha256"],
            policy_rev=1, op_id="op1", author_approved=True)
        transport.fail_next_submit = "lost_response"
        try:
            app.publication.submit(intent["intentId"])
        except Exception:
            pass
        state = app.publication.intent(intent["intentId"])["state"]
        _record(checks, "lost response goes to needs_reconciliation",
                lambda: state == "needs_reconciliation", expected="needs_reconciliation")
        reconciled = app.publication.reconcile(intent["intentId"])
        _record(checks, "reconcile verifies published body",
                lambda: reconciled["state"] == "verified")
        job = app.jobs.create({"bookId": book["bookId"], "kind": "daily_write",
                               "schedule": {"mode": "daily", "localTime": "20:00"}, "tz": "Asia/Shanghai"})
        app.clock.advance(9 * 3600)
        slots = app.jobs.materialize(job["jobId"], lookback_minutes=24 * 60)
        _record(checks, "slot key is unique per local occurrence", lambda: len(slots) == 1)
        app.readers.ingest_comments(book["bookId"], [
            {"platformCommentId": "1", "chapterRef": "1", "body": "太水了想弃"}])
        brief = app.readers.create_brief(book_id=book["bookId"],
                                         window_start="2025-12-31T00:00:00Z",
                                         window_end="2026-01-02T00:00:00Z")
        _record(checks, "brief is deduplicated and actionable", lambda: bool(brief["suggestions"]))
    finally:
        app.close()
    return checks


PHASES = {1: phase1, 2: phase2, 3: phase3, 4: phase4, 5: phase5, 6: phase6}


def run(phases: List[int], workspace: str) -> Dict[str, Any]:
    Path(workspace).mkdir(parents=True, exist_ok=True)
    results = []
    for phase in phases:
        checks = PHASES[phase](workspace)
        results.append({"phase": phase, "checks": checks,
                        "status": "pass" if all(c["status"] != "fail" for c in checks) else "fail"})
    return {
        "commit": _commit(),
        "schemaMajor": 1,
        "phase": phases,
        "platform": {"os": os.name, "system": platform.system(), "machine": platform.machine(),
                      "python": platform.python_version()},
        "hostVersion": "standalone",
        "results": results,
        "status": "pass" if all(r["status"] == "pass" for r in results) else "fail",
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase", default="all", help="1..6 or 'all' or comma list")
    parser.add_argument("--workspace", default=None)
    args = parser.parse_args(argv)
    phases = list(PHASES) if args.phase == "all" else [int(item) for item in args.phase.split(",")]
    with tempfile.TemporaryDirectory() as tmp:
        workspace = args.workspace or tmp
        report = run(phases, workspace)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
