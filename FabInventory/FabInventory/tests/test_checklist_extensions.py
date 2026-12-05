"""Tests des extensions de checklist FabInventory 2.10.

Couvre les filtres appliques aux absences, l'export CSV filtre, la
memorisation serveur du dernier usage, l'historique des checklists et la
navigation clavier de l'apercu des icones.
"""
import csv
import io
import json
import os
import sys
import tempfile
import unittest

_MODULE_TMP = tempfile.mkdtemp(prefix="fabinventory-checklist-extensions-")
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


class ChecklistExtensionsTests(unittest.TestCase):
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
                "VALUES ('PC-EXT', 'pc-ext', 'inventory')"
            ).lastrowid
            software = [
                {
                    "n": "Firefox",
                    "v": "128.0",
                    "e": "Mozilla",
                    "src": "Registre",
                    "cat": "plugin",
                },
                {
                    "n": "7-Zip",
                    "v": "24.0",
                    "e": "Igor Pavlov",
                    "src": "Registre",
                    "cat": "main",
                },
                {
                    "n": "VLC",
                    "v": "3.0",
                    "e": "VideoLAN",
                    "src": "Registre",
                    "cat": "main",
                },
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
            db.execute(
                "INSERT INTO software_flags "
                "(master_id, software_name, is_important, note, is_licensed, "
                " license_type) VALUES (?, 'Firefox', 1, ?, 1, 'reseau')",
                (self.master_id, "Cle reseau"),
            )
            db.execute(
                "INSERT INTO software_flags "
                "(master_id, software_name, is_important, note, is_licensed, "
                " license_type) VALUES (?, '7-Zip', 1, '', 0, '')",
                (self.master_id,),
            )
            cursor = db.execute(
                "INSERT INTO software_followups "
                "(master_id, software_key, software_name, old_version, "
                " old_editor, old_source, last_seen_snapshot_id, "
                " last_missing_date, status) "
                "VALUES (?, 'firefox', 'Firefox', '128.0', 'Mozilla', "
                "        'Registre', ?, '02/12/2026 09:00', 'to_install')",
                (self.master_id, snapshot_id),
            )
            self.firefox_followup_id = cursor.lastrowid
            self.zip_followup_id = db.execute(
                "INSERT INTO software_followups "
                "(master_id, software_key, software_name, old_version, "
                " old_editor, old_source, last_seen_snapshot_id, "
                " last_missing_date, status) "
                "VALUES (?, '7zip', '7-Zip', '24.0', 'Igor Pavlov', "
                "        'Registre', ?, '02/12/2026 09:00', 'pending')",
                (self.master_id, snapshot_id),
            ).lastrowid
            db.execute(
                "INSERT INTO software_followups "
                "(master_id, software_key, software_name, old_version, "
                " old_editor, old_source, last_seen_snapshot_id, "
                " last_missing_date, status) "
                "VALUES (?, 'gimp', 'GIMP', '2.10', 'The GIMP Team', "
                "        'Registre', ?, '02/12/2026 09:00', 'pending')",
                (self.master_id, snapshot_id),
            )
            db.commit()

        login_admin(self.client)

    def _checklist(self, query=""):
        return self.client.get(
            f"/master/{self.master_id}/export/importants/checklist{query}"
        )

    def _history(self):
        return self.client.get(f"/master/{self.master_id}/historique")

    def test_filtres_appliques_aux_absences_et_au_pdf(self):
        licensed = self._checklist(
            "?usage=to_install&license=licensed"
        ).get_data(as_text=True)
        self.assertIn("Firefox", licensed)
        self.assertNotIn("7-Zip", licensed)
        self.assertNotIn("GIMP", licensed)
        self.assertIn("Sous licence", licensed)

        plugin = self._checklist(
            "?usage=to_install&category=plugin"
        ).get_data(as_text=True)
        self.assertIn("Firefox", plugin)
        self.assertNotIn("7-Zip", plugin)

        with_note = self._checklist(
            "?usage=pending&note=with"
        ).get_data(as_text=True)
        self.assertNotIn("7-Zip", with_note)
        self.assertNotIn("GIMP", with_note)
        self.assertIn("Aucun logiciel pour cet usage", with_note)

        unlicensed_main = self._checklist(
            "?usage=pending&license=unlicensed&category=main"
        ).get_data(as_text=True)
        self.assertIn("7-Zip", unlicensed_main)
        self.assertNotIn("GIMP", unlicensed_main)
        self.assertNotIn("Firefox", unlicensed_main)

        pdf = self.client.get(
            f"/master/{self.master_id}/export/importants/pdf"
            "?usage=to_install&license=licensed"
        )
        self.assertEqual(pdf.status_code, 200)
        self.assertIn(b"Firefox", pdf.get_data())
        self.assertNotIn(b"7-Zip", pdf.get_data())

    def test_absences_masquent_licence_et_note_aux_anonymes(self):
        page = self.client.get(
            f"/master/{self.master_id}/absences?license=licensed"
        ).get_data(as_text=True)
        self.assertIn("Firefox", page)
        self.assertIn("Cle reseau", page)
        self.assertIn('name="license"', page)
        self.assertIn("Sous licence", page)

        anonymous = app.test_client()
        public = anonymous.get(
            f"/master/{self.master_id}/absences?license=licensed"
        )
        self.assertEqual(public.status_code, 200)
        public_html = public.get_data(as_text=True)
        self.assertIn("Firefox", public_html)
        self.assertNotIn("Cle reseau", public_html)
        self.assertNotIn('name="license"', public_html)
        self.assertNotIn("Sous licence", public_html)

    def test_csv_checklist_reprend_les_filtres(self):
        response, rows = self._csv(
            f"/master/{self.master_id}/export/importants/checklist.csv"
            "?usage=to_install&license=licensed&category=plugin&note=with"
        )
        self.assertIn("A-Installer.csv", response.headers["Content-Disposition"])
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["logiciel"], "Firefox")
        self.assertEqual(row["fait"], "")
        self.assertEqual(row["categorie"], "Plugin")
        self.assertEqual(row["sous_licence"], "oui")
        self.assertEqual(row["type_licence"], "Réseau")
        self.assertEqual(row["note"], "Cle reseau")

        anonymous = app.test_client()
        refused = anonymous.get(
            f"/master/{self.master_id}/export/importants/checklist.csv"
        )
        self.assertEqual(refused.status_code, 302)
        self.assertTrue(refused.headers["Location"].endswith("/admin/login"))

    def _csv(self, path):
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200, path)
        text = response.get_data(as_text=True).lstrip("\ufeff")
        return response, list(csv.DictReader(io.StringIO(text), delimiter=";"))

    def test_usage_memorise_cote_serveur_pour_tous_les_navigateurs(self):
        self.assertEqual(self._checklist("?usage=to_install").status_code, 200)
        with app.app_context():
            saved = get_db().execute(
                "SELECT usage FROM checklist_preferences WHERE master_id = ?",
                (self.master_id,),
            ).fetchone()
        self.assertEqual(saved["usage"], "to_install")

        other = app.test_client()
        login_admin(other)
        redirect = other.get(
            f"/master/{self.master_id}/export/importants/checklist"
        )
        self.assertEqual(redirect.status_code, 302)
        self.assertIn("usage=to_install", redirect.headers["Location"])

        followed = other.get(
            f"/master/{self.master_id}/export/importants/checklist",
            follow_redirects=True,
        )
        self.assertIn("Absences à installer", followed.get_data(as_text=True))
        self.assertNotIn("localStorage", followed.get_data(as_text=True))
        self.assertNotIn(
            "fabinventory.checklistUsage", followed.get_data(as_text=True)
        )

        self.client.get(
            f"/master/{self.master_id}/export/importants/checklist"
            "?usage=importants"
        )
        direct = self.client.get(
            f"/master/{self.master_id}/export/importants/checklist"
        )
        self.assertEqual(direct.status_code, 200)
        self.assertIn(
            "Checklist des logiciels importants", direct.get_data(as_text=True)
        )

    def test_enregistrement_checklist_et_historique(self):
        self.client.post(
            f"/master/{self.master_id}/absences",
            data={
                "followup_id": self.zip_followup_id,
                "status": "intentional",
            },
        )
        response = self.client.post(
            f"/master/{self.master_id}/export/importants/checklist/save",
            data={
                "usage": "to_install",
                "license": "licensed",
                "category": "all",
                "note": "all",
                "checked_json": json.dumps(["Firefox", "Inconnu"]),
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn("usage=to_install", response.headers["Location"])

        with app.app_context():
            run = get_db().execute(
                "SELECT * FROM checklist_runs WHERE master_id = ?",
                (self.master_id,),
            ).fetchone()
            audit = get_db().execute(
                "SELECT * FROM audit_log WHERE action = 'checklist_save'"
            ).fetchone()
        self.assertEqual(run["usage"], "to_install")
        self.assertEqual(run["item_count"], 1)
        self.assertEqual(run["checked_count"], 1)
        self.assertEqual(json.loads(run["checked_json"]), ["Firefox"])
        self.assertIn("Sous licence", run["filters_summary"])
        self.assertEqual(run["created_by"], "admin")
        self.assertIsNotNone(audit)

        history = self._history()
        self.assertEqual(history.status_code, 200)
        history_html = history.get_data(as_text=True)
        self.assertIn("Checklists enregistrées", history_html)
        self.assertIn("Firefox", history_html)
        self.assertIn("Sous licence", history_html)
        self.assertIn("Décision d", history_html)
        self.assertIn("Retiré volontairement", history_html)

        refused = app.test_client().get(
            f"/master/{self.master_id}/historique"
        )
        self.assertEqual(refused.status_code, 302)
        self.assertTrue(refused.headers["Location"].endswith("/admin/login"))

    def test_apercu_icones_propose_la_navigation_clavier(self):
        script_path = os.path.join(
            _APP_DIR, "static", "js", "software_icon_preview.js"
        )
        with open(script_path, encoding="utf-8") as handle:
            script = handle.read()
        self.assertIn("ArrowLeft", script)
        self.assertIn("ArrowRight", script)
        self.assertIn("previewTriggers", script)
        page = self.client.get(f"/master/{self.master_id}").get_data(as_text=True)
        self.assertIn("← → pour parcourir les icônes", page)


if __name__ == "__main__":
    unittest.main()
