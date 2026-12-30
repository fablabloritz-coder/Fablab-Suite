"""Tests des logiciels ajoutes a la main sur un master.

Un scan ne remonte pas toujours un logiciel, ou seulement des composants dont
le nom n'est pas explicite (« Autodesk Revit 2026 - Content » sans
« Autodesk Revit 2026 »). Ces entrees vivent dans `software_manual`, completent
la fiche et l'export CSV, et suivent la corbeille du master.
"""
import csv
import io
import json
import os
import sys
import tempfile
import unittest

_MODULE_TMP = tempfile.mkdtemp(prefix="fabinventory-manual-")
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

from tests.access_support import enable_auto_access  # noqa: E402
enable_auto_access(
    app, {"admin_settings": "fabinventory.admin.space"}
)


class SoftwareManualTests(unittest.TestCase):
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
                "VALUES ('PC-REVIT', 'pc-revit', 'inventory')"
            ).lastrowid
            software = [
                {
                    "n": "Autodesk Revit 2026 - Content",
                    "v": "2026",
                    "e": "Autodesk",
                    "src": "Registre",
                }
            ]
            snapshot_id = db.execute(
                "INSERT INTO snapshots (master_id, scan_date, software_json, total_software) "
                "VALUES (?, '01/12/2026 09:00', ?, 1)",
                (self.master_id, json.dumps(software)),
            ).lastrowid
            _upsert_snapshot_software_index(db, snapshot_id, self.master_id, software)
            db.commit()

    def _ajouter(self, **donnees):
        payload = {
            "software_name": "Autodesk Revit 2026",
            "software_version": "2026",
            "software_editor": "Autodesk",
            "software_category": "main",
            "note": "Nom explicite",
        }
        payload.update(donnees)
        return self.client.post(
            f"/master/{self.master_id}/software/manual/add",
            data=payload,
            follow_redirects=False,
        )

    def _manuel_rows(self):
        with app.app_context():
            return get_db().execute(
                "SELECT * FROM software_manual WHERE master_id = ? ORDER BY id",
                (self.master_id,),
            ).fetchall()

    def test_ajout_manuel_visible_dans_la_fiche_et_l_export(self):
        login_admin(self.client)
        response = self._ajouter()
        self.assertEqual(response.status_code, 302)

        rows = self._manuel_rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["software_name"], "Autodesk Revit 2026")
        self.assertEqual(rows[0]["software_category"], "main")

        page = self.client.get(f"/master/{self.master_id}").get_data(as_text=True)
        self.assertIn("Logiciels ajoutés à la main", page)
        self.assertIn("Autodesk Revit 2026", page)
        self.assertIn('"src": "Manuel"', page)
        self.assertIn(f"/master/{self.master_id}/software/manual/", page)

        # Le logiciel manuel se marque important comme un logiciel collecte.
        flag = self.client.post(
            "/api/flag",
            json={
                "master_id": self.master_id,
                "name": "Autodesk Revit 2026",
                "important": 1,
            },
        )
        self.assertEqual(flag.status_code, 200)

        export = self.client.get(f"/master/{self.master_id}/export")
        self.assertEqual(export.status_code, 200)
        lignes = list(
            csv.DictReader(
                io.StringIO(export.get_data(as_text=True).lstrip("\ufeff")),
                delimiter=";",
            )
        )
        manuel = [row for row in lignes if row["software_name"] == "Autodesk Revit 2026"]
        self.assertEqual(len(manuel), 1)
        self.assertEqual(manuel[0]["software_source"], "Manuel")
        self.assertEqual(manuel[0]["software_category"], "main")
        self.assertEqual(manuel[0]["is_important"], "yes")
        self.assertEqual(manuel[0]["note"], "Nom explicite")

    def test_anonyme_ne_peut_pas_ajouter_ni_supprimer(self):
        response = self._ajouter()
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login", response.headers["Location"])
        self.assertEqual(self._manuel_rows(), [])

        login_admin(self.client)
        self._ajouter(software_name="Blender", software_version="4.2")
        item_id = self._manuel_rows()[0]["id"]

        self.client.get("/admin/logout", follow_redirects=False)
        refus = self.client.post(
            f"/master/{self.master_id}/software/manual/{item_id}/delete",
            follow_redirects=False,
        )
        self.assertEqual(refus.status_code, 302)
        self.assertIn("/admin/login", refus.headers["Location"])
        self.assertEqual(len(self._manuel_rows()), 1)

        page = self.client.get(f"/master/{self.master_id}").get_data(as_text=True)
        self.assertNotIn(
            f"/master/{self.master_id}/software/manual/add", page
        )

    def test_nom_deja_collecte_refuse_sans_doublon(self):
        login_admin(self.client)
        response = self._ajouter(software_name="Autodesk Revit 2026 - Content")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self._manuel_rows(), [])

    def test_meme_nom_met_a_jour_l_entree_existante(self):
        login_admin(self.client)
        self._ajouter()
        self._ajouter(software_version="2026.1", note="Version corrigee")
        rows = self._manuel_rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["software_version"], "2026.1")
        self.assertEqual(rows[0]["note"], "Version corrigee")

    def test_categorie_invalide_retombe_sur_main(self):
        login_admin(self.client)
        self._ajouter(software_category="inconnue")
        self.assertEqual(self._manuel_rows()[0]["software_category"], "main")

    def test_suppression_retire_l_entree(self):
        login_admin(self.client)
        self._ajouter(software_name="Blender", software_version="4.2")
        item_id = self._manuel_rows()[0]["id"]

        response = self.client.post(
            f"/master/{self.master_id}/software/manual/{item_id}/delete",
            follow_redirects=False,
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self._manuel_rows(), [])

    def test_variante_normalisee_d_un_logiciel_collecte_refusee(self):
        login_admin(self.client)
        with app.app_context():
            db = get_db()
            software = [
                {
                    "n": "Mozilla Firefox",
                    "v": "128.0",
                    "e": "Mozilla",
                    "src": "Registre",
                }
            ]
            snapshot_id = db.execute(
                "INSERT INTO snapshots (master_id, scan_date, software_json, total_software) "
                "VALUES (?, '02/12/2026 09:00', ?, 1)",
                (self.master_id, json.dumps(software)),
            ).lastrowid
            _upsert_snapshot_software_index(db, snapshot_id, self.master_id, software)
            db.commit()

        response = self.client.post(
            f"/master/{self.master_id}/software/manual/add",
            data={
                "software_name": "Firefox",
                "software_version": "128.0",
                "software_category": "main",
            },
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "figure deja dans le dernier scan", response.get_data(as_text=True)
        )
        self.assertEqual(self._manuel_rows(), [])

    def test_variante_normalisee_d_un_manuel_existant_mise_a_jour(self):
        login_admin(self.client)
        self._ajouter(
            software_name="Blender 4.2", software_version="4.2", note="Premier"
        )
        response = self._ajouter(
            software_name="Blender", software_version="4.3", note="Corrige"
        )
        self.assertEqual(response.status_code, 302)
        rows = self._manuel_rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["software_name"], "Blender 4.2")
        self.assertEqual(rows[0]["software_version"], "4.3")
        self.assertEqual(rows[0]["note"], "Corrige")

    def test_doublons_manuels_existants_masques_dans_la_fiche_et_l_export(self):
        login_admin(self.client)
        with app.app_context():
            db = get_db()
            software = [
                {
                    "n": "Mozilla Firefox",
                    "v": "128.0",
                    "e": "Mozilla",
                    "src": "Registre",
                }
            ]
            snapshot_id = db.execute(
                "INSERT INTO snapshots (master_id, scan_date, software_json, total_software) "
                "VALUES (?, '02/12/2026 09:00', ?, 1)",
                (self.master_id, json.dumps(software)),
            ).lastrowid
            _upsert_snapshot_software_index(db, snapshot_id, self.master_id, software)
            db.execute(
                "INSERT INTO software_manual (master_id, software_name, software_version) "
                "VALUES (?, 'Firefox', '128.0')",
                (self.master_id,),
            )
            db.execute(
                "INSERT INTO software_manual (master_id, software_name, software_version) "
                "VALUES (?, 'Blender 4.2', '4.2')",
                (self.master_id,),
            )
            db.execute(
                "INSERT INTO software_manual (master_id, software_name, software_version) "
                "VALUES (?, 'Blender', '4.3')",
                (self.master_id,),
            )
            db.commit()

        page = self.client.get(f"/master/{self.master_id}").get_data(as_text=True)
        self.assertEqual(page.count('"src": "Manuel"'), 1)
        # La carte de gestion des ajouts manuels ne montre que le logiciel
        # retenu : ni la variante du scan, ni le doublon manuel.
        self.assertNotIn('data-confirm="Retirer Firefox de la liste ?"', page)
        self.assertNotIn('data-confirm="Retirer Blender 4.2 de la liste ?"', page)
        self.assertIn('data-confirm="Retirer Blender de la liste ?"', page)

        export = self.client.get(f"/master/{self.master_id}/export")
        self.assertEqual(export.status_code, 200)
        lignes = list(
            csv.DictReader(
                io.StringIO(export.get_data(as_text=True).lstrip("\ufeff")),
                delimiter=";",
            )
        )
        self.assertEqual(
            [row["software_name"] for row in lignes if "irefox" in row["software_name"]],
            ["Mozilla Firefox"],
        )
        self.assertEqual(
            [row["software_name"] for row in lignes if "lender" in row["software_name"]],
            ["Blender"],
        )

    def test_restauration_du_master_conserve_les_logiciels_manuels(self):
        login_admin(self.client)
        self._ajouter(software_name="Blender", software_version="4.2")

        self.client.post(f"/master/{self.master_id}/delete", follow_redirects=False)
        with app.app_context():
            db = get_db()
            archive = db.execute(
                "SELECT id FROM deleted_items "
                "WHERE kind = 'master' AND restored_at IS NULL "
                "ORDER BY id DESC LIMIT 1"
            ).fetchone()
            self.assertIsNotNone(archive)
            payload = json.loads(
                db.execute(
                    "SELECT payload_json FROM deleted_items WHERE id = ?",
                    (archive["id"],),
                ).fetchone()["payload_json"]
            )
            self.assertEqual(
                [row["software_name"] for row in payload["software_manual"]],
                ["Blender"],
            )

        response = self.client.post(
            f"/admin/trash/{archive['id']}/restore", follow_redirects=False
        )
        self.assertEqual(response.status_code, 302)
        rows = self._manuel_rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["software_name"], "Blender")


if __name__ == "__main__":
    unittest.main()
