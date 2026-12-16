"""Tests des listes de preparation reutilisables.

« Preparer un master » peut reprendre des logiciels du dernier scan des masters
inventories, puis enregistrer la checklist sous un nom pour la rejouer sur une
autre preparation.
"""
import json
import os
import sys
import tempfile
import unittest

_MODULE_TMP = tempfile.mkdtemp(prefix="fabinventory-preparation-lists-")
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


class PreparationListsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config.update(TESTING=True)

    def setUp(self):
        self.client = app.test_client()
        with app.app_context():
            reset_temp_db(init_db)
            db = get_db()
            self.inventory_id = db.execute(
                "INSERT INTO masters (pc_name, pc_name_key, workflow_type) "
                "VALUES ('PC-SOURCE', 'pc-source', 'inventory')"
            ).lastrowid
            software = [
                {"n": "Firefox", "v": "128.0", "e": "Mozilla", "src": "Registre"},
                {"n": "7-Zip", "v": "24.0", "e": "Igor Pavlov", "src": "Registre"},
                {"n": "VLC", "v": "3.0", "e": "VideoLAN", "src": "Registre"},
            ]
            snapshot_id = db.execute(
                "INSERT INTO snapshots (master_id, scan_date, software_json, total_software) "
                "VALUES (?, '01/12/2026 09:00', ?, ?)",
                (self.inventory_id, json.dumps(software), len(software)),
            ).lastrowid
            _upsert_snapshot_software_index(db, snapshot_id, self.inventory_id, software)
            db.commit()
        login_admin(self.client)

    def _create_prep(self, pc_name, **extra):
        data = {"pc_name": pc_name}
        data.update(extra)
        response = self.client.post("/master/new", data=data, follow_redirects=False)
        self.assertEqual(response.status_code, 302)
        with app.app_context():
            return get_db().execute(
                "SELECT id FROM masters WHERE pc_name = ? AND workflow_type = 'preparation'",
                (pc_name,),
            ).fetchone()["id"]

    def _roadmap(self, master_id):
        with app.app_context():
            return get_db().execute(
                "SELECT software_name, source FROM roadmap_items WHERE master_id = ? "
                "ORDER BY software_name COLLATE NOCASE",
                (master_id,),
            ).fetchall()

    def _lists(self):
        with app.app_context():
            return get_db().execute(
                "SELECT id, name FROM preparation_lists ORDER BY name COLLATE NOCASE"
            ).fetchall()

    def _list_items(self, list_id):
        with app.app_context():
            return [
                row["software_name"]
                for row in get_db().execute(
                    "SELECT software_name FROM preparation_list_items "
                    "WHERE list_id = ? ORDER BY software_name COLLATE NOCASE",
                    (list_id,),
                ).fetchall()
            ]

    def test_selection_depuis_le_dernier_scan(self):
        data = {
            "pc_name": "MASTER-SELECT",
            "inventory_software[]": ["Firefox", "VLC", "Logiciel inconnu"],
        }
        response = self.client.post("/master/new", data=data, follow_redirects=False)
        self.assertEqual(response.status_code, 302)

        with app.app_context():
            master_id = get_db().execute(
                "SELECT id FROM masters WHERE pc_name = 'MASTER-SELECT'"
            ).fetchone()["id"]

        rows = self._roadmap(master_id)
        self.assertEqual(
            [(row["software_name"], row["source"]) for row in rows],
            [("Firefox", "inventory"), ("VLC", "inventory")],
        )

    def test_selection_reprend_un_logiciel_ajoute_a_la_main(self):
        with app.app_context():
            db = get_db()
            db.execute(
                "INSERT INTO software_manual (master_id, software_name, software_version, software_editor) "
                "VALUES (?, 'Autodesk Revit 2026', '2026', 'Autodesk')",
                (self.inventory_id,),
            )
            db.commit()

        master_id = self._create_prep(
            "MASTER-MANUEL",
            **{"inventory_software[]": ["Autodesk Revit 2026"]},
        )
        self.assertEqual(
            [(row["software_name"], row["source"]) for row in self._roadmap(master_id)],
            [("Autodesk Revit 2026", "inventory")],
        )

    def test_checklist_enregistree_puis_rejouee_sur_une_autre_preparation(self):
        first_id = self._create_prep("MASTER-CAO")
        self.assertEqual(
            self.client.post(
                f"/master/{first_id}/roadmap/add",
                data={"software_name": "Blender"},
            ).status_code,
            302,
        )

        response = self.client.post(
            "/preparation/lists/save",
            data={"master_id": str(first_id), "name": "CAO 2026"},
            follow_redirects=False,
        )
        self.assertEqual(response.status_code, 302)

        lists = self._lists()
        self.assertEqual([row["name"] for row in lists], ["CAO 2026"])
        self.assertEqual(self._list_items(lists[0]["id"]), ["Blender"])

        # Creation directe avec la liste cochee.
        second_id = self._create_prep(
            "MASTER-CAO-2",
            **{"preparation_list_ids[]": [str(lists[0]["id"])]},
        )
        self.assertEqual(
            [(row["software_name"], row["source"]) for row in self._roadmap(second_id)],
            [("Blender", "list")],
        )

        # Application a une checklist existante.
        third_id = self._create_prep("MASTER-CAO-3")
        response = self.client.post(
            f"/preparation/lists/{lists[0]['id']}/apply",
            data={"master_id": str(third_id)},
            follow_redirects=False,
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            [(row["software_name"], row["source"]) for row in self._roadmap(third_id)],
            [("Blender", "list")],
        )

    def test_enregistrer_le_meme_nom_remplace_la_liste(self):
        for item in ("Firefox", "VLC"):
            response = self.client.post(
                "/preparation/lists/save",
                data={"name": "Liste test", "software[]": [item]},
                follow_redirects=False,
            )
            self.assertEqual(response.status_code, 302)

        lists = self._lists()
        self.assertEqual(len(lists), 1)
        self.assertEqual(self._list_items(lists[0]["id"]), ["VLC"])

    def test_supprimer_une_liste_ne_touche_pas_aux_checklists(self):
        master_id = self._create_prep("MASTER-SUPPR")
        self.client.post(
            f"/master/{master_id}/roadmap/add", data={"software_name": "Blender"}
        )
        self.client.post(
            "/preparation/lists/save",
            data={"master_id": str(master_id), "name": "A supprimer"},
        )
        list_id = self._lists()[0]["id"]

        response = self.client.post(
            f"/preparation/lists/{list_id}/delete",
            data={"master_id": str(master_id)},
            follow_redirects=False,
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self._lists(), [])
        self.assertEqual(self._list_items(list_id), [])
        self.assertEqual(
            [row["software_name"] for row in self._roadmap(master_id)], ["Blender"]
        )

    def test_nom_ou_selection_vide_refuses(self):
        response = self.client.post(
            "/preparation/lists/save",
            data={"name": "", "software[]": ["Firefox"]},
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self._lists(), [])

        response = self.client.post(
            "/preparation/lists/save",
            data={"name": "Vide"},
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self._lists(), [])

    def test_anonyme_ne_peut_pas_enregistrer_ni_supprimer(self):
        anonymous = app.test_client()
        response = anonymous.post(
            "/preparation/lists/save",
            data={"name": "Intruse", "software[]": ["Firefox"]},
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/admin/login"))
        self.assertEqual(self._lists(), [])

        response = anonymous.post(
            "/preparation/lists/999/delete", data={"master_id": "1"}
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/admin/login"))


if __name__ == "__main__":
    unittest.main()
