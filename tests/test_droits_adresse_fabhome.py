"""Adresse de FabHome pour la vérification des droits (toutes les copies).

Vérifie qu'une application ne s'appelle jamais elle-même via sa propre
redirection OIDC, que l'adresse est déduite de ``FABSUITE_DOMAINE`` comme le
reste de la suite, et qu'un manque d'adresse est signalé clairement dans les
journaux.
"""
from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CORE_APPS = (
    "FabHome",
    "Fabtrack",
    "PretGo",
    "FabBoard",
    "FabInventory/FabInventory",
)


def _charger(app: str, fichier: str, prefixe: str):
    core = ROOT / app / "fabsuite_core"
    slug = app.lower().replace("/", "_")
    nom = f"_{prefixe}_{slug}"
    spec = importlib.util.spec_from_file_location(
        nom, core / fichier, submodule_search_locations=[str(core)]
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[nom] = module
    spec.loader.exec_module(module)
    return module


class AdresseFabHomeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.droits = {
            app: _charger(app, "droits.py", "test_droits_url")
            for app in CORE_APPS
        }
        cls.champs = {
            app: _charger(app, "annuaire_champs.py", "test_champs_url")
            for app in CORE_APPS
        }

    def test_adresse_explicite_prioritaire(self):
        for app, module in self.droits.items():
            with self.subTest(app=app):
                self.assertEqual(
                    module.adresse_fabhome({
                        "FABHOME_URL": "http://fabhome.test:3101/",
                        "FABSUITE_DOMAINE": "mawheart.fr",
                    }),
                    "http://fabhome.test:3101",
                )

    def test_redirection_propre_jamais_utilisee_comme_fabhome(self):
        for app, module in self.droits.items():
            with self.subTest(app=app):
                self.assertEqual(
                    module.adresse_fabhome({
                        "FABSUITE_OIDC_REDIRECT_URL":
                            "https://fabtrack.mawheart.fr/oidc/callback",
                    }),
                    "",
                )

    def test_domaine_du_canal_deduit_fabhome(self):
        env = {
            "FABSUITE_DOMAINE": "mawheart.fr",
            "FABSUITE_OIDC_REDIRECT_URL":
                "https://fabtrack.mawheart.fr/oidc/callback",
        }
        for app, module in self.droits.items():
            with self.subTest(app=app):
                self.assertEqual(
                    module.adresse_fabhome(env),
                    "https://fabhome.mawheart.fr",
                )
        for app, module in self.champs.items():
            with self.subTest(app=app, module="annuaire_champs"):
                self.assertEqual(
                    module._adresse_fabhome({"FABSUITE_DOMAINE": "mawheart.fr"}),
                    "https://fabhome.mawheart.fr",
                )
                self.assertEqual(
                    module._adresse_fabhome({
                        "FABHOME_URL": "http://fabhome.test:3101/",
                        "FABSUITE_DOMAINE": "mawheart.fr",
                    }),
                    "http://fabhome.test:3101",
                )

    def test_redirection_fabhome_puis_ip_locale(self):
        for app, module in self.droits.items():
            with self.subTest(app=app):
                self.assertEqual(
                    module.adresse_fabhome({
                        "FABHOME_OIDC_REDIRECT_URL":
                            "http://192.168.1.65:3101/oidc/callback",
                    }),
                    "http://192.168.1.65:3101",
                )
                self.assertEqual(
                    module.adresse_fabhome({
                        "FABSUITE_LOCAL_IP": "192.168.1.65",
                        "FABHOME_PORT": "3101",
                    }),
                    "http://192.168.1.65:3101",
                )

    def test_adresse_manquante_signalee_clairement(self):
        for app, module in self.droits.items():
            with self.subTest(app=app):
                appels = []
                with self.assertLogs("fabsuite_core.droits", level="WARNING") as cm:
                    resultat = module.resoudre_droits_http(
                        "sub-1",
                        env={
                            "PRETGO_API_TOKEN": "jeton-test",
                            "FABSUITE_OIDC_REDIRECT_URL":
                                "https://fabtrack.mawheart.fr/oidc/callback",
                        },
                        transport=lambda *args: appels.append(args),
                    )
                self.assertEqual(resultat["source"], "indisponible")
                self.assertEqual(resultat["droits"], [])
                self.assertEqual(appels, [])
                self.assertTrue(any(
                    "FABHOME_URL" in ligne and "FABSUITE_DOMAINE" in ligne
                    for ligne in cm.output
                ))

    def test_resolution_http_utilise_le_domaine_du_canal(self):
        for app, module in self.droits.items():
            with self.subTest(app=app):
                vus = []

                def transport(url, headers, timeout):
                    vus.append((url, headers, timeout))
                    return 200, {
                        "droits": ["fabtrack.consult"],
                        "profil_code": "lecteur",
                        "profil_nom": "Lecteur",
                        "fiche_id": "h-0001",
                    }

                resultat = module.resoudre_droits_http(
                    "sub-1",
                    "freebuff",
                    env={
                        "FABSUITE_DOMAINE": "mawheart.fr",
                        "PRETGO_API_TOKEN": "jeton-test",
                    },
                    transport=transport,
                )
                self.assertEqual(resultat["droits"], ["fabtrack.consult"])
                self.assertEqual(len(vus), 1)
                url, headers, _ = vus[0]
                self.assertEqual(
                    url,
                    "https://fabhome.mawheart.fr/api/annuaire/comptes/sub-1/droits"
                    "?username=freebuff",
                )
                self.assertEqual(headers["X-FabSuite-Token"], "jeton-test")


if __name__ == "__main__":
    unittest.main()
