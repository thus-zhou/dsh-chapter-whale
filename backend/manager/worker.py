"""Isolated worker for AI, browser login and publish operations."""
from __future__ import annotations
import argparse
import asyncio
import hashlib
import json
import os
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from integration import bridge, scheduler, writer_runner, model_roles, studio, memory_library
from integration import concurrent_engine, costs


def sanitized_result(result):
    import re
    try:
        text=json.dumps(result,ensure_ascii=False,default=str)
        for secret in model_roles.secrets(model_roles.load_config()):text=text.replace(secret,'[redacted]')
        text=re.sub(r'\bsk-[A-Za-z0-9_\-]{8,}','[redacted]',text)
        text=re.sub(r"(?i)(authorization[\s\"':=]+(?:bearer\s+)?)[^\s,\"}]+",r'\1[redacted]',text)
        return json.loads(text)
    except Exception:
        return {'status':'failed','error':'结果脱敏失败；原始结果未落盘或输出'}


def _notify_manager(payload: dict) -> bool:
    """Best-effort loopback wake signal to the running manager process."""
    token = os.environ.get("CHAPTER_WHALE_INTERNAL_TOKEN", "")
    raw_port = os.environ.get("CHAPTER_WHALE_MANAGER_PORT", "")
    try:
        port = int(raw_port)
    except (TypeError, ValueError):
        return False
    if not token or port <= 0:
        return False
    try:
        return bool(concurrent_engine.LoopbackNotifier(port, token, timeout=1.0).notify(payload))
    except Exception:
        return False


def result_file(result):
    destination=os.getenv('NOVEL_HELPER_MANAGER_RESULT')
    if destination:bridge.write_json_atomic(Path(destination),sanitized_result(result))


def login(name):
    from playwright.sync_api import sync_playwright
    folder = bridge.account_dir(name)
    folder.mkdir(parents=True, exist_ok=True)
    environment = bridge.child_environment()
    if environment.get("PLAYWRIGHT_BROWSERS_PATH"):
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = environment["PLAYWRIGHT_BROWSERS_PATH"]
    with bridge.runtime_lock("account-login-" + name), sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        try:
            state = folder / "state.json"
            context = browser.new_context(storage_state=str(state) if state.is_file() else None)
            page = context.new_page()
            page.goto("https://fanqienovel.com/main/writer/book-manage", timeout=60000)
            print("NOVEL_HELPER_WAITING_LOGIN 请在浏览器中登录，然后在管理界面点击完成登录", flush=True)
            if not sys.stdin.readline():
                raise RuntimeError("登录操作已取消")
            page.goto("https://fanqienovel.com/main/writer/book-manage", timeout=60000)
            page.wait_for_timeout(1200)
            if "book-manage" not in page.url:
                raise RuntimeError("尚未进入作品管理页，登录状态未保存")
            visible = page.locator("body").inner_text(timeout=10000)
            if not any(x in visible for x in ("我的作品", "我的小说", "创建作品", "创建新书", "章节管理", "创作中心")):
                raise RuntimeError("无法确认作者后台，登录状态未保存")
            saved = context.storage_state()
            if not saved.get("cookies"):
                raise RuntimeError("没有有效的登录 Cookie，登录状态未保存")
            bridge.write_json_atomic(state, saved)
            bridge.harden_secret_file(state)
            bridge.write_json_atomic(folder / "profile.json", {"name": name, "updated_at": bridge.now_iso(), "verified_login_at": bridge.now_iso()})
            return {"status": "logged_in", "account": name, "verified": "creator_center_controls"}
        finally:
            browser.close()


@costs.attributed("probe")
async def test_ai(role=None):
    _, get_ai = writer_runner._load_webnovel_services()
    service = get_ai()
    if role:service=model_roles.service(role,fallback=service)
    service.timeout = 90
    # Reasoning models may spend the output budget before producing visible text.
    # A ten-token probe incorrectly reports those working connections as empty.
    try:
        with costs.scope(role=role or ""):
            reply = await asyncio.wait_for(service.chat(
                [{"role": "user", "content": "Reply only OK."}], temperature=0, max_tokens=1024), timeout=120)
    except (asyncio.TimeoutError, TimeoutError) as exc:
        raise RuntimeError(f"模型 {role or '通用'}（{service.model}）连接测试超过 120 秒，请检查接口或稍后重试") from exc
    if not str(reply or "").strip():
        raise RuntimeError("模型返回空内容")
    return {"status": "ok", "model": service.model, "message": "模型连接可用"}



def execute_queued_task(project: Path, task: dict) -> dict:
    """按 task_queue payload 路由至真实执行器，不破坏现有一次性 CLI 路径。"""
    payload = task.get("payload") or {}
    if not isinstance(payload, dict):
        raise ValueError("队列任务 payload 必须是对象")
    action = str(payload.get("action") or payload.get("command") or "").strip().lower()
    chapter_raw = payload.get("chapter")
    chapter_bound = task.get("chapter_id")
    if chapter_raw is not None and chapter_bound is not None and int(chapter_raw) != int(chapter_bound):
        raise ValueError("队列任务的两个章号不一致")
    if chapter_raw is None:
        chapter_raw = chapter_bound
    max_revisions = payload.get("max_revisions")
    revisions = int(max_revisions) if max_revisions is not None else 1
    if action in {"noop", "echo"}:
        return {"status": "ok", "action": action, "task_id": task.get("task_id")}
    if action == "generate":
        selected = chapter_raw if chapter_raw is not None else task.get("resolved_chapter_id")
        options = {"chapter_id": int(selected) if selected is not None else None}
        if task.get("task_id"):
            options["generation_op_id"] = "writer-task-" + hashlib.sha256(
                task["task_id"].encode()).hexdigest()[:32]
        if selected is None and task.get("lease_owner"):
            options["pick_chapter"] = lambda chapter: concurrent_engine.pin_generation_chapter(
                project, task["task_id"], task["lease_owner"], chapter)
        result = writer_runner.generate_chapter(
            project, int(payload.get("word_count") or 3500), revisions, **options)
        result.pop("review", None)
        return result
    if action == "review":
        if chapter_raw is None:
            raise ValueError("review 任务缺少 chapter 参数")
        return writer_runner.review_existing_chapter(project, int(chapter_raw), task_id=str(task.get("task_id") or ""))
    if action == "polish":
        if chapter_raw is None:
            raise ValueError("polish 任务缺少 chapter 参数")
        return studio.polish_existing(project, int(chapter_raw), preview=bool(payload.get("preview", False)),
                                      task_id=str(task.get("task_id") or ""))
    if action == "plan":
        return studio.plan(project, int(payload.get("count") or 1))
    if action == "batch":
        return studio.batch(
            project, int(payload.get("count") or 1), int(payload.get("word_count") or 3500),
            revisions, payload.get("batch_id") or hashlib.sha256(task["task_id"].encode()).hexdigest()[:32],
            int(payload.get("scenes") or 0))
    if action == "memory-rebuild":
        return memory_library.rebuild(project)
    if action == "learn":
        return studio.learn(
            project, payload.get("sample_id"), int(payload.get("revision") or 0), bool(payload.get("full", False)))
    raise ValueError(f"不支持的队列任务动作：{action or 'unknown'}")


def process_one_task(project: Path, owner: str, *, max_slots: int = 4,
                     pause_path: Path | None = None, max_attempts: int | None = None,
                     executor=None) -> dict:
    """认领、执行、提交并回写单条 concurrent_engine task_queue 任务。"""
    attempts = max_attempts or concurrent_engine.MAX_ATTEMPTS
    concurrent_engine.recover(project, max_attempts=attempts)
    task = concurrent_engine.claim(
        project, owner, max_slots=max(1, min(int(max_slots), 32)),
        pause_path=pause_path, max_attempts=attempts)
    if task is None:
        return {"status": "idle", "claimed": False, "task_id": None}
    task_id = str(task["task_id"])
    stop_heartbeat = threading.Event()
    lease_errors = []

    def heartbeat():
        while not stop_heartbeat.wait(concurrent_engine.LEASE_SECONDS / 3):
            try:
                concurrent_engine.renew(project, task_id, owner)
            except Exception as exc:
                lease_errors.append(exc)
                return

    def checkpoint(*, prepare_only=False):
        if lease_errors:
            raise lease_errors[0]
        concurrent_engine.begin_commit(
            project, task_id, owner, pause_path=pause_path, prepare_only=prepare_only)

    def committed():
        concurrent_engine.end_commit(project, task_id, owner)

    renewer = threading.Thread(target=heartbeat, name="task-lease-renewal", daemon=True)
    renewer.start()
    retryable = True
    try:
        with concurrent_engine.commit_scope(checkpoint, committed):
            if executor is None:
                outcome = execute_queued_task(project, task)
            else:
                checkpoint()
                outcome = executor(project, task)
        if not isinstance(outcome, dict) or outcome.get("status") not in {
            "ok", "generated", "recovered", "needs_human_review", "reviewed",
            "authorized", "polished", "planned", "preview", "learned", "memory_synced",
        }:
            status = outcome.get("status") if isinstance(outcome, dict) else None
            retryable = status != "review_failed"
            raise RuntimeError(f"队列任务未成功完成：{status or 'unknown'}")
        post_save = outcome.get("post_save")
        if isinstance(post_save, dict) and post_save.get("status") == "receipt_update_failed":
            raise RuntimeError("正文已保存，保存后的处理结果仍待写回回执")
        concurrent_engine.complete(project, task_id, owner=owner, pause_path=pause_path)
        _notify_manager({"kind": "task_queue", "task_id": task_id, "status": "completed", "project": str(project)})
        return {"status": "completed", "claimed": True, "task_id": task_id, "result": outcome}
    except Exception as exc:
        err = str(exc) or type(exc).__name__
        try:
            if (isinstance(exc, concurrent_engine.SchedulerError)
                    and exc.code in {"task_paused", "hold_pending"}
                    and concurrent_engine.defer_before_commit(project, task_id, owner, exc.code)):
                _notify_manager({"kind": "task_queue", "task_id": task_id, "status": "deferred", "reason": exc.code})
                return {"status": "deferred", "claimed": True, "task_id": task_id, "reason": exc.code}
            concurrent_engine.fail(project, task_id, owner=owner, error=err,
                                   max_attempts=attempts, retryable=retryable)
            _notify_manager({"kind": "task_queue", "task_id": task_id, "status": "failed", "error": err})
        except Exception:
            pass
        return {"status": "failed", "claimed": True, "task_id": task_id, "error": err}
    finally:
        stop_heartbeat.set()
        renewer.join()


def run_task_worker(project: Path, *, owner: str | None = None, max_slots: int = 4,
                    max_tasks: int = 1, pause_path: Path | None = None,
                    max_attempts: int | None = None, executor=None) -> dict:
    """批量消费 task_queue（最多 max_tasks 条），返回完整执行摘要。"""
    worker_owner = owner or f"worker-{os.getpid()}"
    limit = max(1, min(int(max_tasks), 100))
    results = []
    for _ in range(limit):
        step = process_one_task(
            project, worker_owner, max_slots=max_slots,
            pause_path=pause_path, max_attempts=max_attempts, executor=executor)
        if not step.get("claimed"):
            break
        results.append(step)
    failed = any(item.get("status") == "failed" for item in results)
    return {
        "status": "failed" if failed and not any(item.get("status") == "completed" for item in results) else "ok",
        "owner": worker_owner,
        "processed": len(results),
        "results": results,
    }

def main():
    os.environ.setdefault("NOVEL_HELPER_COST_DB",str(bridge.COMBINED_ROOT / "integration_data" / "costs.sqlite3"))
    os.environ.setdefault('NOVEL_HELPER_RETRIEVAL_HEALTH',str(bridge.COMBINED_ROOT/'integration_data'/'retrieval_health.json'))
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["generate", "review", "stage", "publish", "run", "login", "ai-test", "ai-roles-test", "learn", "plan", "batch", "polish", "memory-rebuild", "task-worker"])
    parser.add_argument("--project")
    parser.add_argument("--book")
    parser.add_argument("--account")
    parser.add_argument("--job-id")
    parser.add_argument("--word-count", type=int, default=3500)
    parser.add_argument("--max-revisions", type=int, default=1)
    parser.add_argument("--count", type=int, default=1)
    parser.add_argument("--chapter", type=int, action="append")
    parser.add_argument("--role",choices=list(model_roles.ROLES))
    parser.add_argument("--sample-id")
    parser.add_argument("--revision",type=int,default=0)
    parser.add_argument("--full",action="store_true")
    parser.add_argument("--batch-id")
    parser.add_argument("--ai-used", choices=["0", "1"], default="1")
    parser.add_argument("--serial-step", action="store_true")
    parser.add_argument("--preview", action="store_true")
    parser.add_argument("--preview-revision")
    parser.add_argument("--scenes", type=int, default=0)
    parser.add_argument("--owner")
    parser.add_argument("--max-slots", type=int, default=4)
    parser.add_argument("--max-tasks", type=int, default=1)
    args = parser.parse_args()
    try:
        if args.command == "login":
            result = login(args.account)
        elif args.command == "ai-test":
            result = asyncio.run(test_ai(args.role))
        elif args.command == "ai-roles-test":
            async def all_roles():
                tested=[]
                for role in model_roles.ROLES:
                    tested.append({"role":role,**await test_ai(role)})
                return {"status":"ok","roles":tested}
            result=asyncio.run(all_roles())
        elif args.command == "memory-rebuild":
            result=memory_library.rebuild(Path(args.project))
        elif args.command == "task-worker":
            if not args.project:
                raise ValueError("task-worker 需要指定 --project")
            result = run_task_worker(
                Path(args.project),
                owner=args.owner,
                max_slots=args.max_slots,
                max_tasks=args.max_tasks,
                pause_path=bridge.COMBINED_ROOT / "integration_data" / "global_pause.json",
            )
        elif args.command == "learn":
            result=studio.learn(Path(args.project),args.sample_id,args.revision,args.full)
        elif args.command == "plan":
            result=studio.plan(Path(args.project),args.count)
        elif args.command == "batch":
            result=studio.batch(Path(args.project),args.count,args.word_count,args.max_revisions,args.batch_id,args.scenes)
        elif args.command == "polish":
            if not args.chapter or len(args.chapter)!=1:raise ValueError("请选择一个章节")
            result=studio.polish_existing(Path(args.project),args.chapter[0],preview=args.preview)
        elif args.command == "generate":
            result = writer_runner.generate_chapter(Path(args.project), args.word_count, args.max_revisions)
            result.pop("review", None)
        elif args.command == "review":
            if not args.chapter or len(args.chapter) != 1:
                raise ValueError("请选择一个章节审查")
            result = writer_runner.review_existing_chapter(Path(args.project), args.chapter[0])
        elif args.command == "stage":
            project = Path(args.project)
            receipts = writer_runner.reviewed_chapters(project)
            selected = set(args.chapter) if args.chapter else set(receipts)
            if not selected:
                raise ValueError("没有有效的审查或 E 授权记录，请先处理正文")
            if not selected.issubset(receipts):
                raise ValueError("所选正文缺少当前有效的审查／E 授权，或内容已被修改，请重新处理")
            result = bridge.stage_project(project, book_name=args.book, selected_ids=selected)
            result["skipped_unreviewed"] = sorted(writer_runner.existing_chapter_ids(project) - set(receipts))
            result["status"] = "queued" if not result["conflicts"] and not result["invalid"] else "failed"
        elif args.command == "publish":
            os.environ["NOVEL_HELPER_AI_USED"] = args.ai_used
            # Explicit publication consumes only the existing queue. It must never
            # silently enqueue all older chapters when the user selects a book.
            code = bridge.run_publish(args.book, count=args.count, account=args.account, project=Path(args.project),
                                      preview_revision=args.preview_revision)
            report = bridge.latest_publish_report(args.book, args.account)
            result = {"status": "success" if code == 0 and report.get("verified_success") else "failed", "exit_code": code,
                      "publication": report, "queue": bridge.sync_manifest(), "book": args.book, "account": args.account}
        else:
            job = scheduler.load_scheduler()['jobs'].get(args.job_id, {})
            if job.get('delivery_mode') == 'serial' and not args.serial_step:
                from integration.serial_service import ensure_started
                result = ensure_started()
            else:
                result = scheduler.run_once(args.job_id)
        result=sanitized_result(result)
        result_file(result)
        _notify_manager({"kind": "operation_finished", "command": args.command,
                         "status": result.get("status"), "project": args.project})
        print(json.dumps(result, ensure_ascii=False, default=str), flush=True)
        return 0 if result.get("status") in {"success", "progress", "configured", "generated", "reviewed", "authorized", "queued", "logged_in", "already_run", "already_ran", "ok", "learned", "planned", "polished", "preview", "memory_synced"} else 2
    except Exception as exc:
        from integration.failure_info import details
        message=str(exc) or type(exc).__name__
        failure=details(exc)
        waiting=args.command=='batch' and failure.get('failure_kind') in {'recovery_cooldown','free_pool_wait'} and failure.get('next_retry_at')
        result_file({"status": "waiting" if waiting else "failed", "error": message,"batch_id":args.batch_id,"project":args.project,**failure})
        safe=sanitized_result({'error':message})
        print('操作失败：'+safe.get('error','未知错误'),file=sys.stderr,flush=True)
        return 1


if __name__ == "__main__":
    with model_roles.execution_snapshot():
        raise SystemExit(main())
