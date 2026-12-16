"""L'agent des mots de passe monte les vrais dossiers de donnees des apps.

Sur le serveur, le fichier d'environnement donne des chemins relatifs au
dossier de chaque application (`FABHOME_DATA_PATH=./data`,
`FABINVENTORY_DATA_PATH=./docker-data/data`). Le helper lance les
applications depuis leur dossier (`with_repo`), mais `suite-admin` depuis la
racine : sans resolution, l'agent montait `<install>/data` (vide, root:root),
prenait root pour proprietaire de la socket et les cinq applications en uid
100 voyaient « L'agent des mots de passe n'est pas installe sur le serveur ».

Ce test lance le vrai `fabsuite-ubuntu.sh` avec un faux Docker qui enregistre
l'environnement recu par `docker compose ... up -d suite-admin`.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from support_env import BASH, exiger_shell_posix

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "fabsuite-ubuntu.sh"

FAUX_DOCKER = '''#!/usr/bin/env python3
import json
import os
import sys

CLES = (
    "FABHOME_DATA_PATH",
    "FABTRACK_DATA_PATH",
    "PRETGO_DATA_PATH",
    "FABBOARD_DATA_PATH",
    "FABINVENTORY_DATA_PATH",
)
args = sys.argv[1:]
if args[:1] == ["info"]:
    print("27.0.0")
    sys.exit(0)
if args[:2] == ["compose", "version"]:
    print("Docker Compose version v2.29.0")
    sys.exit(0)
if args[:1] == ["compose"]:
    journal = os.environ.get("FAKE_DOCKER_JOURNAL")
    if journal:
        with open(journal, "a", encoding="utf-8") as sortie:
            sortie.write(
                json.dumps(
                    {
                        "args": args,
                        "env": {cle: os.environ.get(cle, "") for cle in CLES},
                    }
                )
                + "\\n"
            )
    print("Container fabsuite-admin-agent Running")
    sys.exit(0)
if args[:1] == ["ps"]:
    sys.exit(0)
sys.exit(0)
'''


class AgentCheminsDonneesTest(unittest.TestCase):
    def setUp(self):
        exiger_shell_posix()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve()
        self.home = self.root / "home"
        self.install = self.home / "fablab-suite"
        self.work = self.root / "script"
        self.bin = self.root / "bin"
        self.install.mkdir(parents=True)
        self.work.mkdir()
        self.bin.mkdir()
        shutil.copy2(SCRIPT, self.work / "fabsuite-ubuntu.sh")
        self.docker = self.bin / "docker"
        self.docker.write_text(FAUX_DOCKER, encoding="utf-8")
        self.docker.chmod(0o755)
        self.journal = self.root / "docker-compose.jsonl"
        for app, rel in (
            ("FabHome", "data"),
            ("Fabtrack", "docker-data/data"),
            ("PretGo", "docker-data/data"),
            ("FabBoard", "docker-data/data"),
            ("FabInventory", "docker-data/data"),
        ):
            (self.install / app / rel).mkdir(parents=True)
        self.env_file = self.work / "fabsuite-ubuntu.env"

    def _ecrire_env(self, lignes_sup=()):
        lignes = [
            "GIT_REPO_URL=https://github.com/fablabloritz-coder/Fablab-Suite.git",
            "GIT_BRANCH=main",
            f"INSTALL_DIR={self.install}",
            'APPS="FabHome Fabtrack PretGo FabBoard FabInventory"',
            f"FABSUITE_DOCKER_HOST=unix://{self.root / 'docker.sock'}",
            "FLASK_SECRET_KEY=cle-de-test",
            "FABSUITE_SESSION_SECRET=session-de-test",
        ]
        lignes.extend(lignes_sup)
        self.env_file.write_text("\n".join(lignes) + "\n", encoding="utf-8")

    def _lancer(self, action="start"):
        env = os.environ.copy()
        env["HOME"] = str(self.home)
        env["PATH"] = f"{self.bin}:{env.get('PATH', '')}"
        env["TMPDIR"] = str(self.root)
        env["NON_INTERACTIVE"] = "1"
        env["FAKE_DOCKER_JOURNAL"] = str(self.journal)
        for cle in (
            "FABHOME_DATA_PATH",
            "FABTRACK_DATA_PATH",
            "PRETGO_DATA_PATH",
            "FABBOARD_DATA_PATH",
            "FABINVENTORY_DATA_PATH",
        ):
            env.pop(cle, None)
        return subprocess.run(
            [BASH, str(self.work / "fabsuite-ubuntu.sh"), action],
            capture_output=True,
            text=True,
            timeout=120,
            cwd=str(self.work),
            env=env,
        )

    def _appel_agent(self):
        self.assertTrue(
            self.journal.exists(),
            "docker compose n'a pas ete appele par le helper",
        )
        appels = [
            json.loads(ligne)
            for ligne in self.journal.read_text(encoding="utf-8").splitlines()
            if ligne.strip()
        ]
        agents = [
            appel
            for appel in appels
            if "up" in appel["args"]
            and appel["args"][-1:] == ["suite-admin"]
        ]
        self.assertEqual(len(agents), 1, appels)
        return agents[0]

    def test_chemins_relatifs_resolus_depuis_le_dossier_de_l_app(self):
        self._ecrire_env(
            [
                "FABHOME_DATA_PATH=./data",
                "FABTRACK_DATA_PATH=./docker-data/data",
                "FABINVENTORY_DATA_PATH=./docker-data/data",
            ]
        )

        resultat = self._lancer()

        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
        appel = self._appel_agent()
        attendus = {
            "FABHOME_DATA_PATH": self.install / "FabHome" / "data",
            "FABTRACK_DATA_PATH": self.install / "Fabtrack" / "docker-data" / "data",
            "PRETGO_DATA_PATH": self.install / "PretGo" / "docker-data" / "data",
            "FABBOARD_DATA_PATH": self.install / "FabBoard" / "docker-data" / "data",
            "FABINVENTORY_DATA_PATH": self.install
            / "FabInventory"
            / "docker-data"
            / "data",
        }
        for cle, attendu in attendus.items():
            self.assertEqual(appel["env"][cle], str(attendu), cle)
        self.assertNotEqual(
            appel["env"]["FABHOME_DATA_PATH"], str(self.install / "data")
        )
        self.assertNotIn(
            "FabInventory/FabInventory", appel["env"]["FABINVENTORY_DATA_PATH"]
        )
        # Le fichier d'environnement garde ses valeurs relatives pour les apps.
        contenu = self.env_file.read_text(encoding="utf-8")
        self.assertIn("FABHOME_DATA_PATH=./data", contenu)
        self.assertIn("FABINVENTORY_DATA_PATH=./docker-data/data", contenu)
        self.assertNotIn(f"FABHOME_DATA_PATH={self.install}", contenu)

    def test_chemin_absolu_legacy_conserve(self):
        legacy = self.root / "ancien" / "FabHome" / "data"
        legacy.mkdir(parents=True)
        self._ecrire_env([f"FABHOME_DATA_PATH={legacy}"])

        resultat = self._lancer()

        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
        appel = self._appel_agent()
        self.assertEqual(appel["env"]["FABHOME_DATA_PATH"], str(legacy))

    def test_action_admin_agent_resout_les_memes_chemins(self):
        self._ecrire_env(
            [
                "FABHOME_DATA_PATH=./data",
                "FABINVENTORY_DATA_PATH=./docker-data/data",
            ]
        )

        resultat = self._lancer("admin-agent")

        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
        appel = self._appel_agent()
        self.assertEqual(
            appel["env"]["FABHOME_DATA_PATH"],
            str(self.install / "FabHome" / "data"),
        )
        self.assertEqual(
            appel["env"]["FABINVENTORY_DATA_PATH"],
            str(self.install / "FabInventory" / "docker-data" / "data"),
        )

    def test_update_relance_l_agent_avec_le_helper_du_depot(self):
        # Le helper qui tourne vient du dossier des scripts (avant git pull).
        # Si le depot livre une version plus recente, c'est elle qui relance
        # l'agent, sinon un ancien helper remettrait le mauvais montage.
        script = SCRIPT.read_text(encoding="utf-8")
        debut = script.index("run_update() {")
        bloc = script[debut : script.index("\nrun_logs() {", debut)]
        self.assertIn('helper_repo="${INSTALL_DIR}/fabsuite-ubuntu.sh"', bloc)
        self.assertIn("admin-agent --env-file", bloc)
        self.assertIn("admin-agent)", script)
        self.assertIn("run_admin_agent()", script)


class ComposeRacineFabInventoryTest(unittest.TestCase):
    def test_compose_racine_ne_double_plus_le_dossier_fabinventory(self):
        compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
        self.assertNotIn("FabInventory/FabInventory/docker-data/data", compose)
        self.assertIn(
            "${FABINVENTORY_DATA_PATH:-./FabInventory/docker-data/data}:/data",
            compose,
        )
        self.assertIn(
            "${FABINVENTORY_DATA_PATH:-./FabInventory/docker-data/data}"
            ":/suite-data/fabinventory",
            compose,
        )
        exemple = (ROOT / ".env.example").read_text(encoding="utf-8")
        self.assertNotIn("FabInventory/FabInventory/docker-data/data", exemple)
        self.assertIn(
            "# FABINVENTORY_DATA_PATH=./FabInventory/docker-data/data", exemple
        )


if __name__ == "__main__":
    unittest.main()
