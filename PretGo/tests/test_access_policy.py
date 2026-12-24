"""Politique d'accès admin : branchement complet de PretGo.

Vérifie les défauts du document, la couverture de toutes les routes d'écriture,
le refus sans mot de passe puis l'acceptation avec jeton court, la session
conservée, et l'interdiction de désactiver une action toujours protégée.
"""

import json
import os
import shutil
import sys
import tempfile
import time
import unittest

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

_TMP = tempfile.mkdtemp(prefix="pretgo-access-policy-")
os.environ["FABSUITE_ACCESS_POLICY_FILE"] = os.path.join(_TMP, "access_policy.json")
os.environ["TESTING"] = "1"

import database  # noqa: E402

database.DATA_DIR = _TMP
database.DATABASE_PATH = os.path.join(_TMP, "gestion_prets.db")
database.init_db()

import app as app_module  # noqa: E402
from fabsuite_core import access_policy as politique  # noqa: E402

TEST_PASSWORD = "PretGo-Local-2026!"


class PretGoAccessPolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = app_module.app
        cls.app.config.update(TESTING=True, SECRET_KEY="test-pretgo-acces")
        cls.app.config["FABSUITE_ACCESS_POLICY_FALLBACK"] = os.environ[
            "FABSUITE_ACCESS_POLICY_FILE"
        ]
        store = cls.app.extensions["fabsuite_auth"]
        cls._orig_store = (store.data_dir, store.path)
        store.data_dir = _TMP
        store.path = os.path.join(_TMP, "admin_auth.json")
        ok, message = store.reset_password(TEST_PASSWORD)
        if not ok:
            raise RuntimeError(message)
        with open(store.path, encoding="utf-8") as handle:
            data = json.load(handle)
        data["session_version"] = 0
        data.pop("password_changed_at", None)
        with open(store.path, "w", encoding="utf-8") as handle:
            json.dump(data, handle)

    @classmethod
    def tearDownClass(cls):
        store = cls.app.extensions["fabsuite_auth"]
        store.data_dir, store.path = cls._orig_store

    def setUp(self):
        if os.path.exists(os.environ["FABSUITE_ACCESS_POLICY_FILE"]):
            os.remove(os.environ["FABSUITE_ACCESS_POLICY_FILE"])
        self.client = self.app.test_client()
        with self.client.session_transaction() as session:
            session["admin_logged_in"] = True
            session["must_change_password"] = False

    def _confirmer(self, action_id, password=TEST_PASSWORD):
        return self.client.post(
            "/acces-admin/api/confirmer",
            json={"action_id": action_id, "password": password},
        )

    def test_defauts_pretgo_du_document(self):
        attendus = {
            "pretgo.loan.create": "free",
            "pretgo.loan.return": "free",
            "pretgo.loan.extend": "free",
            "pretgo.loan.edit": "free",
            "pretgo.reservation.edit": "free",
            "pretgo.zebra.print": "free",
            "pretgo.tournee.refresh": "free",
            "pretgo.loan.delete": "checked",
            "pretgo.reservation.delete": "checked",
            "pretgo.people.manage": "checked",
            "pretgo.people.categories": "checked",
            "pretgo.inventory.manage": "checked",
            "pretgo.annuaire.sync": "checked",
            "pretgo.redlist.manage": "checked",
            "pretgo.loan.custom_fields": "checked",
            "pretgo.settings": "checked",
            "pretgo.rentree": "checked",
            "pretgo.backup.restore": "locked",
            "pretgo.reset": "locked",
            "pretgo.demo": "locked",
        }
        obtenus = {
            item["id"]: item["default"]
            for item in politique.catalogue()
            if item["app"] == "pretgo"
        }
        self.assertEqual(obtenus, attendus)

    def test_toutes_les_ecritures_pretgo_sont_branchees(self):
        routes = self.app.config["FABSUITE_ACCESS_ROUTES"]
        exempts = ("fabsuite.", "fabsuite_poste.", "fabsuite_admin.",
                   "fabsuite_acces.", "static")
        # La réinitialisation du mot de passe oublié est un parcours de
        # connexion, hors des actions métier du document.
        auth_exempts = {"password_reset.request_reset", "password_reset.form"}
        for rule in self.app.url_map.iter_rules():
            if rule.endpoint.startswith(exempts) or rule.endpoint in auth_exempts:
                continue
            if not (rule.methods & {"POST", "PUT", "PATCH", "DELETE"}):
                continue
            with self.subTest(endpoint=rule.endpoint):
                self.assertIn(rule.endpoint, routes)
        utilisees = set()
        for endpoint, action_id in routes.items():
            with self.subTest(endpoint=endpoint):
                self.assertIn(endpoint, self.app.view_functions)
                self.assertIsNotNone(politique.action(action_id))
            utilisees.add(action_id)
        attendues = {
            item["id"]
            for item in politique.catalogue()
            if item["app"] == "pretgo"
        }
        self.assertEqual(utilisees, attendues)

    def test_action_cochee_refusee_puis_acceptee_et_session_conservee(self):
        libelle = f"Catégorie accès {os.getpid()}"
        refus = self.client.post(
            "/categories-personnes",
            data={"libelle": libelle},
            headers={"Accept": "application/json"},
        )
        self.assertEqual(refus.status_code, 403, refus.data)
        corps = refus.get_json()
        self.assertEqual(corps["code"], "access_password_required")
        self.assertEqual(corps["action_id"], "pretgo.people.categories")
        self.assertEqual(corps["level"], "checked")

        mauvais = self._confirmer("pretgo.people.categories", "faux")
        self.assertEqual(mauvais.status_code, 403, mauvais.data)
        self.assertEqual(
            mauvais.get_json()["code"], "access_password_invalid"
        )

        with self.client.session_transaction() as avant:
            etat_avant = dict(avant)
        bon = self._confirmer("pretgo.people.categories")
        self.assertEqual(bon.status_code, 200, bon.data)
        token = bon.get_json()["token"]
        with self.client.session_transaction() as apres:
            self.assertTrue(apres.get("admin_logged_in"))
            self.assertEqual(apres.get("must_change_password"), False)
            self.assertGreater(
                apres.get("admin_unlocked_at") or 0,
                etat_avant.get("admin_unlocked_at") or 0,
            )

        rejoue = self.client.post(
            "/categories-personnes",
            data={"libelle": libelle},
            headers={politique.ACTION_TOKEN_HEADER: token},
        )
        self.assertEqual(rejoue.status_code, 302, rejoue.data)
        self.assertEqual(self.client.get("/acces-admin").status_code, 200)
        # PT-5 : les catégories de personnes ne sont plus modifiables dans
        # PretGo (l'Annuaire fait foi) ; l'action d'accès reste protégée.
        conn = database.get_db()
        try:
            ligne = conn.execute(
                "SELECT libelle FROM categories_personnes WHERE libelle = ?",
                (libelle,),
            ).fetchone()
            self.assertIsNone(ligne)
        finally:
            conn.close()

    def test_deverrouillage_admin_couvre_les_actions_puis_expire(self):
        with self.client.session_transaction() as session:
            session["admin_unlocked_at"] = time.time()
        preflight = self.client.get(
            "/acces-admin/api/verifier?action_id=suite.screen_export"
        ).get_json()
        self.assertFalse(preflight["requires_password"])
        libelle = f"Catégorie déverrouillée {time.time_ns()}"
        accepte = self.client.post(
            "/categories-personnes",
            data={"libelle": libelle},
            headers={"Accept": "application/json"},
        )
        self.assertNotEqual(accepte.status_code, 403, accepte.data)

        with self.client.session_transaction() as session:
            session["admin_unlocked_at"] = time.time() - 31 * 60
        refuse = self.client.post(
            "/categories-personnes",
            data={"libelle": f"Catégorie verrouillée {time.time_ns()}"},
            headers={"Accept": "application/json"},
        )
        self.assertEqual(refuse.status_code, 403, refuse.data)
        self.assertTrue(refuse.get_json()["password_required"])

    def test_exports_csv_proteges_par_confirmation_admin(self):
        routes = self.app.config["FABSUITE_ACCESS_EXPORT_ROUTES"]
        for endpoint in (
            "export.export_prets",
            "export.export_prets_en_cours",
            "export.export_alertes",
            "export.export_personnes",
            "export.export_inventaire",
            "export.export_reservations",
            "admin.export_statistiques",
            "admin.api_rappels_export",
        ):
            with self.subTest(endpoint=endpoint):
                self.assertIn(endpoint, self.app.view_functions)
                self.assertEqual(routes.get(endpoint), "suite.screen_export")

        anonyme = self.app.test_client()
        for url in (
            "/export-prets",
            "/export-prets-en-cours",
            "/export-alertes",
            "/export-personnes",
            "/export-inventaire",
            "/export-reservations",
            "/statistiques/export",
            "/api/admin/rappels-export",
        ):
            with self.subTest(url=url):
                refus = self.client.get(url, headers={"Accept": "application/json"})
                self.assertEqual(refus.status_code, 403, refus.data)
                corps = refus.get_json()
                self.assertEqual(corps["action_id"], "suite.screen_export")
                self.assertIn("Exporter les données depuis un écran", corps["action_label"])
                anonyme_refus = anonyme.get(
                    url, headers={"Accept": "application/json"}
                )
                self.assertEqual(anonyme_refus.status_code, 403, anonyme_refus.data)
                self.assertEqual(
                    anonyme_refus.get_json()["code"],
                    "access_password_required",
                )

        mauvais = self._confirmer("suite.screen_export", "faux")
        self.assertEqual(mauvais.status_code, 403, mauvais.data)
        bon = self._confirmer("suite.screen_export")
        self.assertEqual(bon.status_code, 200, bon.data)
        headers = {politique.ACTION_TOKEN_HEADER: bon.get_json()["token"]}

        export = self.client.get("/export-prets", headers=headers)
        self.assertEqual(export.status_code, 200, export.data)
        self.assertIn("text/csv", export.content_type)
        self.assertIn("attachment;", export.headers["Content-Disposition"])
        self.assertIn("Nom;Prénom", export.get_data(as_text=True))

        stats = self.client.get("/statistiques/export", headers=headers)
        self.assertEqual(stats.status_code, 200, stats.data)
        self.assertIn("text/csv", stats.content_type)
        self.assertIn("attachment;", stats.headers["Content-Disposition"])

        self.client.put(
            "/acces-admin/api/policy",
            json={"action_id": "suite.screen_export", "level": "free"},
        )
        libre = self.client.get("/export-prets")
        self.assertEqual(libre.status_code, 200, libre.data)
        self.assertIn("text/csv", libre.content_type)

    def test_verrouille_refuse_desactivation_et_demande_toujours(self):
        refus = self.client.post(
            "/admin/reset-db",
            headers={"Accept": "application/json"},
        )
        self.assertEqual(refus.status_code, 403, refus.data)
        corps = refus.get_json()
        self.assertEqual(corps["action_id"], "pretgo.reset")
        self.assertEqual(corps["level"], "locked")

        for tentative in ("free", "checked"):
            with self.subTest(level=tentative):
                reponse = self.client.put(
                    "/acces-admin/api/policy",
                    json={"action_id": "pretgo.reset", "level": tentative},
                )
                self.assertEqual(reponse.status_code, 400, reponse.data)
                self.assertEqual(
                    reponse.get_json()["code"], "action_locked"
                )

        page = self.client.get("/acces-admin")
        self.assertEqual(page.status_code, 200, page.data[:500])
        html = page.get_data(as_text=True)
        self.assertIn('data-fs-acces-panneau="pretgo"', html)
        self.assertIn('data-fs-acces-action="pretgo.reset"', html)
        self.assertIn("data-verrouille=\"1\"", html)
        self.assertIn("disabled", html)
        self.assertIn("🔒", html)
        self.assertIn("Champs personnalisés des prêts", html)
        self.assertIn("Réinitialiser la base (totale ou partielle)", html)
        self.assertNotIn("fonds d'applis", html.lower())


if __name__ == "__main__":
    unittest.main()
