"""Tests des PDF generes cote serveur pour les checklists d'importants.

Les PDF reprennent les lignes des checklists HTML (scan + ajouts manuels), avec
la note et la licence du flag. Le contenu est non compresse pour que les tests
puissent verifier les noms sans dependre d'un lecteur PDF.
"""
import json
import os
import sys
import tempfile
import unittest

_MODULE_TMP = tempfile.mkdtemp(prefix="fabinventory-checklist-pdf-")
os.environ["DB_PATH"] = os.path.join(_MODULE_TMP, "test.db")
os.environ["UPLOAD_FOLDER"] = os.path.join(_MODULE_TMP, "uploads")
os.environ["SECRET_KEY"] = "tests"

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

from tests.support import login_admin, reset_temp_db  # noqa: E402
from tests.access_support import enable_auto_access  # noqa: E402
from app import (  # noqa: E402

    _upsert_snapshot_software_index,
    app,
    get_db,
    init_db,
)

enable_auto_access(app)


class ChecklistPdfTests(unittest.TestCase):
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
                "VALUES ('PC-PDF', 'pc-pdf', 'inventory')"
            ).lastrowid
            software = [
                {"n": "Firefox", "v": "128.0", "e": "Mozilla", "src": "Registre"},
                {"n": "7-Zip", "v": "24.0", "e": "Igor Pavlov", "src": "Registre"},
                {"n": "VLC", "v": "3.0", "e": "VideoLAN", "src": "Registre"},
            ]
            snapshot_id = db.execute(
                "INSERT INTO snapshots "
                "(master_id, scan_date, software_json, total_software) "
                "VALUES (?, '01/12/2026 09:00', ?, ?)",
                (self.master_id, json.dumps(software), len(software)),
            ).lastrowid
            _upsert_snapshot_software_index(
                db, snapshot_id, self.master_id, software
            )
            self.empty_master_id = db.execute(
                "INSERT INTO masters (pc_name, pc_name_key, workflow_type) "
                "VALUES ('PC-VIDE', 'pc-vide', 'inventory')"
            ).lastrowid
            empty_snapshot_id = db.execute(
                "INSERT INTO snapshots "
                "(master_id, scan_date, software_json, total_software) "
                "VALUES (?, '01/12/2026 09:00', ?, 1)",
                (self.empty_master_id, json.dumps([software[2]])),
            ).lastrowid
            _upsert_snapshot_software_index(
                db, empty_snapshot_id, self.empty_master_id, [software[2]]
            )
            db.commit()

        login_admin(self.client)
        for name in ("Firefox", "7-Zip"):
            response = self.client.post(
                "/api/flag",
                json={
                    "master_id": self.master_id,
                    "name": name,
                    "important": 1,
                    "note": f"Note {name}",
                    "is_licensed": 1 if name == "Firefox" else 0,
                    "license_type": "reseau" if name == "Firefox" else "",
                },
            )
            self.assertEqual(response.status_code, 200)

    def test_pdf_du_master_est_filtre_et_telechargeable(self):
        response = self.client.get(
            f"/master/{self.master_id}/export/importants/pdf"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "application/pdf")
        self.assertIn(
            "PC-PDF-Importants.pdf", response.headers["Content-Disposition"]
        )
        content = response.get_data()
        self.assertTrue(content.startswith(b"%PDF"))
        self.assertIn(b"Firefox", content)
        self.assertIn(b"7-Zip", content)
        self.assertIn(b"Note Firefox", content)
        self.assertNotIn(b"VLC", content)

    def test_pdf_global_reprend_les_importants(self):
        response = self.client.get("/rapports/export/importants/pdf")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "application/pdf")
        self.assertIn(
            "Logiciels-Importants.pdf", response.headers["Content-Disposition"]
        )
        content = response.get_data()
        self.assertTrue(content.startswith(b"%PDF"))
        self.assertIn(b"Firefox", content)
        self.assertIn(b"7-Zip", content)
        self.assertNotIn(b"VLC", content)

    def test_pdf_sans_important_reste_valide(self):
        response = self.client.get(
            f"/master/{self.empty_master_id}/export/importants/pdf"
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_data().startswith(b"%PDF"))

    def test_checklists_lient_les_pdf(self):
        master = self.client.get(
            f"/master/{self.master_id}/export/importants/checklist"
        ).get_data(as_text=True)
        parc = self.client.get(
            "/rapports/export/importants/checklist"
        ).get_data(as_text=True)

        self.assertIn(
            f"/master/{self.master_id}/export/importants/pdf", master
        )
        self.assertIn("/rapports/export/importants/pdf", parc)
        self.assertIn("Télécharger le PDF", master)
        self.assertIn("Télécharger le PDF", parc)

    def test_pdf_et_master_inconnu(self):
        anonymous = app.test_client()
        for path in (
            f"/master/{self.master_id}/export/importants/pdf",
            "/rapports/export/importants/pdf",
        ):
            with self.subTest(path=path):
                response = anonymous.get(path)
                self.assertEqual(response.status_code, 302)
                self.assertTrue(
                    response.headers["Location"].endswith("/admin/login")
                )

        response = self.client.get("/master/99999/export/importants/pdf")
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/"))


if __name__ == "__main__":
    unittest.main()
