"""Tests de la generation des scripts shell et des fichiers Compose.

Verifie que les valeurs viennent de ``fabsuite_deploiement.py`` (derive de
``fabsuite_modes``), que les fichiers versionnes correspondent aux modeles,
que l'apercu ne modifie rien, que ``--check`` echoue sur un ecart et que
``--apply`` regenere le fichier attendu.
"""

from __future__ import annotations

import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import fabsuite_deploiement as deploiement  # noqa: E402
import fabsuite_health  # noqa: E402
import fabsuite_keycloak  # noqa: E402
import fabsuite_modes as modes  # noqa: E402
from scripts.generer_deploiement import (  # noqa: E402
    CIBLES,
    GenerationError,
    main,
    plan_generation,
    rendre_modele,
)


class SourceUniqueTests(unittest.TestCase):
    def test_applications_derivees_du_registre_des_modes(self):
        self.assertEqual(deploiement.APP_IDS, modes.APP_IDS)
        self.assertEqual(
            deploiement.APP_PORTS,
            {app["id"]: app["port"] for app in modes.APPS},
        )
        self.assertEqual(
            deploiement.APP_PORTS,
            {
                "fabhome": 3001,
                "fabtrack": 5555,
                "pretgo": 5000,
                "fabboard": 5580,
                "fabinventory": 5590,
            },
        )
        self.assertEqual(
            deploiement.APP_TLS_PORTS,
            {
                "fabhome": 3443,
                "fabtrack": 3444,
                "pretgo": 3445,
                "fabboard": 3446,
                "fabinventory": 3447,
            },
        )
        self.assertEqual(
            deploiement.APP_CONTAINER_PORTS["fabhome"], 3000
        )

    def test_valeurs_de_deploiement_inchangees(self):
        self.assertEqual(deploiement.HELPER_VERSION, "2026-12-30-sauvegarde-root-v53")
        self.assertEqual(deploiement.SCRIPT_HELPER, "fabsuite-ubuntu.sh")
        self.assertEqual(deploiement.SCRIPT_BETA, "fabsuite_beta.sh")
        self.assertEqual(deploiement.FICHIER_COMPOSE, "docker-compose.yml")
        self.assertEqual(
            deploiement.FICHIER_COMPOSE_KEYCLOAK,
            "docker-compose.keycloak.yml",
        )
        self.assertEqual(deploiement.IMAGE_CADDY, "caddy:2.11.9-alpine")
        self.assertEqual(
            deploiement.IMAGE_KEYCLOAK, "quay.io/keycloak/keycloak:26.0"
        )
        self.assertEqual(deploiement.IMAGE_POSTGRES, "postgres:16-alpine")
        self.assertEqual(deploiement.KEYCLOAK_PORT, "8080")
        self.assertEqual(deploiement.SUBNET_STABLE, "10.83.0.0/24")
        self.assertEqual(deploiement.TRUSTED_PROXIES, "10.83.0.0/16")
        self.assertEqual(
            deploiement.SUBNETS_BETA_APPS,
            {
                "fabhome": "10.83.21.0/24",
                "fabtrack": "10.83.22.0/24",
                "pretgo": "10.83.23.0/24",
                "fabboard": "10.83.24.0/24",
                "fabinventory": "10.83.25.0/24",
            },
        )
        self.assertEqual(deploiement.REPO_URL, modes.DEPOT_GIT_URL)
        self.assertEqual(
            deploiement.REPO_URL_BETA,
            "https://github.com/fablabloritz-coder/FabLab-Suite.git",
        )

    def test_modules_runtime_synchronises_avec_la_source(self):
        self.assertEqual(
            fabsuite_keycloak.IMAGE_KC_DEFAUT, deploiement.IMAGE_KEYCLOAK
        )
        self.assertEqual(
            fabsuite_keycloak.IMAGE_DB_DEFAUT, deploiement.IMAGE_POSTGRES
        )
        self.assertEqual(
            fabsuite_keycloak.PORT_DEFAUT, deploiement.KEYCLOAK_PORT
        )
        self.assertEqual(
            fabsuite_keycloak.ADMIN_CONSOLE_DEFAUT,
            deploiement.KEYCLOAK_ADMIN_UTILISATEUR,
        )
        self.assertEqual(
            fabsuite_keycloak.SERVICE_DB, deploiement.KEYCLOAK_DB_SERVICE
        )
        self.assertEqual(
            fabsuite_health.TRUSTED_PROXIES_DEFAULT,
            deploiement.TRUSTED_PROXIES,
        )
        self.assertEqual(
            fabsuite_health.TRUSTED_PROXIES_ANCIENS,
            set(deploiement.TRUSTED_PROXIES_ANCIENS),
        )

    def test_compose_keycloak_runtime_egal_au_fichier_genere(self):
        contenu = fabsuite_keycloak.COMPOSE_KEYCLOAK_CONTENU.replace(
            "\r\n", "\n"
        ).strip()
        fichier = (ROOT / "keycloak" / deploiement.FICHIER_COMPOSE_KEYCLOAK).read_text(
            encoding="utf-8"
        ).replace("\r\n", "\n").strip()
        self.assertEqual(contenu, fichier)
        for fragment in (
            deploiement.jetons()["KC_DB_NOM_FRAGMENT"],
            deploiement.jetons()["KC_DB_USER_FRAGMENT"],
            deploiement.jetons()["KC_DB_PASSWORD_FRAGMENT"],
            deploiement.jetons()["KC_ADMIN_USER_FRAGMENT"],
            deploiement.jetons()["KC_ADMIN_PASSWORD_FRAGMENT"],
        ):
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, contenu)


class JetonsEtModelesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.jetons = deploiement.jetons()
        cls.modeles = {
            chemin: (ROOT / "scripts" / "modeles" / modele).read_text(
                encoding="utf-8"
            )
            for chemin, modele in CIBLES
        }

    def test_jetons_uniques_et_tous_utilises(self):
        self.assertEqual(len(self.jetons), len(set(self.jetons.values())))
        utilises = set()
        for texte in self.modeles.values():
            utilises.update(re.findall(r"@@([A-Z][A-Z0-9_]*)@@", texte))
        self.assertEqual(utilises, set(self.jetons))
        self.assertGreaterEqual(len(self.jetons), 200)

    def test_les_modeles_ne_contiennent_plus_les_valeurs_centralisees(self):
        texte = "\n".join(self.modeles.values())
        for valeur in (
            "FabHome",
            "fabhome",
            "3001",
            "TLS_PORT_FABHOME=3443",
            "fabsuite-admin-agent-beta",
            "caddy:2.11.9-alpine",
            "quay.io/keycloak/keycloak:26.0",
            "postgres:16-alpine",
            "10.83.0.0/24",
            "fabsuite-ubuntu.env",
            "fabsuite-ubuntu.sh",
        ):
            with self.subTest(valeur=valeur):
                self.assertNotIn(valeur, texte)

    def test_gabarits_outils_ont_logging_et_env_exemple(self):
        for outil in ("glitchtip", "dozzle", "healthchecks", "beszel", "diun"):
            with self.subTest(outil=outil):
                compose = (ROOT / "outils" / outil / "docker-compose.yml").read_text(
                    encoding="utf-8"
                )
                for attendu in ("logging:", "max-size:", "max-file:"):
                    self.assertIn(attendu, compose)
                exemple = (ROOT / "outils" / outil / ".env.example").read_text(
                    encoding="utf-8"
                )
                for variable in set(re.findall(r"\$\{([A-Z][A-Z0-9_]*)", compose)):
                    self.assertIn(variable, exemple)

    def test_rendu_refuse_un_jeton_inconnu(self):
        with self.assertRaises(GenerationError):
            rendre_modele("port=@@JETON_INCONNU@@", self.jetons)

    def test_fichiers_versionnes_alignes_sur_les_modeles(self):
        self.assertEqual(len(CIBLES), 23)
        plan = plan_generation(ROOT)
        self.assertEqual(plan.ecarts, ())
        for cible in plan.cibles:
            self.assertTrue(cible.existe, cible.chemin)

    def test_check_detecte_un_changement_de_la_source(self):
        jetons = dict(self.jetons)
        jetons["APP_PORT_FABHOME"] = "3999"
        with mock.patch.object(deploiement, "jetons", return_value=jetons):
            plan = plan_generation(ROOT)
        chemins = {cible.chemin for cible in plan.ecarts}
        self.assertIn("docker-compose.yml", chemins)
        self.assertIn("fabsuite-ubuntu.sh", chemins)

    def test_scripts_shell_syntaxe_valide(self):
        bash = shutil.which("bash")
        if not bash:
            self.skipTest("bash introuvable")
        for script in (deploiement.SCRIPT_HELPER, deploiement.SCRIPT_BETA):
            with self.subTest(script=script):
                proc = subprocess.run(
                    [bash, "-n", str(ROOT / script)],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    timeout=30,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)


class GenerationCliTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        shutil.copytree(
            ROOT / "scripts" / "modeles", self.root / "scripts" / "modeles"
        )
        for chemin, _modele in CIBLES:
            source = ROOT / chemin
            destination = self.root / chemin
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)

    def _run(self, *args: str) -> tuple[int, str, str]:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = main(["--root", str(self.root), *args])
        return code, stdout.getvalue(), stderr.getvalue()

    def _drift_compose(self) -> tuple[Path, bytes]:
        chemin = self.root / "docker-compose.tls-acme.yml"
        avant = chemin.read_bytes()
        sep = b"\r\n" if b"\r\n" in avant else b"\n"
        chemin.write_bytes(avant + b"# derive manuelle" + sep)
        return chemin, avant

    def test_apercu_montre_l_ecart_sans_ecrire(self):
        chemin, avant = self._drift_compose()
        code, sortie, erreur = self._run()
        self.assertEqual(code, 0, erreur)
        self.assertIn("[ECART] docker-compose.tls-acme.yml", sortie)
        self.assertIn("derive manuelle", sortie)
        self.assertEqual(chemin.read_bytes(), avant + (
            b"# derive manuelle\r\n"
            if b"\r\n" in avant
            else b"# derive manuelle\n"
        ))

    def test_check_echoue_sur_ecart(self):
        chemin, avant = self._drift_compose()
        apres = chemin.read_bytes()
        code, sortie, _erreur = self._run("--check")
        self.assertEqual(code, 1)
        self.assertIn("[ECART] docker-compose.tls-acme.yml", sortie)
        self.assertEqual(chemin.read_bytes(), apres)

    def test_apply_regenere_le_fichier_attendu(self):
        chemin, avant = self._drift_compose()
        code, sortie, erreur = self._run("--apply")
        self.assertEqual(code, 0, erreur)
        self.assertIn("[ECRIT] docker-compose.tls-acme.yml", sortie)
        self.assertEqual(chemin.read_bytes(), avant)
        code, sortie, _erreur = self._run("--check")
        self.assertEqual(code, 0, sortie)

    def test_apply_cree_un_fichier_absent(self):
        chemin = self.root / "PretGo" / "docker-compose.dev.yml"
        avant = chemin.read_bytes()
        chemin.unlink()
        code, sortie, erreur = self._run("--apply")
        self.assertEqual(code, 0, erreur)
        self.assertIn("[ECRIT] PretGo/docker-compose.dev.yml", sortie)
        self.assertEqual(
            chemin.read_text(encoding="utf-8").replace("\r\n", "\n"),
            avant.decode("utf-8").replace("\r\n", "\n"),
        )

    def test_jeton_inconnu_dans_un_modele_echoue(self):
        modele = self.root / "scripts" / "modeles" / "docker-compose.yml.in"
        modele.write_text(
            modele.read_text(encoding="utf-8") + "\n# @@INCONNU@@\n",
            encoding="utf-8",
        )
        code, _sortie, erreur = self._run("--check")
        self.assertEqual(code, 1)
        self.assertIn("Jeton inconnu", erreur)

    def test_cible_non_utf8_echoue_proprement(self):
        chemin = self.root / "docker-compose.tls-acme.yml"
        chemin.write_bytes(b"\xff\xfe")
        code, _sortie, erreur = self._run("--check")
        self.assertEqual(code, 1)
        self.assertIn("non UTF-8", erreur)

    @unittest.skipIf(os.name == "nt", "mode executable POSIX")
    def test_apply_cree_un_script_executable(self):
        chemin = self.root / "fabsuite_beta.sh"
        chemin.unlink()
        code, _sortie, erreur = self._run("--apply")
        self.assertEqual(code, 0, erreur)
        self.assertTrue(chemin.stat().st_mode & 0o111)


if __name__ == "__main__":
    unittest.main()
