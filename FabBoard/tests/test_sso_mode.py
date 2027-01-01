"""Mode SSO / local / secours dans FabBoard (P57).

Voir ``Fabtrack/tests/test_sso_mode.py`` : même module partagé, mêmes garanties.
La sonde est simulée ; aucun test ne fait d'appel réseau.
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
from fabsuite_core import sso_mode  # noqa: E402

SSO_ENV = {
    "FABSUITE_OIDC_ENABLED": "1",
    "FABSUITE_OIDC_ISSUER": "https://sso.invalid/realms/fablab",
    "FABSUITE_OIDC_CLIENT_ID": "fabsuite-tests",
    "FABSUITE_OIDC_REDIRECT_URL": "http://localhost/oidc/callback",
}

LOCAL_PASSWORD = "FabBoard-Local-2026!"


class SsoModeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="fabboard-sso-")
        cls._orig_db_path = getattr(models, "DB_PATH", None)
        models.DB_PATH = os.path.join(cls._tmpdir, "fabboard.db")
        models.init_db()
        models.migrate_db()

        with mock.patch("sync_worker.start_sync_worker", return_value=None), \
             mock.patch("sync_worker.stop_sync_worker", return_value=None):
            import app as app_module

            app_module.app.config["TESTING"] = True
            app_module._db_initialized = True
            cls.app = app_module.app
            store = cls.app.extensions["fabsuite_auth"]
            cls._orig_store = (store.data_dir, store.path)
            store.data_dir = cls._tmpdir
            store.path = os.path.join(cls._tmpdir, "admin_auth.json")
            ok, message = store.reset_password(LOCAL_PASSWORD)
            if not ok:
                raise RuntimeError(message)

    @classmethod
    def tearDownClass(cls):
        store = cls.app.extensions["fabsuite_auth"]
        store.data_dir, store.path = cls._orig_store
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
        self.assertIn("Keycloak non configuré", html)
        self.assertIn("mode secours local", html)
        self.assertIn('data-fs-keycloak-missing="1"', html)
        self.assertNotIn("Se connecter avec FabDesk", html)
        self.assertNotIn("fs-sso-secours", html)
        # Le compte de secours réglé par le lanceur ouvre l'application.
        login = self.client.post(
            "/admin/login",
            data={"username": "admin", "password": LOCAL_PASSWORD},
        )
        self.assertEqual(login.status_code, 302)

    def test_sso_n_affiche_que_keycloak_et_masque_le_formulaire_local(self):
        self.assertEqual(self._mode(), sso_mode.STATE_SSO)
        reponse = self.client.get("/admin/login")
        self.assertEqual(reponse.status_code, 200)
        html = reponse.get_data(as_text=True)
        self.assertIn("Se connecter avec FabDesk (Keycloak)", html)
        self.assertIn('href="/oidc/login', html)
        self.assertIn("Keycloak indisponible ?", html)
        self.assertIn("secours=1", html)
        self.assertNotIn("<form", html)
        self.assertNotIn('name="password"', html)
        self.assertNotIn("1234", html)
        # Un ancien formulaire POST local ne contourne pas Keycloak.
        post = self.client.post(
            "/admin/login",
            data={"username": "admin", "password": LOCAL_PASSWORD},
        )
        self.assertEqual(post.status_code, 302)
        self.assertTrue(post.headers["Location"].startswith("/oidc/login"))
        self.assertNotIn("<form", post.get_data(as_text=True))

    def test_lien_discret_ouvre_le_secours_local(self):
        self._mode()
        reponse = self.client.get("/admin/login?secours=1")
        self.assertEqual(reponse.status_code, 200)
        html = reponse.get_data(as_text=True)
        self.assertIn("<form", html)
        self.assertIn("Connexion locale de secours", html)
        login = self.client.post(
            "/admin/login",
            data={
                "username": "admin",
                "password": LOCAL_PASSWORD,
                "secours": "1",
            },
        )
        self.assertEqual(login.status_code, 302)
        self.assertNotIn("/oidc/login", login.headers.get("Location", ""))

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
        self.assertEqual(self.client.get("/admin/login?secours=1").status_code, 200)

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
        self._ouvrir_secours_local()
        # Sans paramètre secours, la page ne propose que Keycloak.
        page = self.client.get("/admin/login")
        self.assertEqual(page.status_code, 200)
        self.assertNotIn("<form", page.get_data(as_text=True))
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
            data={"username": "admin", "password": LOCAL_PASSWORD},
        )
        self.assertEqual(reponse.status_code, 302)
        self.assertNotIn("/oidc/login", reponse.headers.get("Location", ""))

    def test_la_fenetre_de_secours_expire(self):
        self._mode()
        with self.client.session_transaction() as session_test:
            session_test[sso_mode.CLE_SECOURS_LOCAL] = 1
        # Fenêtre expirée : un POST local sans le lien discret repart vers Keycloak.
        reponse = self.client.post(
            "/admin/login",
            data={"username": "admin", "password": LOCAL_PASSWORD},
        )
        self.assertEqual(reponse.status_code, 302)
        self.assertTrue(reponse.headers["Location"].startswith("/oidc/login"))

    def test_lien_profond_parametres_conserve_next_jusqu_a_keycloak(self):
        """GET /parametres?x=1 : la destination arrive jusqu'au bouton FabDesk."""
        from urllib.parse import parse_qs, urlparse

        self._mode()
        reponse = self.client.get("/parametres?onglet=widgets")
        self.assertEqual(reponse.status_code, 302)
        location = reponse.headers["Location"]
        self.assertIn("/admin/login", location)
        cible = parse_qs(urlparse(location).query).get("next", [""])[0]
        self.assertEqual(cible, "/parametres?onglet=widgets")
        html = self.client.get(location).get_data(as_text=True)
        self.assertIn("/oidc/login?next=", html)
        self.assertIn("onglet%3Dwidgets", html)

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
        self.assertIn("Keycloak ne répond pas", html)
        self.assertIn('data-fs-secours-badge="1"', html)
        self.assertIn("fs-sso-secours", self.client.get("/").get_data(as_text=True))
        login = self.client.post(
            "/admin/login",
            data={"username": "admin", "password": LOCAL_PASSWORD},
        )
        self.assertEqual(login.status_code, 302)
        self.assertNotIn("/oidc/login", login.headers.get("Location", ""))

    def test_retour_automatique_quand_le_fournisseur_repond(self):
        self._mode(False)
        self.assertIn("fs-sso-secours", self.client.get("/").get_data(as_text=True))
        sso_mode.definir_sonde(lambda config: True)
        sso_mode.rafraichir()
        self.assertNotIn("fs-sso-secours", self.client.get("/").get_data(as_text=True))
        page = self.client.get("/admin/login")
        self.assertEqual(page.status_code, 200)
        self.assertIn("Se connecter avec FabDesk (Keycloak)", page.get_data(as_text=True))
        self.assertNotIn("<form", page.get_data(as_text=True))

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

    def test_sante_ne_signale_plus_de_mot_de_passe_d_usine(self):
        self._mode()
        sante = self.client.get("/api/fabsuite/health").get_json()
        self.assertEqual(sante["etat"], "sso")
        self.assertFalse(sante["mot_de_passe_admin_par_defaut"])
        self.assertEqual(sante["avertissement"], "")


if __name__ == "__main__":
    unittest.main()
