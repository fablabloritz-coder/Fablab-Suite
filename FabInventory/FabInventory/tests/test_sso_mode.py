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
from werkzeug.security import generate_password_hash  # noqa: E402

LOCAL_PASSWORD = "FabInventory-Local-2026!"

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
            db = get_db()
            db.execute(
                "INSERT INTO admin_users (username, password_hash, role, is_active) "
                "VALUES ('admin', ?, 'admin', 1)",
                (generate_password_hash(LOCAL_PASSWORD),),
            )
            db.commit()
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
        self.assertIn("Keycloak non configuré", html)
        self.assertIn("mode secours local", html)
        self.assertIn('data-fs-keycloak-missing="1"', html)
        self.assertIn('rel="icon" href="/favicon.ico"', html)
        self.assertNotIn("Se connecter avec FabDesk", html)
        self.assertNotIn("fs-sso-secours", html)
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
        self.assertIn('data-fabsuite-sso="page"', html)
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

    def test_changer_de_profil_propage_prompt_login(self):
        self.assertEqual(self._mode(), sso_mode.STATE_SSO)
        page = self.client.get("/admin/login?changer=1")
        self.assertEqual(page.status_code, 200)
        html = page.get_data(as_text=True)
        self.assertIn("prompt=login", html)
        self.assertIn("/oidc/login", html)

    def test_changer_de_profil_sso_passe_par_la_fin_de_session(self):
        self.assertEqual(self._mode(), sso_mode.STATE_SSO)
        login_admin(self.client)
        with self.client.session_transaction() as sess:
            # Jeton fournisseur simulé : la session reste reconnue admin locale
            # pour le test, sans rattachement Annuaire externe.
            sess["oidc_id_token"] = "id-token-inventaire"
        from unittest import mock
        from fabsuite_core import oidc_routes

        with mock.patch.object(
            oidc_routes,
            "url_deconnexion_fournisseur",
            return_value="https://sso.invalid/logout?fin=1",
        ) as url_deconnexion:
            sortie = self.client.get("/fabsuite/profil/changer")
        self.assertEqual(sortie.status_code, 302)
        self.assertEqual(
            sortie.headers["Location"], "https://sso.invalid/logout?fin=1"
        )
        self.assertTrue(url_deconnexion.called)
        with self.client.session_transaction() as sess:
            self.assertNotIn("admin_logged_in", sess)

        reprise = self.client.get("/")
        self.assertEqual(reprise.status_code, 302)
        cible = reprise.headers["Location"]
        self.assertIn("/admin/login", cible)
        self.assertIn("changer=1", cible)
        page = self.client.get(cible)
        self.assertEqual(page.status_code, 200)
        self.assertIn("prompt=login", page.get_data(as_text=True))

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
        self.assertEqual(
            self.client.get("/admin/login?secours=1").status_code, 200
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
        self._ouvrir_secours_local()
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
        reponse = self.client.post(
            "/admin/login",
            data={"username": "admin", "password": LOCAL_PASSWORD},
        )
        self.assertEqual(reponse.status_code, 302)
        self.assertTrue(reponse.headers["Location"].startswith("/oidc/login"))

    def test_secours_affiche_le_bandeau_et_le_formulaire(self):
        self.assertEqual(self._mode(False), sso_mode.STATE_SECOURS)
        html = self.client.get("/admin/login").get_data(as_text=True)
        self.assertIn("<form", html)
        self.assertIn("fs-sso-secours", html)
        self.assertIn("Mode secours", html)
        self.assertIn("Keycloak ne répond pas", html)
        self.assertIn('data-fs-secours-badge="1"', html)
        login = self.client.post(
            "/admin/login",
            data={"username": "admin", "password": LOCAL_PASSWORD},
        )
        self.assertEqual(login.status_code, 302)
        self.assertNotIn("/oidc/login", login.headers.get("Location", ""))

    def test_retour_automatique_quand_le_fournisseur_repond(self):
        self._mode(False)
        self.assertIn(
            "fs-sso-secours", self.client.get("/admin/login").get_data(as_text=True)
        )
        sso_mode.definir_sonde(lambda config: True)
        sso_mode.rafraichir()
        page = self.client.get("/admin/login")
        self.assertEqual(page.status_code, 200)
        html = page.get_data(as_text=True)
        self.assertIn("Se connecter avec FabDesk (Keycloak)", html)
        self.assertNotIn("<form", html)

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
        self.assertFalse(statut["mot_de_passe_admin_par_defaut"])
        self.assertEqual(statut["avertissement"], "")

        html = sante.get("/sante").get_data(as_text=True)
        self.assertNotIn("usine", html)
        self.assertNotIn("mot de passe par défaut", html)

    def test_sante_en_secours_annonce_le_mode_secours(self):
        self._mode(False)
        sante = app.test_client()
        login_admin(sante)
        html = sante.get("/sante").get_data(as_text=True)
        self.assertIn("mode secours", html.lower())

    def test_page_anonyme_part_directement_vers_keycloak_en_mode_sso(self):
        self.assertEqual(self._mode(), sso_mode.STATE_SSO)
        reponse = self.client.get("/")
        self.assertEqual(reponse.status_code, 302)
        location = reponse.headers["Location"]
        self.assertTrue(location.startswith("/oidc/login"), location)
        self.assertIn("next=/", location)

    def test_page_anonyme_garde_la_connexion_locale_en_mode_secours(self):
        self.assertEqual(self._mode(False), sso_mode.STATE_SECOURS)
        reponse = self.client.get("/")
        self.assertEqual(reponse.status_code, 302)
        self.assertTrue(
            reponse.headers["Location"].endswith("/admin/login"),
            reponse.headers["Location"],
        )

    def test_favicon_public_sert_l_icone_d_identite(self):
        for path in ("/favicon.ico", "/apple-touch-icon.png"):
            with self.subTest(path=path):
                reponse = self.client.get(path)
                self.assertEqual(reponse.status_code, 200)
                self.assertEqual(reponse.mimetype, "image/png")
                self.assertTrue(reponse.data.startswith(b"\x89PNG"))


if __name__ == "__main__":
    unittest.main()
