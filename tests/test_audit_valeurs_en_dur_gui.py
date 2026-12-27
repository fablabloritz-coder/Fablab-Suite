"""Tests anti-derive de l'audit des valeurs en dur du GUI du lanceur.

Le GUI (Python, JS, page HTML) et son bootstrap PowerShell lisent les memes
identifiants techniques. Ces tests figent la synchronisation entre
`fabsuite_modes.py`, `fabsuite_ssh_gui.py`, `web/js/app.js`,
`web/index.html`, `suite_admin.py` et `run_fabsuite_ssh.ps1`.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import types
import unittest
from pathlib import Path

# Stubs avant import du GUI, comme les autres tests racine : evite que
# `_ensure_package` installe le vrai `eel` en CI (expose global).
if "eel" not in sys.modules:
    eel_stub = types.ModuleType("eel")
    eel_stub.expose = lambda fonction: fonction
    sys.modules["eel"] = eel_stub
if "paramiko" not in sys.modules:
    sys.modules["paramiko"] = types.ModuleType("paramiko")

import fabsuite_keycloak
import fabsuite_modes as modes
import fabsuite_ssh_gui as gui
import suite_admin

ROOT = Path(__file__).resolve().parent.parent


class GuiPythonTests(unittest.TestCase):
    def test_constantes_partagees_avec_les_modules(self):
        self.assertEqual(gui.CONFIG_PATH.name, modes.FICHIER_CONFIG_GUI)
        self.assertEqual(modes.SOUS_DOSSIER_SECOURS_LANCEUR, "secours-hors-ligne")
        self.assertEqual(modes.MANIFESTE_SECOURS_LANCEUR, "secours.json")
        self.assertEqual(gui.CACHE_SCHEMA_LANCEUR, modes.CACHE_SCHEMA_LANCEUR)
        self.assertFalse(hasattr(gui, "CACHE_CORE_FILES"))
        self.assertEqual(gui.GUI_INSTANCE_MUTEX_NAME, modes.GUI_MUTEX_NAME)
        self.assertEqual(gui.SUITE_ADMIN_API_MARKER, modes.SUITE_ADMIN_CAPACITES)
        self.assertEqual(
            suite_admin.SUITE_ADMIN_CAPABILITIES, modes.SUITE_ADMIN_CAPACITES
        )
        self.assertEqual(
            gui.OFFSITE_HEURE_DEFAUT, modes.HEURE_COPIE_HORS_SITE_DEFAUT
        )
        self.assertEqual(gui.LOCAL_WORKSPACE_ENV, modes.ENV_LOCAL_WORKSPACE)
        self.assertEqual(gui.CLE_SSH_NOM, modes.CLE_SSH_NOM)
        self.assertEqual(gui.CLE_SSH_PUB_NOM, modes.CLE_SSH_NOM + ".pub")

    def test_urls_et_raccourci_utilisent_le_script_central(self):
        for canal in ("stable", "beta"):
            self.assertTrue(
                gui.url_script_lanceur(canal).endswith("/" + modes.SCRIPT_LANCEUR)
            )
        analyse = gui.analyser_raccourci_lanceur(
            {
                "TargetPath": "powershell.exe",
                "Arguments": "-NoProfile -Command & '"
                + gui.url_script_lanceur("beta")
                + "' -Update",
                "WorkingDirectory": str(Path.home()),
            },
            "beta",
            str(Path.home()),
        )
        self.assertFalse(analyse["needs_repair"], analyse)

    def test_socket_docker_et_ports_depuis_modes(self):
        self.assertIn(modes.SOCKETS_DOCKER[0], gui.DOCKER_DISTANT)
        self.assertEqual(
            gui.DOCKER_DISTANT,
            'if [ -z "${DOCKER_HOST:-}" ] && [ -S /run/snap.docker/docker.sock ]; '
            "then export DOCKER_HOST=unix:///run/snap.docker/docker.sock; fi; ",
        )
        self.assertEqual(modes.PORT_HTTP_DEFAUT, 80)
        self.assertEqual(modes.PORT_HTTPS_DEFAUT, 443)

    def test_plus_de_litteraux_corriges_dans_le_gui(self):
        source = (ROOT / "fabsuite_ssh_gui.py").read_text(encoding="utf-8")
        for interdit in (
            '"run_fabsuite_ssh.ps1"',
            "/run/snap.docker/docker.sock ]; then",
            "unix:///run/snap.docker/docker.sock; ",
            '"fabsuite_ed25519"',
            '"fabsuite_ed25519.pub"',
            '"compte-secours-v2"',
            '"/etc/caddy/custom/cert.pem"',
            '"/etc/caddy/custom/key.pem"',
            '"/fabsuite/poste/activer?poste="',
            '"FabLab Suite.lnk"',
            '"fabsuite.ico"',
            '"$HOME/backup-fabsuite"',
            '"FABSUITE_LAUNCH_CHANNEL"',
            '"FABSUITE_COMPTOIR_DIR"',
            '"FABSUITE_UPDATE_ALLOW_UNVERIFIED_BACKUP=1"',
            '"cache-manifest.json"',
            '".fabsuite_ssh_gui.json"',
        ):
            self.assertNotIn(interdit, source)
        for attendu in (
            "modes.SCRIPT_LANCEUR",
            "modes.PORT_HTTP_DEFAUT",
            "modes.PORT_HTTPS_DEFAUT",
            "modes.SOCKETS_DOCKER[0]",
            "modes.SOCKET_DOCKER_DEFAUT",
            "modes.SUITE_ADMIN_CAPACITES",
            "modes.CHEMIN_CERT_LOCAL",
            "modes.CHEMIN_KEY_LOCAL",
            "modes.CHEMIN_ACTIVATION_POSTE",
            "modes.SCRIPT_COMPTOIR_ADMIN",
            "modes.DOSSIER_BACKUP_HORS_SITE",
        ):
            self.assertIn(attendu, source)


class FrontendGuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = (ROOT / "web/js/app.js").read_text(encoding="utf-8")
        cls.html = (ROOT / "web/index.html").read_text(encoding="utf-8")

    def _constante(self, nom):
        trouve = re.search(
            r"const " + re.escape(nom) + r" = ([^;]+);", self.js
        )
        self.assertIsNotNone(trouve, nom)
        return trouve.group(1)

    def test_constantes_js_synchronisees_avec_python(self):
        self.assertEqual(
            self._constante("FABSUITE_REALM_DEFAUT"),
            f'"{modes.KEYCLOAK_REALM_DEFAUT}"',
        )
        self.assertEqual(
            self._constante("FABSUITE_ENV_FILE"), f'"{modes.FICHIER_ENV}"'
        )
        self.assertEqual(
            self._constante("FABSUITE_HELPER_SCRIPT"), f'"{modes.SCRIPT_HELPER}"'
        )
        self.assertEqual(
            self._constante("FABSUITE_STABLE_DIR"),
            f'"$HOME/{modes.DOSSIER_STABLE_NOM}"',
        )
        self.assertEqual(
            self._constante("FABSUITE_BETA_DIR"),
            f'"$HOME/{modes.DOSSIER_BETA_NOM}"',
        )
        self.assertEqual(
            self._constante("FABSUITE_PORT_OFFSET_BETA"),
            str(modes.PORT_OFFSET_BETA),
        )
        self.assertEqual(
            self._constante("FABSUITE_OFFSITE_HEURE_DEFAUT"),
            f'"{modes.HEURE_COPIE_HORS_SITE_DEFAUT}"',
        )
        self.assertEqual(
            self._constante("FABSUITE_CLE_SSH_NOM"), f'"{modes.CLE_SSH_NOM}"'
        )
        self.assertEqual(
            self._constante("FABSUITE_EXEMPLE_KEYCLOAK_PORT"),
            str(modes.KEYCLOAK_PORT_DEFAUT),
        )
        self.assertEqual(
            self._constante("FABSUITE_OIDC_CALLBACK_PATH"),
            f'"{modes.CHEMIN_RETOUR_OIDC}"',
        )

    def test_html_fallbacks_synchronises(self):
        self.assertIn(
            f'<input type="text" class="form-control form-control-sm" '
            f'id="remoteDir" value="{modes.DOSSIER_DISTANT_DEFAUT}">',
            self.html,
        )
        self.assertIn('id="simpleDomainePortsBeta"', self.html)
        ports_beta = ", ".join(
            str(app["port"] + modes.PORT_OFFSET_BETA) for app in modes.APPS[:-1]
        ) + " et " + str(modes.APPS[-1]["port"] + modes.PORT_OFFSET_BETA)
        self.assertIn(f'id="simpleDomainePortsBeta">{ports_beta}<', self.html)
        self.assertIn(
            f'id="betaDirLabel">$HOME/{modes.DOSSIER_BETA_NOM}<', self.html
        )
        self.assertIn(
            f'id="offsiteHour" value="{modes.HEURE_COPIE_HORS_SITE_DEFAUT}"',
            self.html,
        )
        self.assertIn(f"<title>{gui.APP_TITLE}</title>", self.html)

    def test_keycloak_garde_les_constantes_du_module(self):
        self.assertEqual(
            modes.KEYCLOAK_PORT_DEFAUT, fabsuite_keycloak.PORT_DEFAUT
        )

    @unittest.skipUnless(shutil.which("node"), "node introuvable")
    def test_dom_genere_ports_beta_et_dossier_beta(self):
        driver = ROOT / "tests/js/audit_gui_check.js"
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
        ports = [str(app["port"] + modes.PORT_OFFSET_BETA) for app in modes.APPS]
        attendu = ", ".join(ports[:-1]) + " et " + ports[-1]
        self.assertEqual(resultat["portsBeta"], attendu)
        self.assertEqual(
            resultat["dossierBeta"], "$HOME/" + modes.DOSSIER_BETA_NOM
        )
        self.assertEqual(
            resultat["heureDefaut"], modes.HEURE_COPIE_HORS_SITE_DEFAUT
        )
        self.assertEqual(resultat["cleSsh"], modes.CLE_SSH_NOM)


class PowerShellSyncTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.script = (ROOT / "run_fabsuite_ssh.ps1").read_text(encoding="ascii")

    def test_bootstrap_alignes_sur_modes(self):
        self.assertIn(f'$guiMutexName = "{modes.GUI_MUTEX_NAME}"', self.script)
        self.assertIn(
            f'Join-Path $env:LOCALAPPDATA "{modes.DOSSIER_CACHE_LANCEUR}"',
            self.script,
        )
        self.assertIn(
            f'Join-Path $appRoot "{modes.SOUS_DOSSIER_SECOURS_LANCEUR}"',
            self.script,
        )
        self.assertIn(
            f'Join-Path $fallbackRoot "{modes.MANIFESTE_SECOURS_LANCEUR}"',
            self.script,
        )
        self.assertIn(
            f"$cacheSchemaVersion = {modes.CACHE_SCHEMA_LANCEUR}", self.script
        )

        for cle in (
            modes.ENV_LOCAL_WORKSPACE,
            modes.ENV_LAUNCH_CHANNEL,
            modes.ENV_LAUNCH_SOURCE,
            modes.ENV_LAUNCH_VERSION,
        ):
            self.assertIn(cle, self.script)
        self.assertNotIn("FABSUITE_LAUNCH_LOCAL_IGNORED", self.script)
        self.assertFalse(hasattr(modes, "ENV_LAUNCH_LOCAL_IGNORED"))

    def test_script_reste_ascii_sans_bom(self):
        octets = (ROOT / "run_fabsuite_ssh.ps1").read_bytes()
        self.assertFalse(octets.startswith(b"\xef\xbb\xbf"))
        octets.decode("ascii")

    def test_plus_de_cache_du_lanceur_dans_le_gui(self):
        gui = (ROOT / "fabsuite_ssh_gui.py").read_text(encoding="utf-8")
        for retire in (
            "analyser_cache_lanceur",
            "repair_launcher_cache",
            "_cache_gui_dossier",
            "CACHE_CORE_FILES",
            "cache-manifest.json",
            "launch_local_ignored",
            "ENV_LAUNCH_LOCAL_IGNORED",
        ):
            self.assertNotIn(retire, gui)


class RapportAuditGuiTests(unittest.TestCase):
    def test_le_rapport_existe_et_donne_les_comptes(self):
        rapport = (ROOT / "docs/AUDIT-VALEURS-EN-DUR-GUI.md").read_text(
            encoding="utf-8"
        )
        for marqueur in ("| Fichier", "corrigés", "laissés", "PowerShell"):
            self.assertIn(marqueur, rapport)


if __name__ == "__main__":
    unittest.main()
