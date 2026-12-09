import tempfile
import unittest
from pathlib import Path

from tests.migration.support import fixture

from cw_adapters.workspace.locator import WorkspaceInvalid, WorkspaceLocator, default_workspace_root


class WorkspaceResolutionTests(unittest.TestCase):
    def test_explicit_wins_over_environment_and_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            explicit = Path(tmp) / "explicit"
            env = {"CHAPTERWHALE_WORKSPACE": str(Path(tmp) / "env")}
            locator = WorkspaceLocator.resolve(explicit, environ=env, platform="linux", home=tmp)
            self.assertEqual(explicit, locator.root)

    def test_environment_beats_platform_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {"CHAPTERWHALE_WORKSPACE": str(Path(tmp) / "from-env")}
            locator = WorkspaceLocator.resolve(None, environ=env, platform="linux", home=tmp)
            self.assertEqual(Path(tmp) / "from-env", locator.root)

    def test_platform_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            self.assertEqual(
                home / ".local" / "share" / "ChapterWhale" / "workspace",
                default_workspace_root(platform="linux", environ={}, home=home),
            )
            self.assertEqual(
                home / "Library" / "Application Support" / "ChapterWhale" / "workspace",
                default_workspace_root(platform="darwin", environ={}, home=home),
            )
            self.assertEqual(
                Path(tmp) / "AppData" / "Local" / "ChapterWhale" / "workspace",
                default_workspace_root(platform="win32", environ={"LOCALAPPDATA": str(Path(tmp) / "AppData" / "Local")}, home=home),
            )

    def test_relative_paths_are_rejected(self):
        with self.assertRaises(WorkspaceInvalid):
            WorkspaceLocator.resolve("relative/workspace", environ={})
        with self.assertRaises(WorkspaceInvalid):
            WorkspaceLocator.resolve(None, environ={"CHAPTERWHALE_WORKSPACE": "relative"}, platform="linux")

    def test_empty_environment_override_is_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            locator = WorkspaceLocator.resolve(None, environ={"CHAPTERWHALE_WORKSPACE": "  "}, platform="linux", home=tmp)
            self.assertEqual(Path(tmp) / ".local" / "share" / "ChapterWhale" / "workspace", locator.root)


class BookDiscoveryTests(unittest.TestCase):
    def test_registry_and_books_dir_and_external_root(self):
        with fixture("0.7.4") as built:
            locator = WorkspaceLocator(built.workspace)
            books = locator.books()
            self.assertEqual(2, len(books))
            registry = [book for book in books if book.source == "db"]
            self.assertEqual(2, len(registry))
            external = [book for book in registry if book.external]
            self.assertEqual(1, len(external))
            self.assertEqual(built.external_book.path, external[0].path)
            self.assertTrue(external[0].legacy_project_id)
            self.assertTrue(external[0].book_id.startswith("book_"))

    def test_same_name_books_are_not_merged(self):
        with fixture("0.7.1") as built:
            books = WorkspaceLocator(built.workspace).books()
            self.assertEqual(2, len(books))
            self.assertEqual({"星海"}, {book.title for book in books})
            self.assertEqual(2, len({book.book_id for book in books}))
            self.assertEqual(
                {str(built.books[0].path), str(built.books[1].path)},
                {str(book.path) for book in books},
            )

    def test_alias_table_maps_legacy_ids_to_stable_book_ids(self):
        with fixture("0.7.5") as built:
            locator = WorkspaceLocator(built.workspace)
            table = locator.alias_table()
            self.assertEqual(2, len(table))
            for book in built.books:
                self.assertEqual(table[book.legacy_project_id], locator.book_for_path(book.path).book_id)
            self.assertEqual(table, WorkspaceLocator(built.workspace).alias_table())

    def test_books_dir_only_book_is_provisional(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp) / "workspace"
            only = workspace / "books" / "未登记"
            (only / "正文").mkdir(parents=True)
            (only / "正文" / "第1章 未登记.md").write_text("# 未登记\n", encoding="utf-8")
            locator = WorkspaceLocator(workspace)
            books = locator.books()
            self.assertEqual(1, len(books))
            self.assertEqual("books-dir", books[0].source)
            self.assertIsNone(books[0].legacy_project_id)
            self.assertIn("provisional_unregistered", books[0].notes)
            self.assertEqual({}, locator.alias_table())

    def test_registered_books_dir_path_becomes_alias(self):
        with fixture("0.7.0") as built:
            locator = WorkspaceLocator(built.workspace)
            book = locator.books()[0]
            self.assertEqual("db", book.source)
            self.assertGreaterEqual(len(book.aliases), 1)
            self.assertEqual(book.path, book.aliases[0])

    def test_unicode_equivalent_names_stay_separate(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp) / "workspace"
            (workspace / "books" / "café").mkdir(parents=True)
            (workspace / "books" / "café").joinpath("正文").mkdir()
            (workspace / "books" / "café" / "正文" / "第1章 a.md").write_text("a", encoding="utf-8")
            nfc = "caf\u00e9"
            nfd = "cafe\u0301"
            alternate = workspace / "books" / nfd
            if alternate.exists():
                self.assertTrue(alternate.samefile(workspace / "books" / nfc))
                self.assertEqual(1, len(WorkspaceLocator(workspace).books()))
            else:
                (alternate / "正文").mkdir(parents=True)
                (alternate / "正文" / "第1章 b.md").write_text("b", encoding="utf-8")
                books = WorkspaceLocator(workspace).books()
                self.assertEqual(2, len(books))
                self.assertEqual(2, len({book.book_id for book in books}))

    def test_missing_registry_root_is_reported_not_created(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp) / "workspace"
            workspace.mkdir()
            import sqlite3

            db = workspace / "integration_data" / "manager.sqlite3"
            db.parent.mkdir()
            conn = sqlite3.connect(db)
            conn.executescript("CREATE TABLE projects (id TEXT PRIMARY KEY, path TEXT UNIQUE NOT NULL);")
            conn.execute("INSERT INTO projects VALUES ('legacy-1', ?)", (str(Path(tmp) / "gone"),))
            conn.commit()
            conn.close()
            locator = WorkspaceLocator(workspace)
            books = locator.books()
            self.assertEqual(1, len(books))
            self.assertFalse(books[0].exists)
            self.assertFalse((Path(tmp) / "gone").exists())

    def test_stable_ids_are_deterministic(self):
        with fixture("0.8.0") as built:
            first = [(book.book_id, book.legacy_project_id) for book in WorkspaceLocator(built.workspace).books()]
            second = [(book.book_id, book.legacy_project_id) for book in WorkspaceLocator(built.workspace).books()]
            self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
