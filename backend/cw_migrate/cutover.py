"""Generation pointer, atomic switch and rollback drills.

The only authoritative switch is ``W/.chapterwhale/current.json``; workers read
the generation + fence before every commit and refuse to write after a switch.
"""

from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

from cw_core.errors import Conflict, Invalid, NotFound
from cw_core.timeutil import iso_utc


def _atomic_write(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


@dataclass
class Generation:
    generation_id: str
    root: Path
    created_utc: str
    state: str = "prepared"


class GenerationManager:
    def __init__(self, workspace: Path, clock) -> None:
        self.workspace = Path(workspace)
        self.marker = self.workspace / ".chapterwhale" / "current.json"
        self.generations = self.workspace / ".chapterwhale" / "generations"
        self.clock = clock

    # -- read -------------------------------------------------------------
    def current(self) -> Optional[Dict[str, Any]]:
        if not self.marker.exists():
            return None
        try:
            return json.loads(self.marker.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise Conflict(f"current.json is unreadable: {exc}") from exc

    def require_current(self) -> Dict[str, Any]:
        current = self.current()
        if current is None:
            raise NotFound("no active generation")
        return current

    def list_generations(self) -> List[Generation]:
        if not self.generations.is_dir():
            return []
        out = []
        for path in sorted(self.generations.iterdir()):
            if path.is_dir():
                stamp = ""
                meta = path / "generation.json"
                if meta.exists():
                    try:
                        stamp = json.loads(meta.read_text(encoding="utf-8")).get("createdUtc", "")
                    except ValueError:
                        stamp = ""
                out.append(Generation(path.name, path, stamp))
        return out

    # -- write ------------------------------------------------------------
    def prepare(self, generation_id: str) -> Generation:
        if not generation_id or "/" in generation_id or generation_id in (".", ".."):
            raise Invalid("invalid generation id")
        root = self.generations / generation_id
        root.mkdir(parents=True, exist_ok=True)
        meta = root / "generation.json"
        if not meta.exists():
            _atomic_write(meta, {"generationId": generation_id, "createdUtc": iso_utc(self.clock.now()),
                                 "state": "prepared"})
        return Generation(generation_id, root, iso_utc(self.clock.now()))

    def verify_ready(self, generation_id: str) -> Dict[str, Any]:
        root = self.generations / generation_id
        if not root.is_dir():
            raise NotFound(f"generation {generation_id} does not exist")
        missing = []
        if not (root / "workspace.sqlite3").exists():
            missing.append("workspace.sqlite3")
        books = root / "books"
        if not books.is_dir() or not any(books.iterdir()):
            missing.append("books/")
        verify_marker = root / "verify.json"
        if not verify_marker.exists():
            missing.append("verify.json")
        else:
            try:
                report = json.loads(verify_marker.read_text(encoding="utf-8"))
            except ValueError:
                report = {}
            if report.get("state") not in ("verified", "shadow-verified"):
                missing.append("verify.json:state")
        if missing:
            raise Invalid("generation is not ready to switch", details={"missing": missing})
        return {"generationId": generation_id, "ready": True}

    def switch(self, generation_id: str, *, expected_fence: Optional[int] = None) -> Dict[str, Any]:
        self.verify_ready(generation_id)
        current = self.current()
        fence = int((current or {}).get("fence", 0))
        if expected_fence is not None and fence != int(expected_fence):
            raise Conflict("generation fence changed", details={"fence": fence})
        previous = (current or {}).get("generation")
        history = list((current or {}).get("history") or [])
        if previous and previous != generation_id:
            history.append({"generation": previous, "switchedAt": iso_utc(self.clock.now())})
        payload = {
            "generation": generation_id,
            "fence": fence + 1,
            "previous": previous,
            "history": history[-10:],
            "updatedUtc": iso_utc(self.clock.now()),
        }
        _atomic_write(self.marker, payload)
        return payload

    def rollback(self, *, to_generation: Optional[str] = None, expected_fence: Optional[int] = None) -> Dict[str, Any]:
        current = self.require_current()
        if expected_fence is not None and int(current["fence"]) != int(expected_fence):
            raise Conflict("generation fence changed", details={"fence": current["fence"]})
        target = to_generation or current.get("previous")
        if not target:
            raise Conflict("no previous generation recorded; restore from backup instead")
        self.verify_ready(target)
        payload = {
            "generation": target,
            "fence": int(current["fence"]) + 1,
            "previous": current["generation"],
            "history": list(current.get("history") or []) + [
                {"generation": current["generation"], "rolledBackAt": iso_utc(self.clock.now())}
            ],
            "updatedUtc": iso_utc(self.clock.now()),
            "rolledBack": True,
        }
        _atomic_write(self.marker, payload)
        return payload

    def assert_writable(self, generation_id: str, fence: int) -> None:
        current = self.require_current()
        if current["generation"] != generation_id or int(current["fence"]) != int(fence):
            raise Conflict("generation or fence changed; stop writing",
                           details={"current": current, "expected": {"generation": generation_id,
                                                                     "fence": fence}})


def export_legacy_copy(generation_root: Path, destination: Path, *, clock) -> Dict[str, Any]:
    """Copy author-visible chapters/outline/settings into a legacy-compatible tree.

    New-only data (sessions, grants, approvals) stays in the generation; this is
    what an old build can open after a rollback.
    """
    source = Path(generation_root)
    target = Path(destination)
    if target.exists() and any(target.iterdir()):
        raise Invalid("export destination must be empty")
    target.mkdir(parents=True, exist_ok=True)
    copied: List[str] = []
    for relative in ("正文", "大纲", "设定", "设定集"):
        folder = source / relative
        if folder.is_dir():
            shutil.copytree(folder, target / relative)
            copied.append(relative)
    books = source / "books"
    if books.is_dir():
        for book in books.iterdir():
            for relative in ("正文", "大纲", "设定", "设定集"):
                folder = book / relative
                if folder.is_dir():
                    shutil.copytree(folder, target / book.name / relative)
                    copied.append(f"{book.name}/{relative}")
    report = {"destination": str(target), "copied": copied,
              "exportedUtc": iso_utc(clock.now()), "source": str(source)}
    _atomic_write(target / "legacy-export.json", report)
    return report
