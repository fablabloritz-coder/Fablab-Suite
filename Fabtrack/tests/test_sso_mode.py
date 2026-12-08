"""Mode SSO / local / secours dans Fabtrack (P57).

Trois états, une seule règle : personne ne reste bloqué. Sans configuration,
rien ne change ; avec configuration et fournisseur joignable, la page de
connexion locale redirige vers ``/oidc/login`` ; fournisseur muet, on revient
au formulaire local avec le bandeau « mode secours ». La sonde est simulée :
aucun test ne fait d'appel réseau ni n'attend le cache.
"""
import os
import shutil
import tempfile
import unittest

import app as app_module
import models
from fabsuite_core import sso_mode

SSO_ENV = {
    "FABSUITE_OIDC_ENABLED": "1",
    "FABSUITE_OIDC_ISSUER": "https://sso.invalid/realms/fablab",
    "FABSUITE_OIDC_CLIENT_ID": "fabsuite-tests",
    "FABSUITE_OIDC_REDIRECT_URL": "http://localhost/oidc/callback",
}


class SsoModeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._orig_data_dir = models.DATA_DIR
        cls._orig_db_path = models.DB_PATH
        cls._tmpdir = tempfile.mkdtemp(prefix="fabtrack-sso-")
        models.DATA_DIR = cls._tmpdir
        models.DB_PATH = os.path.join(cls._tmpdir, "fabtrack_sso.db")
        models.init_db()
        models.apply_starter_pack("empty")
        app_module.app.config.update(TESTING=True)
        app_module._db_initialized = True
        cls.app = app_module.app

    @classmethod
    def tearDownClass(cls):
        models.DATA_DIR = cls._orig_data_dir
        models.DB_PATH = cls._orig_db_path
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        sso_mode.reinitialiser_cache()
        sso_mode.definir_sonde(lambda config: True)
        self.client = self.app.test_client()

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

    def test_sso_ne_change_aucune_autre_page(self):
        self._mode()
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertNotIn("fs-sso-secours", self.client.get("/").get_data(as_text=True))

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
        self.assertEqual(self.client.get("/admin/login").status_code, 302)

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

    def test_sante_dit_le_mot_de_passe_d_usine_en_mode_sso(self):
        self._mode()
        sante = self.client.get("/api/fabsuite/health").get_json()
        self.assertEqual(sante["etat"], "sso")
        self.assertTrue(sante["mot_de_passe_admin_par_defaut"])
        self.assertIn("usine", sante["avertissement"])


if __name__ == "__main__":
    unittest.main()
