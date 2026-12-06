"""Workspace database: sessions, events, runs, grants, models, jobs, publication."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from .db import Database
from .schema import WORKSPACE_MIGRATIONS, WORKSPACE_SCHEMA


class WorkspaceDatabase(Database):
    def __init__(self, path: str | Path) -> None:
        super().__init__(path)
        self.migrate(WORKSPACE_SCHEMA, WORKSPACE_MIGRATIONS)


def open_workspace(root: str | Path) -> WorkspaceDatabase:
    return WorkspaceDatabase(Path(root) / ".chapterwhale" / "workspace.sqlite3")
