# Isole la base et les uploads de ce module : les tests peuvent tourner en CI
# sans /data, et chaque fichier dispose de sa propre base temporaire.
import os as _os
import sys as _sys
import tempfile as _tempfile

_APP_DIR = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
if _APP_DIR not in _sys.path:
    _sys.path.insert(0, _APP_DIR)

from tests.support import reset_temp_db
from tests.access_support import enable_auto_access  # noqa: E402

_MODULE_TMP = _tempfile.mkdtemp(prefix="fabinventory-tests-")
_os.environ["DB_PATH"] = _os.path.join(_MODULE_TMP, "test.db")
_os.environ["UPLOAD_FOLDER"] = _os.path.join(_MODULE_TMP, "uploads")
_os.environ["SECRET_KEY"] = "tests"

import os
import sqlite3
import tempfile
import unittest
import csv
import io
from pathlib import Path


class SearchSortingRouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp_dir = tempfile.TemporaryDirectory()
        tmp_path = Path(cls._tmp_dir.name)
        os.environ["DB_PATH"] = str(tmp_path / "fabinventory-test.db")
        os.environ["UPLOAD_FOLDER"] = str(tmp_path / "uploads")

        # Import after env setup so app.py initializes with test DB path.
        import app as fabinventory_app  # pylint: disable=import-outside-toplevel

        fabinventory_app.DB_PATH = os.environ["DB_PATH"]
        fabinventory_app.UPLOAD_FOLDER = os.environ["UPLOAD_FOLDER"]
        os.makedirs(fabinventory_app.UPLOAD_FOLDER, exist_ok=True)
        fabinventory_app.init_db()

        cls._module = fabinventory_app
        cls.app = fabinventory_app.app
        cls.app.config.update(TESTING=True)
        enable_auto_access(cls.app)
        from tests.support import login_admin
        cls._login_admin = staticmethod(login_admin)

    @classmethod
    def tearDownClass(cls):
        cls._tmp_dir.cleanup()

    def setUp(self):
        self.client = self.app.test_client()
        self._reset_db()
        self._login_admin(self.client)

    def _reset_db(self):
        db = sqlite3.connect(os.environ["DB_PATH"])
        db.execute("DELETE FROM software_catalog")
        db.execute("DELETE FROM software_index")
        db.execute("DELETE FROM software_flags")
        db.execute("DELETE FROM snapshots")
        db.execute("DELETE FROM masters")
        db.commit()
        db.close()

    def _seed_results_for_pagination(self, count=30):
        db = sqlite3.connect(os.environ["DB_PATH"])
        cur = db.cursor()
        cur.execute("INSERT INTO masters (pc_name, label) VALUES (?, ?)", ("PC-01", "Bureau"))
        master_id = cur.lastrowid
        cur.execute(
            "INSERT INTO snapshots (master_id, scan_date, software_json, total_software) VALUES (?, ?, ?, ?)",
            (master_id, "2026-03-22", "[]", count),
        )
        snapshot_id = cur.lastrowid

        for i in range(count):
            name = f"Office Tool {i:02d}"
            version = f"{i}.0"
            editor = "FabSoft"
            source = "installer"
            blob = f"{name} {version} {editor} {source}".lower()
            cur.execute(
                """
                INSERT INTO software_index (
                    snapshot_id,
                    master_id,
                    software_name,
                    software_version,
                    software_editor,
                    software_source,
                    search_blob
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (snapshot_id, master_id, name, version, editor, source, blob),
            )

        db.commit()
        db.close()

    def _seed_named_software(self, software_names):
        db = sqlite3.connect(os.environ["DB_PATH"])
        cur = db.cursor()
        cur.execute("INSERT INTO masters (pc_name, label) VALUES (?, ?)", ("PC-CSV", "Export"))
        master_id = cur.lastrowid
        cur.execute(
            "INSERT INTO snapshots (master_id, scan_date, software_json, total_software) VALUES (?, ?, ?, ?)",
            (master_id, "2026-03-22", "[]", len(software_names)),
        )
        snapshot_id = cur.lastrowid

        for name in software_names:
            version = "1.0"
            editor = "FabSoft"
            source = "installer"
            blob = f"{name} {version} {editor} {source}".lower()
            cur.execute(
                """
                INSERT INTO software_index (
                    snapshot_id,
                    master_id,
                    software_name,
                    software_version,
                    software_editor,
                    software_source,
                    search_blob
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (snapshot_id, master_id, name, version, editor, source, blob),
            )

        db.commit()
        db.close()

    def test_search_uses_default_sort_when_query_params_invalid(self):
        response = self.client.get(
            "/search?q=office&scope=all&sort_by=drop_table&sort_dir=sideways"
        )
        self.assertEqual(response.status_code, 200)

        html = response.get_data(as_text=True)
        self.assertRegex(html, r'<option value="master"\s+selected')
        self.assertRegex(html, r'<option value="asc"\s+selected')

    def test_search_uses_latest_scope_when_scope_is_invalid(self):
        response = self.client.get("/search?q=office&scope=invalid-scope")
        self.assertEqual(response.status_code, 200)

        html = response.get_data(as_text=True)
        self.assertIn('option value="latest" selected', html)

    def test_search_keeps_valid_sort_parameters(self):
        response = self.client.get(
            "/search?q=office&scope=latest&sort_by=date&sort_dir=desc"
        )
        self.assertEqual(response.status_code, 200)

        html = response.get_data(as_text=True)
        self.assertRegex(html, r'<option value="date"\s+selected')
        self.assertRegex(html, r'<option value="desc"\s+selected')

    def test_pagination_links_keep_sort_parameters(self):
        self._seed_results_for_pagination(count=30)

        response = self.client.get(
            "/search?q=office&scope=all&per_page=25&page=1&sort_by=software&sort_dir=desc"
        )
        self.assertEqual(response.status_code, 200)

        html = response.get_data(as_text=True)
        self.assertIn("page=2", html)
        self.assertIn("sort_by=software", html)
        self.assertIn("sort_dir=desc", html)

    def test_csv_export_respects_sorting_parameters(self):
        self._seed_named_software(["Office Alpha", "Office Charlie", "Office Bravo"])

        response = self.client.get(
            "/search?q=office&scope=all&sort_by=software&sort_dir=desc&export=csv"
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/csv", response.content_type)

        payload = response.data.decode("utf-8-sig")
        reader = csv.reader(io.StringIO(payload), delimiter=";")
        rows = list(reader)

        self.assertGreaterEqual(len(rows), 4)
        software_names = [row[5] for row in rows[1:4]]
        self.assertEqual(
            software_names,
            ["Office Charlie", "Office Bravo", "Office Alpha"],
        )

    def test_search_page_contains_autosubmit_js_hooks(self):
        response = self.client.get("/search")
        self.assertEqual(response.status_code, 200)

        html = response.get_data(as_text=True)
        self.assertIn("function autoSubmit()", html)
        for selecteur in ("scopeSelect", "perPageSelect", "sortBySelect", "sortDirSelect", "pagingModeSelect"):
            self.assertIn(f"{selecteur}.addEventListener('change', autoSubmit);", html)

    def test_search_page_contains_reset_preferences_hooks(self):
        response = self.client.get("/search")
        self.assertEqual(response.status_code, 200)

        html = response.get_data(as_text=True)
        self.assertIn('id="resetSearchPreferences"', html)
        self.assertIn("STORAGE_KEYS.forEach(k => localStorage.removeItem(k));", html)
        self.assertIn("'fabinventory.search.scope'", html)
        self.assertIn("'fabinventory.search.per_page'", html)
        self.assertIn("'fabinventory.search.sort_by'", html)
        self.assertIn("'fabinventory.search.sort_dir'", html)


if __name__ == "__main__":
    unittest.main()
