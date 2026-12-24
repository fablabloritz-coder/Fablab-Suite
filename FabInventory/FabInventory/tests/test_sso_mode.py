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

    def _ouvrir_secours_local(self):
        with self.client.session_transaction() as session_test:
            session_test[sso_mode.CLE_SECOURS_LOCAL] = 10**12

    def test_echec_sso_sans_refus_ne_rouvre_pas_le_formulaire_local(self):
        self._mode()
        reponse = self.client.get("/admin/login?sso_error=forge")
        self.assertEqual(reponse.status_code, 200)
        html = reponse.get_data(as_text=True)
        self.assertIn("La connexion SSO n'a pas abouti", html)
        self.assertIn("Réessayer la connexion", html)
        self.assertNotIn("Utiliser la connexion locale de secours", html)
        self.assertEqual(
            self.client.get("/admin/login?secours=1").status_code, 302
        )

    def test_echec_sso_propose_relance_et_connexion_locale_de_secours(self):
        self._mode()
        self._ouvrir_secours_local()
        reponse = self.client.get(
            "/admin/login?next=/admin/login&sso_error=refus"
        )
        self.assertEqual(reponse.status_code, 200)
        html = reponse.get_data(as_text=True)
        self.assertIn("La connexion SSO n'a pas abouti", html)
        self.assertNotIn("<form", html)
        self.assertIn("/oidc/login", html)
        self.assertNotIn("/oidc/login?next=/admin/login", html)
        self.assertIn("Réessayer la connexion", html)
        self.assertNotIn("Réessayer avec FabDesk", html)
        self.assertIn("secours=1", html)
        self.assertIn("Utiliser la connexion locale de secours", html)

    def test_apres_echec_sso_le_formulaire_local_redevient_accessible(self):
        self._mode()
        # Sans refus SSO préalable, la porte locale reste masquée.
        self.assertEqual(
            self.client.get("/admin/login?secours=1").status_code, 302
        )
        self._ouvrir_secours_local()
        self.assertEqual(self.client.get("/admin/login").status_code, 302)
        reponse = self.client.get("/admin/login?secours=1")
        self.assertEqual(reponse.status_code, 200)
        self.assertIn("<form", reponse.get_data(as_text=True))
        # Le POST local reste possible pendant la fenêtre de secours.
        reponse = self.client.post(
            "/admin/login",
            data={"username": "admin", "password": "mauvais"},
        )
        self.assertEqual(reponse.status_code, 200)
        self.assertIn("<form", reponse.get_data(as_text=True))
        reponse = self.client.post(
            "/admin/login",
            data={"username": "admin", "password": "1234"},
        )
        self.assertEqual(reponse.status_code, 302)
        self.assertNotIn("/oidc/login", reponse.headers.get("Location", ""))

    def test_la_fenetre_de_secours_expire(self):
        self._mode()
        with self.client.session_transaction() as session_test:
            session_test[sso_mode.CLE_SECOURS_LOCAL] = 1
        self.assertEqual(
            self.client.get("/admin/login?secours=1").status_code, 302
        )

    def test_secours_affiche_le_bandeau_et_le_formulaire(self):
        self.assertEqual(self._mode(False), sso_mode.STATE_SECOURS)
        html = self.client.get("/admin/login").get_data(as_text=True)
        self.assertIn("<form", html)
        self.assertIn("fs-sso-secours", html)
        self.assertIn("Mode secours", html)
        self.assertEqual(self.client.get("/").status_code, 302)
        self.assertIn(
            "fs-sso-secours", self.client.get("/admin/login").get_data(as_text=True)
        )

    def test_retour_automatique_quand_le_fournisseur_repond(self):
        self._mode(False)
        self.assertIn(
            "fs-sso-secours", self.client.get("/admin/login").get_data(as_text=True)
        )
        sso_mode.definir_sonde(lambda config: True)
        sso_mode.rafraichir()
        self.assertNotIn(
            "fs-sso-secours", self.client.get("/admin/login").get_data(as_text=True)
        )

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
        self.assertEqual(self.client.get("/api/fabsuite/status").status_code, 401)
        sante = app.test_client()
        login_admin(sante)
        statut = sante.get("/api/fabsuite/status").get_json()
        self.assertEqual(statut["etat"], "sso")
        self.assertTrue(statut["mot_de_passe_admin_par_defaut"])
        self.assertIn("usine", statut["avertissement"])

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
