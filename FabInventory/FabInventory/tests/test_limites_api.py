"""Tests : limites et erreurs propres des API FabInventory.

Couvre la validation stricte de limit/offset sur /api/software, la réponse
JSON propre de /api/compare sur un snapshot corrompu et la conservation
d'une note longue accentuée sur /api/flag.
"""
import os
import sys
import tempfile
import unittest

_MODULE_TMP = tempfile.mkdtemp(prefix="fabinventory-limites-")
os.environ["DB_PATH"] = os.path.join(_MODULE_TMP, "test.db")
os.environ["UPLOAD_FOLDER"] = os.path.join(_MODULE_TMP, "uploads")
os.environ["SECRET_KEY"] = "limites-secret-key-0123456789abcdef"
os.environ["ADMIN_PASSWORD"] = "limites-admin-password"
os.environ["TRUSTED_PROXIES"] = ""

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

from tests.support import login_admin, reset_temp_db  # noqa: E402
from tests.access_support import enable_auto_access  # noqa: E402
from app import app, get_db, init_db  # noqa: E402

enable_auto_access(app)


class LimitesApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config.update(TESTING=True)

    def setUp(self):
        with app.app_context():
            reset_temp_db(init_db, seed_password="limites-admin-password")
        self.client = app.test_client()
        login_admin(self.client)

    def test_api_software_refuse_limit_et_offset_non_entiers(self):
        for query in ("limit=abc", "offset=abc", "limit=1.5", "limit=0", "limit=501"):
            with self.subTest(query=query):
                reponse = self.client.get(f"/api/software?{query}")
                self.assertEqual(reponse.status_code, 400, reponse.data)
                self.assertIn("error", reponse.get_json())

    def test_api_software_limit_vide_garde_le_defaut(self):
        reponse = self.client.get("/api/software?limit=&offset=")
        self.assertEqual(reponse.status_code, 200, reponse.data)
        corps = reponse.get_json()
        self.assertEqual(corps["limit"], 100)
        self.assertEqual(corps["offset"], 0)

    def test_api_compare_snapshot_tronque_renvoie_un_500_json_propre(self):
        with app.app_context():
            db = get_db()
            master_id = db.execute(
                "INSERT INTO masters (pc_name, pc_name_key, workflow_type) "
                "VALUES ('PC-LIMITES', 'pc-limites', 'inventory')"
            ).lastrowid
            valide = db.execute(
                "INSERT INTO snapshots "
                "(master_id, scan_date, scan_date_iso, num_serie, network_json, "
                " software_json, total_software) "
                "VALUES (?, '01/10/2026 10:00', '2026-10-01 10:00:00', '', '[]', ?, 1)",
                (master_id, '[{"n": "Firefox", "v": "129"}]'),
            ).lastrowid
            corrompus = []
            for index, contenu in enumerate((
                '[{"n": "Firefox"',
                '[{"n": 123}]',
                '[{"n": null}]',
                '{"n": "Firefox"}',
            ), start=2):
                corrompus.append(db.execute(
                    "INSERT INTO snapshots "
                    "(master_id, scan_date, scan_date_iso, num_serie, network_json, "
                    " software_json, total_software) "
                    "VALUES (?, ?, ?, '', '[]', ?, 1)",
                    (
                        master_id,
                        f"0{index}/10/2026 10:00",
                        f"2026-10-0{index} 10:00:00",
                        contenu,
                    ),
                ).lastrowid)
            db.commit()

        for tronque in corrompus:
            with self.subTest(snapshot=tronque):
                reponse = self.client.post(
                    "/api/compare", json={"a": valide, "b": tronque}
                )
                self.assertEqual(reponse.status_code, 500, reponse.data)
                self.assertEqual(reponse.get_json(), {"error": "Snapshot illisible"})

    def test_api_flag_conserve_une_note_longue_accentuee(self):
        note = ("Licence réseau — été 2026 " * 250) + "fin"
        with app.app_context():
            db = get_db()
            master_id = db.execute(
                "INSERT INTO masters (pc_name, pc_name_key, workflow_type) "
                "VALUES ('PC-FLAG', 'pc-flag', 'inventory')"
            ).lastrowid
            db.commit()

        reponse = self.client.post(
            "/api/flag",
            json={
                "master_id": master_id,
                "name": "Logiciel été",
                "important": 1,
                "is_licensed": 1,
                "license_type": "reseau",
                "note": note,
            },
        )
        self.assertEqual(reponse.status_code, 200, reponse.data)
        with app.app_context():
            ligne = get_db().execute(
                "SELECT note, is_important FROM software_flags "
                "WHERE master_id = ? AND software_name = 'Logiciel été'",
                (master_id,),
            ).fetchone()
        self.assertIsNotNone(ligne)
        self.assertEqual(ligne["note"], note)
        self.assertEqual(ligne["is_important"], 1)


if __name__ == "__main__":
    unittest.main()
