"""Tests du lot confidentialité des lectures (suite 9)."""
import json
import os
import re
import sys
import tempfile
import unittest

from werkzeug.security import generate_password_hash

_MODULE_TMP = tempfile.mkdtemp(prefix="fabinventory-read-privacy-")
os.environ["DB_PATH"] = os.path.join(_MODULE_TMP, "test.db")
os.environ["UPLOAD_FOLDER"] = os.path.join(_MODULE_TMP, "uploads")
os.environ["SECRET_KEY"] = "read-privacy-secret-key-0123456789abcdef"
os.environ["ADMIN_PASSWORD"] = "read-privacy-admin-password"
os.environ["TRUSTED_PROXIES"] = ""

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

from tests.support import login_admin, reset_temp_db  # noqa: E402
from tests.access_support import enable_auto_access  # noqa: E402
from app import app, get_db, init_db  # noqa: E402

enable_auto_access(app)

SECRET_NOTE = "CLE-LICENCE-SECRETE"
SECRET_ROADMAP_NOTE = "NOTE-ROADMAP-PRIVEE"
SECRET_PACK_NOTE = "NOTE-PACK-PRIVEE"
SECRET_MASTER_NOTE = "NOTE-MASTER-CONFIDENTIELLE"
SECRET_PROF_URL = "https://example.test/install?token=SECRET-PROF"
SECRET_PROF_COMMENT = "COMMENTAIRE-PROF-PRIVE"
SECRET_SERIAL = "SERIE-CONFIDENTIELLE"
SECRET_SERIAL_OLD = "SERIE-ANCIENNE-CONFIDENTIELLE"
SECRET_IP = "10.42.0.7"
SECRET_IP_OLD = "10.42.0.8"
SECRET_MAC = "AA:BB:CC:DD:EE:01"
SECRET_MAC_OLD = "AA:BB:CC:DD:EE:02"
PROF_TOKEN = "prof-privacy-token"
PROF_SOFTWARE = "ProfApp"


class ReadPrivacyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config.update(TESTING=True)

    def setUp(self):
        with app.app_context():
            reset_temp_db(init_db, seed_password="read-privacy-admin-password")
            db = get_db()
            master_id = db.execute(
                "INSERT INTO masters (pc_name, pc_name_key, notes, workflow_type) "
                "VALUES ('PC-PRIV', 'pc-priv', ?, 'inventory')",
                (SECRET_MASTER_NOTE,),
            ).lastrowid
            software = [
                {
                    "n": "Firefox",
                    "v": "129",
                    "e": "Mozilla",
                    "d": "28/11/2026",
                    "s": 1,
                    "src": "Registre",
                }
            ]
            network = [
                {
                    "name": "Ethernet",
                    "mac": SECRET_MAC,
                    "ip": SECRET_IP,
                    "dhcp": "Oui",
                    "gateway": "10.42.0.1",
                    "dns": "10.42.0.2",
                }
            ]
            old_software = [
                {
                    "n": "Firefox",
                    "v": "128",
                    "e": "Mozilla",
                    "d": "01/10/2026",
                    "s": 1,
                    "src": "Registre",
                },
                {
                    "n": "7-Zip",
                    "v": "24.08",
                    "e": "Igor Pavlov",
                    "d": "01/10/2026",
                    "s": 1,
                    "src": "Registre",
                },
            ]
            old_network = [
                {
                    "name": "Ethernet",
                    "mac": SECRET_MAC_OLD,
                    "ip": SECRET_IP_OLD,
                    "dhcp": "Oui",
                    "gateway": "10.42.0.1",
                    "dns": "10.42.0.2",
                }
            ]
            older_snapshot_id = db.execute(
                "INSERT INTO snapshots "
                "(master_id, scan_date, scan_date_iso, num_serie, network_json, "
                " software_json, total_software) "
                "VALUES (?, '01/10/2026 10:00', '2026-10-01 10:00:00', ?, ?, ?, 2)",
                (
                    master_id,
                    SECRET_SERIAL_OLD,
                    json.dumps(old_network),
                    json.dumps(old_software),
                ),
            ).lastrowid
            snapshot_id = db.execute(
                "INSERT INTO snapshots "
                "(master_id, scan_date, scan_date_iso, num_serie, network_json, "
                " software_json, total_software) "
                "VALUES (?, '28/11/2026 10:00', '2026-11-28 10:00:00', ?, ?, ?, 1)",
                (
                    master_id,
                    SECRET_SERIAL,
                    json.dumps(network),
                    json.dumps(software),
                ),
            ).lastrowid
            db.execute(
                "INSERT INTO software_index "
                "(master_id, snapshot_id, software_name, software_version, "
                " software_editor, software_source, software_category) "
                "VALUES (?, ?, 'Firefox', '129', 'Mozilla', 'Registre', 'main')",
                (master_id, snapshot_id),
            )
            db.execute(
                "INSERT INTO software_flags "
                "(master_id, software_name, is_important, is_licensed, "
                " license_type, note) VALUES (?, 'Firefox', 1, 1, 'reseau', ?)",
                (master_id, SECRET_NOTE),
            )
            prep_id = db.execute(
                "INSERT INTO masters (pc_name, pc_name_key, workflow_type) "
                "VALUES ('PC-PRIV-PREP', 'pc-priv-prep', 'preparation')"
            ).lastrowid
            db.execute(
                "INSERT INTO roadmap_items "
                "(master_id, software_name, install_url, note_text, note, "
                " is_licensed, license_type, is_done, source) "
                "VALUES (?, 'RoadmapPriv', 'https://example.test/roadmap', ?, ?, "
                "        1, 'numero_serie_contrat', 0, 'custom')",
                (prep_id, SECRET_ROADMAP_NOTE, SECRET_ROADMAP_NOTE),
            )
            db.execute(
                "INSERT INTO roadmap_minimal_pack "
                "(software_name, install_url, note_text, note, is_licensed, "
                " license_type) "
                "VALUES ('PackPriv', 'https://example.test/pack', ?, ?, 1, "
                "        'mot_de_passe')",
                (SECRET_PACK_NOTE, SECRET_PACK_NOTE),
            )
            prof_id = db.execute(
                "INSERT INTO prof_tokens (email, nom, token, actif) "
                "VALUES ('prof@example.test', 'Prof Test', ?, 1)",
                (PROF_TOKEN,),
            ).lastrowid
            logiciel_id = db.execute(
                "INSERT INTO logiciels (nom, actif) VALUES (?, 1)",
                (PROF_SOFTWARE,),
            ).lastrowid
            version_id = db.execute(
                "INSERT INTO logiciel_versions "
                "(logiciel_id, numero_version, type_licence, gratuit_education, "
                " url_download, commentaires) "
                "VALUES (?, '9.9', 'Gratuit', 1, ?, ?)",
                (logiciel_id, SECRET_PROF_URL, SECRET_PROF_COMMENT),
            ).lastrowid
            demande_id = db.execute(
                "INSERT INTO demandes "
                "(prof_token_id, logiciel_id, version_id, statut, precisions) "
                "VALUES (?, ?, ?, 'Demandé', 'Demande historique')",
                (prof_id, logiciel_id, version_id),
            ).lastrowid
            db.commit()
            self.master_id = master_id
            self.snapshot_id = snapshot_id
            self.older_snapshot_id = older_snapshot_id
            self.prep_id = prep_id
            self.logiciel_id = logiciel_id
            self.demande_id = demande_id

        self.anonymous = app.test_client()
        self.admin = app.test_client()
        login_admin(self.admin)

    def _export_paths(self):
        return {
            "/rapports/export/licences.csv",
            "/rapports/export/importants.csv",
            "/rapports/export/importants/pdf",
            f"/master/{self.master_id}/export",
            f"/master/{self.master_id}/export/importants.csv",
            f"/master/{self.master_id}/export/importants/checklist.csv",
            f"/master/{self.master_id}/export/importants/pdf",
            f"/master/{self.master_id}/historique.csv",
            f"/master/{self.master_id}/historique.pdf",
        }

    def _protected_paths(self):
        return (
            "/sante",
            "/reseau",
            "/rapports",
            "/rapports/export/licences.csv",
            "/rapports/export/importants.csv",
            "/rapports/export/importants/checklist",
            "/rapports/export/importants/pdf",
            f"/master/{self.master_id}/export",
            f"/master/{self.master_id}/export/importants.csv",
            f"/master/{self.master_id}/export/importants/checklist",
            f"/master/{self.master_id}/export/importants/checklist.csv",
            f"/master/{self.master_id}/export/importants/pdf",
            f"/master/{self.master_id}/historique",
            f"/master/{self.master_id}/historique.csv",
            f"/master/{self.master_id}/historique.pdf",
            f"/snapshot/{self.snapshot_id}",
        )

    def test_anonyme_est_redirige_sur_les_lectures_sensibles(self):
        for path in self._protected_paths():
            with self.subTest(path=path):
                response = self.anonymous.get(
                    path,
                    headers={
                        "Accept": "application/json",
                        "X-FabSuite-Access-Token": "",
                    },
                )
                self.assertEqual(response.status_code, 302, path)
                self.assertTrue(
                    response.headers["Location"].endswith("/admin/login"), path
                )

    def test_anonyme_recoit_401_sur_les_api(self):
        for path in (
            "/api/software",
            "/api/category-stats",
            "/api/fabsuite/health",
            "/api/fabsuite/status",
        ):
            with self.subTest(path=path):
                response = self.anonymous.get(path)
                self.assertEqual(response.status_code, 401, path)
                self.assertEqual(
                    response.get_json()["error"],
                    "Authentification admin requise",
                )

    def test_admin_accede_aux_lectures_sensibles(self):
        for client, label in ((self.admin, "admin"),):
            for path in self._protected_paths():
                with self.subTest(client=label, path=path):
                    self.assertEqual(client.get(path).status_code, 200, path)

    def test_note_de_licence_masquee_sur_master_public(self):
        public = self.anonymous.get(f"/master/{self.master_id}")
        self.assertEqual(public.status_code, 302)
        self.assertTrue(public.headers["Location"].endswith("/admin/login"))
        public_html = public.get_data(as_text=True)
        self.assertNotIn("Firefox", public_html)
        self.assertNotIn(SECRET_NOTE, public_html)

        staff_html = self.admin.get(f"/master/{self.master_id}").get_data(as_text=True)
        self.assertIn("Firefox", staff_html)
        self.assertIn(SECRET_NOTE, staff_html)

    def test_notes_generales_masquees_sur_master_public(self):
        public = self.anonymous.get(f"/master/{self.master_id}")
        self.assertEqual(public.status_code, 302)
        public_html = public.get_data(as_text=True)
        self.assertNotIn("PC-PRIV", public_html)
        self.assertNotIn(SECRET_MASTER_NOTE, public_html)

        for client, label in ((self.admin, "admin"),):
            with self.subTest(client=label):
                self.assertIn(
                    SECRET_MASTER_NOTE,
                    client.get(f"/master/{self.master_id}").get_data(as_text=True),
                )

    def test_pages_preparation_reservees_au_staff(self):
        paths = (
            f"/master/{self.prep_id}/roadmap",
            f"/master/{self.prep_id}/roadmap/print",
            "/roadmap/minimal-pack",
            "/master/new",
        )
        for path in paths:
            with self.subTest(path=path):
                response = self.anonymous.get(path)
                self.assertEqual(response.status_code, 302, path)
                self.assertTrue(
                    response.headers["Location"].endswith("/admin/login")
                )
                self.assertNotIn(SECRET_ROADMAP_NOTE, response.get_data(as_text=True))
                self.assertNotIn(SECRET_PACK_NOTE, response.get_data(as_text=True))

        admin_roadmap = self.admin.get(
            f"/master/{self.prep_id}/roadmap"
        ).get_data(as_text=True)
        self.assertIn(SECRET_ROADMAP_NOTE, admin_roadmap)

        admin_pack = self.admin.get("/roadmap/minimal-pack").get_data(as_text=True)
        self.assertIn(SECRET_PACK_NOTE, admin_pack)

        for client, label in ((self.admin, "admin"),):
            for path in paths:
                with self.subTest(client=label, path=path):
                    self.assertEqual(client.get(path).status_code, 200, path)

    def test_license_type_masque_sur_master_public(self):
        public = self.anonymous.get(f"/master/{self.master_id}")
        self.assertEqual(public.status_code, 302)
        self.assertNotIn(SECRET_NOTE, public.get_data(as_text=True))
        staff_html = self.admin.get(
            f"/master/{self.master_id}"
        ).get_data(as_text=True)

        def flags_from(html):
            match = re.search(r"const FLAGS = (\{.*?\});", html, re.S)
            self.assertIsNotNone(match)
            return json.loads(match.group(1))

        staff_flags = flags_from(staff_html)
        self.assertEqual(staff_flags["Firefox"]["license_type"], "reseau")
        self.assertEqual(staff_flags["Firefox"]["note"], SECRET_NOTE)

    def test_evolution_masque_reseau_et_serie_aux_anonymes(self):
        public = self.anonymous.get(
            f"/master/{self.master_id}/evolution"
        )
        self.assertEqual(public.status_code, 302)
        self.assertTrue(public.headers["Location"].endswith("/admin/login"))
        public_html = public.get_data(as_text=True)
        self.assertNotIn("Firefox", public_html)
        self.assertNotIn("7-Zip", public_html)
        self.assertNotIn("Numero serie", public_html)
        self.assertNotIn("Avant (IP / MAC)", public_html)
        for secret in (
            SECRET_SERIAL,
            SECRET_SERIAL_OLD,
            SECRET_IP,
            SECRET_IP_OLD,
            SECRET_MAC,
            SECRET_MAC_OLD,
        ):
            self.assertNotIn(secret, public_html)

        staff_html = self.admin.get(
            f"/master/{self.master_id}/evolution"
        ).get_data(as_text=True)
        self.assertIn("Avant (IP / MAC)", staff_html)
        for secret in (
            SECRET_SERIAL,
            SECRET_SERIAL_OLD,
            SECRET_IP,
            SECRET_IP_OLD,
            SECRET_MAC,
            SECRET_MAC_OLD,
        ):
            self.assertIn(secret, staff_html)

    def test_api_compare_ne_divulgue_pas_reseau_ni_serie(self):
        anonyme = self.anonymous.post(
            "/api/compare",
            json={"a": self.older_snapshot_id, "b": self.snapshot_id},
        )
        self.assertEqual(anonyme.status_code, 401)
        self.assertEqual(
            anonyme.get_json()["error"], "Authentification admin requise"
        )

        response = self.admin.post(
            "/api/compare",
            json={"a": self.older_snapshot_id, "b": self.snapshot_id},
        )
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        body = json.dumps(payload)
        self.assertIn("Firefox", body)
        self.assertIn("7-Zip", body)
        self.assertNotIn("network", payload)
        self.assertNotIn("system", payload)
        for secret in (
            SECRET_SERIAL,
            SECRET_SERIAL_OLD,
            SECRET_IP,
            SECRET_IP_OLD,
            SECRET_MAC,
            SECRET_MAC_OLD,
        ):
            self.assertNotIn(secret, body)

    def test_portail_prof_supprime_et_historique_conserve(self):
        for client, label in ((self.anonymous, "anonyme"), (self.admin, "admin")):
            for method, path in (
                ("get", f"/prof/{PROF_TOKEN}"),
                ("get", f"/prof/{PROF_TOKEN}/guide/{self.logiciel_id}"),
                ("post", f"/api/prof/{PROF_TOKEN}/demandes"),
            ):
                with self.subTest(client=label, path=path):
                    response = getattr(client, method)(path, json={})
                    self.assertEqual(response.status_code, 404, path)

        with app.app_context():
            db = get_db()
            prof = db.execute(
                "SELECT nom, token, actif FROM prof_tokens WHERE token = ?",
                (PROF_TOKEN,),
            ).fetchone()
            self.assertIsNotNone(prof)
            self.assertEqual(prof["nom"], "Prof Test")
            version = db.execute(
                "SELECT url_download, commentaires FROM logiciel_versions WHERE logiciel_id = ?",
                (self.logiciel_id,),
            ).fetchone()
            self.assertEqual(version["url_download"], SECRET_PROF_URL)
            self.assertEqual(version["commentaires"], SECRET_PROF_COMMENT)
            self.assertIsNotNone(
                db.execute(
                    "SELECT id FROM demandes WHERE id = ?", (self.demande_id,)
                ).fetchone()
            )

        demandes = self.admin.get("/admin/demandes").get_data(as_text=True)
        self.assertIn("Prof Test", demandes)
        self.assertIn("Demande historique", demandes)
        self.assertIn("lecture seule", demandes)
        self.assertIn("Annuaire de FabHome", demandes)
        self.assertNotIn("href=\"/admin/profs\"", demandes)

        export = self.admin.get(
            "/admin/export-pdf", query_string={"statut": "Demandé"}
        ).get_data(as_text=True)
        self.assertIn("Prof Test", export)
        self.assertIn("Annuaire de FabHome", export)
        self.assertNotIn(SECRET_PROF_URL, export)
        self.assertNotIn(SECRET_PROF_COMMENT, export)


if __name__ == "__main__":
    unittest.main()
