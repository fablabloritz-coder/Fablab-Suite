"""Tests de l'envoi des erreurs non gérées vers GlitchTip."""

from __future__ import annotations

import ast
import importlib.util
import json
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock
from uuid import uuid4

from flask import Flask

ROOT = Path(__file__).resolve().parent.parent
CORE = ROOT / "FabHome" / "fabsuite_core"
CLE_TEST = "0123456789abcdef0123456789abcdef"
DSN_VALIDE = f"http://{CLE_TEST}@192.168.1.65:5800/42"


def _charger_module():
    """Charge le module depuis la copie de référence du core."""
    paquet = f"_fabsuite_observabilite_{uuid4().hex}"
    spec_paquet = importlib.util.spec_from_file_location(
        paquet, CORE / "__init__.py", submodule_search_locations=[str(CORE)]
    )
    module_paquet = importlib.util.module_from_spec(spec_paquet)
    sys.modules[paquet] = module_paquet
    spec_paquet.loader.exec_module(module_paquet)
    nom = f"{paquet}.observabilite"
    spec = importlib.util.spec_from_file_location(nom, CORE / "observabilite.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[nom] = module
    spec.loader.exec_module(module)
    return module


OBS = _charger_module()


def _nouvelle_app():
    app = Flask(f"glitchtip_test_{uuid4().hex}")
    app.config["TESTING"] = False
    app.config["PROPAGATE_EXCEPTIONS"] = False
    app.logger.disabled = True

    @app.errorhandler(500)
    def erreur_interne(_exception):
        """Gestionnaire existant : il doit continuer à répondre."""
        return "erreur interne", 500

    @app.route("/ok")
    def ok():
        return "ok"

    @app.route("/panne", methods=["GET", "POST"])
    def panne():
        raise RuntimeError("panne volontaire")

    return app


class GlitchtipInitTest(unittest.TestCase):
    def test_dsn_absente_aucun_envoi_et_aucune_erreur(self):
        app = _nouvelle_app()
        appels = []
        self.assertFalse(
            OBS.init_glitchtip(
                app, "fabhome", environ={}, sender=lambda e, d: appels.append(e)
            )
        )
        self.assertNotIn("glitchtip", app.extensions)
        client = app.test_client()
        self.assertEqual(client.get("/panne").status_code, 500)
        self.assertEqual(client.get("/panne").data, b"erreur interne")
        self.assertEqual(client.get("/ok").status_code, 200)
        self.assertEqual(appels, [])

        app_vide = _nouvelle_app()
        self.assertFalse(
            OBS.init_glitchtip(
                app_vide,
                "fabhome",
                environ={"GLITCHTIP_DSN_FABHOME": "   "},
                sender=lambda e, d: appels.append(e),
            )
        )
        self.assertEqual(app_vide.test_client().get("/ok").status_code, 200)
        self.assertEqual(appels, [])

    def test_dsn_invalide_l_app_continue(self):
        invalides = (
            "pas-une-dsn",
            "ftp://0123456789abcdef0123456789abcdef@192.168.1.65:5800/42",
            "http://cle-trop-courte@192.168.1.65:5800/42",
            f"http://{CLE_TEST}@192.168.1.65:5800/projet",
            f"http://{CLE_TEST}@192.168.1.65:5800/\u0664\u0662",
            f"http://{CLE_TEST}:motdepasse@192.168.1.65:5800/42",
            f"http://{CLE_TEST}@192.168.1.65:99999/42",
            f"http://{CLE_TEST}@192.168.1.65:5800/42?token=x",
            f"http://{CLE_TEST}@192.168.1.65:5800/42#fragment",
            f"http://{CLE_TEST}@192.168.1.65:5800/",
        )
        for dsn in invalides:
            with self.subTest(dsn=dsn):
                self.assertIsNone(OBS.analyser_dsn(dsn))
                app = _nouvelle_app()
                appels = []
                self.assertFalse(
                    OBS.init_glitchtip(
                        app,
                        "fabtrack",
                        environ={"GLITCHTIP_DSN_FABTRACK": dsn},
                        sender=lambda e, d: appels.append(e),
                    )
                )
                self.assertNotIn("glitchtip", app.extensions)
                client = app.test_client()
                self.assertEqual(client.get("/ok").status_code, 200)
                self.assertEqual(client.post("/panne").status_code, 500)
                self.assertEqual(appels, [])

    def test_analyse_dsn_valide_et_prefixe(self):
        dsn = OBS.analyser_dsn(DSN_VALIDE)
        self.assertIsNotNone(dsn)
        self.assertEqual(dsn.endpoint, "http://192.168.1.65:5800/api/42/store/")
        self.assertEqual(dsn.cle, CLE_TEST)
        self.assertIn(f"sentry_key={CLE_TEST}", dsn.entete_auth)

        avec_prefixe = OBS.analyser_dsn(
            f"https://{CLE_TEST}@exemple.invalid/glitchtip/7"
        )
        self.assertIsNotNone(avec_prefixe)
        self.assertEqual(
            avec_prefixe.endpoint,
            "https://exemple.invalid/glitchtip/api/7/store/",
        )

    def test_init_est_idempotent(self):
        app = _nouvelle_app()
        env = {"GLITCHTIP_DSN_FABHOME": DSN_VALIDE}
        self.assertTrue(
            OBS.init_glitchtip(
                app, "fabhome", environ=env, sender=lambda e, d: None
            )
        )
        premier = app.extensions["glitchtip"]
        self.assertTrue(
            OBS.init_glitchtip(
                app, "fabhome", environ=env, sender=lambda e, d: None
            )
        )
        self.assertIs(app.extensions["glitchtip"], premier)
        self.assertTrue(premier.vider(2))


class GlitchtipEnvoiTest(unittest.TestCase):
    def test_evenement_envoye_sans_donnees_personnelles_et_filtre(self):
        app = _nouvelle_app()

        @app.route("/formulaire", methods=["POST"])
        def formulaire():
            raise RuntimeError(
                "Echec eleve=Jean password=hunter2 token=jeton123 "
                "email=prof@example.org eleve2 'valeur sensible'"
            )

        evenements = []
        dsn_vue = []
        recu = threading.Event()

        def sender(evenement, dsn):
            evenements.append(evenement)
            dsn_vue.append(dsn)
            recu.set()

        self.assertTrue(
            OBS.init_glitchtip(
                app,
                "fabinventory",
                environ={"GLITCHTIP_DSN_FABINVENTORY": DSN_VALIDE},
                sender=sender,
            )
        )
        client = app.test_client()
        reponse = client.post(
            "/formulaire?token=query-secret&nom=Jean+Dupont",
            data={
                "nom": "Jean Dupont",
                "password": "form-secret",
                "commentaire": "contenu confidentiel",
            },
            headers={
                "Cookie": "session=cookie-secret",
                "Authorization": "Bearer bearer-secret",
                "X-Api-Key": "header-secret",
            },
        )
        self.assertEqual(reponse.status_code, 500)
        self.assertEqual(reponse.data, b"erreur interne")
        self.assertTrue(recu.wait(2))
        self.assertTrue(app.extensions["glitchtip"].vider(2))

        self.assertEqual(len(evenements), 1)
        self.assertEqual(len(dsn_vue), 1)
        self.assertEqual(dsn_vue[0].endpoint, "http://192.168.1.65:5800/api/42/store/")
        self.assertEqual(dsn_vue[0].cle, CLE_TEST)
        evenement = evenements[0]
        self.assertEqual(evenement["tags"]["app"], "fabinventory")
        self.assertEqual(evenement["level"], "error")
        exception = evenement["exception"]["values"][0]
        self.assertEqual(exception["type"], "RuntimeError")
        self.assertIn("[filtré]", exception["value"])
        self.assertTrue(exception["stacktrace"]["frames"])
        self.assertEqual(evenement["request"]["method"], "POST")
        self.assertTrue(evenement["request"]["url"].endswith("/formulaire"))
        self.assertNotIn("?", evenement["request"]["url"])

        serialise = json.dumps(evenement, ensure_ascii=False)
        for interdit in (
            "Jean Dupont",
            "Eleve",
            "eleve=Jean",
            "hunter2",
            "jeton123",
            "prof@example.org",
            "query-secret",
            "form-secret",
            "contenu confidentiel",
            "cookie-secret",
            "bearer-secret",
            "header-secret",
            "valeur sensible",
        ):
            with self.subTest(interdit=interdit):
                self.assertNotIn(interdit, serialise)
        self.assertNotIn("form", evenement["request"])
        self.assertNotIn("headers", evenement["request"])
        self.assertNotIn("cookies", evenement["request"])

    def test_filtre_nom_libre_et_espaces_sans_ralentissement(self):
        debut = time.monotonic()
        texte = OBS._nettoyer_texte(" " * 20000)
        self.assertLess(time.monotonic() - debut, 0.5)
        self.assertLessEqual(len(texte), 2001)

        evenement = OBS.construire_evenement(
            RuntimeError("Eleve Jean Dupont absent, password=secret123"), "fabhome"
        )
        valeur = evenement["exception"]["values"][0]["value"]
        self.assertIn("[filtré]", valeur)
        for interdit in ("Jean", "Dupont", "secret123"):
            with self.subTest(interdit=interdit):
                self.assertNotIn(interdit, valeur)

        valeur_longue = OBS._nettoyer_texte('"' + "a" * 5000 + '"')
        self.assertEqual(valeur_longue, "[filtré]")

    def test_filtrer_donnees_retire_les_champs_sensibles(self):
        donnees = {
            "route": "/api/test",
            "password": "secret",
            "token": "abc",
            "cookie": "session=1",
            "authorization": "Bearer xyz",
            "api_key": "cle",
            "eleve": "Jean Dupont",
            "nom": "Dupont",
            "formulaire": {"commentaire": "libre"},
            "nested": {
                "mot_de_passe": "x",
                "session_id": "y",
                "valeurs": ["ok", "prof@example.org"],
            },
        }
        filtre = OBS.filtrer_donnees(donnees)
        self.assertEqual(filtre["route"], "/api/test")
        for cle in (
            "password",
            "token",
            "cookie",
            "authorization",
            "api_key",
            "eleve",
            "nom",
            "formulaire",
        ):
            self.assertEqual(filtre[cle], "[filtré]", cle)
        self.assertEqual(filtre["nested"]["mot_de_passe"], "[filtré]")
        self.assertEqual(filtre["nested"]["session_id"], "[filtré]")
        self.assertEqual(filtre["nested"]["valeurs"][0], "ok")
        self.assertEqual(filtre["nested"]["valeurs"][1], "[filtré]")

    def test_envoi_http_direct_au_endpoint_store(self):
        dsn = OBS.analyser_dsn(DSN_VALIDE)
        capture = {}

        class Reponse:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self, _taille=-1):
                return b'{"id":"ok"}'

        def ouvrir(requete, timeout=None):
            capture["url"] = requete.full_url
            capture["methode"] = requete.get_method()
            capture["entetes"] = {k.lower(): v for k, v in requete.header_items()}
            capture["corps"] = json.loads(requete.data.decode("utf-8"))
            capture["timeout"] = timeout
            return Reponse()

        with mock.patch.object(OBS, "_OUVREUR") as ouvrer:
            ouvrer.open.side_effect = ouvrir
            self.assertTrue(OBS._envoyer_http({"event_id": "abc"}, dsn, timeout=1.5))
        self.assertEqual(capture["url"], "http://192.168.1.65:5800/api/42/store/")
        self.assertEqual(capture["methode"], "POST")
        self.assertEqual(capture["entetes"]["content-type"], "application/json")
        self.assertIn(f"sentry_key={CLE_TEST}", capture["entetes"]["x-sentry-auth"])
        self.assertEqual(capture["corps"], {"event_id": "abc"})
        self.assertEqual(capture["timeout"], 1.5)

        with mock.patch.object(OBS, "_OUVREUR") as ouvrer:
            ouvrer.open.side_effect = OSError("GlitchTip indisponible")
            self.assertFalse(OBS._envoyer_http({"event_id": "abc"}, dsn))

    def test_panne_glitchtip_ne_bloque_pas_et_ne_boucle_pas(self):
        app = _nouvelle_app()
        blocage = threading.Event()
        premier_recu = threading.Event()
        appels = []

        def sender_en_panne(evenement, _dsn):
            appels.append(evenement["event_id"])
            premier_recu.set()
            blocage.wait(3)
            raise RuntimeError("GlitchTip en panne")

        self.assertTrue(
            OBS.init_glitchtip(
                app,
                "pretgo",
                environ={"GLITCHTIP_DSN_PRETGO": DSN_VALIDE},
                sender=sender_en_panne,
                max_queue=2,
            )
        )
        client = app.test_client()
        debut = time.monotonic()
        for _ in range(8):
            self.assertEqual(client.get("/panne").status_code, 500)
        duree = time.monotonic() - debut
        self.assertLess(duree, 1.0)
        self.assertTrue(premier_recu.wait(2))
        time.sleep(0.15)
        # Le premier envoi est bloqué ; seuls deux événements tiennent dans la
        # file, les autres sont abandonnés sans attente ni nouvelle tentative.
        self.assertEqual(len(appels), 1)
        self.assertEqual(client.get("/ok").status_code, 200)

        blocage.set()
        client_glitchtip = app.extensions["glitchtip"]
        self.assertTrue(client_glitchtip.vider(3))
        self.assertLessEqual(len(appels), 3)
        self.assertGreaterEqual(len(appels), 1)

        avant = len(appels)
        self.assertEqual(client.get("/panne").status_code, 500)
        self.assertTrue(client_glitchtip.vider(3))
        self.assertEqual(len(appels), avant + 1)


class ApplicationsBrancheesTest(unittest.TestCase):
    def test_les_cinq_applications_initialisent_glitchtip_avec_leur_app_id(self):
        applications = {
            "fabhome": "FabHome/app.py",
            "fabtrack": "Fabtrack/app.py",
            "pretgo": "PretGo/app.py",
            "fabboard": "FabBoard/app.py",
            "fabinventory": "FabInventory/FabInventory/app.py",
        }
        for app_id, chemin in applications.items():
            with self.subTest(app=app_id):
                arbre = ast.parse((ROOT / chemin).read_text(encoding="utf-8"))
                appels = [
                    noeud
                    for noeud in ast.walk(arbre)
                    if isinstance(noeud, ast.Call)
                    and isinstance(noeud.func, ast.Name)
                    and noeud.func.id == "init_glitchtip"
                ]
                self.assertEqual(len(appels), 1, chemin)
                self.assertEqual(len(appels[0].args), 2, chemin)
                self.assertIsInstance(appels[0].args[0], ast.Name, chemin)
                self.assertEqual(appels[0].args[0].id, "app", chemin)
                self.assertEqual(ast.literal_eval(appels[0].args[1]), app_id, chemin)
                imports = [
                    noeud
                    for noeud in ast.walk(arbre)
                    if isinstance(noeud, ast.ImportFrom)
                    and noeud.module == "fabsuite_core.observabilite"
                    and any(alias.name == "init_glitchtip" for alias in noeud.names)
                ]
                self.assertEqual(len(imports), 1, chemin)


if __name__ == "__main__":
    unittest.main()
