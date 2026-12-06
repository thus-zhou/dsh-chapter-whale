"""Script and shell tools.  Real OS permissions; no false sandbox claims."""

from __future__ import annotations

import os
import shlex
import subprocess
from typing import Any, Dict, List

from cw_core.agent.registry import Tool, ToolContext, ToolRegistry
from cw_core.errors import Forbidden, Invalid
from cw_core.paths import is_within, real
from cw_core.policy.engine import ToolSpec

MAX_OUTPUT = 64 * 1024


def _cwd(ctx: ToolContext, raw: str) -> str:
    if not raw:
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


def _run(command: List[str], cwd: str, timeout_ms: int, ctx: ToolContext) -> Dict[str, Any]:
    try:
        completed = subprocess.run(
            command, cwd=cwd, env=_clean_env(), capture_output=True, timeout=max(timeout_ms, 1000) / 1000.0,
        )
    except FileNotFoundError as exc:
        raise Invalid(f"executable not found: {command[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        return {"exitCode": 124, "timedOut": True, "stdout": (exc.stdout or b"")[:MAX_OUTPUT].decode("utf-8", "replace"),
                "stderr": (exc.stderr or b"")[:MAX_OUTPUT].decode("utf-8", "replace")}
    return {
        "exitCode": completed.returncode,
        "timedOut": False,
        "stdout": completed.stdout[:MAX_OUTPUT].decode("utf-8", "replace"),
        "stderr": completed.stderr[:MAX_OUTPUT].decode("utf-8", "replace"),
        "truncated": len(completed.stdout) > MAX_OUTPUT or len(completed.stderr) > MAX_OUTPUT,
    }


def _script(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    path = real(args["path"])
    roots = [real(root) for root in ctx.scope.get("rootIds") or []]
    if not roots or not any(is_within(path, root) or path == root for root in roots):
        raise Forbidden("script is outside the authorized roots")
    if not path.is_file():
        raise Invalid("script does not exist")
    import hashlib

    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if args.get("sha256") and args["sha256"] != digest:
        raise Forbidden("script bytes changed after approval", details={"sha256": digest})
    cwd = _cwd(ctx, args.get("cwd") or str(path.parent))
    interpreter = args.get("argv") or []
    if not isinstance(interpreter, list) or not interpreter:
        raise Invalid("argv must be a non-empty list")
    command = [str(part) for part in interpreter] + [str(path)]
    result = _run(command, cwd, int(args.get("timeoutMs") or 30000), ctx)
    result["scriptSha256"] = digest
    return result


def _shell(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    command_text = args.get("command")
    if not command_text:
        raise Invalid("command is required")
    if args.get("argv"):
        command = [str(part) for part in args["argv"]]
    else:
        command = shlex.split(command_text, posix=os.name != "nt")
    cwd = _cwd(ctx, args.get("cwd"))
    return _run(command, cwd, int(args.get("timeoutMs") or 30000), ctx)


def register_shell_tools(registry: ToolRegistry) -> None:
    registry.register(Tool(ToolSpec(
        id="os.run_script", version="1.0.0", risk=3, effect="process", idempotency="operation_key",
        timeout_ms=60000, scope_fields=("rootIds",), description="运行已获授权的脚本",
        input_schema={"type": "object", "properties": {"path": {"type": "string"}, "argv": {"type": "array"},
                                                       "cwd": {"type": "string"}, "sha256": {"type": "string"},
                                                       "timeoutMs": {"type": "integer"}},
                      "required": ["path", "argv"]},
    ), _script))
    registry.register(Tool(ToolSpec(
        id="os.shell", version="1.0.0", risk=3, effect="process", idempotency="operation_key",
        timeout_ms=60000, scope_fields=("rootIds",), description="在授权目录运行系统命令（真实用户权限）",
        input_schema={"type": "object", "properties": {"command": {"type": "string"}, "argv": {"type": "array"},
                                                       "cwd": {"type": "string"}, "timeoutMs": {"type": "integer"}}},
    ), _shell))
