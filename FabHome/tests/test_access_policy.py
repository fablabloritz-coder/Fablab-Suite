"""Politique d'accès admin : branchement complet de FabHome."""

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

_TMP = tempfile.mkdtemp(prefix="fabhome-access-policy-")
os.environ["FABHOME_DATA"] = _TMP
os.environ["FABHOME_DB"] = os.path.join(_TMP, "fabhome.db")
os.environ["FABSUITE_ACCESS_POLICY_FILE"] = os.path.join(_TMP, "access_policy.json")

import models as fabhome_models  # noqa: E402

fabhome_models.DB_PATH = os.environ["FABHOME_DB"]
fabhome_models.init_db()

import app as app_module  # noqa: E402
from fabsuite_core import access_policy as politique  # noqa: E402


class FabHomeAccessPolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = app_module.app
        cls.app.config.update(TESTING=True, SECRET_KEY="test-fabhome-acces")
        cls.app.config["FABSUITE_ACCESS_POLICY_FALLBACK"] = os.environ[
            "FABSUITE_ACCESS_POLICY_FILE"
        ]
        ok, message = cls.app.extensions["fabsuite_auth"].reset_password(
            "FabHome-Local-2026!"
        )
        if not ok:
            raise RuntimeError(message)
        path = cls.app.extensions["fabsuite_auth"].path
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        data["session_version"] = 0
        data.pop("password_changed_at", None)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(data, handle)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(_TMP, ignore_errors=True)

    def setUp(self):
        if os.path.exists(os.environ["FABSUITE_ACCESS_POLICY_FILE"]):
            os.remove(os.environ["FABSUITE_ACCESS_POLICY_FILE"])
        self.client = self.app.test_client()
        with self.client.session_transaction() as session:
            session["admin_logged_in"] = True
            session["admin_username"] = "admin"
            session["admin_role"] = "admin"

    def _confirmer(self, action_id, password="FabHome-Local-2026!"):
        return self.client.post(
            "/acces-admin/api/confirmer",
            json={"action_id": action_id, "password": password},
        )

    def test_defauts_fabhome_du_document_sans_fonds(self):
        attendus = {
            "fabhome.dashboard.use": "free",
            "fabhome.profile.display": "free",
            "fabhome.theme": "free",
            "fabhome.shortcuts.manage": "checked",
            "fabhome.dashboard.manage": "checked",
            "fabhome.suite_apps.manage": "checked",
            "fabhome.services.manage": "checked",
            "fabhome.profiles.manage": "checked",
            "fabhome.config.import_icon": "checked",
            "fabhome.secure_access": "locked",
        }
        obtenus = {
            item["id"]: item["default"]
            for item in politique.catalogue()
            if item["app"] == "fabhome"
        }
        self.assertEqual(obtenus, attendus)
        for item in politique.catalogue():
            self.assertNotIn("fonds", item["id"].lower())
            self.assertNotIn("fonds", item["label"].lower())

    def test_toutes_les_ecritures_fabhome_sont_branchees(self):
        routes = self.app.config["FABSUITE_ACCESS_ROUTES"]
        exempts = ("fabsuite.", "fabsuite_poste.", "fabsuite_admin.",
                   "fabsuite_acces.", "static")
        # Rafraîchissement des statuts du launchpad : relit les manifestes.
        lecture_exempte = {"api_suite.api_suite_refresh_all"}
        for rule in self.app.url_map.iter_rules():
            if rule.endpoint.startswith(exempts) or rule.endpoint in lecture_exempte:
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
            if item["app"] == "fabhome"
        }
        # Ouvrir le tableau de bord est une lecture, déjà couverte par le GET.
        self.assertEqual(utilisees, attendues - {"fabhome.dashboard.use"})

    def test_action_cochee_refusee_puis_acceptee_et_session_conservee(self):
        nom = "Profil accès test"
        refus = self.client.post("/api/profiles", json={"name": nom})
        self.assertEqual(refus.status_code, 403, refus.data)
        corps = refus.get_json()
        self.assertEqual(corps["code"], "access_password_required")
        self.assertEqual(corps["action_id"], "fabhome.profiles.manage")
        self.assertEqual(corps["level"], "checked")

        mauvais = self._confirmer("fabhome.profiles.manage", "faux")
        self.assertEqual(mauvais.status_code, 403, mauvais.data)
        self.assertEqual(
            mauvais.get_json()["code"], "access_password_invalid"
        )
        with self.client.session_transaction() as avant:
            etat_avant = dict(avant)
        bon = self._confirmer("fabhome.profiles.manage")
        self.assertEqual(bon.status_code, 200, bon.data)
        token = bon.get_json()["token"]
        with self.client.session_transaction() as apres:
            self.assertTrue(apres.get("admin_logged_in"))
            self.assertGreater(
                apres.get("admin_unlocked_at") or 0,
                etat_avant.get("admin_unlocked_at") or 0,
            )
        accepte = self.client.post(
            "/api/profiles",
            json={"name": nom},
            headers={politique.ACTION_TOKEN_HEADER: token},
        )
        self.assertEqual(accepte.status_code, 201, accepte.data)
        self.assertEqual(self.client.get("/acces-admin").status_code, 200)

    def test_deverrouillage_admin_couvre_les_actions_puis_expire(self):
        with self.client.session_transaction() as session:
            session["admin_unlocked_at"] = time.time()
        preflight = self.client.get(
            "/acces-admin/api/verifier",
            query_string={"path": "/api/profiles", "method": "POST"},
        ).get_json()
        self.assertFalse(preflight["requires_password"])
        accepte = self.client.post(
            "/api/profiles", json={"name": "Profil déverrouillé"}
        )
        self.assertEqual(accepte.status_code, 201, accepte.data)

        with self.client.session_transaction() as session:
            session["admin_unlocked_at"] = time.time() - 31 * 60
        refuse = self.client.post(
            "/api/profiles", json={"name": "Profil verrouillé"}
        )
        self.assertEqual(refuse.status_code, 403, refuse.data)
        self.assertTrue(refuse.get_json()["password_required"])

    def test_actions_libres_ne_demandent_rien(self):
        changement = self.client.post(
            "/api/profiles/switch", json={"profile_id": 1}
        )
        self.assertEqual(changement.status_code, 200, changement.data)
        self.assertEqual(self.client.get("/acces-admin").status_code, 200)

    def test_preflight_des_formulaires(self):
        libre = self.client.get(
            "/acces-admin/api/verifier",
            query_string={"path": "/api/profiles/switch", "method": "POST"},
        )
        self.assertEqual(libre.status_code, 200)
        self.assertFalse(libre.get_json()["requires_password"])

        coche = self.client.get(
            "/acces-admin/api/verifier",
            query_string={"path": "/api/profiles", "method": "POST"},
        )
        corps = coche.get_json()
        self.assertTrue(corps["requires_password"])
        self.assertEqual(corps["action_id"], "fabhome.profiles.manage")
        self.assertEqual(corps["level"], "checked")
        self.assertEqual(corps["action_label"], "Créer ou supprimer une ambiance")
        self.assertEqual(corps["confirm_url"], "/acces-admin/api/confirmer")

        verrouille = self.client.get(
            "/acces-admin/api/verifier",
            query_string={"path": "/acces-securise", "method": "POST"},
        )
        corps = verrouille.get_json()
        self.assertTrue(corps["requires_password"])
        self.assertEqual(corps["action_id"], "fabhome.secure_access")
        self.assertEqual(corps["level"], "locked")

        exempte = self.client.get(
            "/acces-admin/api/verifier",
            query_string={"path": "/api/suite/apps/refresh", "method": "POST"},
        )
        self.assertFalse(exempte.get_json()["requires_password"])

    def test_verrouille_refuse_desactivation_et_demande_toujours(self):
        refus = self.client.post(
            "/acces-securise",
            data={},
            headers={"Accept": "application/json"},
        )
        self.assertEqual(refus.status_code, 403, refus.data)
        corps = refus.get_json()
        self.assertEqual(corps["action_id"], "fabhome.secure_access")
        self.assertEqual(corps["level"], "locked")

        for tentative in ("free", "checked"):
            with self.subTest(level=tentative):
                reponse = self.client.put(
                    "/acces-admin/api/policy",
                    json={"action_id": "fabhome.secure_access",
                          "level": tentative},
                )
                self.assertEqual(reponse.status_code, 400, reponse.data)
                self.assertEqual(reponse.get_json()["code"], "action_locked")

        page = self.client.get("/acces-admin")
        self.assertEqual(page.status_code, 200, page.data[:500])
        html = page.get_data(as_text=True)
        self.assertIn('data-fs-acces-panneau="fabhome"', html)
        self.assertIn('data-fs-acces-action="fabhome.secure_access"', html)
        self.assertIn('data-verrouille="1"', html)
        self.assertIn("disabled", html)
        self.assertIn("🔒", html)
        self.assertIn("Accès sécurisé (HTTPS, certificat)", html)
        self.assertIn("Gérer les applis de la Suite affichées", html)
        self.assertNotIn("fonds d'applis", html.lower())


if __name__ == "__main__":
    unittest.main()
