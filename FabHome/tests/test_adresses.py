"""Tests FabHome : le lanceur suit FABSUITE_DOMAINE.

L'URL stockée dans `suite_apps` reste l'adresse interne que FabHome interroge.
Seuls les liens du lanceur prennent le domaine public quand la variable est
renseignée, y compris pour une application pas encore enregistrée.

    cd FabHome && python3 -m unittest discover -s tests -p 'test_adresses.py' -v
"""

import os
import shutil
import sys
import tempfile
import unittest

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

CLES = ("FABHOME_DB", "FABHOME_DATA", "FABSUITE_DOMAINE")
URL_INTERNE = "http://192.168.1.65:5555"
MANIFESTE = {
    "app": "fabtrack",
    "name": "Fabtrack",
    "version": "2.24.1",
    "description": "Machines",
    "icon": "bi-tools",
    "color": "#F59E0B",
    "status": "running",
}


class AdressesLanceurTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="fabhome-adresses-")
        cls._anciens = {cle: os.environ.get(cle) for cle in CLES}
        os.environ["FABHOME_DB"] = os.path.join(cls._tmpdir, "fabhome.db")
        os.environ["FABHOME_DATA"] = cls._tmpdir
        os.environ.pop("FABSUITE_DOMAINE", None)

        import models as fabhome_models
        fabhome_models.DB_PATH = os.environ["FABHOME_DB"]
        fabhome_models.init_db()
        cls.models = fabhome_models

        import app as app_module
        app_module.app.config["TESTING"] = True
        cls.client = app_module.app.test_client()

    @classmethod
    def tearDownClass(cls):
        cls._vider()
        shutil.rmtree(cls._tmpdir, ignore_errors=True)
        for cle, valeur in cls._anciens.items():
            if valeur is None:
                os.environ.pop(cle, None)
            else:
                os.environ[cle] = valeur

    @classmethod
    def _vider(cls):
        for app in cls.models.get_suite_apps():
            cls.models.delete_suite_app(app["id"])

    def setUp(self):
        os.environ.pop("FABSUITE_DOMAINE", None)
        self._vider()
        self.app_id = self.models.create_suite_app(URL_INTERNE, MANIFESTE)

    def tearDown(self):
        self._vider()
        os.environ.pop("FABSUITE_DOMAINE", None)

    def _app(self):
        return next(
            app for app in self.models.get_suite_apps()
            if app["id"] == self.app_id
        )

    def test_domaine_vide_garde_le_lien_stocke(self):
        self.assertEqual(self._app()["browser_url"], URL_INTERNE)

    def test_domaine_renseigne_donne_le_lien_public(self):
        os.environ["FABSUITE_DOMAINE"] = "mawheart.fr"
        app = self._app()
        self.assertEqual(app["browser_url"], "https://fabtrack.mawheart.fr")
        # L'adresse interne ne bouge pas : FabHome continue de la joindre.
        self.assertEqual(app["url"], URL_INTERNE)

    def test_lanceur_suit_le_domaine_sans_application_enregistree(self):
        os.environ["FABSUITE_DOMAINE"] = "mawheart.fr"
        self._vider()
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn("https://pretgo.mawheart.fr", html)
        self.assertIn("https://fabtrack.mawheart.fr", html)
        self.assertNotIn("http://localhost:5000", html)

    def test_fabhome_affiche_son_adresse_fabhome(self):
        os.environ["FABSUITE_DOMAINE"] = "mawheart.fr"
        identifiant = self.models.create_suite_app(
            URL_INTERNE, {**MANIFESTE, "app": "fabhome", "name": "FabHome"}
        )
        app = next(
            app for app in self.models.get_suite_apps()
            if app["id"] == identifiant
        )
        self.assertEqual(app["browser_url"], "https://fabhome.mawheart.fr")

    def test_lanceur_sans_domaine_garde_le_repli_local(self):
        self._vider()
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn("http://localhost:5000", html)


if __name__ == "__main__":
    unittest.main()
