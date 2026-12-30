"""Tests du sélecteur de profil FabSuite (pièce 3, P54).

Le module est chargé depuis une copie vendored, comme `contract_fabsuite.py`,
et monté dans une petite application Flask : le composant doit fonctionner
sans Fabtrack.
"""
import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from flask import Flask, render_template, session

ROOT = Path(__file__).resolve().parent.parent

OIDC_ENV = {
    "FABSUITE_OIDC_ENABLED": "1",
    "FABSUITE_OIDC_ISSUER": "https://auth.example/realms/test",
    "FABSUITE_OIDC_CLIENT_ID": "fabsuite",
    "FABSUITE_OIDC_REDIRECT_URL": "https://app.example/oidc/callback",
}


def _load_profile(app: str = "FabHome"):
    core = ROOT / app / "fabsuite_core"
    nom = f"_p54_profile_{app.lower()}"
    if nom in sys.modules:
        return sys.modules[nom]
    spec = importlib.util.spec_from_file_location(
        nom, core / "profile.py", submodule_search_locations=[str(core)]
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[nom] = module
    spec.loader.exec_module(module)
    return module


PROFILE = _load_profile()
PAGE = "fabsuite_profil/selecteur.html"


def _app(static_folder: str, connecte: bool = False):
    app = Flask(
        f"profil_{os.getpid()}_{id(object())}",
        static_folder=static_folder,
        static_url_path="/static",
    )
    app.secret_key = "secret-p54"
    app.register_blueprint(PROFILE.create_profile_blueprint())

    @app.route("/")
    def page():
        return render_template(PAGE)

    @app.route("/__login")
    def login():
        session["admin_logged_in"] = True
        session["admin_username"] = "Alice Fablab"
        return "ok"

    @app.route("/__login_sso")
    def login_sso():
        session["admin_logged_in"] = True
        session["admin_username"] = "Alice Fablab"
        session["oidc_sub"] = "sub-1"
        session["oidc_email"] = "alice@example.org"
        return "ok"

    return app


class SelecteurRenduTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.static = Path(self._tmp.name)
        (self.static / "avatars").mkdir()
        self.app = _app(str(self.static))
        self.client = self.app.test_client()

    def tearDown(self):
        self._tmp.cleanup()

    def test_anonyme_discret_et_sans_sso(self):
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn("data-fs-profil", html)
        self.assertIn("Se connecter", html)
        self.assertNotIn("Quitter le poste", html)
        self.assertNotIn("Changer de profil", html)
        self.assertNotIn("FabDesk", html)
        self.assertIn("fs-profil-silhouette", html)
        self.assertIn('aria-expanded="false"', html)
        self.assertIn("fs-profil-menu", html)
        self.assertIn("hidden", html)

    def test_aucun_grade_affiche(self):
        for route in ("/", "/__login", "/__login_sso"):
            html = self.client.get(route).get_data(as_text=True)
            for mot in ("visiteur", "staff", "superadmin", "grade"):
                with self.subTest(route=route, mot=mot):
                    self.assertNotIn(mot, html.lower())

    def test_connecte_local_nom_initiales_et_actions(self):
        self.client.get("/__login")
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn("Alice Fablab", html)
        self.assertIn(">AF<", html)
        self.assertIn("Compte local", html)
        self.assertIn("Quitter le poste", html)
        self.assertIn("data-fs-quitter-poste", html)
        self.assertIn("Changer de profil", html)
        self.assertNotIn("FabDesk", html)

    def test_session_sso_source_et_identifiant(self):
        self.client.get("/__login_sso")
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn("Compte FabDesk", html)
        self.assertIn("Alice Fablab", html)
        with self.app.test_request_context("/"):
            session.update(
                {
                    "admin_logged_in": True,
                    "admin_username": "Alice Fablab",
                    "oidc_sub": "sub-1",
                    "oidc_email": "alice@example.org",
                }
            )
            profil = PROFILE.construire_profil()
        self.assertEqual(profil["identifiant"], "sub-1")
        self.assertEqual(profil["source"], "sso")

    def test_avatar_depose_prend_le_pas_sur_les_initiales(self):
        (self.static / "avatars" / "admin.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        self.client.get("/__login")
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn("fs-profil-image", html)
        self.assertIn("/static/avatars/admin.png", html)
        self.assertNotIn("fs-profil-initiales", html)

    def test_sans_fichier_les_initiales_reviennent(self):
        self.client.get("/__login")
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn("fs-profil-initiales", html)
        self.assertNotIn("fs-profil-image", html)
        self.assertIn(">AF<", html)

    def test_couleur_stable_et_distincte(self):
        couleur = PROFILE.couleur_pastille("admin")
        self.assertEqual(couleur, PROFILE.couleur_pastille("admin"))
        self.assertRegex(couleur, r"^hsl\(\d+ 58% 38%\)$")
        self.assertNotEqual(couleur, PROFILE.couleur_pastille("alice"))

    def test_nom_de_fichier_avatar_assaini(self):
        self.assertEqual(PROFILE.nom_fichier_avatar("admin"), "admin")
        self.assertEqual(PROFILE.nom_fichier_avatar("  ADMIN "), "admin")
        for dangereux in ("../../etc/passwd", "a/b\\c", "../.."):
            with self.subTest(valeur=dangereux):
                resultat = PROFILE.nom_fichier_avatar(dangereux)
                self.assertNotIn("/", resultat)
                self.assertNotIn("\\", resultat)
                self.assertNotIn("..", resultat)

    def test_fichiers_statiques_servis_par_le_blueprint(self):
        css = self.client.get("/fabsuite/profil/profil.css")
        js = self.client.get("/fabsuite/profil/profil.js")
        self.assertEqual(css.status_code, 200)
        self.assertEqual(js.status_code, 200)
        self.assertIn(b".fs-profil", css.data)
        self.assertIn(b"data-fs-profil", js.data)
        self.assertIn(b".fs-verrou", css.data)
        self.assertIn(b".fs-sortie", css.data)
        self.assertIn("Le poste sera verrouillé.".encode("utf-8"), js.data)
        self.assertIn(
            "Le poste est verrouillé. La session est fermée.".encode("utf-8"),
            js.data,
        )
        self.assertIn(b"data-fs-quitter-poste", js.data)
        self.assertIn(b"data-fs-sortie", js.data)
        self.assertIn(b"sso_logout_url", js.data)
        self.assertIn(b"login_url", js.data)
        self.assertIn(b"fabsuite:brouillon:", js.data)
        css.close()
        js.close()


class SsoDisponibleTests(unittest.TestCase):
    def tearDown(self):
        for cle in OIDC_ENV:
            os.environ.pop(cle, None)

    def test_sso_inactif_par_defaut(self):
        self.assertFalse(PROFILE.sso_disponible())

    def test_sso_actif_seulement_si_complet(self):
        os.environ.update(OIDC_ENV)
        self.assertTrue(PROFILE.sso_disponible())

    def test_configuration_incomplete_reste_inactive(self):
        os.environ["FABSUITE_OIDC_ENABLED"] = "1"
        os.environ["FABSUITE_OIDC_ISSUER"] = "https://auth.example/realms/test"
        self.assertFalse(PROFILE.sso_disponible())


class SsoBoutonTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.static = Path(self._tmp.name)
        (self.static / "avatars").mkdir()
        self.app = _app(str(self.static))
        self.client = self.app.test_client()

    def tearDown(self):
        for cle in OIDC_ENV:
            os.environ.pop(cle, None)
        self._tmp.cleanup()

    def test_bouton_fabdesk_visible_une_fois_le_sso_configure(self):
        os.environ.update(OIDC_ENV)
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn("Se connecter avec FabDesk", html)
        self.assertIn("/oidc/login", html)

    def test_bouton_absent_sans_configuration(self):
        html = self.client.get("/").get_data(as_text=True)
        self.assertNotIn("FabDesk", html)
        self.assertNotIn("/oidc/login", html)


class ChangementDeProfilTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.static = Path(self._tmp.name)
        (self.static / "avatars").mkdir()
        self.app = _app(str(self.static))
        self.client = self.app.test_client()

    def tearDown(self):
        self._tmp.cleanup()

    def test_changer_de_profil_ferme_la_session_et_revient_a_la_connexion(self):
        self.client.get("/__login")
        reponse = self.client.get("/fabsuite/profil/changer")
        self.assertEqual(reponse.status_code, 302)
        self.assertIn("/admin/login", reponse.headers["Location"])
        with self.client.session_transaction() as session_test:
            self.assertNotIn("admin_logged_in", session_test)
            self.assertNotIn(PROFILE._CLE_CHANGEMENT, session_test)

    def test_changer_de_profil_sans_session_ne_casse_rien(self):
        reponse = self.client.get("/fabsuite/profil/changer")
        self.assertEqual(reponse.status_code, 302)

    def test_changer_de_profil_sso_ferme_le_fournisseur_puis_ecran_connexion(self):
        """En SSO actif, on passe par la fin de session du fournisseur."""
        self.client.get("/__login_sso")
        with mock.patch.object(
            PROFILE, "_deconnexion_sso",
            return_value="https://auth.example/logout?id_token_hint=jeton",
        ):
            reponse = self.client.get("/fabsuite/profil/changer")
        self.assertEqual(reponse.status_code, 302)
        self.assertEqual(
            reponse.headers["Location"],
            "https://auth.example/logout?id_token_hint=jeton",
        )
        with self.client.session_transaction() as session_test:
            self.assertNotIn("admin_logged_in", session_test)
            self.assertTrue(session_test.get(PROFILE._CLE_CHANGEMENT))

        # Au retour du fournisseur, l'application reprend sur la connexion
        # avec changer=1, puis le marqueur est consommé (pas de boucle).
        retour = self.client.get("/")
        self.assertEqual(retour.status_code, 302)
        self.assertIn("/admin/login", retour.headers["Location"])
        self.assertIn("changer=1", retour.headers["Location"])
        with self.client.session_transaction() as session_test:
            self.assertNotIn(PROFILE._CLE_CHANGEMENT, session_test)
        # La page suivante n'est plus redirigée.
        self.assertEqual(self.client.get("/").status_code, 200)

    def test_changer_de_profil_sso_sans_fournisseur_joignable_demande_prompt(self):
        with mock.patch.object(PROFILE, "_deconnexion_sso", return_value=None), \
                mock.patch.object(PROFILE, "sso_disponible", return_value=True):
            reponse = self.client.get("/fabsuite/profil/changer")
        self.assertEqual(reponse.status_code, 302)
        self.assertIn("/admin/login", reponse.headers["Location"])
        with self.client.session_transaction() as session_test:
            self.assertTrue(session_test.get(PROFILE._CLE_CHANGEMENT))
        reprise = self.client.get("/admin/login?next=%2F")
        self.assertEqual(reprise.status_code, 302)
        self.assertIn("changer=1", reprise.headers["Location"])
        with self.client.session_transaction() as session_test:
            self.assertNotIn(PROFILE._CLE_CHANGEMENT, session_test)


if __name__ == "__main__":
    unittest.main()
