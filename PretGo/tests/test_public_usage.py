"""Non-régression : les prêts PretGo restent utilisables sans connexion.

L'administration ne doit protéger que les réglages. L'accueil, la création d'un
prêt, les retours, l'historique et les réservations restent accessibles ; seul
l'espace /admin demande une connexion.
"""
import os
import shutil
import sys
import tempfile
import unittest

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

os.environ["TESTING"] = "1"

import database  # noqa: E402


class PublicLoanUsageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="pretgo-public-usage-")
        cls._orig_db = database.DATABASE_PATH
        cls._orig_data = database.DATA_DIR
        database.DATA_DIR = cls._tmpdir
        database.DATABASE_PATH = os.path.join(cls._tmpdir, "test.db")
        database.init_db()

        import app as app_module
        app_module.app.config.update(TESTING=True)
        cls.app = app_module.app

    @classmethod
    def tearDownClass(cls):
        database.DATA_DIR = cls._orig_data
        database.DATABASE_PATH = cls._orig_db
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        # Client neuf, sans cookie de session : on vérifie l'accès anonyme.
        self.client = self.app.test_client()

    def test_pages_de_pret_accessibles_sans_connexion(self):
        for path in ("/", "/nouveau-pret", "/retour", "/historique", "/reservations"):
            with self.subTest(path=path):
                reponse = self.client.get(path)
                self.assertEqual(reponse.status_code, 200)

    def test_soumission_d_un_pret_non_bloquee_par_admin(self):
        reponse = self.client.post("/nouveau-pret", data={})
        self.assertEqual(reponse.status_code, 200)
        self.assertNotIn(
            "/admin/login", reponse.headers.get("Location", "")
        )

    def test_reglages_admin_proteges_sans_connexion(self):
        reponse = self.client.get("/admin/reglages")
        self.assertEqual(reponse.status_code, 302)
        self.assertIn("/admin/login", reponse.headers["Location"])

    def test_entete_utilise_le_logo_combo(self):
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn("/static/img/combo_pretgo.png", html)
        self.assertIn('class="pg-logo"', html)
        self.assertNotIn("pg-logo-repli", html)
        self.assertNotIn("pg-marque-nom", html)

    def test_connexion_utilise_le_logo_combo(self):
        html = self.client.get("/admin/login").get_data(as_text=True)
        self.assertIn('src="/static/img/combo_pretgo.png"', html)
        self.assertNotIn("icon-192.png", html)
        self.assertNotIn(">FL<", html)

    def test_back_office_garde_l_icone_seule(self):
        with self.client.session_transaction() as session:
            session["admin_logged_in"] = True
            session["must_change_password"] = False
        html = self.client.get("/admin/reglages").get_data(as_text=True)
        self.assertIn('class="pg-logo-admin"', html)
        self.assertIn("/static/icon-192.png", html)
        self.assertNotIn("combo_pretgo.png", html)


if __name__ == "__main__":
    unittest.main()
