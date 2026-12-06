"""TXT and DOCX import/export without third-party libraries."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path
from typing import Any, Dict, List
from xml.etree import ElementTree as ET

from cw_core.agent.registry import Tool, ToolContext, ToolRegistry
from cw_core.errors import Invalid
from cw_core.paths import is_within, real
from cw_core.policy.engine import ToolSpec

W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
MAX_EXPANDED = 32 * 1024 * 1024


def _guard(ctx: ToolContext, raw: str) -> Path:
    target = real(raw)
    roots = [real(root) for root in ctx.scope.get("rootIds") or []]
    if not roots or not any(is_within(target, root) or target == root for root in roots):
        raise Invalid("path is outside the authorized roots")
    return target


def _read_docx(path: Path) -> Dict[str, Any]:
    info = zipfile.ZipFile(path)
    total = sum(item.file_size for item in info.infolist())
    if total > MAX_EXPANDED:
        raise Invalid("docx expands beyond the configured limit")
    with info:
        xml = info.read("word/document.xml")
    root = ET.fromstring(xml)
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


def _import(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    path = _guard(ctx, args["path"])
    suffix = path.suffix.lower()
    if suffix == ".docx":
        data = _read_docx(path)
        data["source"] = str(path)
        return data
    if suffix in (".txt", ".md"):
        raw = path.read_bytes()
        encoding = args.get("encoding") or "auto"
        candidates = [encoding] if encoding != "auto" else ["utf-8-sig", "utf-8", "gb18030"]
        for candidate in candidates:
            try:
                text = raw.decode(candidate)
                return {"text": text, "encoding": candidate, "source": str(path), "blocks": [], "warnings": []}
            except UnicodeDecodeError:
                continue
        raise Invalid("cannot decode text file; pass an explicit encoding")
    raise Invalid("only .txt/.md/.docx are supported")


def _export(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    path = _guard(ctx, args["path"])
    text = args.get("text")
    if text is None:
        raise Invalid("text is required")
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
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(buffer.getvalue())
        return {"path": str(path), "format": "docx", "bytes": path.stat().st_size}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return {"path": str(path), "format": "txt", "bytes": path.stat().st_size}


def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def register_document_tools(registry: ToolRegistry) -> None:
    registry.register(Tool(ToolSpec(
        id="doc.import", version="1.0.0", risk=0, effect="read", idempotency="pure", timeout_ms=30000,
        scope_fields=("rootIds",), description="导入 TXT/DOCX 文本",
        input_schema={"type": "object", "properties": {"path": {"type": "string"}, "encoding": {"type": "string"}},
                      "required": ["path"]},
    ), _import))
    registry.register(Tool(ToolSpec(
        id="doc.export", version="1.0.0", risk=1, effect="write_local", idempotency="operation_key",
        timeout_ms=30000, scope_fields=("rootIds",), description="导出 TXT/DOCX",
        input_schema={"type": "object", "properties": {"path": {"type": "string"}, "text": {"type": "string"}},
                      "required": ["path", "text"]},
    ), _export))
