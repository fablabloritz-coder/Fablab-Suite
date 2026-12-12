"""Tests du socle d'identité FabSuite (P53).

Le module est chargé depuis une copie vendored, comme `contract_fabsuite.py`,
pour ne dépendre ni d'un `pip install` ni d'un contexte applicatif.
"""
import ast
import importlib.util
import os
import subprocess
import sys
import unittest
from pathlib import Path

from flask import Flask, session

ROOT = Path(__file__).resolve().parent.parent
APPS = ("Fabtrack", "FabBoard", "PretGo", "FabHome")


def _load_identity(app: str = "FabHome"):
    path = ROOT / app / "fabsuite_core" / "identity.py"
    name = f"_fabsuite_identity_{app.lower()}"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


IDENTITY = _load_identity()


def _app(with_admin_blueprint: bool = True):
    app = Flask(f"identite_{os.getpid()}_{id(object())}")
    app.secret_key = "test-secret"
    gateway_calls = {"ecriture": 0}

    if with_admin_blueprint:
        # Plan d'administration minimal, comme celui des vraies applications.
        from flask import Blueprint

        admin = Blueprint("fabsuite_admin", __name__, url_prefix="/admin")
        admin.add_url_rule("/login", "login", lambda: "connexion")
        app.register_blueprint(admin)

    @app.route("/lire")
    def lire():
        return "lecture libre"

    @app.route("/api/ecrire", methods=["POST", "PUT", "DELETE"])
    @IDENTITY.require_authenticated
    def ecrire_api():
        gateway_calls["ecriture"] += 1
        return {"ok": True}

    @app.route("/ecrire", methods=["POST"])
    @IDENTITY.require_authenticated
    def ecrire_page():
        gateway_calls["ecriture"] += 1
        return "écrit"

    @app.route("/__login")
    def login():
        session["admin_logged_in"] = True
        session["admin_username"] = "Alice Fablab"
        return "connecté"

    return app, gateway_calls


class IdentiteAnonymeTests(unittest.TestCase):
    def test_session_vide_est_anonyme(self):
        identite = IDENTITY.identity_from_session({})
        self.assertEqual(identite.source, IDENTITY.SOURCE_ANONYMOUS)
        self.assertEqual(identite.nom, "")
        self.assertEqual(identite.initiales, "")
        self.assertIsNone(identite.avatar)
        self.assertFalse(identite.est_authentifie)

    def test_cle_presente_mais_fausse_est_anonyme(self):
        for valeur in (False, 0, "", None):
            with self.subTest(valeur=valeur):
                identite = IDENTITY.identity_from_session(
                    {"admin_logged_in": valeur, "admin_username": "Alice"}
                )
                self.assertEqual(identite.source, IDENTITY.SOURCE_ANONYMOUS)

    def test_hors_requete_current_identity_reste_anonyme(self):
        self.assertFalse(IDENTITY.current_identity().est_authentifie)
        self.assertFalse(IDENTITY.is_authenticated())


class IdentiteLocaleTests(unittest.TestCase):
    def test_compte_local_connecte(self):
        identite = IDENTITY.identity_from_session(
            {"admin_logged_in": True, "admin_username": "Alice Fablab"}
        )
        self.assertEqual(identite.source, IDENTITY.SOURCE_LOCAL)
        self.assertEqual(identite.nom, "Alice Fablab")
        self.assertEqual(identite.initiales, "AF")
        self.assertIsNone(identite.avatar)
        self.assertTrue(identite.est_authentifie)

    def test_compte_local_sans_nom_affiche_le_repli_admin(self):
        # L'ancienne connexion locale ne pose que ``admin_logged_in``.
        identite = IDENTITY.identity_from_session({"admin_logged_in": True})
        self.assertEqual(identite.nom, "admin")
        self.assertEqual(identite.initiales, "A")
        self.assertEqual(identite.source, IDENTITY.SOURCE_LOCAL)

    def test_avatar_est_facultatif(self):
        sans = IDENTITY.identity_from_session({"admin_logged_in": True})
        avec = IDENTITY.identity_from_session(
            {"admin_logged_in": True, "identity_avatar": "/static/avatar.png"}
        )
        self.assertIsNone(sans.avatar)
        self.assertEqual(avec.avatar, "/static/avatar.png")


class IdentiteSsoTests(unittest.TestCase):
    def test_session_sso_reconnue_sans_importer_oidc(self):
        identite = IDENTITY.identity_from_session(
            {
                "admin_logged_in": True,
                "oidc_sub": "abc-123",
                "oidc_email": "alice@example.org",
                "admin_username": "Alice Fablab",
            }
        )
        self.assertEqual(identite.source, IDENTITY.SOURCE_SSO)
        self.assertEqual(identite.email, "alice@example.org")
        self.assertEqual(identite.nom, "Alice Fablab")
        self.assertEqual(identite.initiales, "AF")

    def test_nom_absent_prend_l_adresse_email(self):
        identite = IDENTITY.identity_from_session(
            {"admin_logged_in": True, "oidc_sub": "abc", "oidc_email": "bob@example.org"}
        )
        self.assertEqual(identite.nom, "bob@example.org")
        self.assertEqual(identite.initiales, "B")

    def test_to_dict_expose_les_memes_champs(self):
        donnees = IDENTITY.identity_from_session(
            {"admin_logged_in": True, "admin_username": "Alice Fablab"}
        ).to_dict()
        self.assertEqual(
            set(donnees),
            {
                "nom",
                "initiales",
                "avatar",
                "source",
                "email",
                "identifiant",
                "authentifie",
            },
        )
        self.assertTrue(donnees["authentifie"])

    def test_identifiant_stable_pour_l_avatar_et_la_couleur(self):
        self.assertEqual(
            IDENTITY.identity_from_session({"admin_logged_in": True}).identifiant,
            "admin",
        )
        self.assertEqual(
            IDENTITY.identity_from_session(
                {"admin_logged_in": True, "oidc_sub": "abc-123"}
            ).identifiant,
            "abc-123",
        )
        self.assertEqual(IDENTITY.identity_from_session({}).identifiant, "")


class InitialesTests(unittest.TestCase):
    def test_cas_courants(self):
        cas = {
            "Alice Fablab": "AF",
            "admin": "A",
            "Élodie Dupont": "ÉD",
            "Jean-Pierre Martin": "JM",
            "Jean de La Fontaine": "JF",
            "  alice   fablab  ": "AF",
            "": "",
            "   ": "",
        }
        for nom, attendu in cas.items():
            with self.subTest(nom=nom):
                self.assertEqual(IDENTITY.initiales(nom), attendu)

    def test_nom_non_textuel_ne_leve_pas(self):
        for valeur in (None, 42, {"nom": "Alice"}):
            with self.subTest(valeur=valeur):
                self.assertEqual(IDENTITY.initiales(valeur), "")


class GardeEcritureTests(unittest.TestCase):
    def test_lecture_libre_sans_connexion(self):
        app, _ = _app()
        reponse = app.test_client().get("/lire")
        self.assertEqual(reponse.status_code, 200)

    def test_ecriture_api_refusee_sans_connexion(self):
        app, appels = _app()
        reponse = app.test_client().post(
            "/api/ecrire", headers={"Accept": "application/json"}
        )
        self.assertEqual(reponse.status_code, 401)
        self.assertEqual(reponse.get_json(), {"error": "Authentification requise"})
        self.assertEqual(appels["ecriture"], 0)

    def test_ecriture_page_renvoie_vers_la_connexion_avec_le_retour(self):
        app, appels = _app()
        reponse = app.test_client().post("/ecrire")
        self.assertEqual(reponse.status_code, 302)
        self.assertIn("/admin/login", reponse.headers["Location"])
        self.assertIn("next=", reponse.headers["Location"])
        self.assertEqual(appels["ecriture"], 0)

    def test_sans_plan_admin_la_garde_renvoie_au_chemin_par_defaut(self):
        app, appels = _app(with_admin_blueprint=False)
        reponse = app.test_client().post("/ecrire")
        self.assertEqual(reponse.status_code, 302)
        self.assertEqual(reponse.headers["Location"], "/admin/login?next=%2Fecrire")
        self.assertEqual(appels["ecriture"], 0)

    def test_ecriture_acceptee_une_fois_connecte(self):
        app, appels = _app()
        client = app.test_client()
        client.get("/__login")
        self.assertEqual(client.post("/api/ecrire").status_code, 200)
        self.assertEqual(client.post("/ecrire").status_code, 200)
        self.assertEqual(appels["ecriture"], 2)


class AucuneDependanceAuFournisseurTests(unittest.TestCase):
    """Le module ne connaît ni Keycloak ni le module OIDC de la suite."""

    def test_source_sans_import_oidc_ni_keycloak(self):
        for app in APPS:
            with self.subTest(app=app):
                source = (ROOT / app / "fabsuite_core" / "identity.py").read_text(
                    encoding="utf-8"
                )
                arbre = ast.parse(source)
                noms = []
                for noeud in ast.walk(arbre):
                    if isinstance(noeud, ast.Import):
                        noms.extend(alias.name for alias in noeud.names)
                    elif isinstance(noeud, ast.ImportFrom) and noeud.module:
                        noms.append(noeud.module)
                for nom in noms:
                    self.assertNotIn("oidc", nom.lower(), f"{app} : import {nom}")
                    self.assertNotIn("keycloak", nom.lower(), f"{app} : import {nom}")

    def test_import_du_module_ne_charge_ni_oidc_ni_keycloak(self):
        script = (
            "import importlib.util, sys\n"
            "spec = importlib.util.spec_from_file_location('identite_seule', "
            f"r'{ROOT / 'FabHome' / 'fabsuite_core' / 'identity.py'}')\n"
            "module = importlib.util.module_from_spec(spec)\n"
            "sys.modules['identite_seule'] = module\n"
            "spec.loader.exec_module(module)\n"
            "print(sorted(n for n in sys.modules if 'oidc' in n.lower() "
            "or 'keycloak' in n.lower()))\n"
        )
        resultat = subprocess.run(
            [sys.executable, "-c", script],
            capture_output=True,
            text=True,
            cwd=str(ROOT),
            timeout=60,
        )
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        self.assertEqual(resultat.stdout.strip(), "[]")


class DegradationTests(unittest.TestCase):
    """La présence du module ne change rien à ce qui marche aujourd'hui."""

    def test_la_cle_de_session_historique_reste_la_seule_porte(self):
        # Les quatre applications testent ``bool(session["admin_logged_in"])`` :
        # le module lit exactement cette clé, sans en ajouter une autre.
        identite = IDENTITY.identity_from_session({"admin_logged_in": True})
        self.assertTrue(identite.est_authentifie)
        # Une clé inventée ne suffit pas : la porte reste la même.
        self.assertFalse(
            IDENTITY.identity_from_session({"identite_ouverte": True}).est_authentifie
        )

    def test_le_module_n_ajoute_aucun_etat_global(self):
        module = _load_identity()
        self.assertIs(module, IDENTITY)
        self.assertEqual(module.ANONYME.nom, "")
        self.assertFalse(hasattr(module, "app"))
        self.assertFalse(hasattr(module, "blueprint"))

    def test_une_page_publique_reste_accessibles_sans_connexion(self):
        app, _ = _app()
        client = app.test_client()
        for _ in range(3):
            self.assertEqual(client.get("/lire").status_code, 200)


if __name__ == "__main__":
    unittest.main()
