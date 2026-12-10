"""Non-régression : le dashboard TV FabBoard reste public.

L'administration ne doit protéger que la configuration (slides, médias,
paramètres). L'affichage et le rendu des widgets restent accessibles sans
connexion, y compris pour un écran dédié.
"""
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

import models  # noqa: E402


class PublicDashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="fabboard-public-usage-")
        cls._orig_db_path = getattr(models, "DB_PATH", None)
        models.DB_PATH = os.path.join(cls._tmpdir, "fabboard.db")
        models.init_db()
        models.migrate_db()

        # Neutraliser le worker de synchronisation (threads) avant l'import
        # de l'application, comme les autres tests FabBoard.
        with mock.patch("sync_worker.start_sync_worker", return_value=None), \
             mock.patch("sync_worker.stop_sync_worker", return_value=None):
            import app as app_module
            app_module.app.config["TESTING"] = True
            app_module._db_initialized = True
            cls.app = app_module.app

    @classmethod
    def tearDownClass(cls):
        if cls._orig_db_path is not None:
            models.DB_PATH = cls._orig_db_path
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        self.client = self.app.test_client()

    def test_dashboard_et_ecran_dedie_publics(self):
        for path in ("/", "/ecran/2"):
            with self.subTest(path=path):
                reponse = self.client.get(path)
                self.assertEqual(reponse.status_code, 200)

    def test_rendu_des_widgets_public(self):
        reponse = self.client.post(
            "/api/widgets/compteurs/render", json={"config": {}}
        )
        self.assertEqual(reponse.status_code, 200, reponse.data)
        self.assertTrue(reponse.get_json()["success"])

    def test_parametres_proteges_sans_connexion(self):
        reponse = self.client.get("/parametres")
        self.assertEqual(reponse.status_code, 302)
        self.assertIn("/admin/login", reponse.headers["Location"])

    def test_ecriture_de_configuration_refusee_sans_connexion(self):
        reponse = self.client.post("/api/slides", json={})
        self.assertEqual(reponse.status_code, 401)

    def test_connexion_utilise_le_logo_combo(self):
        html = self.client.get("/admin/login").get_data(as_text=True)
        self.assertIn('src="/static/img/combo_fabboard.png"', html)
        self.assertNotIn("logo-fabboard.png", html)
        self.assertNotIn(">FL<", html)

    def test_entete_utilise_le_logo_combo(self):
        client = self.app.test_client()
        with client.session_transaction() as session:
            session["admin_logged_in"] = True
            session["admin_username"] = "admin"
            session["admin_role"] = "admin"
            session["session_version"] = self.app.extensions[
                "fabsuite_auth"
            ].session_version()
        html = client.get("/parametres").get_data(as_text=True)
        self.assertIn("/static/img/combo_fabboard.png", html)
        self.assertIn('class="fb-logo"', html)
        self.assertNotIn("navbar-logo", html)
        self.assertNotIn("fb-logo-repli", html)

    def test_tv_sans_en_tete_ni_pied(self):
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn("dashboard-tv", html)
        self.assertNotIn("<nav", html)
        self.assertNotIn("fb-pied", html)
        self.assertNotIn("fb-entete", html)


if __name__ == "__main__":
    unittest.main()
