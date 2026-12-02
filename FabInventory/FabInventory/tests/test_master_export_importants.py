"""Tests de l'export CSV d'un master limite aux logiciels importants.

La fiche master sait deja filtrer « Importants uniquement » a l'ecran. Cet
export produit la meme liste en CSV, avec les logiciels ajoutes a la main
marques importants et sans les autres.
"""
import csv
import io
import json
import os
import sys
import tempfile
import unittest

_MODULE_TMP = tempfile.mkdtemp(prefix="fabinventory-export-importants-")
os.environ["DB_PATH"] = os.path.join(_MODULE_TMP, "test.db")
os.environ["UPLOAD_FOLDER"] = os.path.join(_MODULE_TMP, "uploads")
os.environ["SECRET_KEY"] = "tests"

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

from tests.support import login_admin, reset_temp_db  # noqa: E402
from app import (  # noqa: E402
    _upsert_snapshot_software_index,
    app,
    get_db,
    init_db,
)


class MasterExportImportantsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config.update(TESTING=True)

    def setUp(self):
        self.client = app.test_client()
        with app.app_context():
            reset_temp_db(init_db)
            db = get_db()
            self.master_id = db.execute(
                "INSERT INTO masters (pc_name, pc_name_key, workflow_type) "
                "VALUES ('PC-EXPORT', 'pc-export', 'inventory')"
            ).lastrowid
            software = [
                {"n": "Firefox", "v": "128.0", "e": "Mozilla", "src": "Registre"},
                {"n": "7-Zip", "v": "24.0", "e": "Igor Pavlov", "src": "Registre"},
                {"n": "VLC", "v": "3.0", "e": "VideoLAN", "src": "Registre"},
            ]
            snapshot_id = db.execute(
                "INSERT INTO snapshots (master_id, scan_date, software_json, total_software) "
                "VALUES (?, '01/12/2026 09:00', ?, ?)",
                (self.master_id, json.dumps(software), len(software)),
            ).lastrowid
            _upsert_snapshot_software_index(db, snapshot_id, self.master_id, software)
            db.commit()

        login_admin(self.client)
        for name in ("Firefox", "7-Zip"):
            response = self.client.post(
                "/api/flag",
                json={"master_id": self.master_id, "name": name, "important": 1},
            )
            self.assertEqual(response.status_code, 200)

        # Un logiciel manuel important doit aussi sortir dans l'export cible.
        response = self.client.post(
            f"/master/{self.master_id}/software/manual/add",
            data={
                "software_name": "Autodesk Revit 2026",
                "software_version": "2026",
                "software_editor": "Autodesk",
                "software_category": "main",
            },
        )
        self.assertEqual(response.status_code, 302)
        response = self.client.post(
            "/api/flag",
            json={
                "master_id": self.master_id,
                "name": "Autodesk Revit 2026",
                "important": 1,
            },
        )
        self.assertEqual(response.status_code, 200)

    def _csv(self, path):
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200, path)
        text = response.get_data(as_text=True).lstrip("\ufeff")
        return response, list(csv.DictReader(io.StringIO(text), delimiter=";"))

    def test_export_importants_ne_contient_que_les_flags(self):
        response, rows = self._csv(
            f"/master/{self.master_id}/export/importants.csv"
        )

        self.assertIn(
            "Importants.csv", response.headers["Content-Disposition"]
        )
        self.assertEqual(
            [row["software_name"] for row in rows],
            ["7-Zip", "Autodesk Revit 2026", "Firefox"],
        )
        self.assertTrue(all(row["is_important"] == "yes" for row in rows))
        self.assertNotIn("VLC", [row["software_name"] for row in rows])

    def test_export_complet_reste_inchange(self):
        _, rows = self._csv(f"/master/{self.master_id}/export")

        self.assertEqual(
            [row["software_name"] for row in rows],
            ["7-Zip", "Autodesk Revit 2026", "Firefox", "VLC"],
        )
        self.assertEqual(
            {row["software_name"]: row["is_important"] for row in rows},
            {
                "7-Zip": "yes",
                "Autodesk Revit 2026": "yes",
                "Firefox": "yes",
                "VLC": "no",
            },
        )

    def test_anonyme_est_redirige_vers_la_connexion(self):
        anonymous = app.test_client()
        response = anonymous.get(f"/master/{self.master_id}/export/importants.csv")
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/admin/login"))


if __name__ == "__main__":
    unittest.main()
