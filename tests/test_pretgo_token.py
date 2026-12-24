"""Tests du jeton partagé PretGo/FabBoard géré automatiquement.

Couvre l'initialiseur local, la règle « ne jamais régénérer », la propagation
Compose du jeton et des variables OIDC, l'étape non bloquante du GUI local et le
helper serveur.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts.ensure_pretgo_token import (  # noqa: E402
    TOKEN_ENV_VAR,
    ensure_pretgo_token,
)

from support_env import BASH, exiger_shell_posix  # noqa: E402


class EnsurePretgoTokenTests(unittest.TestCase):
    def test_genere_un_jeton_hexadecimal_si_absent(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            env_file.write_text("FLASK_SECRET_KEY=test\n", encoding="utf-8")

            token, created = ensure_pretgo_token(env_file)

            self.assertTrue(created)
            self.assertRegex(token, r"^[0-9a-f]{64}$")
            contenu = env_file.read_text(encoding="utf-8")
            self.assertIn(f"{TOKEN_ENV_VAR}={token}", contenu)
            self.assertIn("FLASK_SECRET_KEY=test", contenu)

    def test_ne_regenere_jamais_un_jeton_existant(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            original = "PRETGO_API_TOKEN=jeton-personnalise\nAUTRE=valeur\n"
            env_file.write_text(original, encoding="utf-8")

            token, created = ensure_pretgo_token(env_file)

            self.assertFalse(created)
            self.assertEqual(token, "jeton-personnalise")
            self.assertEqual(env_file.read_text(encoding="utf-8"), original)

    def test_remplace_une_valeur_vide_sans_toucher_aux_fins_de_ligne(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            env_file.write_bytes(
                b"FLASK_SECRET_KEY=test\r\nPRETGO_API_TOKEN=\r\nAUTRE=1\r\n"
            )

            token, created = ensure_pretgo_token(env_file)

            self.assertTrue(created)
            data = env_file.read_bytes()
            self.assertNotIn(b"\r\r\n", data)
            self.assertIn(f"PRETGO_API_TOKEN={token}".encode(), data)
            self.assertTrue(data.endswith(b"\r\n"))

    def test_une_seule_affectation_est_ecrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            env_file.write_text(
                "PRETGO_API_TOKEN=\nAUTRE=1\nPRETGO_API_TOKEN=\n",
                encoding="utf-8",
            )

            token, created = ensure_pretgo_token(env_file)

            self.assertTrue(created)
            contenu = env_file.read_text(encoding="utf-8")
            affectations = [
                ligne
                for ligne in contenu.splitlines()
                if ligne.startswith(f"{TOKEN_ENV_VAR}=")
            ]
            self.assertEqual(affectations, [f"{TOKEN_ENV_VAR}={token}"])

    def test_cree_le_fichier_si_absent(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"

            token, created = ensure_pretgo_token(env_file)

            self.assertTrue(created)
            self.assertIn(
                f"{TOKEN_ENV_VAR}={token}",
                env_file.read_text(encoding="utf-8"),
            )


class ComposeAndWorkflowTests(unittest.TestCase):
    OIDC_SERVICES = {
        "fabhome": "FABHOME",
        "fabtrack": "FABTRACK",
        "pretgo": "PRETGO",
        "fabboard": "FABBOARD",
        "fabinventory": "FABINVENTORY",
    }

    @staticmethod
    def _environnement_du_service(compose_path, service):
        """Lit les clés `environment:` d'un service sans dépendre de PyYAML."""
        texte = Path(compose_path).read_text(encoding="utf-8")
        bloc = re.search(
            rf"^  {re.escape(service)}:\s*$(.*?)(?=^  [A-Za-z0-9_-]+:\s*$|\Z)",
            texte,
            re.MULTILINE | re.DOTALL,
        )
        if bloc is None:
            raise AssertionError(f"service {service} absent de {compose_path}")
        environnement = {}
        for ligne in bloc.group(1).splitlines():
            declaration = re.match(r"^      ([A-Z0-9_]+):\s*(.*?)\s*$", ligne)
            if declaration:
                environnement[declaration.group(1)] = declaration.group(2)
        return environnement

    def _attendu_oidc(self, prefixe):
        secret = f"${{{prefixe}_OIDC_CLIENT_SECRET:-${{FABSUITE_OIDC_CLIENT_SECRET:-}}}}"
        return {
            "FABSUITE_OIDC_ENABLED": "${FABSUITE_OIDC_ENABLED:-}",
            "FABSUITE_OIDC_ISSUER": "${FABSUITE_OIDC_ISSUER:-}",
            "FABSUITE_OIDC_CLIENT_ID": f"${{{prefixe}_OIDC_CLIENT_ID:-}}",
            "FABSUITE_OIDC_CLIENT_SECRET": secret,
            "FABSUITE_OIDC_REDIRECT_URL": f"${{{prefixe}_OIDC_REDIRECT_URL:-}}",
            "FABSUITE_OIDC_ADMIN_GROUP": "${FABSUITE_OIDC_ADMIN_GROUP:-}",
        }

    def test_le_compose_racine_transmet_le_meme_jeton_aux_deux_services(self):
        compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
        occurrences = re.findall(
            r"PRETGO_API_TOKEN:\s*\$\{PRETGO_API_TOKEN:-\}", compose
        )
        self.assertGreaterEqual(len(occurrences), 2)
        self.assertIn("pretgo:", compose)
        self.assertIn("fabboard:", compose)
        for app in ("PretGo", "FabBoard"):
            app_compose = (ROOT / app / "docker-compose.yml").read_text(
                encoding="utf-8"
            )
            self.assertIn("PRETGO_API_TOKEN", app_compose)

    def test_les_composes_transmettent_oidc_par_service_avec_defauts_vides(self):
        for service, prefixe in self.OIDC_SERVICES.items():
            environnement = self._environnement_du_service(
                ROOT / "docker-compose.yml", service
            )
            for cle, valeur in self._attendu_oidc(prefixe).items():
                self.assertEqual(environnement.get(cle), valeur, f"{service}: {cle}")

        applications = {
            "FabHome": ("fabhome", "FABHOME"),
            "Fabtrack": ("fabtrack", "FABTRACK"),
            "PretGo": ("pretgo", "PRETGO"),
            "FabBoard": ("fabboard", "FABBOARD"),
        }
        for application, (service, prefixe) in applications.items():
            environnement = self._environnement_du_service(
                ROOT / application / "docker-compose.yml", service
            )
            for cle, valeur in self._attendu_oidc(prefixe).items():
                self.assertEqual(
                    environnement.get(cle), valeur, f"{application}: {cle}"
                )

        for chemin in (
            ROOT / "docker-compose.yml",
            ROOT / "FabInventory" / "docker-compose.yml",
        ):
            fabinventory = self._environnement_du_service(chemin, "fabinventory")
            for cle, valeur in self._attendu_oidc("FABINVENTORY").items():
                self.assertEqual(
                    fabinventory.get(cle), valeur, f"{chemin}: fabinventory: {cle}"
                )

    def test_les_exemples_env_documentent_oidc_par_application(self):
        communes = {
            "FABSUITE_OIDC_ENABLED": "1",
            "FABSUITE_OIDC_ISSUER": "https://auth.example.org/realms/fablab",
            "FABSUITE_OIDC_CLIENT_SECRET": "change-me",
            "FABSUITE_OIDC_ADMIN_GROUP": "fablab-admins",
        }
        paires = {
            "FABHOME": ("fabhome", "https://fabhome.example.org/oidc/callback"),
            "FABTRACK": ("fabtrack", "https://fabtrack.example.org/oidc/callback"),
            "PRETGO": ("pretgo", "https://pretgo.example.org/oidc/callback"),
            "FABBOARD": ("fabboard", "https://fabboard.example.org/oidc/callback"),
            "FABINVENTORY": (
                "fabinventory",
                "https://fabinventory.example.org/oidc/callback",
            ),
        }
        applications = {
            "FabHome": "FABHOME",
            "Fabtrack": "FABTRACK",
            "PretGo": "PRETGO",
            "FabBoard": "FABBOARD",
        }

        exemples = [(ROOT / ".env.example", set(paires))]
        exemples += [
            (ROOT / application / ".env.example", {prefixe})
            for application, prefixe in applications.items()
        ]
        exemples.append((ROOT / "fabsuite-ubuntu.env.example", set(paires)))

        for chemin, prefixes in exemples:
            contenu = chemin.read_text(encoding="utf-8")
            for cle, valeur in communes.items():
                self.assertIn(f"# {cle}={valeur}", contenu, f"{chemin}: {cle}")
            for prefixe in prefixes:
                client, url = paires[prefixe]
                self.assertIn(
                    f"# {prefixe}_OIDC_CLIENT_ID={client}", contenu, f"{chemin}: {prefixe}"
                )
                self.assertIn(
                    f"# {prefixe}_OIDC_REDIRECT_URL={url}", contenu, f"{chemin}: {prefixe}"
                )

    def test_le_gui_local_initialise_le_jeton_avant_compose(self):
        from deploy_core import DeploymentMode, Operation, WorkflowContext, build_workflow

        for operation in (Operation.INSTALL, Operation.UPDATE):
            steps = build_workflow(
                operation, WorkflowContext(mode=DeploymentMode.LOCAL)
            )
            self.assertEqual(steps[0].step_id, "local-secret-key")
            self.assertEqual(steps[1].step_id, "local-pretgo-token")
            self.assertIn("ensure_pretgo_token.py", steps[1].command)
            self.assertFalse(steps[1].stop_on_failure)
            self.assertEqual(steps[2].step_id, "local-up")


class HelperTokenTests(unittest.TestCase):
    """Le helper serveur applique la même règle sur son .env partagé."""

    @classmethod
    def setUpClass(cls):
        exiger_shell_posix()

    def _run_repair_env(self, env_content: str):
        with tempfile.TemporaryDirectory() as tmp:
            racine = Path(tmp)
            env_file = racine / "fabsuite-ubuntu.env"
            env_file.write_text(env_content, encoding="utf-8")

            faux_bin = racine / "bin"
            faux_bin.mkdir()
            docker = faux_bin / "docker"
            docker.write_text(
                "#!/usr/bin/env bash\n"
                'if [[ "$1" == "compose" && "$2" == "version" ]]; then exit 0; fi\n'
                "exit 1\n",
                encoding="utf-8",
            )
            docker.chmod(0o755)

            env = os.environ.copy()
            env["PATH"] = f"{faux_bin}:{env['PATH']}"
            env["HOME"] = str(racine / "home")
            env["NON_INTERACTIVE"] = "1"
            processus = subprocess.run(
                [
                    BASH,
                    str(ROOT / "fabsuite-ubuntu.sh"),
                    "repair-env",
                    "--env-file",
                    str(env_file),
                ],
                cwd=ROOT,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=60,
            )
            self.assertEqual(
                processus.returncode,
                0,
                processus.stdout + processus.stderr,
            )
            return env_file.read_text(encoding="utf-8")

    def _env_content(self, token: str = "") -> str:
        return "\n".join(
            (
                "GIT_REPO_URL=https://github.com/fablabloritz-coder/Fablab-Suite.git",
                "GIT_BRANCH=main",
                "APPS=\"FabHome Fabtrack PretGo FabBoard FabInventory\"",
                "FLASK_SECRET_KEY=test-secret",
                f"PRETGO_API_TOKEN={token}",
                "",
            )
        )

    def test_le_helper_genere_puis_conserve_le_jeton(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / "fabsuite-ubuntu.env"
            # Le helper est exécuté avec un INSTALL_DIR explicite pour ne pas
            # dépendre du dépôt courant.
            content = self._env_content() + f"INSTALL_DIR={Path(tmp) / 'suite'}\n"
            env_file.write_text(content, encoding="utf-8")

            faux_bin = Path(tmp) / "bin"
            faux_bin.mkdir()
            docker = faux_bin / "docker"
            docker.write_text(
                "#!/usr/bin/env bash\n"
                'if [[ "$1" == "compose" && "$2" == "version" ]]; then exit 0; fi\n'
                "exit 1\n",
                encoding="utf-8",
            )
            docker.chmod(0o755)
            env = os.environ.copy()
            env["PATH"] = f"{faux_bin}:{env['PATH']}"
            env["HOME"] = str(Path(tmp) / "home")
            env["NON_INTERACTIVE"] = "1"

            def run():
                return subprocess.run(
                    [
                        BASH,
                        str(ROOT / "fabsuite-ubuntu.sh"),
                        "repair-env",
                        "--env-file",
                        str(env_file),
                    ],
                    cwd=ROOT,
                    env=env,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    timeout=60,
                )

            premier = run()
            self.assertEqual(
                premier.returncode, 0, premier.stdout + premier.stderr
            )
            contenu = env_file.read_text(encoding="utf-8")
            trouve = re.search(
                rf"^{TOKEN_ENV_VAR}=([0-9a-f]{{64}})$", contenu, re.MULTILINE
            )
            self.assertIsNotNone(trouve, contenu)
            token = trouve.group(1)

            second = run()
            self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
            contenu_apres = env_file.read_text(encoding="utf-8")
            self.assertIn(f"{TOKEN_ENV_VAR}={token}", contenu_apres)

    def test_le_helper_genere_si_la_variable_est_absente(self):
        contenu = self._run_repair_env(
            self._env_content().replace(f"{TOKEN_ENV_VAR}=\n", "")
        )
        self.assertRegex(
            contenu, rf"(?m)^{TOKEN_ENV_VAR}=[0-9a-f]{{64}}$"
        )

    def test_le_helper_respecte_une_valeur_modifiee(self):
        contenu = self._run_repair_env(self._env_content("valeur-choisie"))
        self.assertIn(f"{TOKEN_ENV_VAR}=valeur-choisie", contenu)
        self.assertNotRegex(
            contenu, rf"^{TOKEN_ENV_VAR}=[0-9a-f]{{64}}$"
        )


if __name__ == "__main__":
    unittest.main()
