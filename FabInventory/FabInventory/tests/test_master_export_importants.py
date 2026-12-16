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
from tests.access_support import enable_auto_access  # noqa: E402
from app import (  # noqa: E402

    _upsert_snapshot_software_index,
    app,
    get_db,
    init_db,
)

enable_auto_access(app)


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
                {"n": "Firefox", "v": "128.0", "e": "Mozilla", "src": "Registre", "cat": "plugin"},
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
            payload = {"master_id": self.master_id, "name": name, "important": 1}
            if name == "Firefox":
                payload.update(
                    {
                        "is_licensed": 1,
                        "license_type": "reseau",
                        "note": "Cle reseau",
                    }
                )
            response = self.client.post("/api/flag", json=payload)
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
        # Consomme le flash de l'ajout manuel : la checklist affiche aussi les
        # messages, et ce test verifie les lignes du tableau, pas les alertes.
        self.client.get(f"/master/{self.master_id}")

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

    def test_checklist_importants_est_imprimable_et_filtree(self):
        response = self.client.get(
            f"/master/{self.master_id}/export/importants/checklist"
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("text/html", response.mimetype)
        body = response.get_data(as_text=True)
        self.assertIn("Checklist des logiciels importants", body)
        self.assertIn("PC-EXPORT", body)
        self.assertIn("Télécharger le PDF", body)
        self.assertIn(">Imprimer<", body)
        self.assertEqual(body.count('type="checkbox"'), 3)
        for name in ("7-Zip", "Autodesk Revit 2026", "Firefox"):
            self.assertIn(name, body)
        self.assertNotIn("VLC", body)
        self.assertIn("128.0", body)
        self.assertIn("Manuel", body)

    def test_checklist_usage_absences(self):
        with app.app_context():
            db = get_db()
            db.execute(
                "INSERT INTO software_followups "
                "(master_id, software_key, software_name, old_version, "
                " old_editor, old_source, status, last_missing_date) "
                "VALUES (?, 'vlc', 'VLC', '3.0', 'VideoLAN', 'Registre', "
                " 'to_install', '02/12/2026 09:00')",
                (self.master_id,),
            )
            db.execute(
                "INSERT INTO software_followups "
                "(master_id, software_key, software_name, old_version, "
                " old_editor, old_source, status, last_missing_date) "
                "VALUES (?, 'gimp', 'GIMP', '2.10', 'The GIMP Team', "
                " 'Registre', 'pending', '02/12/2026 09:00')",
                (self.master_id,),
            )
            db.commit()

        to_install = self.client.get(
            f"/master/{self.master_id}/export/importants/checklist"
            "?usage=to_install"
        ).get_data(as_text=True)
        self.assertIn("Absences à installer", to_install)
        self.assertIn("VLC", to_install)
        self.assertNotIn("GIMP", to_install)
        self.assertNotIn("Firefox", to_install)

        pending = self.client.get(
            f"/master/{self.master_id}/export/importants/checklist"
            "?usage=pending"
        ).get_data(as_text=True)
        self.assertIn("Absences à vérifier", pending)
        self.assertIn("GIMP", pending)
        self.assertNotIn("VLC", pending)

        fallback = self.client.get(
            f"/master/{self.master_id}/export/importants/checklist"
            "?usage=inconnu"
        ).get_data(as_text=True)
        self.assertIn("Checklist des logiciels importants", fallback)
        self.assertIn("Firefox", fallback)

        pdf = self.client.get(
            f"/master/{self.master_id}/export/importants/pdf?usage=to_install"
        )
        self.assertEqual(pdf.status_code, 200)
        self.assertIn("A-Installer.pdf", pdf.headers["Content-Disposition"])
        self.assertIn(b"VLC", pdf.get_data())

    def test_checklist_filtre_licence_categorie_et_note(self):
        licensed = self.client.get(
            f"/master/{self.master_id}/export/importants/checklist"
            "?usage=importants&license=licensed"
        ).get_data(as_text=True)
        self.assertIn("Sous licence", licensed)
        self.assertIn("Firefox", licensed)
        self.assertNotIn("7-Zip", licensed)
        self.assertNotIn("Autodesk Revit 2026", licensed)

        unlicensed = self.client.get(
            f"/master/{self.master_id}/export/importants/checklist"
            "?usage=importants&license=unlicensed"
        ).get_data(as_text=True)
        self.assertIn("7-Zip", unlicensed)
        self.assertIn("Autodesk Revit 2026", unlicensed)
        self.assertNotIn("Firefox", unlicensed)

        plugin = self.client.get(
            f"/master/{self.master_id}/export/importants/checklist"
            "?usage=importants&category=plugin"
        ).get_data(as_text=True)
        self.assertIn("Firefox", plugin)
        self.assertNotIn("7-Zip", plugin)
        self.assertNotIn("Autodesk Revit 2026", plugin)

        with_note = self.client.get(
            f"/master/{self.master_id}/export/importants/checklist"
            "?usage=importants&note=with"
        ).get_data(as_text=True)
        self.assertIn("Firefox", with_note)
        self.assertNotIn("7-Zip", with_note)

        without_note = self.client.get(
            f"/master/{self.master_id}/export/importants/checklist"
            "?usage=importants&note=without"
        ).get_data(as_text=True)
        self.assertIn("7-Zip", without_note)
        self.assertIn("Autodesk Revit 2026", without_note)
        self.assertNotIn("Firefox", without_note)

        pdf = self.client.get(
            f"/master/{self.master_id}/export/importants/pdf"
            "?usage=importants&license=licensed"
        )
        self.assertEqual(pdf.status_code, 200)
        self.assertIn(b"Firefox", pdf.get_data())
        self.assertNotIn(b"7-Zip", pdf.get_data())

    def test_fiche_master_lie_la_checklist(self):
        body = self.client.get(f"/master/{self.master_id}").get_data(as_text=True)

        self.assertIn(
            f"/master/{self.master_id}/export/importants/checklist", body
        )

    def test_checklist_et_csv_exportent_la_meme_liste(self):
        _, rows = self._csv(f"/master/{self.master_id}/export/importants.csv")
        body = self.client.get(
            f"/master/{self.master_id}/export/importants/checklist"
        ).get_data(as_text=True)

        self.assertEqual(body.count('type="checkbox"'), len(rows))
        for row in rows:
            self.assertIn(row["software_name"], body)

    def test_anonyme_est_redirige_vers_la_connexion(self):
        anonymous = app.test_client()
        for path in (
            f"/master/{self.master_id}/export/importants.csv",
            f"/master/{self.master_id}/export/importants/checklist",
        ):
            with self.subTest(path=path):
                response = anonymous.get(path)
                self.assertEqual(response.status_code, 302)
                self.assertTrue(
                    response.headers["Location"].endswith("/admin/login")
                )


if __name__ == "__main__":
    unittest.main()
