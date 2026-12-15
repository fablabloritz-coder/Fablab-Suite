"""Sélecteur de profil dans PretGo (pièce 3, P55).

Même composant que Fabtrack, inclus par `base.html` : toutes les pages qui en
héritent l'affichent, et aucune ne se met à demander une connexion.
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


class ProfileSelectorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="pretgo-profil-")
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
        self.client = self.app.test_client()

    def _connecte(self):
        client = self.app.test_client()
        with client.session_transaction() as session:
            session["admin_logged_in"] = True
            session["admin_username"] = "admin"
            session["admin_role"] = "admin"
        return client

    def test_non_connecte_discret_sans_sso(self):
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn("data-fs-profil", html)
        self.assertIn("Se connecter", html)
        self.assertIn("fs-profil-silhouette", html)
        self.assertNotIn("Quitter le poste", html)
        self.assertNotIn("Se connecter avec FabDesk", html)

    def test_les_pages_publiques_ne_demandent_pas_de_connexion(self):
        for chemin in ("/", "/nouveau-pret", "/historique", "/reservations"):
            with self.subTest(chemin=chemin):
                reponse = self.client.get(chemin)
                self.assertEqual(reponse.status_code, 200)
                self.assertIn("data-fs-profil", reponse.get_data(as_text=True))

    def test_connecte_affiche_le_nom_et_les_actions(self):
        html = self._connecte().get("/").get_data(as_text=True)
        self.assertIn("Compte local", html)
        self.assertIn("Quitter le poste", html)
        self.assertIn("data-fs-quitter-poste", html)
        self.assertIn("Changer de profil", html)
        # Compte local sans nom affiché : repli documenté « admin » → « A ».
        self.assertIn(">A<", html)

    def test_css_et_js_servis(self):
        css = self.client.get("/fabsuite/profil/profil.css")
        js = self.client.get("/fabsuite/profil/profil.js")
        self.assertEqual(css.status_code, 200)
        self.assertEqual(js.status_code, 200)
        self.assertIn(b".fs-profil", css.data)
        self.assertIn(b"data-fs-profil", js.data)
        css.close()
        js.close()


if __name__ == "__main__":
    unittest.main()
