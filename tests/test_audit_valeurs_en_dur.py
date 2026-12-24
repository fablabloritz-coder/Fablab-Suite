"""Tests anti-doublon de l'audit des valeurs en dur du GUI.

Ils verifient que les listes derivees des modules restent identiques au
registre `fabsuite_modes.APPS`, que le frontend garde un seul registre
d'applications, et que les valeurs techniques centralisees ne divergent pas.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

import fabsuite_bascule
import fabsuite_beta
import fabsuite_demarrage
import fabsuite_health
import fabsuite_keycloak
import fabsuite_modes as modes
import fabsuite_repairs

ROOT = Path(__file__).resolve().parent.parent


class RegistreUniqueTests(unittest.TestCase):
    def test_app_dossiers_viennent_du_registre(self):
        self.assertEqual(
            modes.APP_DOSSIERS,
            {app["id"]: app["dossier"] for app in modes.APPS},
        )
        self.assertEqual(modes.APP_IDS, tuple(app["id"] for app in modes.APPS))
        self.assertEqual(sum(1 for _ in modes.APP_IDS), 5)

    def test_fabtrack_affiche_avec_un_t_majuscule_et_dossier_inchange(self):
        self.assertEqual(modes.APP_LABELS["fabtrack"], "FabTrack")
        self.assertEqual(modes.APP_LABELS_KEYCLOAK["fabtrack"], "FabTrack")
        self.assertEqual(modes.APP_JOURNAUX_DEFAUT, "FabTrack")
        # Les noms techniques gardent la casse du dossier et des variables.
        self.assertEqual(modes.APP_DOSSIERS["fabtrack"], "Fabtrack")
        self.assertEqual(
            fabsuite_bascule.VERSION_FICHIER["fabtrack"][0], "Fabtrack"
        )
        app = next(a for a in modes.APPS if a["id"] == "fabtrack")
        self.assertEqual(app["dossier"], "Fabtrack")
        self.assertEqual(app["sous_domaine"], "fabtrack")
        self.assertEqual(app["env_prefix"], "FABTRACK")
        self.assertNotIn("Fabtrack", modes.APP_LABELS.values())
        self.assertEqual(modes.libelle_app("Fabtrack"), "FabTrack")
        self.assertEqual(modes.libelle_app("fabtrack"), "FabTrack")
        self.assertEqual(modes.dossier_app("FabTrack"), "Fabtrack")
        self.assertEqual(modes.libelle_app("inconnue"), "")

    def test_ports_et_libelles_derives(self):
        self.assertEqual(
            fabsuite_repairs.APP_LABELS, dict(modes.APP_LABELS)
        )
        self.assertEqual(fabsuite_repairs.APP_IDS, modes.APP_IDS)
        self.assertEqual(
            fabsuite_repairs.DEFAULT_PORTS,
            {
                app_id: defaut
                for app_id, (_cle, defaut) in modes.PORTS_PAR_APP.items()
            },
        )
        self.assertEqual(
            fabsuite_demarrage.APPS,
            tuple(
                (
                    app["id"],
                    app["label"],
                    app["port_key"],
                    app["port"],
                    modes.APP_VERSION_FILES[app["id"]],
                )
                for app in modes.APPS
            ),
        )

    def test_plage_tls_derivee_des_ports_tls(self):
        self.assertEqual(modes.plage_ports_tls(), "3443 à 3447")
        self.assertEqual(
            sorted(modes.PORTS_TLS.values()), [3443, 3444, 3445, 3446, 3447]
        )

    def test_oide_et_memoire_suivent_le_registre(self):
        attendus = ("FABSUITE_OIDC_ISSUER",) + tuple(
            f"{app['env_prefix']}_OIDC_{suffixe}"
            for app in modes.APPS
            for suffixe in ("CLIENT_ID", "CLIENT_SECRET", "REDIRECT_URL")
        )
        self.assertEqual(fabsuite_health.OIDC_REQUIRED, attendus)
        self.assertEqual(
            fabsuite_health.MEMORY_LIMIT_VARS,
            {app["id"]: f"{app['env_prefix']}_MEM_LIMIT" for app in modes.APPS},
        )

    def test_bascule_et_beta_partagent_les_fichiers(self):
        self.assertEqual(fabsuite_bascule.APPS, modes.APP_IDS)
        self.assertEqual(fabsuite_bascule.DONNEES, modes.APP_DONNEES)
        self.assertEqual(
            fabsuite_bascule.SCHEMA_FICHIER, dict(modes.APP_SCHEMA_FILES)
        )
        self.assertEqual(
            fabsuite_bascule.VERSION_FICHIER,
            {
                app_id: (modes.APP_DOSSIERS[app_id], chemin)
                for app_id, chemin in modes.APP_VERSION_FILES.items()
            },
        )
        self.assertEqual(fabsuite_beta.DATA_PATHS, dict(modes.APP_DATA_PATHS))
        self.assertEqual(
            fabsuite_beta.CONTAINER_URLS,
            (
                "FABHOME_URL",
                "FABTRACK_URL",
                "PRETGO_URL",
                "FABBOARD_URL",
                "FABINVENTORY_URL",
            ),
        )
        self.assertEqual(
            fabsuite_beta.OIDC_PREFIXES,
            (
                "FABSUITE_OIDC_",
                "FABHOME_OIDC_",
                "FABTRACK_OIDC_",
                "PRETGO_OIDC_",
                "FABBOARD_OIDC_",
                "FABINVENTORY_OIDC_",
            ),
        )

    def test_keycloak_garde_ses_alias_du_registre(self):
        self.assertEqual(fabsuite_keycloak.CONTAINER_KC, modes.CONTAINER_KEYCLOAK)
        self.assertEqual(
            fabsuite_keycloak.CONTAINER_DB, modes.CONTAINER_KEYCLOAK_DB
        )
        self.assertEqual(
            fabsuite_keycloak.COMPOSE_KEYCLOAK_FILE,
            modes.FICHIER_COMPOSE_KEYCLOAK,
        )
        self.assertEqual(fabsuite_keycloak.PORT_DEFAUT, modes.KEYCLOAK_PORT_DEFAUT)
        self.assertIn(
            "${KEYCLOAK_DB_IMAGE:-postgres:16-alpine}",
            fabsuite_keycloak.COMPOSE_KEYCLOAK_CONTENU,
        )
        self.assertIn("--http-port=8080", fabsuite_keycloak.COMPOSE_KEYCLOAK_CONTENU)


class FrontendUniqueTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = (ROOT / "web/js/app.js").read_text(encoding="utf-8")
        cls.html = (ROOT / "web/index.html").read_text(encoding="utf-8")

    def test_registre_js_synchronise_avec_python(self):
        bloc = re.search(
            r"const FABSUITE_APPS = \[(.*?)\];", self.js, re.S
        )
        self.assertIsNotNone(bloc)
        entrees = re.findall(
            r'\{ id: "([^"]+)", prefix: "([^"]+)", label: "([^"]+)", '
            r'oidcLabel: "([^"]+)", port: (\d+) \}',
            bloc.group(1),
        )
        self.assertEqual(len(entrees), 5)
        for entree, app in zip(entrees, modes.APPS):
            with self.subTest(app=app["id"]):
                self.assertEqual(
                    entree,
                    (
                        app["id"],
                        app["env_prefix"],
                        app["label"],
                        app["label"],
                        str(app["port"]),
                    ),
                )
                self.assertNotEqual(app["label"], "Fabtrack")

    def test_une_seule_liste_js_d_applications(self):
        self.assertNotIn('fabhome: "FabHome"', self.js)
        self.assertEqual(self.js.count("const FABSUITE_APPS = ["), 1)
        self.assertNotIn('["fabhome", "fabtrack"', self.js)

    def test_placeholder_oidc_construit_depuis_le_registre(self):
        self.assertIn("FABSUITE_OIDC_CALLBACK_PATH = \"/oidc/callback\"", self.js)
        self.assertIn("exempleIssuer()", self.js)
        self.assertNotIn("http://192.168.1.65:5555/oidc/callback", self.js)

    def test_html_liste_apps_generee_par_js(self):
        self.assertNotIn('<option value="FabHome">', self.html)
        self.assertIn("interface v2.68", self.html)
        self.assertIn('id="sidebarVersion">v2.68<', self.html)
        self.assertNotIn('id="sshLogsApp" value="Fabtrack"', self.html)
        self.assertIn("ex: FabTrack ou FabInventory", self.html)
        self.assertIn("ouvre FabTrack et PretGo", self.html)
        self.assertNotIn("ouvre Fabtrack", self.html)

    @unittest.skipUnless(shutil.which("node"), "node introuvable")
    def test_helper_dom_genere_les_listes_d_applications(self):
        driver = ROOT / "tests/js/audit_helpers_check.js"
        proc = subprocess.run(
            [shutil.which("node"), str(driver), str(ROOT / "web/js/app.js")],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        resultat = json.loads(proc.stdout)
        self.assertEqual(
            [option["value"] for option in resultat["options"]],
            [app["label"] for app in modes.APPS],
        )
        self.assertEqual(
            [option["text"] for option in resultat["options"]],
            [app["label"] for app in modes.APPS],
        )
        self.assertEqual(
            [option["value"] for option in resultat["options"] if option["selected"]],
            ["FabTrack"],
        )
        self.assertEqual(resultat["localLogs"], "FabTrack")
        self.assertEqual(resultat["sshLogs"], "FabTrack")
        self.assertEqual(resultat["logsAncien"], "FabTrack")


class ScriptsCentralisesTests(unittest.TestCase):
    def test_tls_ports_check_derive_du_registre(self):
        source = (ROOT / "scripts/tls_ports_check.py").read_text(encoding="utf-8")
        self.assertIn("import fabsuite_modes as modes", source)
        self.assertNotIn("DEFAULT_PORTS = (80, 443, 3443", source)


class RapportAuditTests(unittest.TestCase):
    def test_le_rapport_existe_et_couvre_les_trois_cas(self):
        rapport = (ROOT / "docs/AUDIT-VALEURS-EN-DUR.md").read_text(
            encoding="utf-8"
        )
        for marqueur in ("(a)", "(b)", "(c)", "| Fichier"):
            self.assertIn(marqueur, rapport)


if __name__ == "__main__":
    unittest.main()
