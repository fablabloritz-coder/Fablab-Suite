"""Tests du catalogue persistant des logiciels decouverts.

Chaque import alimente `software_catalog`, une ligne par nom normalise. La
creation d'une preparation et l'ajout a une checklist peuvent ensuite piocher
dans ce catalogue, y compris pour un logiciel absent des derniers scans.
"""
import json
import os
import sys
import tempfile
import unittest

_MODULE_TMP = tempfile.mkdtemp(prefix="fabinventory-software-catalog-")
os.environ["DB_PATH"] = os.path.join(_MODULE_TMP, "test.db")
os.environ["UPLOAD_FOLDER"] = os.path.join(_MODULE_TMP, "uploads")
os.environ["SECRET_KEY"] = "tests"

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

from tests.support import login_admin, reset_temp_db  # noqa: E402
from app import (  # noqa: E402
    _inventory_software_choices,
    _normalize_software_name,
    _upsert_snapshot_software_index,
    app,
    get_db,
    init_db,
)

ICON_DATA = (
    "data:image/png;base64,"
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


class SoftwareCatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config.update(TESTING=True)

    def setUp(self):
        self.client = app.test_client()
        with app.app_context():
            reset_temp_db(init_db)
            self.master_id = self._create_master("PC-CATALOGUE", "inventory")
            self.prep_id = self._create_master("PC-CATALOGUE-PREP", "preparation")
        login_admin(self.client)

    def _create_master(self, pc_name, workflow_type):
        db = get_db()
        master_id = db.execute(
            "INSERT INTO masters (pc_name, pc_name_key, workflow_type) "
            "VALUES (?, ?, ?)",
            (pc_name, pc_name.lower(), workflow_type),
        ).lastrowid
        db.commit()
        return master_id

    def _snapshot(self, scan_date, software):
        db = get_db()
        snapshot_id = db.execute(
            "INSERT INTO snapshots (master_id, scan_date, software_json, total_software) "
            "VALUES (?, ?, ?, ?)",
            (self.master_id, scan_date, json.dumps(software), len(software)),
        ).lastrowid
        _upsert_snapshot_software_index(db, snapshot_id, self.master_id, software)
        db.commit()
        return snapshot_id

    def _catalog(self):
        return {
            row["software_name_norm"]: row
            for row in get_db().execute("SELECT * FROM software_catalog").fetchall()
        }

    def _choices(self):
        return {
            item["name"]: item
            for item in _inventory_software_choices(get_db())
        }

    def test_import_alimente_le_catalogue(self):
        with app.app_context():
            self._snapshot(
                "01/12/2026 09:00",
                [
                    {"n": "Mozilla Firefox", "v": "128.0", "e": "Mozilla", "src": "Registre"},
                    {"n": "7-Zip", "v": "24.0", "e": "Igor Pavlov", "src": "Registre"},
                ],
            )
            catalog = self._catalog()
            self.assertEqual(len(catalog), 2)
            firefox = catalog[_normalize_software_name("Mozilla Firefox")]
            self.assertEqual(firefox["software_name"], "Mozilla Firefox")
            self.assertEqual(firefox["software_version"], "128.0")
            self.assertEqual(firefox["software_editor"], "Mozilla")
            self.assertEqual(firefox["software_category"], "main")
            self.assertTrue(firefox["first_seen_at"])
            self.assertTrue(firefox["last_seen_at"])

            choices = self._choices()
            self.assertEqual(choices["Mozilla Firefox"]["master_count"], 1)
            self.assertEqual(choices["7-Zip"]["master_count"], 1)

    def test_catalogue_conserve_un_logiciel_absent_du_dernier_scan(self):
        with app.app_context():
            self._snapshot(
                "01/12/2026 09:00",
                [
                    {"n": "Mozilla Firefox", "v": "128.0", "e": "Mozilla", "src": "Registre"},
                    {"n": "7-Zip", "v": "24.0", "e": "Igor Pavlov", "src": "Registre"},
                ],
            )
            self._snapshot(
                "02/12/2026 09:00",
                [
                    {"n": "Firefox", "v": "129.0", "e": "Mozilla", "src": "Registre"},
                ],
            )
            catalog = self._catalog()
            self.assertEqual(len(catalog), 2)
            firefox = catalog[_normalize_software_name("Firefox")]
            self.assertEqual(firefox["software_name"], "Firefox")
            self.assertEqual(firefox["software_version"], "129.0")
            seven = catalog[_normalize_software_name("7-Zip")]
            self.assertEqual(seven["software_version"], "24.0")

            choices = self._choices()
            self.assertEqual(choices["Firefox"]["master_count"], 1)
            self.assertEqual(choices["7-Zip"]["master_count"], 0)
            self.assertEqual(choices["7-Zip"]["category"], "main")

        response = self.client.post(
            "/master/new",
            data={
                "pc_name": "PC-HISTORIQUE",
                "inventory_software[]": ["7-Zip"],
            },
            follow_redirects=False,
        )
        self.assertEqual(response.status_code, 302)

        with app.app_context():
            row = get_db().execute(
                "SELECT ri.source FROM roadmap_items ri "
                "JOIN masters m ON m.id = ri.master_id "
                "WHERE m.pc_name = ? AND ri.software_name = ?",
                ("PC-HISTORIQUE", "7-Zip"),
            ).fetchone()
            self.assertIsNotNone(row)
            self.assertEqual(row["source"], "inventory")

    def test_variantes_de_nom_regroupees(self):
        with app.app_context():
            self._snapshot(
                "01/12/2026 09:00",
                [
                    {"n": "Mozilla Firefox", "v": "128.0", "e": "Mozilla", "src": "Registre"},
                ],
            )
            self._snapshot(
                "02/12/2026 09:00",
                [
                    {"n": "Firefox", "v": "129.0", "e": "Mozilla", "src": "Registre"},
                ],
            )
            catalog = self._catalog()
            self.assertEqual(len(catalog), 1)
            self.assertEqual(
                catalog[_normalize_software_name("Firefox")]["software_version"],
                "129.0",
            )
            choices = self._choices()
            self.assertEqual(len(choices), 1)
            self.assertEqual(choices["Firefox"]["master_count"], 1)

    def test_icone_et_datalist_dans_les_pages_de_preparation(self):
        with app.app_context():
            self._snapshot(
                "01/12/2026 09:00",
                [
                    {"n": "Mozilla Firefox", "v": "128.0", "e": "Mozilla", "src": "Registre"},
                ],
            )
            db = get_db()
            db.execute(
                "INSERT INTO software_icons "
                "(software_name_norm, software_name, icon) VALUES (?, ?, ?)",
                (
                    _normalize_software_name("Mozilla Firefox"),
                    "Mozilla Firefox",
                    ICON_DATA,
                ),
            )
            db.commit()

        response = self.client.get("/master/new")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn(ICON_DATA, html)
        self.assertIn("Mozilla Firefox", html)

        response = self.client.get(f"/master/{self.prep_id}/roadmap")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn('id="softwareCatalogOptions"', html)
        self.assertIn("Mozilla Firefox", html)

    def test_anonyme_ne_voit_pas_le_catalogue(self):
        with app.app_context():
            self._snapshot(
                "01/12/2026 09:00",
                [
                    {
                        "n": "CatalogueSecretApp",
                        "v": "1.0",
                        "e": "Secret",
                        "src": "Registre",
                    },
                ],
            )

        anonymous = app.test_client()
        response = anonymous.get("/master/new")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login", response.headers["Location"])
        self.assertNotIn("CatalogueSecretApp", response.get_data(as_text=True))

        response = anonymous.get(f"/master/{self.prep_id}/roadmap")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login", response.headers["Location"])

        response = self.client.get("/master/new")
        self.assertEqual(response.status_code, 200)
        self.assertIn("CatalogueSecretApp", response.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
