"""Script and shell tools.  Real OS permissions; no false sandbox claims."""

from __future__ import annotations

import hashlib
import os
import re
import shlex
import shutil
import signal
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List

from cw_core.agent.registry import Tool, ToolContext, ToolRegistry
from cw_core.errors import Forbidden, Invalid, ScopeUnenforceable
from cw_core.paths import is_within, real
from cw_core.policy.engine import ToolSpec

from .args import valid_args

MAX_OUTPUT = 64 * 1024
MAX_BUFFER = MAX_OUTPUT * 2
MAX_SCRIPT_BYTES = 8 * 1024 * 1024
POLL_SECONDS = 0.02
HOST_WIDE_MARKER = {"hostWide": True, "scopeEnforced": False}

# ``os.run_script`` executes ``<interpreter> <flags> <script>``.  Only these
# interpreters and inert flags are accepted: a model-chosen ``-c``/``-e`` turns
# an approved script path into arbitrary code execution.
_INTERPRETER = re.compile(
    r"^(python|pypy|py|node|nodejs|deno|bun|ruby|perl|php|bash|sh|dash|zsh|rscript)(\d+(\.\d+)*)?$"
)
_SAFE_ARGV_FLAGS = frozenset({
    "-B", "-E", "-I", "-O", "-OO", "-S", "-s", "-u", "--no-site-packages", "--no-warnings",
})
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


def _cwd(ctx: ToolContext, raw: Any) -> str:
    if not isinstance(raw, str) or not raw:
        raise Invalid("cwd is required")
    target = real(raw)
    roots = [real(root) for root in ctx.scope.get("rootIds") or []]
    if not roots or not any(is_within(target, root) or target == root for root in roots):
        raise Forbidden("cwd is outside the authorized roots")
    if not target.is_dir():
        raise Invalid("cwd is not a directory")
    return str(target)


def _clean_env() -> Dict[str, str]:
    keep = {"PATH", "LANG", "LC_ALL", "TZ", "HOME", "TMPDIR", "TEMP", "TMP", "SYSTEMROOT", "COMSPEC",
            "PYTHONPATH", "PYTHONHOME", "USERPROFILE"}
    return {key: value for key, value in os.environ.items() if key in keep}


def _assert_host_wide_allowed(ctx: ToolContext) -> None:
    """OS processes cannot be confined to ``rootIds``; refuse a scope that demands it."""

    scope = ctx.scope or {}
    sandbox = str(scope.get("sandbox") or "").strip().lower()
    if scope.get("enforceRoots") is True or sandbox in {"root", "roots", "rootids", "book"}:
        raise ScopeUnenforceable(
            "os.shell/os.run_script run with the host user's permissions; rootIds only bound cwd and "
            "cannot be enforced at the OS level",
            details={"toolScope": "host-wide"},
        )


def _timeout_seconds(value: Any, cap_ms: int) -> float:
    if value is None:
        requested = int(cap_ms)
    else:
        if isinstance(value, bool):
            raise Invalid("timeoutMs must be an integer")
        try:
            requested = int(value)
        except (TypeError, ValueError):
            raise Invalid("timeoutMs must be an integer") from None
    cap = max(int(cap_ms), 1000)
    return min(max(requested, 1000), cap) / 1000.0


def _cancel_requested(ctx: ToolContext) -> bool:
    cancel = getattr(ctx, "cancel", None)
    if cancel is None:
        return False
    if callable(cancel):
        try:
            return bool(cancel())
        except Exception:  # noqa: BLE001 - a broken cancel hook must not wedge the tool
            return False
    cancelled = getattr(cancel, "cancelled", None)
    if cancelled is not None:
        try:
            return bool(cancelled() if callable(cancelled) else cancelled)
        except Exception:  # noqa: BLE001
            return False
    is_set = getattr(cancel, "is_set", None)
    if callable(is_set):
        try:
            return bool(is_set())
        except Exception:  # noqa: BLE001
            return False
    return False


def _kill_group(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=5, check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            pass
    else:
        try:
            os.killpg(os.getpgid(process.pid), signal.SIGKILL)
            return
        except (ProcessLookupError, PermissionError, OSError):
            pass
    try:
        process.kill()
    except OSError:
        pass


def _size(handle: Any) -> int:
    try:
        return os.fstat(handle.fileno()).st_size
    except OSError:
        return 0


def _run(command: List[str] | str, cwd: str, timeout_ms: Any, ctx: ToolContext, cap_ms: int) -> Dict[str, Any]:
    timeout = _timeout_seconds(timeout_ms, cap_ms)
    if _cancel_requested(ctx):
        return {"exitCode": 130, "timedOut": False, "cancelled": True, "stdout": "", "stderr": "",
                "truncated": False, **HOST_WIDE_MARKER}

    kwargs: Dict[str, Any] = {}
    if os.name != "nt":
        kwargs["start_new_session"] = True
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        try:
            process = subprocess.Popen(
                command, cwd=cwd, env=_clean_env(), stdin=subprocess.DEVNULL,
                stdout=out, stderr=err, **kwargs,
            )
        except FileNotFoundError as exc:
            raise Invalid("executable not found") from exc
        deadline = time.monotonic() + timeout
        timed_out = cancelled = overflow = False
        while True:
            if process.poll() is not None:
                break
            if _cancel_requested(ctx):
                cancelled = True
                _kill_group(process)
                break
            if _size(out) + _size(err) > MAX_BUFFER:
                overflow = True
                _kill_group(process)
                break
            if time.monotonic() >= deadline:
                timed_out = True
                _kill_group(process)
                break
            time.sleep(POLL_SECONDS)
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            _kill_group(process)
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:  # pragma: no cover - SIGKILL should always land
                pass
        out.seek(0)
        err.seek(0)
        stdout = out.read(MAX_OUTPUT + 1)
        stderr = err.read(MAX_OUTPUT + 1)

    exit_code = 124 if timed_out else (130 if cancelled else int(process.returncode or 0))
    return {
        "exitCode": exit_code,
        "timedOut": timed_out,
        "cancelled": cancelled,
        "stdout": stdout[:MAX_OUTPUT].decode("utf-8", "replace"),
        "stderr": stderr[:MAX_OUTPUT].decode("utf-8", "replace"),
        "truncated": overflow or len(stdout) > MAX_OUTPUT or len(stderr) > MAX_OUTPUT,
        **HOST_WIDE_MARKER,
    }


def _interpreter_name(path: Path) -> str:
    """Normalize Windows launcher suffixes before applying the allowlist."""

    return re.sub(r"\.(exe|cmd|bat|com)$", "", path.name.lower())


def _interpreter(argv: Any, roots: List[Path]) -> List[str]:
    if not isinstance(argv, list) or not argv:
        raise Invalid("argv must be a non-empty list")
    parts = [str(part) for part in argv]
    executable = parts[0]
    if not os.path.isabs(executable):
        if os.name != "nt":
            raise Invalid("argv[0] must be an absolute interpreter path")
        executable = shutil.which(executable) or ""
        if not executable:
            raise Invalid(f"interpreter not found: {parts[0]}")
    resolved = real(executable)
    if not resolved.is_file():
        raise Invalid(f"interpreter not found: {executable}")
    if any(is_within(resolved, root) or resolved == root for root in roots):
        raise Forbidden("interpreter inside the authorized roots is not allowed for script tools")
    if not _INTERPRETER.match(_interpreter_name(resolved)):
        raise Invalid(f"interpreter {resolved.name!r} is not in the script allowlist")
    for flag in parts[1:]:
        if flag not in _SAFE_ARGV_FLAGS:
            raise Invalid(f"interpreter flag {flag!r} is not allowed for script tools")
    return [str(resolved)] + parts[1:]


@valid_args
def _script(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    _assert_host_wide_allowed(ctx)
    raw = args.get("path")
    if not isinstance(raw, str) or not raw:
        raise Invalid("path is required")
    if not os.path.isabs(raw):
        raise Invalid("script path must be absolute")
    path = real(raw)
    roots = [real(root) for root in ctx.scope.get("rootIds") or []]
    if not roots or not any(is_within(path, root) or path == root for root in roots):
        raise Forbidden("script is outside the authorized roots")
    if not path.is_file():
        raise Invalid("script does not exist")
    size = path.stat().st_size
    if size > MAX_SCRIPT_BYTES:
        raise Invalid(f"script is {size} bytes, above the {MAX_SCRIPT_BYTES} byte limit", code="file_too_large")
    expected = args.get("sha256")
    if not isinstance(expected, str) or not _SHA256.match(expected.lower()):
        raise Invalid("sha256 is required: the approved script digest must be supplied and matched")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if expected.lower() != digest:
        raise Forbidden("script bytes changed after approval", details={"sha256": digest})
    cwd = _cwd(ctx, args.get("cwd") or str(path.parent))
    command = _interpreter(args.get("argv"), roots) + [str(path)]
    result = _run(command, cwd, args.get("timeoutMs"), ctx, 60000)
    result["scriptSha256"] = digest
    return result


@valid_args
def _shell(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    _assert_host_wide_allowed(ctx)
    command_text = args.get("command")
    if command_text is None:
        raise Invalid("command is required")
    if not isinstance(command_text, str):
        raise Invalid("command must be a string")
    argv = args.get("argv")
    if argv is not None:
        if not isinstance(argv, list) or not argv:
            raise Invalid("argv must be a non-empty list")
        command = [str(part) for part in argv]
    elif os.name == "nt":
        # CreateProcess takes a command line. Splitting and then re-quoting it
        # with POSIX shlex rules changes literal quotes in native arguments.
        command = command_text.strip()
    else:
        try:
            command = shlex.split(command_text)
        except ValueError as exc:
            raise Invalid(f"cannot parse command: {exc}") from exc
    if not command:
        raise Invalid("command is required")
    cwd = _cwd(ctx, args.get("cwd"))
    return _run(command, cwd, args.get("timeoutMs"), ctx, 60000)


def register_shell_tools(registry: ToolRegistry) -> None:
    registry.register(Tool(ToolSpec(
        id="os.run_script", version="1.0.0", risk=3, effect="process", idempotency="operation_key",
        timeout_ms=60000, scope_fields=("rootIds",),
        description="运行已获授权的脚本（host-wide：真实用户权限，rootIds 仅约束 cwd）",
        input_schema={"type": "object", "properties": {"path": {"type": "string"}, "argv": {"type": "array"},
                                                       "cwd": {"type": "string"}, "sha256": {"type": "string"},
                                                       "timeoutMs": {"type": "integer"}},
                      "required": ["path", "argv", "sha256"]},
    ), _script))
    registry.register(Tool(ToolSpec(
        id="os.shell", version="1.0.0", risk=3, effect="process", idempotency="operation_key",
        timeout_ms=60000, scope_fields=("rootIds",),
        description="在授权目录运行系统命令（host-wide：真实用户权限，rootIds 仅约束 cwd，不是 OS 沙箱）",
        input_schema={"type": "object", "properties": {"command": {"type": "string"}, "argv": {"type": "array"},
                                                       "cwd": {"type": "string"}, "timeoutMs": {"type": "integer"}}},
    ), _shell))
