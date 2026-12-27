"""Politique d'accès admin : branchement complet de FabInventory.

FabInventory garde son compte admin en base : la confirmation ponctuelle passe
par le hook `_confirmer_mot_de_passe_admin_acces` qui vérifie le mot de passe
du compte local sans toucher à la session.
"""

import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

_MODULE_TMP = tempfile.mkdtemp(prefix="fabinventory-access-policy-")
os.environ["DB_PATH"] = os.path.join(_MODULE_TMP, "test.db")
os.environ["UPLOAD_FOLDER"] = os.path.join(_MODULE_TMP, "uploads")
os.environ["SECRET_KEY"] = "tests"
os.environ["FABSUITE_ACCESS_POLICY_FILE"] = os.path.join(
    _MODULE_TMP, "access_policy.json"
)

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

from tests.support import login_admin, reset_temp_db  # noqa: E402
from app import app, get_db, init_db  # noqa: E402
from fabsuite_core import access_policy as politique  # noqa: E402
from werkzeug.security import generate_password_hash  # noqa: E402

TEST_PASSWORD = "FabInventory-Local-2026!"


class FabInventoryAccessPolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config.update(TESTING=True)
        app.config["FABSUITE_ACCESS_POLICY_FALLBACK"] = os.environ[
            "FABSUITE_ACCESS_POLICY_FILE"
        ]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(_MODULE_TMP, ignore_errors=True)

    def setUp(self):
        if os.path.exists(os.environ["FABSUITE_ACCESS_POLICY_FILE"]):
            os.remove(os.environ["FABSUITE_ACCESS_POLICY_FILE"])
        with app.app_context():
            reset_temp_db(init_db)
            db = get_db()
            db.execute(
                "INSERT INTO admin_users (username, password_hash, role, is_active) "
                "VALUES ('admin', ?, 'admin', 1)",
                (generate_password_hash(TEST_PASSWORD),),
            )
            db.commit()
        self.client = app.test_client()
        login_admin(self.client)

    def _confirmer(self, action_id, password=TEST_PASSWORD):
        return self.client.post(
            "/acces-admin/api/confirmer",
            json={"action_id": action_id, "password": password},
        )

    def _creer_master(self, nom="MASTER-ACCES"):
        with app.app_context():
            db = get_db()
            master_id = db.execute(
                "INSERT INTO masters (pc_name, pc_name_key, workflow_type) "
                "VALUES (?, ?, 'inventory')",
                (nom, nom.lower()),
            ).lastrowid
            db.commit()
            return master_id

    def test_defauts_fabinventory_du_document(self):
        attendus = {
            "fabinventory.master.create_edit": "free",
            "fabinventory.master.software": "free",
            "fabinventory.preparation": "free",
            "fabinventory.roadmap.edit": "free",
            "fabinventory.snapshot": "free",
            "fabinventory.master.delete": "checked",
            "fabinventory.master.software.remove": "checked",
            "fabinventory.preparation.delete": "checked",
            "fabinventory.request.review": "checked",
            "fabinventory.admin.catalog": "locked",
            "fabinventory.admin.space": "locked",
            "fabinventory.admin.trash": "locked",
            "fabinventory.admin.backup": "locked",
        }
        obtenus = {
            item["id"]: item["default"]
            for item in politique.catalogue()
            if item["app"] == "fabinventory"
        }
        self.assertEqual(obtenus, attendus)

    def test_toutes_les_ecritures_fabinventory_sont_branchees(self):
        routes = app.config["FABSUITE_ACCESS_ROUTES"]
        exempts = ("fabsuite.", "fabsuite_poste.", "fabsuite_admin.",
                   "fabsuite_acces.", "static")
        # Connexion, déverrouillage, changement de mot de passe et comparaison
        # publique de scan : parcours d'authentification et lecture, hors des
        # actions métier du document.
        auth_exempts = {
            "admin_login",
            "admin_unlock",
            "admin_password",
            "admin_password_retry",
            "api_compare",
        }
        for rule in app.url_map.iter_rules():
            if rule.endpoint.startswith(exempts) or rule.endpoint in auth_exempts:
                continue
            if not (rule.methods & {"POST", "PUT", "PATCH", "DELETE"}):
                continue
            with self.subTest(endpoint=rule.endpoint):
                self.assertIn(rule.endpoint, routes)
        utilisees = set()
        for endpoint, mapped in routes.items():
            with self.subTest(endpoint=endpoint):
                self.assertIn(endpoint, app.view_functions)
                if callable(mapped):
                    # Le formulaire de mot de passe de /admin/settings reste un
                    # geste d'authentification ; les autres POST sont couverts
                    # par l'espace admin verrouillé.
                    self.assertEqual(endpoint, "admin_settings")
                    action_id = "fabinventory.admin.space"
                else:
                    action_id = mapped
                self.assertIsNotNone(politique.action(action_id))
                utilisees.add(action_id)
        # Les actions historiques sans route ont ete retirees du catalogue
        # partage : chaque action restante est branchee sur une route.
        self.assertNotIn("fabinventory.request", {
            item["id"] for item in politique.catalogue()})
        self.assertNotIn("fabinventory.admin.teacher_links", {
            item["id"] for item in politique.catalogue()})
        attendues = {
            item["id"]
            for item in politique.catalogue()
            if item["app"] == "fabinventory"
        }
        self.assertEqual(utilisees, attendues)

    def test_action_cochee_refusee_puis_acceptee_et_session_conservee(self):
        master_id = self._creer_master()
        url = f"/master/{master_id}/delete"

        refus = self.client.post(
            url, headers={"Accept": "application/json"}
        )
        self.assertEqual(refus.status_code, 403, refus.data)
        corps = refus.get_json()
        self.assertEqual(corps["code"], "access_password_required")
        self.assertEqual(corps["action_id"], "fabinventory.master.delete")
        self.assertEqual(corps["level"], "checked")

        # Le hook FabInventory vérifie le mot de passe du compte admin en base.
        mauvais = self._confirmer("fabinventory.master.delete", "faux")
        self.assertEqual(mauvais.status_code, 403, mauvais.data)
        self.assertEqual(
            mauvais.get_json()["code"], "access_password_invalid"
        )
        with self.client.session_transaction() as avant:
            etat_avant = dict(avant)
        bon = self._confirmer("fabinventory.master.delete")
        self.assertEqual(bon.status_code, 200, bon.data)
        token = bon.get_json()["token"]
        with self.client.session_transaction() as apres:
            self.assertTrue(apres.get("admin_logged_in"))
            self.assertEqual(apres.get("admin_role"), "admin")
            self.assertEqual(
                apres.get("auth_epoch"), etat_avant.get("auth_epoch")
            )

        rejoue = self.client.post(
            url,
            headers={
                politique.ACTION_TOKEN_HEADER: token,
                "Accept": "application/json",
            },
        )
        self.assertEqual(rejoue.status_code, 302, rejoue.data)
        with app.app_context():
            supprime = get_db().execute(
                "SELECT id FROM masters WHERE id = ?", (master_id,)
            ).fetchone()
            self.assertIsNone(supprime)
        self.assertEqual(self.client.get("/acces-admin").status_code, 200)

    def test_exports_csv_pdf_proteges_par_confirmation_admin(self):
        routes = app.config["FABSUITE_ACCESS_EXPORT_ROUTES"]
        for endpoint in (
            "admin_audit_export",
            "parc_reports_licences_csv",
            "parc_reports_importants_csv",
            "parc_reports_importants_pdf",
            "master_export",
            "master_export_importants",
            "master_export_importants_checklist_csv",
            "master_export_importants_pdf",
            "master_history_csv",
            "master_history_pdf",
            "search_multi_master",
        ):
            with self.subTest(endpoint=endpoint):
                self.assertIn(endpoint, app.view_functions)
                self.assertIn(endpoint, routes)

        master_id = self._creer_master()
        urls_csv = (
            "/admin/journal/export.csv",
            "/rapports/export/licences.csv",
            "/rapports/export/importants.csv",
            f"/master/{master_id}/export",
            f"/master/{master_id}/export/importants.csv",
            f"/master/{master_id}/export/importants/checklist.csv",
            f"/master/{master_id}/historique.csv",
            "/search?q=office&scope=all&export=csv",
        )
        urls_pdf = (
            "/rapports/export/importants/pdf",
            f"/master/{master_id}/export/importants/pdf",
            f"/master/{master_id}/historique.pdf",
        )
        anonyme = app.test_client()
        for url in urls_csv + urls_pdf:
            with self.subTest(url=url):
                refus = self.client.get(url, headers={"Accept": "application/json"})
                self.assertEqual(refus.status_code, 403, refus.data)
                corps = refus.get_json()
                self.assertEqual(corps["action_id"], "suite.screen_export")
                self.assertIn("Exporter les données depuis un écran", corps["action_label"])
                anonyme_refus = anonyme.get(
                    url, headers={"Accept": "application/json"}
                )
                self.assertEqual(anonyme_refus.status_code, 302, anonyme_refus.data)
                self.assertTrue(
                    anonyme_refus.headers["Location"].endswith("/admin/login")
                )

        # La page de recherche normale n'est pas un export.
        self.assertEqual(self.client.get("/search?q=office").status_code, 200)

        mauvais = self._confirmer("suite.screen_export", "faux")
        self.assertEqual(mauvais.status_code, 403, mauvais.data)
        bon = self._confirmer("suite.screen_export")
        self.assertEqual(bon.status_code, 200, bon.data)
        headers = {politique.ACTION_TOKEN_HEADER: bon.get_json()["token"]}

        csv_export = self.client.get(
            "/rapports/export/licences.csv", headers=headers
        )
        self.assertEqual(csv_export.status_code, 200, csv_export.data)
        self.assertIn("text/csv", csv_export.content_type)
        self.assertIn("attachment;", csv_export.headers["Content-Disposition"])
        self.assertIn("master_id;master;logiciel", csv_export.get_data(as_text=True))

        pdf_export = self.client.get(
            f"/master/{master_id}/historique.pdf", headers=headers
        )
        self.assertEqual(pdf_export.status_code, 200, pdf_export.data[:200])
        self.assertIn("application/pdf", pdf_export.content_type)
        self.assertTrue(pdf_export.data.startswith(b"%PDF-"))

        search_csv = self.client.get(
            "/search?q=office&scope=all&export=csv", headers=headers
        )
        self.assertEqual(search_csv.status_code, 200, search_csv.data)
        self.assertIn("text/csv", search_csv.content_type)

        self.client.put(
            "/acces-admin/api/policy",
            json={"action_id": "suite.screen_export", "level": "free"},
        )
        libre = self.client.get("/rapports/export/licences.csv")
        self.assertEqual(libre.status_code, 200, libre.data)
        self.assertIn("text/csv", libre.content_type)

    def test_confirmation_accepte_un_compte_admin_secondaire(self):
        from werkzeug.security import generate_password_hash

        with app.app_context():
            db = get_db()
            user_id = db.execute(
                "INSERT INTO admin_users (username, password_hash, role) "
                "VALUES (?, ?, ?)",
                ("second", generate_password_hash("Second-123456"), "admin"),
            ).lastrowid
            db.commit()
        with self.client.session_transaction() as session:
            session["admin_user_id"] = user_id
            session["admin_username"] = "second"
            session["admin_role"] = "admin"

        # Le compte de la session est vérifié, pas seulement le compte `admin`.
        ancien = self._confirmer("fabinventory.master.delete", "1234")
        self.assertEqual(ancien.status_code, 403, ancien.data)
        self.assertEqual(
            ancien.get_json()["code"], "access_password_invalid"
        )
        bon = self._confirmer(
            "fabinventory.master.delete", "Second-123456"
        )
        self.assertEqual(bon.status_code, 200, bon.data)
        self.assertTrue(bon.get_json().get("token"))

    def test_confirmation_checklist_importants_acceptee_et_pdf_telecharge(self):
        master_id = self._creer_master("MASTER-CHECKLIST")
        page = self.client.get(
            f"/master/{master_id}/export/importants/checklist"
        )
        self.assertEqual(page.status_code, 200, page.data[:200])
        html = page.get_data(as_text=True)
        self.assertIn("acces.js", html)
        pdf_url = f"/master/{master_id}/export/importants/pdf"
        refuse = self.client.get(pdf_url, headers={"Accept": "application/json"})
        self.assertEqual(refuse.status_code, 403, refuse.data)
        bon = self._confirmer("suite.screen_export", TEST_PASSWORD)
        self.assertEqual(bon.status_code, 200, bon.data)
        with self.client.session_transaction() as session:
            self.assertGreater(session.get("admin_unlocked_at") or 0, 0)
        # Le déverrouillage admin suffit : pas de nouvelle demande à la
        # navigation ni au téléchargement suivant.
        pdf = self.client.get(pdf_url)
        self.assertEqual(pdf.status_code, 200, pdf.data[:200])
        self.assertIn("application/pdf", pdf.content_type)
        self.assertTrue(pdf.data.startswith(b"%PDF-"))

    def test_confirmation_en_session_oidc_acceptee(self):
        with self.client.session_transaction() as session:
            session["admin_username"] = "Alice Fablab"
            session.pop("admin_user_id", None)
            session["oidc_sub"] = "utilisateur-1"
            session["oidc_email"] = "alice@example.org"
        # Compte Keycloak rattaché au profil administrateur (ou admin partagé) :
        # la résolution des droits FabHome le confirme administrateur.
        with mock.patch.dict(
            app.extensions["fabsuite_droits"],
            {"resolver": lambda sub, username, *_: {
                "droits": [], "admin_partage": True,
                "source": "admin_partage",
            }},
        ):
            bon = self._confirmer("suite.screen_export", TEST_PASSWORD)
        self.assertEqual(bon.status_code, 200, bon.data)
        self.assertTrue(bon.get_json().get("token"))
        with self.client.session_transaction() as session:
            self.assertGreater(session.get("admin_unlocked_at") or 0, 0)

    def test_deverrouillage_admin_couvre_actions_exports_et_preflight_puis_expire(self):
        master_id = self._creer_master("MASTER-DEVERROUILLE")
        with self.client.session_transaction() as session:
            session["admin_unlocked_at"] = time.time()
        preflight_action = self.client.get(
            "/acces-admin/api/verifier?action_id=suite.screen_export"
        ).get_json()
        self.assertFalse(preflight_action["requires_password"])
        preflight_route = self.client.get(
            "/acces-admin/api/verifier",
            query_string={
                "path": f"/master/{master_id}/delete",
                "method": "POST",
            },
        ).get_json()
        self.assertFalse(preflight_route["requires_password"])
        pdf = self.client.get(
            f"/master/{master_id}/export/importants/pdf"
        )
        self.assertEqual(pdf.status_code, 200, pdf.data[:200])
        supprime = self.client.post(f"/master/{master_id}/delete")
        self.assertEqual(supprime.status_code, 302, supprime.data[:200])

        autre = self._creer_master("MASTER-EXPIRE")
        with self.client.session_transaction() as session:
            session["admin_unlocked_at"] = time.time() - 31 * 60
        refuse = self.client.get(
            f"/master/{autre}/export/importants/pdf",
            headers={"Accept": "application/json"},
        )
        self.assertEqual(refuse.status_code, 403, refuse.data)
        self.assertTrue(refuse.get_json()["password_required"])
        # Le délai est bien lu dans FABSUITE_ADMIN_UNLOCK_MINUTES.
        with mock.patch.dict(os.environ, {"FABSUITE_ADMIN_UNLOCK_MINUTES": "1"}):
            with self.client.session_transaction() as session:
                session["admin_unlocked_at"] = time.time() - 2 * 60
            court = self.client.get(
                f"/master/{autre}/export/importants/pdf",
                headers={"Accept": "application/json"},
            )
            self.assertEqual(court.status_code, 403, court.data)

    def test_verrouille_refuse_desactivation_et_demande_toujours(self):
        refus = self.client.post(
            "/admin/logiciels/add",
            data={"nom": "Logiciel accès"},
            headers={"Accept": "application/json"},
        )
        self.assertEqual(refus.status_code, 403, refus.data)
        corps = refus.get_json()
        self.assertEqual(corps["action_id"], "fabinventory.admin.catalog")
        self.assertEqual(corps["level"], "locked")

        for tentative in ("free", "checked"):
            with self.subTest(level=tentative):
                reponse = self.client.put(
                    "/acces-admin/api/policy",
                    json={
                        "action_id": "fabinventory.admin.catalog",
                        "level": tentative,
                    },
                )
                self.assertEqual(reponse.status_code, 400, reponse.data)
                self.assertEqual(reponse.get_json()["code"], "action_locked")

        # Le formulaire de mot de passe de /admin/settings n'est pas bloqué par
        # la politique : il relève de l'authentification.
        changement = self.client.post(
            "/admin/settings",
            data={
                "old_password": "mauvais",
                "new_password": "Nouveau-123456",
                "confirm_password": "Nouveau-123456",
            },
        )
        self.assertEqual(changement.status_code, 200, changement.data[:200])
        self.assertIn(
            "Mot de passe actuel incorrect",
            changement.get_data(as_text=True),
        )
        # Tout autre POST de /admin/settings reste verrouillé.
        autre = self.client.post(
            "/admin/settings",
            data={"site_name": "Test"},
            headers={"Accept": "application/json"},
        )
        self.assertEqual(autre.status_code, 403, autre.data)
        self.assertEqual(
            autre.get_json()["action_id"], "fabinventory.admin.space"
        )

        page = self.client.get("/acces-admin")
        self.assertEqual(page.status_code, 200, page.data[:500])
        html = page.get_data(as_text=True)
        self.assertIn('data-fs-acces-panneau="fabinventory"', html)
        self.assertIn('data-fs-acces-action="fabinventory.admin.catalog"', html)
        self.assertIn('data-verrouille="1"', html)
        self.assertIn("disabled", html)
        self.assertIn("🔒", html)
        self.assertIn("Catalogue des logiciels", html)
        self.assertIn("Ajouter ou modifier un élément de feuille de route", html)
        self.assertNotIn("fonds d'applis", html.lower())


if __name__ == "__main__":
    unittest.main()
