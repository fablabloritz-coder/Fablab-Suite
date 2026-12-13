"""Droits PretGo : comptoir ouvert pour créer et rendre, admin pour le reste.

La règle validée garde la création d'un prêt et l'enregistrement d'un retour
accessibles sans connexion. Modifier, prolonger ou supprimer un prêt reste une
action d'administration, comme les exports, les statistiques et la tournée.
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


class DroitsComptoirTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="pretgo-droits-")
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

    def _assert_connexion_requise(self, method, path):
        reponse = getattr(self.client, method)(path)
        self.assertEqual(reponse.status_code, 302, path)
        self.assertIn("/admin/login", reponse.headers.get("Location", ""), path)

    def test_creation_et_retour_restent_ouverts(self):
        for path in ("/nouveau-pret", "/retour"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 200)

        reponse = self.client.post("/nouveau-pret", data={})
        self.assertEqual(reponse.status_code, 200)
        self.assertNotIn("/admin/login", reponse.headers.get("Location", ""))

        for path in ("/retour/1", "/retour/masse"):
            with self.subTest(path=path):
                reponse = self.client.post(path, data={})
                self.assertNotIn(
                    "/admin/login", reponse.headers.get("Location", "")
                )

    def test_modifier_prolonger_supprimer_restent_admin(self):
        for method, path in (
            ("get", "/pret/modifier/1"),
            ("post", "/pret/modifier/1"),
            ("post", "/pret/1/prolonger"),
            ("post", "/pret/supprimer/1"),
        ):
            with self.subTest(path=path):
                self._assert_connexion_requise(method, path)

    def test_exports_statistiques_et_tournee_restent_admin(self):
        for path in (
            "/export",
            "/export-prets",
            "/export-prets-en-cours",
            "/export-alertes",
            "/export-personnes",
            "/export-inventaire",
            "/export-reservations",
            "/statistiques",
            "/statistiques/export",
            "/tournee",
            "/tournee/etablissement/export",
        ):
            with self.subTest(path=path):
                self._assert_connexion_requise("get", path)

    def test_un_admin_ouvre_les_exports(self):
        with self.client.session_transaction() as session:
            session["admin_logged_in"] = True
            session["must_change_password"] = False
        self.assertEqual(self.client.get("/export").status_code, 200)


if __name__ == "__main__":
    unittest.main()
