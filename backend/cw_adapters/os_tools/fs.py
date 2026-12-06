"""File tools with real-path guards and a recoverable trash."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path
from typing import Any, Dict, List

from cw_core.agent.registry import Tool, ToolContext, ToolRegistry
from cw_core.errors import Forbidden, Invalid, NotFound
from cw_core.paths import is_within, real
from cw_core.policy.engine import ToolSpec

MAX_READ_BYTES = 2 * 1024 * 1024


def _roots(ctx: ToolContext) -> List[Path]:
    roots = ctx.scope.get("rootIds") or []
    resolved = []
    for item in roots:
        path = Path(item)
        if not path.is_absolute():
            continue
        resolved.append(real(path))
    if not resolved:
        base = ctx.scope.get("workspacePath")
        if base:
            resolved.append(real(base))
    if not resolved:
        raise Forbidden("no authorized root in this call scope")
    return resolved


def _resolve(ctx: ToolContext, raw: str) -> Path:
    if not raw:
        raise Invalid("path is required")
    candidate = Path(raw).expanduser()
    if not candidate.is_absolute():
        raise Invalid("path must be absolute; callers resolve relative paths against a declared root")
    target = real(candidate)
    if not any(is_within(target, root) or target == root for root in _roots(ctx)):
        raise Forbidden("path escapes the authorized roots", details={"path": str(target)})
    return target


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _trash_root(ctx: ToolContext) -> Path:
    base = Path(ctx.scope.get("workspacePath") or (_roots(ctx)[0]))
    return base / ".chapterwhale" / "trash"


def _move_to_trash(ctx: ToolContext, target: Path) -> Path:
    root = _trash_root(ctx)
    root.mkdir(parents=True, exist_ok=True)
    stamp = ctx.clock.now().strftime("%Y%m%dT%H%M%S%f")
    destination = root / f"{stamp}-{target.name}"
    shutil.move(str(target), str(destination))
    return destination


def _list(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    target = _resolve(ctx, args["path"])
    if not target.is_dir():
        raise Invalid("path is not a directory")
    entries = []
    for entry in sorted(target.iterdir(), key=lambda p: p.name):
        try:
            stat = entry.lstat()
        except OSError:
            continue
        entries.append({
            "name": entry.name,
            "type": "dir" if entry.is_dir() else ("link" if entry.is_symlink() else "file"),
            "size": stat.st_size,
            "modifiedUtc": ctx.clock.now().fromtimestamp(stat.st_mtime, tz=ctx.clock.now().tzinfo).isoformat(),
        })
    return {"path": str(target), "entries": entries[:2000]}


def _stat(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    target = _resolve(ctx, args["path"])
    if not target.exists():
        raise NotFound(f"no such path {target}")
    stat = target.stat()
    return {"path": str(target), "size": stat.st_size, "isDir": target.is_dir(),
            "sha256": _sha256(target) if target.is_file() else None}


def _read(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    target = _resolve(ctx, args["path"])
    if not target.is_file():
        raise Invalid("path is not a file")
    size = target.stat().st_size
    limit = min(int(args.get("maxBytes") or MAX_READ_BYTES), MAX_READ_BYTES)
    if size > limit:
        raise Invalid(f"file is {size} bytes, above the {limit} byte limit", code="file_too_large")
    raw = target.read_bytes()
    encoding = args.get("encoding") or "utf-8"
    if encoding == "auto":
        for candidate in ("utf-8-sig", "utf-8", "gb18030"):
            try:
                return {"path": str(target), "text": raw.decode(candidate), "encoding": candidate,
                        "sha256": _sha256(target), "bytes": size}
            except UnicodeDecodeError:
                continue
        raise Invalid("cannot decode file; pass an explicit encoding")
    try:
        text = raw.decode(encoding)
    except UnicodeDecodeError as exc:
        raise Invalid(f"cannot decode as {encoding}: {exc}") from exc
    return {"path": str(target), "text": text, "encoding": encoding, "sha256": _sha256(target), "bytes": size}


def _write(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    target = _resolve(ctx, args["path"])
    text = args.get("text")
    if text is None:
        raise Invalid("text is required")
    if target.exists() and not args.get("overwrite"):
        raise Invalid("file exists; pass overwrite=true to replace", code="file_exists")
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".cwtmp")
    with open(tmp, "w", encoding=args.get("encoding") or "utf-8", newline="") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, target)
    return {"path": str(target), "sha256": _sha256(target), "bytes": target.stat().st_size}


def _mkdir(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    target = _resolve(ctx, args["path"])
    target.mkdir(parents=True, exist_ok=True)
    return {"path": str(target), "created": True}


def _copy(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    source = _resolve(ctx, args["source"])
    destination = _resolve(ctx, args["destination"])
    if not source.exists():
        raise NotFound("source does not exist")
    if destination.exists() and not args.get("overwrite"):
        raise Invalid("destination exists", code="file_exists")
    if destination.is_dir():
        destination = destination / source.name
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp = destination.with_name(destination.name + ".cwcopy")
    if source.is_dir():
        shutil.copytree(source, tmp, symlinks=False)
    else:
        shutil.copy2(source, tmp)
    expected = _sha256(source) if source.is_file() else None
    if expected and _sha256(tmp) != expected:
        shutil.rmtree(tmp, ignore_errors=True) if tmp.is_dir() else tmp.unlink(missing_ok=True)
        raise Invalid("copy verification failed")
    os.replace(tmp, destination)
    return {"destination": str(destination), "sha256": expected}


def _move(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    source = _resolve(ctx, args["source"])
    destination = _resolve(ctx, args["destination"])
    if not source.exists():
        raise NotFound("source does not exist")
    if source == destination:
        return {"moved": False, "path": str(source)}
    if not args.get("overwrite") and destination.exists():
        raise Invalid("destination exists", code="file_exists")
    destination.parent.mkdir(parents=True, exist_ok=True)
    if source.stat().st_dev != destination.parent.stat().st_dev:
        _copy({"source": str(source), "destination": str(destination), "overwrite": True}, ctx)
        if source.is_dir():
            shutil.rmtree(source)
        else:
            source.unlink()
    else:
        os.replace(source, destination)
    return {"moved": True, "source": str(source), "destination": str(destination)}


def _trash(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    target = _resolve(ctx, args["path"])
    if not target.exists():
        raise NotFound("path does not exist")
    moved = _move_to_trash(ctx, target)
    return {"trashed": str(target), "recoverableAt": str(moved)}


def _spec(tool_id: str, risk: int, description: str, schema: Dict[str, Any],
          effect: str = "read", idempotency: str = "pure") -> ToolSpec:
    return ToolSpec(id=tool_id, version="1.0.0", risk=risk, effect=effect, idempotency=idempotency,
                    timeout_ms=15000, scope_fields=("rootIds",), input_schema=schema,
                    output_schema={"type": "object"}, description=description)


def register_fs_tools(registry: ToolRegistry) -> None:
    path_only = {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}
    registry.register(Tool(_spec("fs.list", 0, "列出目录内容", path_only), _list))
    registry.register(Tool(_spec("fs.stat", 0, "查看文件大小与摘要", path_only), _stat))
    registry.register(Tool(_spec("fs.read", 0, "读取 UTF-8 文本文件", {
        "type": "object", "properties": {"path": {"type": "string"}, "encoding": {"type": "string"},
                                          "maxBytes": {"type": "integer"}}, "required": ["path"]}), _read))
    registry.register(Tool(_spec("fs.mkdir", 1, "创建目录", path_only, effect="write_local",
                                 idempotency="operation_key"), _mkdir))
    registry.register(Tool(_spec("fs.write", 1, "写入文本文件", {
        "type": "object", "properties": {"path": {"type": "string"}, "text": {"type": "string"},
                                          "overwrite": {"type": "boolean"}, "encoding": {"type": "string"}},
        "required": ["path", "text"]}, effect="write_local", idempotency="operation_key"), _write))
    registry.register(Tool(_spec("fs.copy", 1, "复制文件或目录", {
        "type": "object", "properties": {"source": {"type": "string"}, "destination": {"type": "string"},
                                          "overwrite": {"type": "boolean"}},
        "required": ["source", "destination"]}, effect="write_local", idempotency="operation_key"), _copy))
    registry.register(Tool(_spec("fs.move", 1, "移动文件或目录", {
        "type": "object", "properties": {"source": {"type": "string"}, "destination": {"type": "string"},
                                          "overwrite": {"type": "boolean"}},
        "required": ["source", "destination"]}, effect="write_local", idempotency="operation_key"), _move))
    registry.register(Tool(_spec("fs.trash", 1, "移入可恢复回收站", path_only, effect="write_local",
                                 idempotency="operation_key"), _trash))
