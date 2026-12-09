"""TXT and DOCX import/export without third-party libraries."""

from __future__ import annotations

import io
import os
import stat
import tempfile
import zipfile
import zlib
from pathlib import Path
from typing import Any, Dict, List
from xml.etree import ElementTree as ET

from cw_core.agent.registry import Tool, ToolContext, ToolRegistry
from cw_core.errors import Forbidden, Invalid
from cw_core.paths import is_within, real
from cw_core.policy.engine import ToolSpec

from ..os_tools.args import valid_args

W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
MAX_EXPANDED = 32 * 1024 * 1024
MAX_TEXT_BYTES = 32 * 1024 * 1024
MAX_ENTRIES = 4096

_ZIP_ERRORS = (zipfile.BadZipFile, OSError, RuntimeError, NotImplementedError, zlib.error)


def _guard(ctx: ToolContext, raw: Any) -> Path:
    if not isinstance(raw, str) or not raw:
        raise Invalid("path is required")
    target = real(raw)
    roots = [real(root) for root in ctx.scope.get("rootIds") or []]
    if not roots or not any(is_within(target, root) or target == root for root in roots):
        raise Invalid("path is outside the authorized roots")
    internal = {".chapterwhale", "book.sqlite3", "workspace.sqlite3", "secrets.key"}
    if any(part in internal for part in target.parts) or target.name.startswith(".cwtmp-"):
        raise Forbidden("internal state files cannot be overwritten by doc.export",
                        details={"path": str(target)})
    return target


def _open_docx(path: Path) -> zipfile.ZipFile:
    try:
        return zipfile.ZipFile(path)
    except _ZIP_ERRORS as exc:
        raise Invalid(f"not a readable docx: {exc}") from exc


def _read_docx(path: Path) -> Dict[str, Any]:
    archive = _open_docx(path)
    with archive:
        infos = archive.infolist()
        if len(infos) > MAX_ENTRIES:
            raise Invalid("docx contains too many parts")
        # Cheap pre-check only: central-directory sizes are attacker-controlled,
        # so the real guard is the bounded stream read below.
        if sum(max(item.file_size, 0) for item in infos) > MAX_EXPANDED:
            raise Invalid("docx expands beyond the configured limit")
        try:
            entry = archive.getinfo("word/document.xml")
        except KeyError as exc:
            raise Invalid("docx has no word/document.xml") from exc
        try:
            with archive.open(entry) as handle:
                xml = handle.read(MAX_EXPANDED + 1)
        except _ZIP_ERRORS as exc:
            raise Invalid(f"cannot read docx body: {exc}") from exc
    if len(xml) > MAX_EXPANDED:
        raise Invalid("docx expands beyond the configured limit")
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as exc:
        raise Invalid(f"docx body is not valid XML: {exc}") from exc
    blocks: List[Dict[str, Any]] = []
    for paragraph in root.iter(f"{W_NS}p"):
        runs = [node.text or "" for node in paragraph.iter(f"{W_NS}t")]
        text = "".join(runs)
        style = ""
        ppr = paragraph.find(f"{W_NS}pPr")
        if ppr is not None:
            pstyle = ppr.find(f"{W_NS}pStyle")
            if pstyle is not None:
                style = pstyle.get(f"{W_NS}val", "")
        if text or style.lower().startswith("heading"):
            blocks.append({"type": "heading" if style.lower().startswith("heading") else "paragraph",
                           "style": style, "text": text})
    for table in root.iter(f"{W_NS}tbl"):
        rows = []
        for row in table.iter(f"{W_NS}tr"):
            cells = ["".join(node.text or "" for node in cell.iter(f"{W_NS}t")) for cell in row.iter(f"{W_NS}tc")]
            rows.append(cells)
        blocks.append({"type": "table", "rows": rows})
    text = "\n".join(
        block["text"] if block["type"] != "table" else " | ".join(" / ".join(row) for row in block["rows"])
        for block in blocks
    )
    return {"blocks": blocks, "text": text, "warnings": []}


def _read_text(path: Path, encoding: str) -> Dict[str, Any]:
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise Invalid(f"cannot stat {path}: {exc}") from exc
    if size > MAX_TEXT_BYTES:
        raise Invalid(f"text file is {size} bytes, above the {MAX_TEXT_BYTES} byte limit",
                      code="file_too_large")
    with path.open("rb") as handle:
        raw = handle.read(MAX_TEXT_BYTES + 1)
    if len(raw) > MAX_TEXT_BYTES:
        raise Invalid(f"text file grows beyond the {MAX_TEXT_BYTES} byte limit", code="file_too_large")
    candidates = [encoding] if encoding != "auto" else ["utf-8-sig", "utf-8", "gb18030"]
    for candidate in candidates:
        try:
            return {"text": raw.decode(candidate), "encoding": candidate, "source": str(path),
                    "blocks": [], "warnings": []}
        except UnicodeDecodeError:
            continue
    raise Invalid("cannot decode text file; pass an explicit encoding")


@valid_args
def _import(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    path = _guard(ctx, args.get("path"))
    suffix = path.suffix.lower()
    if suffix == ".docx":
        data = _read_docx(path)
        data["source"] = str(path)
        return data
    if suffix in (".txt", ".md"):
        encoding = args.get("encoding") or "auto"
        if not isinstance(encoding, str):
            raise Invalid("encoding must be a string")
        return _read_text(path, encoding)
    raise Invalid("only .txt/.md/.docx are supported")


def _atomic_write(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        mode = stat.S_IMODE(path.stat().st_mode)
    except OSError:
        mode = 0o644
    descriptor, temporary = tempfile.mkstemp(prefix=".cwtmp-", dir=str(path.parent))
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


@valid_args
def _export(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    path = _guard(ctx, args.get("path"))
    text = args.get("text")
    if text is None:
        raise Invalid("text is required")
    if not isinstance(text, str):
        raise Invalid("text must be a string")
    if len(text.encode("utf-8")) > MAX_TEXT_BYTES:
        raise Invalid(f"text is above the {MAX_TEXT_BYTES} byte limit", code="file_too_large")
    if path.suffix.lower() == ".docx":
        document = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<w:document xmlns:w="{W_NS[1:-1]}"><w:body>'
            + "".join(
                f"<w:p><w:r><w:t xml:space=\"preserve\">{_escape(line)}</w:t></w:r></w:p>"
                for line in text.splitlines() or [""]
            )
            + "</w:body></w:document>"
        )
        content_types = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-'
            'officedocument.wordprocessingml.document.main+xml"/></Types>'
        )
        rels = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
            'officeDocument" Target="word/document.xml"/></Relationships>'
        )
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("[Content_Types].xml", content_types)
            archive.writestr("_rels/.rels", rels)
            archive.writestr("word/document.xml", document)
        _atomic_write(path, buffer.getvalue())
        return {"path": str(path), "format": "docx", "bytes": path.stat().st_size}
    _atomic_write(path, text.encode("utf-8"))
    return {"path": str(path), "format": "txt", "bytes": path.stat().st_size}


def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def register_document_tools(registry: ToolRegistry) -> None:
    registry.register(Tool(ToolSpec(
        id="doc.import", version="1.0.0", risk=0, effect="read", idempotency="pure", timeout_ms=30000,
        scope_fields=("rootIds",), description="导入 TXT/DOCX 文本（解压与读取均有上限）",
        input_schema={"type": "object", "properties": {"path": {"type": "string"}, "encoding": {"type": "string"}},
                      "required": ["path"]},
    ), _import))
    registry.register(Tool(ToolSpec(
        id="doc.export", version="1.0.0", risk=1, effect="write_local", idempotency="operation_key",
        timeout_ms=30000, scope_fields=("rootIds",), description="导出 TXT/DOCX",
        input_schema={"type": "object", "properties": {"path": {"type": "string"}, "text": {"type": "string"}},
                      "required": ["path", "text"]},
    ), _export))
