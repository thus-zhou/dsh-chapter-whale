"""File tools with real-path guards, bounded tree copies and a recoverable trash."""

from __future__ import annotations

import hashlib
import os
import shutil
import stat
import tempfile
from pathlib import Path
from typing import Any, Dict, List

from cw_core.agent.registry import Tool, ToolContext, ToolRegistry
from cw_core.errors import Forbidden, Invalid, NotFound
from cw_core.paths import is_within, real
from cw_core.policy.engine import ToolSpec

from .args import valid_args

ENGINE_STATE_DIR = ".webnovel"
MAX_READ_BYTES = 2 * 1024 * 1024
MAX_COPY_ENTRIES = 5000
MAX_COPY_BYTES = 512 * 1024 * 1024

Manifest = Dict[str, tuple]


def _roots(ctx: ToolContext) -> List[Path]:
    roots = ctx.scope.get("rootIds") or []
    resolved = []
    for item in roots:
        path = Path(item)
        if not path.is_absolute():
            continue
        resolved.append(real(path))
    if not resolved:
        # Authorization never falls back to "the whole workspace": a missing
        # rootIds is a malformed call, not an unrestricted one.
        raise Forbidden("no authorized root in this call scope")
    return resolved


def _resolve(ctx: ToolContext, raw: str, *, write: bool = False) -> Path:
    if not isinstance(raw, str) or not raw:
        raise Invalid("path is required")
    candidate = Path(raw).expanduser()
    if not candidate.is_absolute():
        raise Invalid("path must be absolute; callers resolve relative paths against a declared root")
    target = real(candidate)
    if not any(is_within(target, root) or target == root for root in _roots(ctx)):
        raise Forbidden("path escapes the authorized roots", details={"path": str(target)})
    # Internal state (approval nonces, grants, publication intents) lives in
    # .chapterwhale/*.sqlite3.  Reading it through the author's own R0 file
    # tool would hand the model the very tokens the policy withholds.
    internal = {".chapterwhale", "book.sqlite3", "workspace.sqlite3"}
    if any(part in internal for part in target.parts) or target.name.startswith(".cwtmp-"):
        raise Forbidden("internal state files are not readable by tools", details={"path": str(target)})
    # The writing engine's own state (.webnovel: progress, batches, draft
    # checkpoints, receipts) only changes through the novel.* tools, which keep
    # it consistent and go through approval.  Reading it stays allowed.
    if write and ENGINE_STATE_DIR in target.parts:
        raise Forbidden("engine state is read-only for file tools; use the novel.* tools",
                        code="engine_state_readonly", details={"path": str(target)})
    return target


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _atomic_write(target: Path, payload: bytes) -> None:
    """Write via ``mkstemp`` (O_CREAT|O_EXCL) + ``os.replace``; never follow a planted symlink."""

    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        mode = stat.S_IMODE(target.stat().st_mode)
    except OSError:
        mode = 0o644
    descriptor, temporary = tempfile.mkstemp(prefix=".cwtmp-", dir=str(target.parent))
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, mode)
        os.replace(temporary, target)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def _replace(destination: Path, source: Path, *, overwrite: bool) -> None:
    if destination.exists() or destination.is_symlink():
        if not overwrite:
            raise Invalid("destination exists", code="file_exists")
        if destination.is_dir() and not destination.is_symlink():
            shutil.rmtree(destination)
        else:
            destination.unlink()
    os.replace(source, destination)


def _tree_manifest(root: Path, roots: List[Path]) -> Manifest:
    """Describe a source tree without following symlinks, with entry/byte caps.

    Every symlink must resolve inside an authorized root: the copy preserves
    links (``symlinks=True``) so a link that escaped the root would otherwise
    smuggle host bytes into the book directory.
    """

    manifest: Manifest = {}
    total = 0
    for dirpath, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
        base = Path(dirpath)
        for name in list(dirnames) + filenames:
            entry = base / name
            relative = entry.relative_to(root).as_posix()
            try:
                info = entry.lstat()
            except OSError as exc:
                raise Invalid(f"cannot inspect {relative}: {exc}") from exc
            if len(manifest) >= MAX_COPY_ENTRIES:
                raise Invalid("source tree has too many entries", code="copy_too_large")
            if stat.S_ISLNK(info.st_mode):
                target = os.readlink(entry)
                resolved = Path(os.path.realpath(entry))
                if not any(is_within(resolved, allowed) or resolved == allowed for allowed in roots):
                    raise Forbidden(
                        "source tree contains a symlink that escapes the authorized roots",
                        details={"path": str(entry), "target": target},
                    )
                manifest[relative] = ("link", target)
            elif stat.S_ISDIR(info.st_mode):
                manifest[relative] = ("dir", 0)
            elif stat.S_ISREG(info.st_mode):
                total += info.st_size
                if total > MAX_COPY_BYTES:
                    raise Invalid("source tree is larger than the copy limit", code="copy_too_large")
                manifest[relative] = ("file", info.st_size, _sha256(entry))
            else:
                raise Invalid(f"unsupported file type in source tree: {relative}")
    return manifest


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


@valid_args
def _list(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    target = _resolve(ctx, args["path"])
    if not target.is_dir():
        raise Invalid("path is not a directory")
    entries = []
    for entry in sorted(target.iterdir(), key=lambda p: p.name):
        try:
            info = entry.lstat()
        except OSError:
            continue
        entries.append({
            "name": entry.name,
            "type": "dir" if entry.is_dir() else ("link" if entry.is_symlink() else "file"),
            "size": info.st_size,
            "modifiedUtc": ctx.clock.now().fromtimestamp(info.st_mtime, tz=ctx.clock.now().tzinfo).isoformat(),
        })
    return {"path": str(target), "entries": entries[:2000]}


@valid_args
def _stat(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    target = _resolve(ctx, args["path"])
    if not target.exists():
        raise NotFound(f"no such path {target}")
    info = target.stat()
    if target.is_file() and info.st_size > MAX_READ_BYTES:
        raise Invalid(f"file is {info.st_size} bytes, above the {MAX_READ_BYTES} byte hash limit",
                      code="file_too_large")
    return {"path": str(target), "size": info.st_size, "isDir": target.is_dir(),
            "sha256": _sha256(target) if target.is_file() else None}


@valid_args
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


@valid_args
def _write(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    target = _resolve(ctx, args["path"], write=True)
    text = args.get("text")
    if text is None:
        raise Invalid("text is required")
    if not isinstance(text, str):
        raise Invalid("text must be a string")
    if (target.exists() or target.is_symlink()) and not args.get("overwrite"):
        raise Invalid("file exists; pass overwrite=true to replace", code="file_exists")
    encoding = args.get("encoding") or "utf-8"
    payload = text.encode(encoding)
    if len(payload) > MAX_READ_BYTES:
        raise Invalid(f"file is {len(payload)} bytes, above the {MAX_READ_BYTES} byte write limit",
                      code="file_too_large")
    _atomic_write(target, payload)
    return {"path": str(target), "sha256": _sha256(target), "bytes": target.stat().st_size}


@valid_args
def _mkdir(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    target = _resolve(ctx, args["path"], write=True)
    target.mkdir(parents=True, exist_ok=True)
    return {"path": str(target), "created": True}


@valid_args
def _copy(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    source = _resolve(ctx, args["source"])
    destination = _resolve(ctx, args["destination"], write=True)
    if not source.exists():
        raise NotFound("source does not exist")
    if not source.is_dir() and not source.is_file():
        raise Invalid("source is not a regular file or directory")
    if source == destination:
        raise Invalid("source and destination are the same path")
    overwrite = bool(args.get("overwrite"))
    if (destination.exists() or destination.is_symlink()) and not overwrite:
        raise Invalid("destination exists", code="file_exists")
    if destination.is_dir() and not destination.is_symlink():
        destination = destination / source.name
        if source == destination:
            raise Invalid("source and destination are the same path")
        if (destination.exists() or destination.is_symlink()) and not overwrite:
            raise Invalid("destination exists", code="file_exists")
    if source.is_dir() and (is_within(destination, source) or destination == source):
        raise Invalid("destination must not be inside the source directory")
    destination.parent.mkdir(parents=True, exist_ok=True)
    roots = _roots(ctx)

    if source.is_dir():
        manifest = _tree_manifest(source, roots)
        staging = Path(tempfile.mkdtemp(prefix=".cwcopy-", dir=str(destination.parent)))
        try:
            payload = staging / "payload"
            shutil.copytree(source, payload, symlinks=True)
            if _tree_manifest(payload, roots) != manifest:
                raise Invalid("directory copy verification failed", code="copy_verification_failed")
            _replace(destination, payload, overwrite=overwrite)
        finally:
            shutil.rmtree(staging, ignore_errors=True)
        return {"destination": str(destination), "sha256": None, "entries": len(manifest),
                "manifestVerified": True}

    expected = _sha256(source)
    descriptor, temporary = tempfile.mkstemp(prefix=".cwcopy-", dir=str(destination.parent))
    try:
        with os.fdopen(descriptor, "wb") as out, open(source, "rb") as handle:
            shutil.copyfileobj(handle, out)
            out.flush()
            os.fsync(out.fileno())
        os.chmod(temporary, stat.S_IMODE(source.stat().st_mode))
        if _sha256(Path(temporary)) != expected:
            raise Invalid("copy verification failed", code="copy_verification_failed")
        _replace(destination, Path(temporary), overwrite=overwrite)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    return {"destination": str(destination), "sha256": expected, "bytes": destination.stat().st_size}


@valid_args
def _move(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    source = _resolve(ctx, args["source"], write=True)
    destination = _resolve(ctx, args["destination"], write=True)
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


@valid_args
def _trash(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    target = _resolve(ctx, args["path"], write=True)
    if not target.exists():
        raise NotFound("path does not exist")
    if any(target == root for root in _roots(ctx)):
        raise Invalid("cannot trash an authorized root")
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
    registry.register(Tool(_spec("fs.copy", 1, "复制文件或目录（不跟随源目录符号链接）", {
        "type": "object", "properties": {"source": {"type": "string"}, "destination": {"type": "string"},
                                          "overwrite": {"type": "boolean"}},
        "required": ["source", "destination"]}, effect="write_local", idempotency="operation_key"), _copy))
    registry.register(Tool(_spec("fs.move", 1, "移动文件或目录", {
        "type": "object", "properties": {"source": {"type": "string"}, "destination": {"type": "string"},
                                          "overwrite": {"type": "boolean"}},
        "required": ["source", "destination"]}, effect="write_local", idempotency="operation_key"), _move))
    registry.register(Tool(_spec("fs.trash", 1, "移入可恢复回收站", path_only, effect="write_local",
                                 idempotency="operation_key"), _trash))
