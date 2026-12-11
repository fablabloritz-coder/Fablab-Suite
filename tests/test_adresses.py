"""Tests des adresses publiques deduites de FABSUITE_DOMAINE.

Couvre la derivation (variable vide, domaine simple, point final, sous-domaine
deja present, valeur invalide), l'URL de retour SSO, la ligne du centre de
controle, l'identite des cinq copies vendored et l'absence d'adresse IP en dur
dans les fichiers de configuration.

    python3 -m unittest discover -s tests

Aucune dependance : le module d'adresses et le journal de sante sont lus
directement, sans Flask.
"""

import importlib
import importlib.util
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import fabsuite_adresses as adresses  # noqa: E402
from fabsuite_health import build_health_report  # noqa: E402

COPIES = (
    "FabHome/fabsuite_core/adresses.py",
    "Fabtrack/fabsuite_core/adresses.py",
    "PretGo/fabsuite_core/adresses.py",
    "FabBoard/fabsuite_core/adresses.py",
    "FabInventory/FabInventory/fabsuite_core/adresses.py",
)

COMPOSES = (
    ROOT / "docker-compose.yml",
    ROOT / "FabHome/docker-compose.yml",
    ROOT / "Fabtrack/docker-compose.yml",
    ROOT / "PretGo/docker-compose.yml",
    ROOT / "FabBoard/docker-compose.yml",
    ROOT / "FabInventory/docker-compose.yml",
    ROOT / "FabInventory/FabInventory/docker-compose.yml",
    ROOT / ".env.example",
    ROOT / "fabsuite-ubuntu.env.example",
    ROOT / "FabHome/routes/launcher.py",
    ROOT / "fabsuite-ubuntu.sh",
)

URLS = {
    "fabhome": "https://fabhome.mawheart.fr",
    "fabtrack": "https://fabtrack.mawheart.fr",
    "pretgo": "https://pretgo.mawheart.fr",
    "fabboard": "https://fabboard.mawheart.fr",
    "fabinventory": "https://fabinventory.mawheart.fr",
}

# 127.0.0.1 sert aux controles locaux du script : ce n'est pas une adresse
# d'exposition, donc il est exclu.
IP_DANS_URL = re.compile(
    r"https?://(?!127\.)(?:\d{1,3}\.){3}\d{1,3}(?::\d+)?/?"
)


def _charger_oidc():
    """Charge `FabHome/fabsuite_core` sous un nom unique, avec ses imports."""
    nom = "_adresses_core"
    if nom in sys.modules:
        return sys.modules[nom + ".oidc"]
    dossier = ROOT / "FabHome" / "fabsuite_core"
    spec = importlib.util.spec_from_file_location(
        nom, dossier / "__init__.py", submodule_search_locations=[str(dossier)]
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[nom] = module
    spec.loader.exec_module(module)
    return importlib.import_module(nom + ".oidc")


def _controle(rapport, ident):
    for controle in rapport["checks"]:
        if controle["id"] == ident:
            return controle
    raise AssertionError(f"controle {ident} absent du journal")


class DerivationTest(unittest.TestCase):
    def test_variable_vide_ne_deduit_aucune_adresse(self):
        for valeur in ("", "   ", ".", "/"):
            with self.subTest(valeur=valeur):
                self.assertEqual(adresses.normaliser_domaine(valeur), "")
                self.assertEqual(adresses.urls_suite(valeur), {app_id: "" for app_id in URLS})
                self.assertEqual(adresses.url_retour_oidc("fabhome", valeur), "")

    def test_domaine_simple(self):
        self.assertEqual(adresses.urls_suite("mawheart.fr"), URLS)

    def test_domaine_avec_point_final(self):
        self.assertEqual(adresses.normaliser_domaine("mawheart.fr."), "mawheart.fr")
        self.assertEqual(adresses.urls_suite("mawheart.fr."), URLS)

    def test_domaine_avec_schema_et_slash(self):
        self.assertEqual(
            adresses.normaliser_domaine("https://MawHeart.fr/accueil"), "mawheart.fr"
        )
        self.assertEqual(adresses.urls_suite("https://mawheart.fr/"), URLS)

    def test_sous_domaine_deja_present_n_est_pas_double(self):
        self.assertEqual(
            adresses.url_app("fabhome", "fabhome.mawheart.fr"),
            "https://fabhome.mawheart.fr",
        )
        self.assertEqual(
            adresses.url_app("fabtrack", "fabtrack.mawheart.fr"),
            "https://fabtrack.mawheart.fr",
        )
        # Un autre prefixe reste un prefixe du domaine de base.
        self.assertEqual(
            adresses.url_app("pretgo", "fabsuite.mawheart.fr"),
            "https://pretgo.fabsuite.mawheart.fr",
        )

    def test_fabhome_prend_fabhome_et_garde_l_ancien_nom(self):
        # Nouvelle adresse deduite pour FabHome ; les quatre autres ne changent pas.
        self.assertEqual(
            adresses.url_app("fabhome", "mawheart.fr"),
            "https://fabhome.mawheart.fr",
        )
        # Ancien nom encore valable, pour les liens deja partages.
        self.assertEqual(
            adresses.ancienne_url_app("fabhome", "mawheart.fr"),
            "https://fabsuite.mawheart.fr",
        )
        self.assertEqual(adresses.ancienne_url_app("fabtrack", "mawheart.fr"), "")
        # Une valeur deja prefixee par l'ancien nom ne produit pas de double prefixe.
        self.assertEqual(
            adresses.url_app("fabhome", "fabsuite.mawheart.fr"),
            "https://fabhome.mawheart.fr",
        )
        self.assertEqual(
            adresses.ancienne_url_app("fabhome", "fabsuite.mawheart.fr"),
            "https://fabsuite.mawheart.fr",
        )

    def test_valeur_invalide_refusee(self):
        for valeur in (
            "192.168.1.10",
            "localhost",
            "maw heart.fr",
            "mawheart..fr",
            "-mawheart.fr",
            "mawheart.fr_autre",
        ):
            with self.subTest(valeur=valeur):
                self.assertEqual(adresses.normaliser_domaine(valeur), "")

    def test_port_et_chemin_sont_ignores(self):
        self.assertEqual(adresses.normaliser_domaine("mawheart.fr:3001"), "mawheart.fr")

    def test_url_de_retour_oidc(self):
        self.assertEqual(
            adresses.url_retour_oidc("fabhome", "mawheart.fr"),
            "https://fabhome.mawheart.fr/oidc/callback",
        )
        self.assertEqual(
            adresses.url_retour_oidc("pretgo", "mawheart.fr", "retour"),
            "https://pretgo.mawheart.fr/retour",
        )

    def test_validation_accepte_un_nom_simple_ou_des_sous_domaines(self):
        for valeur in ("", "   ", None, "mawheart.fr", "fablab.mawheart.fr", "MawHeart.fr."):
            with self.subTest(valeur=valeur):
                self.assertEqual(adresses.erreur_domaine(valeur), "")

    def test_validation_refuse_schema_chemin_et_espace(self):
        for valeur in ("https://mawheart.fr", "http://mawheart.fr", "mawheart.fr/", "mawheart.fr/accueil", "maw heart.fr", "mawheart.fr:3001"):
            with self.subTest(valeur=valeur):
                message = adresses.erreur_domaine(valeur)
                self.assertTrue(message, valeur)
        self.assertIn("http://", adresses.erreur_domaine("https://mawheart.fr"))
        self.assertIn("/", adresses.erreur_domaine("mawheart.fr/accueil"))
        self.assertIn("espace", adresses.erreur_domaine("maw heart.fr"))

    def test_validation_refuse_une_ip_et_un_nom_sans_point(self):
        for valeur in ("192.168.1.10", "localhost", "mawheart..fr"):
            with self.subTest(valeur=valeur):
                self.assertTrue(adresses.erreur_domaine(valeur))

    def test_oidc_deduit_l_url_de_retour(self):
        oidc = _charger_oidc()
        env = {
            "FABSUITE_OIDC_ENABLED": "1",
            "FABSUITE_OIDC_ISSUER": "https://auth.example/realms/test",
            "FABSUITE_OIDC_CLIENT_ID": "fabhome",
            "FABSUITE_APP_ID": "fabhome",
            "FABSUITE_DOMAINE": "mawheart.fr",
        }
        config = oidc.configuration_depuis_env(env)
        self.assertIsNotNone(config)
        self.assertEqual(config.redirect_url, "https://fabhome.mawheart.fr/oidc/callback")

    def test_oidc_url_ecrite_a_la_main_garde_la_priorite(self):
        oidc = _charger_oidc()
        env = {
            "FABSUITE_OIDC_ENABLED": "1",
            "FABSUITE_OIDC_ISSUER": "https://auth.example/realms/test",
            "FABSUITE_OIDC_CLIENT_ID": "fabhome",
            "FABSUITE_OIDC_REDIRECT_URL": "https://ecrit.example/oidc/callback",
            "FABSUITE_APP_ID": "fabhome",
            "FABSUITE_DOMAINE": "mawheart.fr",
        }
        self.assertEqual(
            oidc.configuration_depuis_env(env).redirect_url,
            "https://ecrit.example/oidc/callback",
        )

    def test_oidc_sans_domaine_ni_url_reste_inactif(self):
        oidc = _charger_oidc()
        env = {
            "FABSUITE_OIDC_ENABLED": "1",
            "FABSUITE_OIDC_ISSUER": "https://auth.example/realms/test",
            "FABSUITE_OIDC_CLIENT_ID": "fabhome",
            "FABSUITE_APP_ID": "fabhome",
            "FABSUITE_DOMAINE": "",
        }
        self.assertIsNone(oidc.configuration_depuis_env(env))


class JournalDeSanteTest(unittest.TestCase):
    def _rapport(self, env_text, hote="serveur.ecole"):
        return build_health_report(env_text=env_text, hote=hote)

    def test_domaine_affiche_les_cinq_adresses(self):
        controle = _controle(
            self._rapport("FABSUITE_DOMAINE=mawheart.fr\n"), "adresses"
        )
        self.assertEqual(controle["state"], "ok")
        for url in URLS.values():
            self.assertIn(url, controle["detail"])

    def test_variable_vide_affiche_le_repli_local(self):
        controle = _controle(self._rapport(""), "adresses")
        self.assertEqual(controle["state"], "info")
        self.assertIn("http://serveur.ecole:3001", controle["detail"])
        self.assertIn("http://serveur.ecole:5590", controle["detail"])
        self.assertNotIn("https://", controle["detail"])

    def test_fichier_illisible_demande_une_verification(self):
        rapport = build_health_report(
            env_text="",
            env_error="fabsuite-ubuntu.env illisible",
            hote="serveur.ecole",
        )
        controle = _controle(rapport, "adresses")
        self.assertEqual(controle["state"], "attention")
        self.assertNotIn("http://serveur.ecole", controle["detail"])

    def test_domaine_invalide_demande_une_correction(self):
        controle = _controle(
            self._rapport("FABSUITE_DOMAINE=192.168.1.10\n"), "adresses"
        )
        self.assertEqual(controle["state"], "attention")
        self.assertNotIn("https://", controle["detail"])


class CoherenceFichiersTest(unittest.TestCase):
    def test_les_cinq_copies_sont_identiques(self):
        source = (ROOT / "fabsuite_adresses.py").read_bytes()
        for relative in COPIES:
            with self.subTest(copie=relative):
                self.assertEqual((ROOT / relative).read_bytes(), source)

    def test_aucune_ip_en_dur_dans_une_url_de_configuration(self):
        for chemin in COMPOSES:
            with self.subTest(fichier=chemin.name):
                trouve = IP_DANS_URL.search(chemin.read_text(encoding="utf-8"))
                self.assertIsNone(
                    trouve, f"{chemin.name} contient une IP dans une URL : {trouve}"
                )

    def test_chaque_compose_transmet_domaine_et_identite(self):
        attendu = {
            "docker-compose.yml": ["fabhome", "fabtrack", "pretgo", "fabboard", "fabinventory"],
            "FabHome/docker-compose.yml": ["fabhome"],
            "Fabtrack/docker-compose.yml": ["fabtrack"],
            "PretGo/docker-compose.yml": ["pretgo"],
            "FabBoard/docker-compose.yml": ["fabboard"],
            "FabInventory/docker-compose.yml": ["fabinventory"],
            "FabInventory/FabInventory/docker-compose.yml": ["fabinventory"],
        }
        for relative, app_ids in attendu.items():
            texte = (ROOT / relative).read_text(encoding="utf-8")
            with self.subTest(compose=relative):
                self.assertIn("FABSUITE_DOMAINE", texte)
                self.assertIn("${FABSUITE_DOMAINE:-}", texte)
                for app_id in app_ids:
                    # Forme mapping (`FABSUITE_APP_ID: x`) ou liste (`- FABSUITE_APP_ID=x`).
                    self.assertRegex(texte, rf"FABSUITE_APP_ID[=:] ?{app_id}\b")


if __name__ == "__main__":
    unittest.main()
