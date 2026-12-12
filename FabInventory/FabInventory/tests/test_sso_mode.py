"""Mode SSO / local / secours dans FabInventory (P57).

Le parcours OIDC de FabInventory existe depuis P58 : le masquage de
`/admin/login` s'applique ici par le même module partagé que dans les quatre
autres applications. La sonde est simulée ; aucun test ne fait d'appel réseau.
"""

import os
import shutil
import sys
import tempfile
import unittest

_MODULE_TMP = tempfile.mkdtemp(prefix="fabinventory-sso-")
os.environ["DB_PATH"] = os.path.join(_MODULE_TMP, "test.db")
os.environ["UPLOAD_FOLDER"] = os.path.join(_MODULE_TMP, "uploads")
os.environ["SECRET_KEY"] = "tests-sso-mode-cle-longue-0123456789abcdef"

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

from tests.support import login_admin, reset_temp_db  # noqa: E402
from app import app, get_db, init_db  # noqa: E402
from fabsuite_core import sso_mode  # noqa: E402

SSO_ENV = {
    "FABSUITE_OIDC_ENABLED": "1",
    "FABSUITE_OIDC_ISSUER": "https://sso.invalid/realms/fablab",
    "FABSUITE_OIDC_CLIENT_ID": "fabsuite-tests",
    "FABSUITE_OIDC_REDIRECT_URL": "http://localhost/oidc/callback",
}


class SsoModeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config.update(TESTING=True)
        with app.app_context():
            init_db()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(_MODULE_TMP, ignore_errors=True)

    def setUp(self):
        self.client = app.test_client()
        with app.app_context():
            reset_temp_db(init_db)
            get_db().execute(
                "INSERT INTO app_meta (key, value) VALUES ('admin_password_is_default', '1') "
                "ON CONFLICT(key) DO UPDATE SET value = '1'"
            )
            get_db().commit()
        sso_mode.reinitialiser_cache()
        sso_mode.definir_sonde(lambda config: True)

    def tearDown(self):
        sso_mode.definir_sonde(None)
        sso_mode.reinitialiser_cache()
        for cle in SSO_ENV:
            os.environ.pop(cle, None)

    def _mode(self, fournisseur_repond=True):
        os.environ.update(SSO_ENV)
        sso_mode.definir_sonde(lambda config: fournisseur_repond)
        sso_mode.reinitialiser_cache()
        return sso_mode.etat_actuel(attendre=True)

    def test_local_sans_configuration(self):
        self.assertEqual(sso_mode.etat_actuel(attendre=True), sso_mode.STATE_LOCAL)
        html = self.client.get("/admin/login").get_data(as_text=True)
        self.assertIn("<form", html)
        self.assertNotIn("fs-sso-secours", html)

    def test_sso_masque_la_connexion_locale(self):
        # Le parcours `/oidc/login` existe depuis P58 : le masquage est le même
        # que dans les quatre autres applications, sans condition propre ici.
        self.assertEqual(self._mode(), sso_mode.STATE_SSO)
        for methode in ("get", "post"):
            with self.subTest(methode=methode):
                reponse = getattr(self.client, methode)(
                    "/admin/login",
                    data={"username": "admin", "password": "admin"} if methode == "post" else None,
                )
                self.assertEqual(reponse.status_code, 302)
                self.assertTrue(reponse.headers["Location"].startswith("/oidc/login"))
                self.assertNotIn("<form", reponse.get_data(as_text=True))

    def test_echec_sso_affiche_une_page_de_reprise_sans_formulaire(self):
        self._mode()
        reponse = self.client.get("/admin/login?sso_error=refus")
        self.assertEqual(reponse.status_code, 200)
        html = reponse.get_data(as_text=True)
        self.assertIn("La connexion SSO n'a pas abouti", html)
        self.assertNotIn("<form", html)
        self.assertIn("/oidc/login", html)

    def test_secours_affiche_le_bandeau_et_le_formulaire(self):
        self.assertEqual(self._mode(False), sso_mode.STATE_SECOURS)
        html = self.client.get("/admin/login").get_data(as_text=True)
        self.assertIn("<form", html)
        self.assertIn("fs-sso-secours", html)
        self.assertIn("Mode secours", html)
        self.assertIn("fs-sso-secours", self.client.get("/").get_data(as_text=True))

    def test_retour_automatique_quand_le_fournisseur_repond(self):
        self._mode(False)
        self.assertIn("fs-sso-secours", self.client.get("/").get_data(as_text=True))
        sso_mode.definir_sonde(lambda config: True)
        sso_mode.rafraichir()
        self.assertNotIn("fs-sso-secours", self.client.get("/").get_data(as_text=True))

    def test_sonde_en_erreur_ne_produit_jamais_de_500(self):
        os.environ.update(SSO_ENV)

        def sonde_en_panne(config):
            raise RuntimeError("réseau coupé")

        sso_mode.definir_sonde(sonde_en_panne)
        sso_mode.reinitialiser_cache()
        self.assertEqual(sso_mode.etat_actuel(attendre=True), sso_mode.STATE_SECOURS)
        self.assertEqual(self.client.get("/admin/login").status_code, 200)

    def test_le_cache_evite_d_interroger_le_fournisseur_a_chaque_page(self):
        os.environ.update(SSO_ENV)
        appels = []
        sso_mode.definir_sonde(lambda config: appels.append(1) or True)
        sso_mode.reinitialiser_cache()
        sso_mode.etat_actuel(attendre=True)
        sso_mode.etat_actuel()
        sso_mode.etat_actuel()
        self.assertEqual(len(appels), 1)

    def test_statut_et_sante_disent_l_etat_et_le_mot_de_passe_d_usine(self):
        self._mode()
        statut = self.client.get("/api/fabsuite/status").get_json()
        self.assertEqual(statut["etat"], "sso")
        self.assertTrue(statut["mot_de_passe_admin_par_defaut"])
        self.assertIn("usine", statut["avertissement"])

        sante = app.test_client()
        login_admin(sante)
        html = sante.get("/sante").get_data(as_text=True)
        self.assertIn("data-fs-sso-sante", html)
        self.assertIn("usine", html)

    def test_sante_en_secours_annonce_le_mode_secours(self):
        self._mode(False)
        sante = app.test_client()
        login_admin(sante)
        html = sante.get("/sante").get_data(as_text=True)
        self.assertIn("data-fs-sso-sante", html)
        self.assertIn("mode secours", html)


if __name__ == "__main__":
    unittest.main()
