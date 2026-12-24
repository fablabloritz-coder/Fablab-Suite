"""Politique d'accès admin : branchement complet de FabBoard."""

import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

_TMP = tempfile.mkdtemp(prefix="fabboard-access-policy-")
os.environ["FABSUITE_ACCESS_POLICY_FILE"] = os.path.join(_TMP, "access_policy.json")

import models  # noqa: E402

_ORIG_DB = models.DB_PATH
models.DB_PATH = os.path.join(_TMP, "fabboard.db")
models.init_db()
models.migrate_db()

with mock.patch("sync_worker.start_sync_worker", return_value=None), \
     mock.patch("sync_worker.stop_sync_worker", return_value=None):
    import app as app_module  # noqa: E402

from fabsuite_core import access_policy as politique  # noqa: E402

TEST_PASSWORD = "FabBoard-Local-2026!"


class FabBoardAccessPolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = app_module.app
        cls.app.config.update(TESTING=True, SECRET_KEY="test-fabboard-acces")
        cls.app.config["FABSUITE_ACCESS_POLICY_FALLBACK"] = os.environ[
            "FABSUITE_ACCESS_POLICY_FILE"
        ]
        app_module._db_initialized = True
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
        models.DB_PATH = _ORIG_DB
        shutil.rmtree(_TMP, ignore_errors=True)

    def setUp(self):
        if os.path.exists(os.environ["FABSUITE_ACCESS_POLICY_FILE"]):
            os.remove(os.environ["FABSUITE_ACCESS_POLICY_FILE"])
        self.client = self.app.test_client()
        with self.client.session_transaction() as session:
            session["admin_logged_in"] = True
            session["admin_username"] = "admin"
            session["admin_role"] = "admin"

    def _confirmer(self, action_id, password=TEST_PASSWORD):
        return self.client.post(
            "/acces-admin/api/confirmer",
            json={"action_id": action_id, "password": password},
        )

    def test_defauts_fabboard_du_document(self):
        attendus = {
            "fabboard.slide.manage": "checked",
            "fabboard.media.manage": "checked",
            "fabboard.source.manage": "checked",
            "fabboard.settings": "checked",
            "fabboard.slides.delete_all": "locked",
            "fabboard.demo": "locked",
        }
        obtenus = {
            item["id"]: item["default"]
            for item in politique.catalogue()
            if item["app"] == "fabboard"
        }
        self.assertEqual(obtenus, attendus)

    def test_toutes_les_ecritures_fabboard_sont_branchees(self):
        routes = self.app.config["FABSUITE_ACCESS_ROUTES"]
        exempts = ("fabsuite.", "fabsuite_poste.", "fabsuite_admin.",
                   "fabsuite_acces.", "static")
        # Rendu d'un widget par le dashboard TV : lecture seule, reste public.
        lecture_exempte = {"api_slides.render_widget"}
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
            if item["app"] == "fabboard"
        }
        self.assertEqual(utilisees, attendues)

    def test_action_cochee_refusee_puis_acceptee_et_session_conservee(self):
        conn = models.get_db()
        try:
            layout_id = conn.execute(
                "SELECT id FROM layouts ORDER BY id LIMIT 1"
            ).fetchone()["id"]
        finally:
            conn.close()

        payload = {"nom": "Diapo accès", "layout_id": layout_id}
        refus = self.client.post("/api/slides", json=payload)
        self.assertEqual(refus.status_code, 403, refus.data)
        corps = refus.get_json()
        self.assertEqual(corps["code"], "access_password_required")
        self.assertEqual(corps["action_id"], "fabboard.slide.manage")
        self.assertEqual(corps["level"], "checked")

        mauvais = self._confirmer("fabboard.slide.manage", "faux")
        self.assertEqual(mauvais.status_code, 403, mauvais.data)
        self.assertEqual(
            mauvais.get_json()["code"], "access_password_invalid"
        )
        with self.client.session_transaction() as avant:
            etat_avant = dict(avant)
        bon = self._confirmer("fabboard.slide.manage")
        self.assertEqual(bon.status_code, 200, bon.data)
        token = bon.get_json()["token"]
        with self.client.session_transaction() as apres:
            self.assertTrue(apres.get("admin_logged_in"))
            self.assertGreater(
                apres.get("admin_unlocked_at") or 0,
                etat_avant.get("admin_unlocked_at") or 0,
            )
        accepte = self.client.post(
            "/api/slides",
            json=payload,
            headers={politique.ACTION_TOKEN_HEADER: token},
        )
        self.assertEqual(accepte.status_code, 201, accepte.data)
        self.assertEqual(self.client.get("/acces-admin").status_code, 200)

    def test_deverrouillage_admin_couvre_les_actions_puis_expire(self):
        conn = models.get_db()
        try:
            layout_id = conn.execute(
                "SELECT id FROM layouts ORDER BY id LIMIT 1"
            ).fetchone()["id"]
        finally:
            conn.close()
        with self.client.session_transaction() as session:
            session["admin_unlocked_at"] = time.time()
        preflight = self.client.get(
            "/acces-admin/api/verifier",
            query_string={"path": "/api/slides", "method": "POST"},
        ).get_json()
        self.assertFalse(preflight["requires_password"])
        accepte = self.client.post(
            "/api/slides",
            json={"nom": "Diapo déverrouillée", "layout_id": layout_id},
        )
        self.assertEqual(accepte.status_code, 201, accepte.data)

        with self.client.session_transaction() as session:
            session["admin_unlocked_at"] = time.time() - 31 * 60
        refuse = self.client.post(
            "/api/slides",
            json={"nom": "Diapo verrouillée", "layout_id": layout_id},
        )
        self.assertEqual(refuse.status_code, 403, refuse.data)
        self.assertTrue(refuse.get_json()["password_required"])

    def test_admin_deverrouille_enchaine_les_modifications_de_slides(self):
        """Déverrouillé, l'admin enchaîne ajout, édition, ordre et suppression.

        Une seule confirmation ouvre la fenêtre : les modifications suivantes
        passent sans jeton ni nouvelle demande. Après expiration, la demande
        revient ; une confirmation rouvre la fenêtre pour la suite.
        """
        conn = models.get_db()
        try:
            layout_id = conn.execute(
                "SELECT id FROM layouts ORDER BY id LIMIT 1"
            ).fetchone()["id"]
        finally:
            conn.close()
        with self.client.session_transaction() as session:
            session["admin_unlocked_at"] = time.time()

        creation = self.client.post(
            "/api/slides",
            json={"nom": "Diapo chaînée", "layout_id": layout_id},
        )
        self.assertEqual(creation.status_code, 201, creation.data)
        slide_id = creation.get_json()["data"]["id"]
        modification = self.client.put(
            f"/api/slides/{slide_id}", json={"nom": "Diapo chaînée 2"}
        )
        self.assertEqual(modification.status_code, 200, modification.data)
        reorder = self.client.patch(
            "/api/slides/reorder", json={"order": [slide_id]}
        )
        self.assertEqual(reorder.status_code, 200, reorder.data)
        widget = self.client.put(
            f"/api/slides/{slide_id}",
            json={"nom": "Diapo chaînée 3", "widgets": []},
        )
        self.assertEqual(widget.status_code, 200, widget.data)
        suppression = self.client.delete(f"/api/slides/{slide_id}")
        self.assertEqual(suppression.status_code, 200, suppression.data)

        # Expiration : la demande revient sur la modification suivante.
        with self.client.session_transaction() as session:
            session["admin_unlocked_at"] = time.time() - 31 * 60
        refus = self.client.put(
            f"/api/slides/{slide_id}", json={"nom": "Diapo verrouillée"}
        )
        self.assertEqual(refus.status_code, 403, refus.data)
        self.assertEqual(
            refus.get_json()["code"], "access_password_required"
        )

        # Une seule confirmation rouvre la fenêtre pour les modifications
        # suivantes, sans jeton ni nouvelle demande.
        bon = self._confirmer("fabboard.slide.manage")
        self.assertEqual(bon.status_code, 200, bon.data)
        creation2 = self.client.post(
            "/api/slides",
            json={"nom": "Diapo rouverte", "layout_id": layout_id},
        )
        self.assertEqual(creation2.status_code, 201, creation2.data)
        second_id = creation2.get_json()["data"]["id"]
        modification2 = self.client.put(
            f"/api/slides/{second_id}", json={"nom": "Diapo rouverte 2"}
        )
        self.assertEqual(modification2.status_code, 200, modification2.data)
        self.client.delete(f"/api/slides/{second_id}")

    def test_verrouille_refuse_desactivation_et_demande_toujours(self):
        refus = self.client.delete("/api/slides/all")
        self.assertEqual(refus.status_code, 403, refus.data)
        corps = refus.get_json()
        self.assertEqual(corps["action_id"], "fabboard.slides.delete_all")
        self.assertEqual(corps["level"], "locked")

        for tentative in ("free", "checked"):
            with self.subTest(level=tentative):
                reponse = self.client.put(
                    "/acces-admin/api/policy",
                    json={
                        "action_id": "fabboard.slides.delete_all",
                        "level": tentative,
                    },
                )
                self.assertEqual(reponse.status_code, 400, reponse.data)
                self.assertEqual(reponse.get_json()["code"], "action_locked")

        page = self.client.get("/acces-admin")
        self.assertEqual(page.status_code, 200, page.data[:500])
        html = page.get_data(as_text=True)
        self.assertIn('data-fs-acces-panneau="fabboard"', html)
        self.assertIn('data-fs-acces-action="fabboard.slides.delete_all"', html)
        self.assertIn('data-verrouille="1"', html)
        self.assertIn("disabled", html)
        self.assertIn("🔒", html)
        self.assertIn("Supprimer toutes les diapos", html)
        self.assertNotIn("fonds d'applis", html.lower())


if __name__ == "__main__":
    unittest.main()
