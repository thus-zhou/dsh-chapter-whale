"""Linux amd64 常驻存稿服务：单协调器、检查点、健康分项与卷校验。

本模块只做「服务化」这一层：认领与写稿完全复用 scheduler/run_once，
不复制生成、审查、落稿逻辑。目标机是可独立运行的 Linux amd64，
不依赖 Windows DSH、浏览器或 OFM；首版关闭未验证渠道。
"""
from __future__ import annotations

import json
import os
import shutil
import signal
import sqlite3
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional

from . import bridge, costs, model_roles, scheduler as s, writer_runner as writer

SCHEMA = 1
DEFAULT_INTERVAL = 30
DEFAULT_SHUTDOWN_SECONDS = 25
MIN_FREE_BYTES = 256 * 1024 * 1024
CHECKPOINT_NAME = "checkpoint.json"
HEARTBEAT_NAME = "heartbeat.json"
PID_NAME = "service.pid"
LOCK_NAME = "service.lock"
BACKUP_DIR = "backups"

# 每一项都必须在代码里落实，不能只写在文档里。
INVENTORY: List[Dict[str, str]] = [
    {"item": "python", "status": "supported", "note": "目标解释器 3.11+，仓库不携带便携运行时"},
    {"item": "lock", "status": "supported", "note": "POSIX fcntl 咨询锁，进程退出即释放"},
    {"item": "atomic_replace", "status": "supported", "note": "os.replace 同卷原子替换，写入后 fsync"},
    {"item": "case_sensitive", "status": "supported", "note": "路径比较使用 resolve 后的大小写敏感值"},
    {"item": "signal", "status": "supported", "note": "SIGTERM/SIGINT 停认领，当前章结束后写检查点退出"},
    {"item": "timezone", "status": "supported", "note": "任务时区来自 zoneinfo，缺少 tzdata 时显式回退并标记"},
    {"item": "credential", "status": "replaced", "note": "DPAPI 密文不迁移，目标机重新配置密钥"},
    {"item": "browser", "status": "disabled", "note": "首版不装 Chromium，不开放浏览器发表"},
    {"item": "free_service", "status": "disabled", "note": "免费池策略不因平台变化而改变，首版不启用"},
    {"item": "dsh_bridge", "status": "disabled", "note": "不依赖 Windows DSH 宿主模型，远程管理仅本机"},
    {"item": "ofm", "status": "disabled", "note": "未验证的 OFM 运行时在首版关闭"},
]

_STOP: Dict[str, bool] = {"requested": False, "signal": ""}


def service_dir(root: Optional[Path] = None) -> Path:
    base = Path(root) if root else bridge.COMBINED_ROOT
    return base / "integration_data" / "resident_service"


def service_paths(root: Optional[Path] = None) -> Dict[str, Path]:
    folder = service_dir(root)
    return {
        "dir": folder,
        "lock": folder / LOCK_NAME,
        "pid": folder / PID_NAME,
        "heartbeat": folder / HEARTBEAT_NAME,
        "checkpoint": folder / CHECKPOINT_NAME,
        "backups": folder / BACKUP_DIR,
    }


def inventory() -> List[Dict[str, str]]:
    """能力盘点（E01.1）：支持/替换/关闭三态，供部署核对。"""
    return [dict(row) for row in INVENTORY]


def service_now(tz_name: str = "Asia/Shanghai") -> datetime:
    try:
        from zoneinfo import ZoneInfo

        return datetime.now(ZoneInfo(tz_name or "Asia/Shanghai"))
    except Exception:
        return datetime.now(timezone(timedelta(hours=8)))


def free_bytes(path: Path) -> int:
    try:
        return int(shutil.disk_usage(str(path)).free)
    except OSError:
        return -1


def volume_report(root: Optional[Path] = None, *, min_free: int = MIN_FREE_BYTES) -> Dict[str, Any]:
    """卷可用性：可写、只读、剩余空间。只读卷必须显式诊断，不能空库开调度。"""
    base = Path(root) if root else bridge.COMBINED_ROOT
    report: Dict[str, Any] = {"path": str(base), "ok": False, "status": "unknown", "reason": ""}
    try:
        base.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        report.update(status="missing", reason=f"数据目录不可创建：{exc}")
        return report
    try:
        with tempfile.NamedTemporaryFile(dir=base, prefix=".resident-write-probe-") as probe:
            probe.write(b"ok")
            probe.flush()
    except OSError as exc:
        status = "read_only" if getattr(exc, "errno", None) not in (28, 122) else "low_space"
        reason = ("数据卷只读：" if status == "read_only" else "磁盘已满，无法写入：") + str(exc)
        report.update(status=status, reason=reason)
        return report
    free = free_bytes(base)
    report["free_bytes"] = free
    if free < 0:
        report.update(status="unknown", reason="无法读取剩余空间")
        return report
    if free < min_free:
        report.update(status="low_space", reason=f"剩余空间不足：{free} 字节，低于 {min_free}")
        return report
    report.update(ok=True, status="ok")
    return report


def config_report(root: Optional[Path] = None) -> Dict[str, Any]:
    """配置可用性：ready/empty/broken。empty 与 broken 都不认领任务。"""
    if root is None:
        path = Path(s.SCHEDULER_PATH)
    else:
        path = Path(root) / "integration_data" / "scheduler.json"
    if not Path(path).exists():
        return {"ok": False, "status": "empty", "path": str(path), "jobs": 0,
                "reason": "尚未初始化任务配置：先建任务再开调度"}
    try:
        document = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {"ok": False, "status": "broken", "path": str(path), "jobs": 0,
                "reason": f"任务配置损坏：{exc}"}
    jobs = document.get("jobs") if isinstance(document, dict) else None
    if not isinstance(jobs, dict):
        return {"ok": False, "status": "broken", "path": str(path), "jobs": 0,
                "reason": "任务配置缺少 jobs 字典"}
    # 配置自检要够深：否则坏任务会一路走到认领阶段才失败，然后卡在重试边界上。
    version = document.get("version")
    if version != 2:
        return {"ok": False, "status": "broken", "path": str(path), "jobs": len(jobs),
                "reason": f"任务配置版本不受支持：{version!r}（需要 2）"}
    settings = document.get("settings")
    if not isinstance(settings, dict) or settings.get("auto_schedule") is not True:
        return {"ok": False, "status": "broken", "path": str(path), "jobs": len(jobs),
                "reason": "调度总开关未打开：服务会一直空转，先在界面开启自动调度"}
    if not jobs:
        return {"ok": False, "status": "empty", "path": str(path), "jobs": 0,
                "reason": "还没有任务：先建任务再开调度"}
    for job_id, job in jobs.items():
        if not isinstance(job, dict):
            return {"ok": False, "status": "broken", "path": str(path), "jobs": len(jobs),
                    "reason": f"任务 {job_id} 不是对象"}
        for field in ("name", "project", "daily_time"):
            if not str(job.get(field) or "").strip():
                return {"ok": False, "status": "broken", "path": str(path), "jobs": len(jobs),
                        "reason": f"任务 {job_id} 缺少 {field}"}
        project = Path(str(job.get("project")))
        if not project.is_dir():
            return {"ok": False, "status": "broken", "path": str(path), "jobs": len(jobs),
                    "reason": f"任务 {job_id} 的作品目录不存在：{project}"}
    return {"ok": True, "status": "ready", "path": str(path), "jobs": len(jobs), "reason": ""}


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        try:
            import ctypes

            handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
            if handle:
                ctypes.windll.kernel32.CloseHandle(handle)
                return True
            return False
        except Exception:
            return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def read_pid(root: Optional[Path] = None) -> int:
    path = service_paths(root)["pid"]
    try:
        return int(path.read_text(encoding="utf-8").strip() or 0)
    except (OSError, ValueError):
        return 0


class SingletonBusy(RuntimeError):
    """已有实例持有服务锁。"""


class Service:
    """单协调器：OS 锁 + pid 指纹，双实例不重复写章。"""

    def __init__(self, root: Optional[Path] = None) -> None:
        self.root = Path(root) if root else bridge.COMBINED_ROOT
        self.paths = service_paths(self.root)
        self.paths["dir"].mkdir(parents=True, exist_ok=True)
        self._lock = None
        self.pid = os.getpid()

    def acquire(self) -> "Service":
        try:
            self._lock = writer.file_lock(self.paths["lock"], blocking=False)
            self._lock.__enter__()
        except RuntimeError as exc:
            raise SingletonBusy(f"已有常驻实例持有服务锁：{self.paths['lock']}") from exc
        self.paths["pid"].write_text(str(self.pid), encoding="utf-8")
        return self

    def release(self) -> None:
        try:
            if read_pid(self.root) == self.pid and self.paths["pid"].exists():
                self.paths["pid"].unlink()
        except OSError:
            pass
        if self._lock is not None:
            try:
                self._lock.__exit__(None, None, None)
            except Exception:
                pass
            self._lock = None

    def __enter__(self) -> "Service":
        return self.acquire()

    def __exit__(self, *exc: Any) -> None:
        self.release()


def health(root: Optional[Path] = None, *, interval: float = DEFAULT_INTERVAL,
           max_age: Optional[int] = None) -> Dict[str, Any]:
    """健康分项：进程、协调器心跳、配置、卷。探活不调用模型。

    `ok` 由四项合成，`reasons` 说明为什么不算健康——只输出字段而不判定，
    HEALTHCHECK 就等于永远 healthy。
    """
    paths = service_paths(root)
    pid = read_pid(root)
    alive = _pid_alive(pid)
    heartbeat = bridge.read_json(paths["heartbeat"], {}) or {}
    beat_at = heartbeat.get("at") or ""
    age = None
    if beat_at:
        try:
            age = int((datetime.now(timezone.utc) - datetime.fromisoformat(beat_at)).total_seconds())
        except (TypeError, ValueError):
            age = None
    config = config_report(root)
    volume = volume_report(root)
    limit = int(max_age if max_age is not None else max(90, float(interval) * 3))
    reasons = []
    if not alive:
        reasons.append("process_not_running")
    if age is None:
        reasons.append("no_heartbeat")
    elif age > limit:
        reasons.append(f"heartbeat_stale:{age}s>{limit}s")
    if not config["ok"]:
        reasons.append(f"config_{config['status']}")
    if not volume["ok"]:
        reasons.append(f"volume_{volume['status']}")
    return {
        "ok": not reasons,
        "reasons": reasons,
        "process": {"pid": pid, "alive": alive,
                    "schema": SCHEMA, "shutdown_requested": bool(_STOP["requested"])},
        "coordinator": {"heartbeat_at": beat_at, "age_seconds": age,
                        "state": heartbeat.get("state") or "unknown",
                        "job_id": heartbeat.get("job_id") or "",
                        "degraded": heartbeat.get("degraded") or ""},
        "config": config,
        "volume": volume,
    }


def write_checkpoint(root: Optional[Path] = None, value: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    paths = service_paths(root)
    payload = {"schema": SCHEMA, "at": bridge.now_iso(), **(value or {})}
    bridge.write_json_atomic(paths["checkpoint"], payload)
    return payload


def read_checkpoint(root: Optional[Path] = None) -> Dict[str, Any]:
    value = bridge.read_json(service_paths(root)["checkpoint"], {}) or {}
    return value if isinstance(value, dict) else {}


def write_heartbeat(root: Optional[Path] = None, **value: Any) -> None:
    paths = service_paths(root)
    bridge.write_json_atomic(paths["heartbeat"], {"schema": SCHEMA, "at": bridge.now_iso(), **value})


def request_stop(signum: int = 0, frame: Any = None) -> None:
    _STOP["requested"] = True
    _STOP["signal"] = str(signum or "")


def _start_stop_watchdog(root: Optional[Path], seconds: float) -> None:
    """收到信号后限时退出：单个任务卡住时由守护线程兜底。

    主循环只在任务边界检查信号，一次生成可能远超 25 秒；没有这条兜底，
    「限时退出」就只是文档里的一句话（systemd 到点会 SIGKILL）。
    """
    import threading

    def watch() -> None:
        while not _STOP["requested"]:
            time.sleep(0.2)
        deadline = time.monotonic() + max(1.0, float(seconds))
        while time.monotonic() < deadline:
            time.sleep(0.2)
        _safe(write_checkpoint, root, {"state": "stopping", "reason": "shutdown_timeout",
                                      "signal": _STOP["signal"]})
        sys.stderr.write("resident_service: 已停认领，但当前任务超过限时，强制退出\n")
        sys.stderr.flush()
        # 退出码 1：任务超时是异常终止，launchd（KeepAlive.SuccessfulExit=false）
        # 与 systemd（Restart=on-failure）都应该重启；用 0 会被当成正常退出而不重启。
        os._exit(1)

    threading.Thread(target=watch, name="shutdown-watchdog", daemon=True).start()


def install_signal_handlers() -> None:
    for name in ("SIGTERM", "SIGINT"):
        sig = getattr(signal, name, None)
        if sig is None:
            continue
        try:
            signal.signal(sig, request_stop)
        except (ValueError, OSError):
            continue


def _safe(call: Callable[..., Any], *args: Any, **kwargs: Any) -> str:
    """状态写入不许把服务打死：只读卷或磁盘满时降级为 stderr 诊断。

    返回错误文本（空串表示成功）。调用方据此把 degraded 写进内存态，
    而不是让 PermissionError/ENOSPC 直接冒到进程外——那会变成 exit 1，
    运维脚本就分不清「卷坏了」和「代码崩了」。
    """
    try:
        call(*args, **kwargs)
        return ""
    except OSError as error:
        sys.stderr.write(f"resident_service: 状态写入失败：{error}\n")
        sys.stderr.flush()
        return str(error)


def run(
    root: Optional[Path] = None,
    *,
    interval: float = DEFAULT_INTERVAL,
    once: bool = False,
    clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    sleep: Callable[[float], None] = time.sleep,
    shutdown_seconds: int = DEFAULT_SHUTDOWN_SECONDS,
    max_cycles: int = 0,
    force_exit: bool = True,
) -> int:
    """常驻主循环：停认领 → 当前章结束 → 写检查点 → 限时退出。

    返回 0 正常；2 已有实例；3 配置不可调度；4 卷不可写。
    """
    base = Path(root) if root else bridge.COMBINED_ROOT
    # --root 必须同时管住调度读写，否则配置读的是新卷、任务却从进程默认路径来。
    original = (s.SCHEDULER_PATH, s.RUNS_ROOT)
    if root is not None:
        s.SCHEDULER_PATH = base / "integration_data" / "scheduler.json"
        s.RUNS_ROOT = base / "integration_data" / "runs"
    volume = volume_report(base)
    if not volume["ok"]:
        _safe(write_checkpoint, base, {"state": "refused", "reason": volume["status"],
                                       "detail": volume.get("reason", "")})
        if root is not None:
            s.SCHEDULER_PATH, s.RUNS_ROOT = original
        return 4
    service = Service(base)
    try:
        service.acquire()
    except SingletonBusy as exc:
        # 不覆盖正在工作那个实例的检查点，只留一行诊断。
        sys.stderr.write(f"resident_service: 已有实例在跑：{exc}\n")
        sys.stderr.flush()
        if root is not None:
            s.SCHEDULER_PATH, s.RUNS_ROOT = original
        return 2
    _STOP["requested"] = False
    _STOP["signal"] = ""
    cycles = 0
    counts = {"claimed": 0, "skipped": 0, "failed": 0, "blocked": 0}
    state = "idle"
    degraded = ""
    if force_exit and not once:
        _start_stop_watchdog(base, shutdown_seconds)
    try:
        # 上次被强杀留下的 running/failed 批次：先补齐提交，再交给 due_jobs 重试。
        recovered = _recover_pending(base)
        while not _STOP["requested"]:
            config = config_report(root)
            volume = volume_report(base)
            degraded = "" if config["ok"] and volume["ok"] else (
                config["status"] if not config["ok"] else volume["status"])
            _safe(write_heartbeat, base, state=state, degraded=degraded)
            if degraded:
                _safe(write_checkpoint, base, {
                    "state": "degraded", "reason": config["reason"] or volume["reason"],
                    "cycles": cycles, **counts, "recovered": recovered})
                state = "degraded"
                if once or (max_cycles and cycles + 1 >= max_cycles):
                    return 0
                cycles += 1
                _wait(max(1.0, float(interval)), sleep=sleep)
                continue
            state = "polling"
            try:
                due = s.due_jobs()
            except Exception as exc:  # 单坏任务不能拖垮整个服务
                _safe(write_heartbeat, base, state="poll_error", degraded=str(exc))
                due = []
            for summary in due:
                if _STOP["requested"]:
                    break
                job_id = summary["id"] if isinstance(summary, dict) else str(summary)
                _safe(write_heartbeat, base, state="running", job_id=job_id)
                try:
                    ledger = os.environ.get("NOVEL_HELPER_COST_DB") or str(base / "integration_data" / "costs.sqlite3")
                    with model_roles.config_root(base), costs.scope(db=ledger):
                        result = s.run_once(job_id, draft_only=True)
                    counts[_outcome(result)] += 1
                except Exception as exc:
                    counts["failed"] += 1
                    _safe(write_heartbeat, base, state="job_failed", job_id=job_id, degraded=str(exc))
            state = "idle"
            _safe(write_checkpoint, base, {"state": "running", "cycles": cycles + 1,
                                           **counts, "last_poll_at": clock().isoformat(),
                                           "recovered": recovered})
            cycles += 1
            if once or (max_cycles and cycles >= max_cycles):
                break
            if _STOP["requested"]:
                break
            _wait(max(1.0, float(interval)), sleep=sleep)
        state = "stopped"
        _safe(write_checkpoint, base, {"state": "stopped", "cycles": cycles, **counts,
                                       "signal": _STOP["signal"],
                                       "shutdown_seconds": shutdown_seconds,
                                       "recovered": recovered})
        return 0
    finally:
        service.release()
        if root is not None:
            s.SCHEDULER_PATH, s.RUNS_ROOT = original


def _wait(seconds: float, sleep: Callable[[float], None] = time.sleep) -> None:
    """分片等待：信号到来后最多再等一片，不会被 PEP475 睡满整段。"""
    remaining = max(0.0, float(seconds))
    while remaining > 0 and not _STOP["requested"]:
        step = min(0.2, remaining)
        sleep(step)
        remaining -= step


def _outcome(result: Any) -> str:
    status = ""
    if isinstance(result, dict):
        status = str(result.get("status") or "")
    if status == "success":
        return "claimed"
    if status in {"already_ran", "busy", "disabled", "skipped", "stopped"}:
        return "skipped"
    if status == "blocked":
        return "blocked"
    return "failed"


def _recover_pending(base: Path) -> int:
    """把上次强杀留下的未完成提交补齐；坏项目只诊断，不阻断服务。"""
    from . import chapter_versions, scheduler

    fixed = 0
    try:
        data = scheduler.load_scheduler()
    except (ValueError, OSError) as error:
        sys.stderr.write(f"resident_service: 读调度失败，跳过提交恢复：{error}\n")
        return 0
    for job in (data.get("jobs") or {}).values():
        if not isinstance(job, dict) or not job.get("project"):
            continue
        try:
            fixed += len(chapter_versions.recover_pending(Path(job["project"])))
        except Exception as error:  # noqa: BLE001 - one bad project must not stop the service
            sys.stderr.write(f"resident_service: 恢复提交失败（{job.get('project')}）：{type(error).__name__}: {error}\n")
    return fixed


BACKUP_TREES = ("books", "works", "integration_data", "logs")
_SQLITE_SUFFIXES = {".sqlite3", ".sqlite", ".db"}
_SQLITE_HEADER = b"SQLite format 3\x00"


def _manifest_record(entries: List[Dict[str, Any]], relative: str, kind: str,
                     data: bytes) -> None:
    for row in entries:
        if row.get("path") == relative:
            row["kind"] = kind
            row["sha256"] = _digest(data)
            row["bytes"] = len(data)
            return
    entries.append({"path": relative, "kind": kind, "sha256": _digest(data),
                    "bytes": len(data)})


def _copy_into_backup(base: Path, source: Path, target: Path,
                      entries: List[Dict[str, Any]]) -> str:
    relative = source.relative_to(base)
    out = target / relative
    out.parent.mkdir(parents=True, exist_ok=True)
    data = source.read_bytes()
    out.write_bytes(data)
    _manifest_record(entries, str(relative), "copy", data)
    return str(relative)


def _reconcile_resident_versions(base: Path, target: Path,
                                 entries: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Re-copy index/body/object triples that a concurrent save split apart.

    The generic tree walk can copy ``index.json`` before a save and the body
    after it, leaving a backup whose index current-sha disagrees with the body
    it just restored (A-P2-11).  Each book's version lock is held while the
    index and the files it references are re-checked, reusing the same
    primitives as :mod:`transaction_journal`.
    """
    from . import transaction_journal as journal

    reports: List[Dict[str, Any]] = []
    for index_path in sorted(target.rglob("index.json")):
        if index_path.parent.name != "chapter_versions" or index_path.parent.parent.name != ".webnovel":
            continue
        try:
            book_rel = index_path.relative_to(target).parts[:-3]
        except ValueError:
            continue
        project = base.joinpath(*book_rel)
        index_rel = Path(*book_rel) / ".webnovel" / "chapter_versions" / "index.json"
        dest_root = target.joinpath(*book_rel)
        problems: List[str] = []
        chapters = 0
        objects = 0
        try:
            with journal._versions_lock(project, 5.0):
                backed_receipt = None
                for name in journal._WRITER_RECEIPT_PATHS:
                    journal.assert_within(project, name)
                    receipt = project / name
                    relative = str(receipt.relative_to(base))
                    if receipt.is_file():
                        _copy_into_backup(base, receipt, target, entries)
                        if backed_receipt is None:
                            backed_receipt = target / relative
                    elif any(row.get("path") == relative for row in entries):
                        (target / relative).unlink(missing_ok=True)
                        entries[:] = [row for row in entries if row.get("path") != relative]
                source_index = project / ".webnovel" / "chapter_versions" / "index.json"
                if not source_index.is_file():
                    continue
                _copy_into_backup(base, source_index, target, entries)
                try:
                    index_data = json.loads(
                        (dest_root / ".webnovel" / "chapter_versions" / "index.json")
                        .read_text(encoding="utf-8-sig"))
                except (OSError, ValueError):
                    reports.append({"book": str(Path(*book_rel)), "ok": False,
                                    "problems": ["index_unreadable"]})
                    continue
                if backed_receipt is not None:
                    problems.extend(journal._receipt_version_problems(index_data, backed_receipt.read_bytes()))
                current = journal._index_current(index_data)
                source_bodies = journal._body_files_by_chapter(project / "正文")
                dest_body = dest_root / "正文"
                backup_bodies = journal._body_files_by_chapter(dest_body)
                for number, sha in sorted(current.items()):
                    bodies = [(path, journal._file_sha(path)) for path in source_bodies.get(number, [])]
                    if any(actual == sha for _, actual in bodies):
                        chapters += 1
                    else:
                        problems.append(f"index_body_missing:{number}")
                    if len(bodies) > 1:
                        problems.append(f"index_body_duplicate:{number}")
                    elif bodies and bodies[0][1] == sha:
                        keep = bodies[0][0]
                        for stale in backup_bodies.get(number, []):
                            if stale.name == keep.name:
                                continue
                            try:
                                stale.unlink()
                            except OSError:
                                continue
                            stale_rel = str(stale.relative_to(target))
                            entries[:] = [row for row in entries if row.get("path") != stale_rel]
                    for body_path, actual in bodies:
                        target_body = dest_body / body_path.name
                        if actual is not None and journal._file_sha(target_body) != actual:
                            _copy_into_backup(base, body_path, target, entries)
                for number, sha in journal._index_version_objects(index_data):
                    objects += 1
                    source_object = project / ".webnovel" / "chapter_versions" / "objects" / f"{sha}.txt"
                    dest_object = dest_root / ".webnovel" / "chapter_versions" / "objects" / f"{sha}.txt"
                    if not source_object.is_file() or journal._file_sha(source_object) != sha:
                        problems.append(f"index_object_missing:{number}:{sha}")
                        continue
                    if journal._file_sha(dest_object) != sha:
                        _copy_into_backup(base, source_object, target, entries)
                for folder, archived, payload_sha in journal._trash_entries(dest_root / ".webnovel" / "trash"):
                    if not journal._trash_payload_intact(folder, payload_sha):
                        problems.append(f"trash_payload_missing:{folder.name}")
                    for sha, rel in journal._trash_history_objects(archived, payload_sha):
                        if journal._file_sha(dest_root / rel) == sha:
                            continue
                        source = project / rel
                        if not journal._is_link_like(source) and journal._file_sha(source) == sha:
                            _copy_into_backup(base, source, target, entries)
                        else:
                            problems.append(f"trash_object_missing:{folder.name}:{sha}")
        except Exception as exc:  # noqa: BLE001 - one bad book must not abort backup
            reports.append({"book": str(Path(*book_rel)), "ok": False,
                            "problems": [f"reconcile_error:{type(exc).__name__}"]})
            continue
        reports.append({"book": str(Path(*book_rel)), "ok": not problems,
                        "problems": problems, "chapters": chapters, "objects": objects})
    return reports


def _backup_tree(base: Path, destination: Path) -> Iterable[Path]:
    """共用文件与数据库的备份白名单。"""
    root = base.resolve()
    excluded = (service_dir(base).resolve(), destination.resolve())
    for name in BACKUP_TREES:
        folder = base / name
        if not folder.is_dir() or folder.is_symlink():
            continue
        for path in sorted(folder.rglob("*")):
            if not path.is_file() or path.is_symlink() or path.name.endswith(("-wal", "-shm")):
                continue
            resolved = path.resolve()
            if not resolved.is_relative_to(root / name):
                continue
            if any(resolved.is_relative_to(skip) for skip in excluded):
                continue
            yield path


def _workbench_backup_members(paths: Iterable[Path]) -> Iterable[Path]:
    return (path for path in paths if path.parent.name == ".webnovel" and path.name == "workbench.sqlite3")


def _reconcile_resident_annotation_snapshots(base: Path, target: Path,
                                             entries: List[Dict[str, Any]]) -> List[str]:
    from . import transaction_journal as journal

    members = {Path(row["path"]) for row in entries}
    problems: List[str] = []
    for workbench in sorted(_workbench_backup_members(members)):
        try:
            data = (target / workbench).read_bytes()
        except OSError:
            problems.append(f"{workbench}:annotation_snapshot_unreadable")
            continue
        book = workbench.parent.parent
        for digest, relative in journal._annotation_snapshot_members(data):
            member = book / relative
            if member in members and journal._file_sha(target / member) == digest:
                continue
            original = base / member
            if not journal._is_link_like(original) and journal._file_sha(original) == digest:
                _copy_into_backup(base, original, target, entries)
                members.add(member)
            else:
                problems.append(f"{book}:annotation_snapshot_missing:{digest}")
    return problems


def backup(root: Optional[Path] = None, dest: Optional[Path] = None, *, now: Optional[datetime] = None) -> Dict[str, Any]:
    """一致性备份：SQLite 用 backup API，正文/回执/运行记录按白名单递归复制。"""
    base = Path(root) if root else bridge.COMBINED_ROOT
    if not dest:
        stamp = (now or datetime.now(timezone.utc)).strftime("%Y%m%dT%H%M%SZ")
        target = service_paths(base)["backups"] / f"backup-{stamp}"
    else:
        target = Path(dest)
    base_root = base.resolve()
    target_root = target.resolve()
    inside_source = any(target_root.is_relative_to((base_root / name).resolve()) for name in BACKUP_TREES)
    if (base_root.is_relative_to(target_root)
            or (inside_source and not target_root.is_relative_to(service_paths(base)["backups"].resolve()))):
        raise ValueError("备份目标不能覆盖数据卷或其备份源目录")
    target.mkdir(parents=True, exist_ok=True)
    manifest_files: List[Dict[str, Any]] = []
    inputs = list(_backup_tree(base, target))
    databases = set()
    for path in inputs:
        if path.suffix.lower() in _SQLITE_SUFFIXES:
            with path.open("rb") as stream:
                header = stream.read(len(_SQLITE_HEADER))
                if header == _SQLITE_HEADER or (not header and path.suffix.lower() != ".db"):
                    databases.add(path)
                elif path.suffix.lower() != ".db":
                    raise ValueError(f"SQLite 备份校验失败：{path.relative_to(base)}")
    for db_path in sorted(databases):
        relative = db_path.relative_to(base)
        out = target / relative
        out.parent.mkdir(parents=True, exist_ok=True)
        source = sqlite3.connect(str(db_path))
        try:
            clone = sqlite3.connect(str(out))
            try:
                source.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                source.backup(clone)
                if clone.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                    raise ValueError(f"SQLite 备份校验失败：{relative}")
            finally:
                clone.close()
        finally:
            source.close()
        manifest_files.append({"path": str(relative), "kind": "sqlite",
                               "sha256": _file_sha(out), "bytes": out.stat().st_size})
    for item in (path for path in inputs if path not in databases):
        relative = item.relative_to(base)
        out = target / relative
        out.parent.mkdir(parents=True, exist_ok=True)
        data = item.read_bytes()
        out.write_bytes(data)
        manifest_files.append({"path": str(relative), "kind": "copy",
                               "sha256": _digest(data), "bytes": len(data)})
    consistency = _reconcile_resident_versions(base, target, manifest_files)
    problems = [f"{row.get('book')}:{item}" for row in consistency
                for item in (row.get("problems") or [])]
    problems.extend(_reconcile_resident_annotation_snapshots(base, target, manifest_files))
    manifest = {"schema": SCHEMA, "created_at": bridge.now_iso(), "files": len(manifest_files),
                "root": str(base), "dest": str(target), "contents": manifest_files,
                "versions_consistency": consistency,
                "ok": not problems, "problems": problems}
    bridge.write_json_atomic(target / "backup.json", manifest)
    return manifest


def _digest(data: bytes) -> str:
    import hashlib

    return hashlib.sha256(data).hexdigest()


def _file_sha(path: Path) -> str:
    return _digest(path.read_bytes())


def restore(root: Optional[Path] = None, source: Optional[Path] = None, *,
            force: bool = False, allow_root_mismatch: bool = False) -> Dict[str, Any]:
    """还原：先拿服务锁，原子落盘，清掉旧 WAL，再核对 root。"""
    base = Path(root) if root else bridge.COMBINED_ROOT
    if not source:
        candidates = sorted(service_paths(base)["backups"].glob("backup-*"))
        if not candidates:
            raise ValueError("没有可用的备份目录")
        source = candidates[-1]
    source = Path(source)
    manifest_path = source / "backup.json"
    if not manifest_path.exists():
        raise ValueError(f"备份缺少 backup.json：{source}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or manifest.get("ok") is False:
        raise ValueError("备份清单标记为不一致，拒绝还原")
    recorded = str(manifest.get("root") or "")
    if recorded and not allow_root_mismatch:
        try:
            same = Path(recorded).resolve() == base.resolve()
        except OSError:
            same = False
        if not same:
            raise ValueError(f"备份来自另一个卷：{recorded}；确认要还原请显式允许换卷")
    # 服务锁比 pid 可靠：持锁说明真有实例在工作（容器里 pid 1 在宿主看不见）。
    try:
        with writer.file_lock(service_paths(base)["lock"], blocking=False):
            restored = _restore_into(base, source, force, manifest)
    except ValueError:
        raise
    except (RuntimeError, OSError) as error:
        raise ValueError(f"服务仍在运行：先停止再还原（{error}）") from None
    return {"schema": SCHEMA, "restored": restored, "source": str(source),
            "created_at": manifest.get("created_at", ""), "forced": bool(force)}


def _restore_into(base: Path, source: Path, force: bool,
                  manifest: Dict[str, Any]) -> int:
    source_root = source.resolve()
    base_root = base.resolve()
    items: List[tuple] = []
    contents = manifest.get("contents")
    if not isinstance(contents, list):
        raise ValueError("备份清单缺少 contents 校验表，拒绝无校验还原")
    if not contents:
        if manifest.get("files") == 0:
            return 0
        raise ValueError("备份清单 contents 为空，拒绝绕过完整性校验")
    # Validate the whole manifest *before* writing anything: a corrupted
    # or tampered backup must be refused instead of quietly restored
    # (A-P3-06 / P2-B16).
    for entry in contents:
        if not isinstance(entry, dict):
            raise ValueError("备份清单条目无效")
        relative = str(entry.get("path") or "")
        candidate = Path(relative)
        if (not relative or candidate.is_absolute() or ".." in candidate.parts
                or relative == "backup.json"):
            raise ValueError(f"备份清单路径不安全：{relative}")
        if entry.get("sha256") is None or entry.get("bytes") is None:
            raise ValueError(f"备份清单缺少校验信息：{relative}")
        path = source / relative
        if path.is_symlink():
            raise ValueError(f"备份文件禁止为符号链接：{relative}")
        probe = path.parent
        while probe != source and source in probe.parents:
            if probe.is_symlink():
                raise ValueError(f"备份目录包含符号链接：{relative}")
            probe = probe.parent
        try:
            path.resolve().relative_to(source_root)
        except (OSError, ValueError):
            raise ValueError(f"备份清单路径越界：{relative}") from None
        if not path.is_file():
            raise ValueError(f"备份文件缺失：{relative}")
        data = path.read_bytes()
        if len(data) != int(entry.get("bytes")) or _digest(data) != str(entry.get("sha256")):
            raise ValueError(f"备份已损坏（哈希不符）：{relative}")
        target_out = base / relative
        try:
            target_out.resolve().relative_to(base_root)
        except (OSError, ValueError):
            raise ValueError(f"还原目标路径越界：{relative}") from None
        items.append((Path(relative), data))
    from . import transaction_journal as journal

    verified = dict(items)
    indexed_suffix = (".webnovel", "chapter_versions", "index.json")
    for member, data in verified.items():
        if member.parts[-3:] != indexed_suffix:
            continue
        book = member.parent.parent.parent
        receipts = next((verified[book / name] for name in journal._WRITER_RECEIPT_PATHS
                         if book / name in verified), None)
        if receipts is not None:
            try:
                index_data = json.loads(data.decode("utf-8-sig"))
            except (UnicodeDecodeError, ValueError):
                continue
            problems = journal._receipt_version_problems(index_data, receipts)
            if problems:
                raise ValueError(f"备份审查回执缺少对应版本（{book} / {problems[0]}）")
    for workbench in _workbench_backup_members(verified):
        book = workbench.parent.parent
        for digest, relative in journal._annotation_snapshot_members(verified[workbench]):
            snapshot = verified.get(book / relative)
            if snapshot is None or _digest(snapshot) != digest:
                raise ValueError(f"备份缺少批注快照（annotation_snapshot_missing，{book} / {digest}）")
    # Refuse before touching any target so a half-restore cannot happen.
    for relative, _data in items:
        out = base / relative
        if out.exists() and not force:
            raise ValueError(f"目标已有同名文件，拒绝覆盖：{relative}")
    restored = 0
    for relative, data in items:
        out = base / relative
        out.parent.mkdir(parents=True, exist_ok=True)
        temp = out.with_name(out.name + ".restore.tmp")
        try:
            temp.write_bytes(data)
            os.replace(temp, out)
        finally:
            try:
                temp.unlink()
            except OSError:
                pass
        if out.suffix.lower() in _SQLITE_SUFFIXES and data.startswith(_SQLITE_HEADER):
            for suffix in ("-wal", "-shm"):
                sidecar = out.with_name(out.name + suffix)
                if sidecar.exists():
                    sidecar.unlink()
        restored += 1
    return restored


def main(argv: Optional[List[str]] = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="码章鲸常驻存稿服务（Linux/macOS amd64/arm64）")
    parser.add_argument("command", choices=["start", "health", "inventory", "status",
                                            "backup", "restore", "checkpoint", "platform"])
    parser.add_argument("--root", default="")
    parser.add_argument("--interval", type=float, default=DEFAULT_INTERVAL)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--max-cycles", type=int, default=0)
    parser.add_argument("--dest", default="")
    parser.add_argument("--source", default="")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--allow-root-mismatch", action="store_true")
    args = parser.parse_args(argv)
    root = Path(args.root) if args.root else None
    if args.command == "start":
        install_signal_handlers()
        return run(root, interval=args.interval, once=args.once, max_cycles=args.max_cycles)
    if args.command == "health":
        report = health(root, interval=args.interval)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        if report["ok"]:
            return 0
        sys.stderr.write("resident_service: 不健康：" + ",".join(report["reasons"]) + "\n")
        return 1
    if args.command == "inventory":
        print(json.dumps(inventory(), ensure_ascii=False, indent=2))
        return 0
    if args.command == "platform":
        from . import platform_support
        print(json.dumps(platform_support.matrix(), ensure_ascii=False, indent=2))
        return 0
    if args.command == "status":
        print(json.dumps({"pid": read_pid(root), "checkpoint": read_checkpoint(root)},
                         ensure_ascii=False, indent=2))
        return 0
    if args.command == "checkpoint":
        print(json.dumps(read_checkpoint(root), ensure_ascii=False, indent=2))
        return 0
    if args.command == "backup":
        report = backup(root, Path(args.dest) if args.dest else None)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["ok"] else 1
    print(json.dumps(restore(root, Path(args.source) if args.source else None, force=args.force,
                             allow_root_mismatch=bool(args.allow_root_mismatch)),
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
