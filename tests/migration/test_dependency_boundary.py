import ast
import subprocess
import sys
import unittest
from pathlib import Path

from tests.migration.support import BACKEND, REPO

FORBIDDEN_PREFIXES = (
    "backend.integration",
    "backend.manager",
    "integration",
    "manager",
)
FORBIDDEN_THREADING = ("threading", "concurrent.futures", "multiprocessing", "subprocess")


def _modules(*roots: str):
    for root in roots:
        directory = BACKEND / root
        if not directory.is_dir():
            continue
        for path in sorted(directory.rglob("*.py")):
            yield path


def _imports(path: Path):
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name
        elif isinstance(node, ast.ImportFrom) and node.module:
            yield node.module


class DependencyBoundaryTests(unittest.TestCase):
    def test_migration_core_and_domain_never_import_legacy_apps(self):
        roots = [root for root in ("cw_migrate", "cw_core", "cw_domain") if (BACKEND / root).is_dir()]
        self.assertIn("cw_migrate", roots)
        violations = []
        for path in _modules(*roots):
            for module in _imports(path):
                if any(module == prefix or module.startswith(prefix + ".") for prefix in FORBIDDEN_PREFIXES):
                    violations.append((str(path.relative_to(REPO)), module))
        self.assertEqual([], violations)

    def test_migration_has_no_background_threads_or_process_spawns(self):
        violations = []
        for path in _modules("cw_migrate"):
            for module in _imports(path):
                if any(module == name or module.startswith(name + ".") for name in FORBIDDEN_THREADING):
                    violations.append((str(path.relative_to(REPO)), module))
        self.assertEqual([], violations)

    def test_importing_the_cli_does_not_load_legacy_modules(self):
        script = (
            "import sys\n"
            "import cw_migrate, cw_migrate.inventory, cw_migrate.backup, cw_migrate.shadow, "
            "cw_migrate.verify, cw_migrate.restore, cw_migrate.discover, cw_migrate.legacy\n"
            "bad = [name for name in sys.modules if name == 'backend.integration' or name.startswith('backend.integration.') "
            "or name == 'backend.manager' or name.startswith('backend.manager.')]\n"
            "print(','.join(sorted(bad)))\n"
        )
        import os

        environment = dict(os.environ)
        environment["PYTHONPATH"] = str(BACKEND)
        process = subprocess.run(
            [sys.executable, "-B", "-c", script],
            cwd=str(REPO),
            env=environment,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(0, process.returncode, process.stderr)
        self.assertEqual("", process.stdout.strip())


if __name__ == "__main__":
    unittest.main()
