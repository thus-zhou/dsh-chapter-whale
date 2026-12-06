"""``python -B -m cw_migrate`` command line.

Every command prints exactly one JSON object on stdout.  Diagnostics go to
stderr.  Exit codes: 0 success, 1 hard failure, 3 injected interruption.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from cw_core.errors import CwError

from . import (
    MigrationError,
    MigrationInterrupted,
    empty_result,
    normalize_result,
    utc_stamp,
)
from . import backup as backup_module
from . import inventory as inventory_module
from . import restore as restore_module
from . import shadow as shadow_module
from . import verify as verify_module


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cw_migrate",
        description="ChapterWhale legacy migration kernel (Phase 1)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    inventory_parser = sub.add_parser("inventory", help="read-only workspace inventory")
    inventory_parser.add_argument("--workspace", required=True)

    backup_parser = sub.add_parser("backup", help="full backup with a manifest")
    backup_parser.add_argument("--workspace", required=True)
    backup_parser.add_argument("--destination", required=True)
    backup_parser.add_argument("--passphrase-file", default=None)

    shadow_parser = sub.add_parser("shadow", help="shadow migration into .chapterwhale/generations/G1")
    shadow_parser.add_argument("--workspace", required=True)
    shadow_parser.add_argument("--destination", required=True)
    shadow_parser.add_argument(
        "--allow-empty",
        action="store_true",
        help="allow a deliberately empty workspace (writes an empty generation)",
    )

    verify_parser = sub.add_parser("verify", help="verify a backup or shadow generation")
    verify_parser.add_argument("--workspace", required=True)
    verify_parser.add_argument("--destination", required=True)
    verify_parser.add_argument("--backup", default=None)
    verify_parser.add_argument("--passphrase-file", default=None)

    restore_parser = sub.add_parser("restore-drill", help="restore a backup into an empty directory")
    restore_parser.add_argument("--workspace", required=True)
    restore_parser.add_argument("--destination", required=True)
    restore_parser.add_argument("--backup", required=True)
    restore_parser.add_argument("--passphrase-file", default=None)
    return parser


def _context(workspace: str) -> Dict[str, str]:
    """Best-effort fingerprint/identity for failure and interruption reports."""
    try:
        plan = inventory_module.build_plan(workspace, require_books=False)
    except Exception:
        return {"fingerprint": "", "migrationId": "", "manifestHash": ""}
    from cw_adapters.workspace.locator import stable_token

    return {
        "fingerprint": str(plan.fingerprint),
        "migrationId": stable_token(
            "migrate", plan.workspace_id, plan.fingerprint.shape_id, plan.source_signature, length=24
        ),
        "manifestHash": "",
    }


def _failure_result(exc: BaseException, workspace: str) -> Dict[str, Any]:
    context = _context(workspace)
    result = empty_result(
        fingerprint=context["fingerprint"],
        migration_id=context["migrationId"],
        manifest_hash=context["manifestHash"],
    )
    if isinstance(exc, MigrationInterrupted):
        result["state"] = "interrupted"
        code = exc.code
    elif isinstance(exc, MigrationError):
        result["state"] = "failed"
        code = exc.code
    elif isinstance(exc, CwError):
        result["state"] = "failed"
        code = exc.code
    else:
        result["state"] = "failed"
        code = "internal_error"
    detail = str(exc) or exc.__class__.__name__
    unresolved = [{"code": code, "path": workspace, "detail": detail}]
    if isinstance(exc, MigrationError):
        # Surface the concrete inventory/hard problems (no_books,
        # root_chapters_unsupported, ...) so ops can act on the JSON result.
        for row in exc.details.get("hardProblems") or []:
            if isinstance(row, dict):
                unresolved.append(
                    {
                        "code": str(row.get("code") or ""),
                        "path": str(row.get("path") or ""),
                        "detail": str(row.get("detail") or ""),
                    }
                )
    result["unresolved"] = unresolved
    return normalize_result(result)


def _exit_code(state: str) -> int:
    if state in {"inventory", "backup-complete", "backup-partial", "shadow-complete", "verified", "restore-verified"}:
        return 0
    if state == "interrupted":
        return 3
    return 1


def _emit(result: Dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(normalize_result(result), ensure_ascii=False, sort_keys=True) + "\n")
    sys.stdout.flush()


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "inventory":
            result, _plan = inventory_module.run_inventory(args.workspace)
            if _plan.hard_problems:
                result["state"] = "inventory-partial"
        elif args.command == "backup":
            result, _manifest = backup_module.run_backup(
                args.workspace, args.destination, passphrase_file=args.passphrase_file
            )
        elif args.command == "shadow":
            result, _detail = shadow_module.run_shadow(
                args.workspace, args.destination, allow_empty=args.allow_empty
            )
        elif args.command == "verify":
            result = verify_module.run_verify(
                args.workspace,
                args.destination,
                backup_dir=args.backup,
                passphrase_file=args.passphrase_file,
            )
        elif args.command == "restore-drill":
            result, _map = restore_module.run_restore(
                args.backup,
                args.destination,
                passphrase_file=args.passphrase_file,
                workspace=args.workspace,
            )
        else:  # pragma: no cover - argparse rejects unknown commands
            raise MigrationError(f"unknown command: {args.command}")
    except BaseException as exc:  # noqa: BLE001 - the CLI must always answer JSON
        if isinstance(exc, (KeyboardInterrupt, SystemExit)):
            raise
        result = _failure_result(exc, args.workspace)
        _emit(result)
        return _exit_code(result["state"])
    _emit(result)
    return _exit_code(result["state"])


if __name__ == "__main__":
    raise SystemExit(main())
