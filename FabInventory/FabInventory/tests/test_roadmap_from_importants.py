"""Tests : checklist de preparation generee depuis les importants d'un master.

La generation reutilise le master de preparation qui porte le meme
`pc_name_key` que le master inventorie. Elle est rejouable : les logiciels deja
presentes ne sont ni dupliques ni ecrases.
"""
import json
import os
import re
import sys
import tempfile
import unittest

_MODULE_TMP = tempfile.mkdtemp(prefix="fabinventory-roadmap-importants-")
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


class RoadmapFromImportantsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config.update(TESTING=True)

    def setUp(self):
        self.client = app.test_client()
        with app.app_context():
            reset_temp_db(init_db)
            db = get_db()
            self.master_id = db.execute(
                "INSERT INTO masters (pc_name, pc_name_key, label, workflow_type) "
                "VALUES ('PC-PREP', 'pc-prep', 'Atelier CAO', 'inventory')"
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
            db.commit()

        login_admin(self.client)
        for name, licensed, license_type in (
            ("Firefox", 1, "reseau"),
            ("7-Zip", 0, ""),
        ):
            response = self.client.post(
                "/api/flag",
                json={
                    "master_id": self.master_id,
                    "name": name,
                    "important": 1,
                    "is_licensed": licensed,
                    "license_type": license_type,
                    "note": "Cle reseau" if licensed else "",
                },
            )
            self.assertEqual(response.status_code, 200)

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
                "is_licensed": 1,
                "license_type": "numero_serie_contrat",
                "note": "Contrat 42",
            },
        )
        self.assertEqual(response.status_code, 200)

    def _preparations(self):
        with app.app_context():
            return get_db().execute(
                "SELECT * FROM masters WHERE workflow_type = 'preparation'"
            ).fetchall()

    def _items(self, preparation_id):
        with app.app_context():
            return get_db().execute(
                "SELECT * FROM roadmap_items WHERE master_id = ? "
                "ORDER BY software_name COLLATE NOCASE",
                (preparation_id,),
            ).fetchall()

    def test_genere_une_liste_avec_les_importants(self):
        response = self.client.post(
            f"/master/{self.master_id}/roadmap/from-importants"
        )

        preparations = self._preparations()
        self.assertEqual(len(preparations), 1)
        preparation = preparations[0]
        self.assertEqual(preparation["pc_name"], "PC-PREP")
        self.assertEqual(preparation["pc_name_key"], "pc-prep")
        self.assertEqual(preparation["label"], "Atelier CAO")
        self.assertEqual(
            response.headers["Location"],
            f"/master/{preparation['id']}/roadmap",
        )

        items = self._items(preparation["id"])
        self.assertEqual(
            [item["software_name"] for item in items],
            ["7-Zip", "Autodesk Revit 2026", "Firefox"],
        )
        self.assertNotIn("VLC", [item["software_name"] for item in items])
        by_name = {item["software_name"]: item for item in items}
        self.assertEqual(by_name["Firefox"]["note"], "Cle reseau")
        self.assertEqual(by_name["Firefox"]["is_licensed"], 1)
        self.assertEqual(by_name["Firefox"]["license_type"], "reseau")
        self.assertEqual(
            by_name["Autodesk Revit 2026"]["license_type"],
            "numero_serie_contrat",
        )
        self.assertEqual(by_name["7-Zip"]["is_licensed"], 0)
        self.assertTrue(all(item["source"] == "inventory" for item in items))
        self.assertTrue(all(item["is_done"] == 0 for item in items))

    def test_generation_idempotente(self):
        first = self.client.post(
            f"/master/{self.master_id}/roadmap/from-importants"
        )
        preparation_id = int(
            first.headers["Location"].rstrip("/").split("/")[-2]
        )
        second = self.client.post(
            f"/master/{self.master_id}/roadmap/from-importants",
            follow_redirects=True,
        )

        self.assertEqual(len(self._preparations()), 1)
        self.assertEqual(len(self._items(preparation_id)), 3)
        self.assertIn(
            "contenait deja tous les logiciels importants",
            second.get_data(as_text=True),
        )

    def test_reutilise_la_liste_existante_sans_ecraser(self):
        with app.app_context():
            db = get_db()
            preparation_id = db.execute(
                "INSERT INTO masters (pc_name, pc_name_key, workflow_type) "
                "VALUES ('PC-PREP', 'pc-prep', 'preparation')"
            ).lastrowid
            db.execute(
                "INSERT INTO roadmap_items "
                "(master_id, software_name, install_url, note_text, note, "
                " is_licensed, license_type, is_done, source) "
                "VALUES (?, 'Firefox', 'https://example.test/firefox', "
                "        'Note conservee', 'Note conservee', 0, '', 1, 'custom')",
                (preparation_id,),
            )
            db.commit()

        response = self.client.post(
            f"/master/{self.master_id}/roadmap/from-importants"
        )

        self.assertEqual(
            response.headers["Location"],
            f"/master/{preparation_id}/roadmap",
        )
        self.assertEqual(len(self._preparations()), 1)
        items = self._items(preparation_id)
        self.assertEqual(
            [item["software_name"] for item in items],
            ["7-Zip", "Autodesk Revit 2026", "Firefox"],
        )
        firefox = next(item for item in items if item["software_name"] == "Firefox")
        self.assertEqual(firefox["source"], "custom")
        self.assertEqual(firefox["note"], "Note conservee")
        self.assertEqual(firefox["is_done"], 1)

    def test_master_sans_important_ne_cree_rien(self):
        with app.app_context():
            db = get_db()
            empty_id = db.execute(
                "INSERT INTO masters (pc_name, pc_name_key, workflow_type) "
                "VALUES ('PC-VIDE', 'pc-vide', 'inventory')"
            ).lastrowid
            software = [{"n": "VLC", "v": "3.0", "e": "VideoLAN", "src": "Registre"}]
            snapshot_id = db.execute(
                "INSERT INTO snapshots "
                "(master_id, scan_date, software_json, total_software) "
                "VALUES (?, '01/12/2026 09:00', ?, 1)",
                (empty_id, json.dumps(software)),
            ).lastrowid
            _upsert_snapshot_software_index(db, snapshot_id, empty_id, software)
            db.commit()

        response = self.client.post(
            f"/master/{empty_id}/roadmap/from-importants"
        )

        self.assertTrue(
            response.headers["Location"].endswith(
                f"/master/{empty_id}/export/importants/checklist"
            )
        )
        self.assertEqual(self._preparations(), [])

    def test_checklist_porte_le_jeton_csrf_et_le_choix_usage(self):
        body = self.client.get(
            f"/master/{self.master_id}/export/importants/checklist"
        ).get_data(as_text=True)

        self.assertRegex(body, r'name="_csrf_token" value="[0-9a-f]{64}"')
        self.assertIn('name="usage"', body)
        for label in (
            "Logiciels importants",
            "Absences à installer",
            "Absences à vérifier",
        ):
            self.assertIn(label, body)
        self.assertIn(
            f"/master/{self.master_id}/export/importants/pdf?usage=importants",
            body,
        )
        self.assertIn("/roadmaps", body)
        self.assertIn("Tout décocher", body)
        self.assertIn("Enregistrer la checklist", body)
        self.assertIn("Télécharger le CSV", body)
        self.assertIn("Historique", body)
        self.assertNotIn("localStorage", body)
        self.assertNotIn("fabinventory.checklistUsage", body)
        for name in ("license", "category", "note"):
            self.assertIn(f'name="{name}"', body)

    def test_lien_pdf_reprend_les_filtres_actifs(self):
        body = self.client.get(
            f"/master/{self.master_id}/export/importants/checklist"
            "?usage=importants&license=licensed&category=main&note=with"
        ).get_data(as_text=True)

        self.assertIn("usage=importants", body)
        self.assertIn("license=licensed", body)
        self.assertIn("category=main", body)
        self.assertIn("note=with", body)
        self.assertIn("/export/importants/checklist.csv", body)
        self.assertIn("/export/importants/checklist/save", body)

    def test_generation_de_la_preparation_avec_jeton_csrf(self):
        app.config.update(TESTING=False)
        try:
            page = self.client.get(
                f"/master/{self.master_id}/export/importants/checklist"
            )
            match = re.search(
                r'name="_csrf_token" value="([0-9a-f]{64})"',
                page.get_data(as_text=True),
            )
            self.assertIsNotNone(match)

            refused = self.client.post(
                f"/master/{self.master_id}/roadmap/from-importants"
            )
            self.assertEqual(refused.status_code, 403)
            self.assertIn(
                "Formulaire expiré", refused.get_data(as_text=True)
            )
            self.assertEqual(self._preparations(), [])

            accepted = self.client.post(
                f"/master/{self.master_id}/roadmap/from-importants",
                data={"_csrf_token": match.group(1)},
            )
            self.assertEqual(accepted.status_code, 302)
            preparations = self._preparations()
            self.assertEqual(len(preparations), 1)
            self.assertEqual(
                accepted.headers["Location"],
                f"/master/{preparations[0]['id']}/roadmap",
            )
        finally:
            app.config.update(TESTING=True)

    def test_checklist_propose_la_generation(self):
        body = self.client.get(
            f"/master/{self.master_id}/export/importants/checklist"
        ).get_data(as_text=True)

        self.assertIn(
            f"/master/{self.master_id}/roadmap/from-importants", body
        )
        self.assertIn("Générer la préparation", body)

    def test_acces_reserve_au_staff_et_post_uniquement(self):
        anonymous = app.test_client()
        response = anonymous.post(
            f"/master/{self.master_id}/roadmap/from-importants"
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/admin/login"))

        self.assertEqual(
            self.client.get(
                f"/master/{self.master_id}/roadmap/from-importants"
            ).status_code,
            405,
        )
        self.assertEqual(self._preparations(), [])

    def test_master_inconnu_redirige_vers_le_tableau_de_bord(self):
        response = self.client.post("/master/99999/roadmap/from-importants")

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/"))
        self.assertEqual(self._preparations(), [])


if __name__ == "__main__":
    unittest.main()
