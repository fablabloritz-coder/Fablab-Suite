"""Entretien : le vrai script `fabsuite-ubuntu.sh` reconnait ses quatre actions.

Le lanceur envoie `maintenance-timer-status`, `entretien-analyse`,
`entretien-appliquer` et `install-maintenance-timer`. Un test qui simule la
reponse du helper ne voit pas qu'un nom manque dans le parseur bash : ici le
script est lance pour de vrai, avec un dossier temporaire, et chaque nom doit
produire sa sortie attendue. Un nom inconnu doit echouer (code 1), jamais
afficher l'aide avec le code 0.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from support_env import exiger_shell_posix  # noqa: E402
FICHIERS = ("fabsuite-ubuntu.sh", "fabsuite-ubuntu.env.example", "suite_entretien.py")
SUDO_STUB = (
    "#!/bin/sh\n"
    'if [ "$1" = "-n" ]; then shift; fi\n'
    'if [ "$1" = "-S" ]; then shift 2; fi\n'
    'exec "$@"\n'
)
DOCKER_STUB = (
    "#!/bin/sh\n"
    'if [ "$1" = "image" ] && [ "$2" = "prune" ]; then\n'
    '  echo "Total reclaimed space: 0B"\n'
    "  exit 0\n"
    "fi\n"
    "exit 0\n"
)


class HelperEntretienReelTest(unittest.TestCase):
    """Lance le script bash lui-meme, jamais une reponse simulee."""

    def setUp(self):
        # Script Ubuntu : chemins POSIX et python3 reel requis.
        exiger_shell_posix()
        self.bash = shutil.which("bash")
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.script_dir = self.base / "repo"
        self.script_dir.mkdir()
        for nom in FICHIERS:
            shutil.copy2(ROOT / nom, self.script_dir / nom)
        self.home = self.base / "home"
        self.home.mkdir()
        self.backups = self.home / "backup-fabsuite"
        self.unites = self.base / "systemd"
        self.unites.mkdir()
        self.bin = self.base / "bin"
        self.bin.mkdir()
        # Stubs : sudo sans privilege, systemctl muet, docker qui ne touche a
        # rien (jamais de prune reel sur la machine qui execute les tests).
        for nom, contenu in (
            ("sudo", SUDO_STUB),
            ("systemctl", "#!/bin/sh\nexit 0\n"),
            ("docker", DOCKER_STUB),
        ):
            chemin = self.bin / nom
            chemin.write_text(contenu, encoding="utf-8")
            chemin.chmod(0o755)

    def _lancer(self, *args):
        env = os.environ.copy()
        env["HOME"] = str(self.home)
        env["FABSUITE_BACKUP_DIR"] = str(self.backups)
        env["FABSUITE_SYSTEMD_UNIT_DIR"] = str(self.unites)
        env["PATH"] = str(self.bin) + os.pathsep + env.get("PATH", "")
        return subprocess.run(
            [self.bash, str(self.script_dir / "fabsuite-ubuntu.sh"), *args],
            capture_output=True,
            text=True,
            timeout=120,
            env=env,
        )

    def _sortie(self, resultat):
        return resultat.stdout + resultat.stderr

    def _rapport(self, resultat):
        """Derniere ligne JSON du module d'entretien, telle que le lit le lanceur."""
        for ligne in reversed((resultat.stdout or "").splitlines()):
            texte = ligne.strip()
            if texte.startswith("{") and texte.endswith("}"):
                return json.loads(texte)
        self.fail("Rapport JSON de l'entretien absent : " + self._sortie(resultat))

    def test_maintenance_timer_status_reconnu(self):
        resultat = self._lancer("maintenance-timer-status")

        self.assertEqual(resultat.returncode, 0, self._sortie(resultat))
        self.assertNotIn("FabLab Suite - Ubuntu helper", self._sortie(resultat))
        self.assertIn(
            "[helper] version=", resultat.stdout
        )
        self.assertIn("action=maintenance-timer-status", resultat.stdout)
        self.assertIn("[maintenance-timer] backup_dir=", resultat.stdout)
        self.assertIn(
            "[maintenance-timer] calendar=Sun *-*-* 04:00:00", resultat.stdout
        )
        self.assertIn("[maintenance-timer] installed=", resultat.stdout)

    def test_entretien_analyse_reconnu_et_ne_supprime_rien(self):
        resultat = self._lancer("entretien-analyse")
        sortie = self._sortie(resultat)

        self.assertNotIn("FabLab Suite - Ubuntu helper", sortie)
        self.assertIn("action=entretien-analyse", resultat.stdout)
        self.assertIn("[entretien] mode=analyse code=", resultat.stdout)
        self.assertIn(resultat.returncode, (0, 3), sortie)
        rapport = self._rapport(resultat)
        self.assertEqual(rapport["mode"], "analyse")
        self.assertEqual(rapport["snapshots"]["purgers"], [])
        self.assertFalse((self.backups / "entretien.state").exists())

    def test_entretien_appliquer_reconnu_et_ecrit_son_etat(self):
        resultat = self._lancer("entretien-appliquer")
        sortie = self._sortie(resultat)

        self.assertNotIn("FabLab Suite - Ubuntu helper", sortie)
        self.assertIn("action=entretien-appliquer", resultat.stdout)
        self.assertIn("[entretien] mode=appliquer code=", resultat.stdout)
        self.assertIn(resultat.returncode, (0, 3), sortie)
        rapport = self._rapport(resultat)
        self.assertEqual(rapport["mode"], "appliquer")
        etat = self.backups / "entretien.state"
        self.assertTrue(etat.is_file(), sortie)
        self.assertEqual(
            json.loads(etat.read_text(encoding="utf-8"))["mode"], "appliquer"
        )

    def test_install_maintenance_timer_reconnu_et_pose_les_unites(self):
        resultat = self._lancer("install-maintenance-timer")
        sortie = self._sortie(resultat)

        self.assertEqual(resultat.returncode, 0, sortie)
        self.assertNotIn("FabLab Suite - Ubuntu helper", sortie)
        self.assertIn("action=install-maintenance-timer", resultat.stdout)
        self.assertIn("[maintenance-timer] installe et active", sortie)
        timer = self.unites / "fabsuite-maintenance.timer"
        service = self.unites / "fabsuite-maintenance.service"
        self.assertTrue(timer.is_file(), sortie)
        self.assertTrue(service.is_file(), sortie)
        self.assertIn("OnCalendar=Sun *-*-* 04:00:00", timer.read_text(encoding="utf-8"))

    def test_nom_inconnu_echoue_au_lieu_d_afficher_l_aide(self):
        resultat = self._lancer("action-bidon")

        self.assertEqual(resultat.returncode, 1, self._sortie(resultat))
        self.assertIn("unknown argument 'action-bidon'", resultat.stderr)
        self.assertNotIn("FabLab Suite - Ubuntu helper", self._sortie(resultat))

    def test_logs_garde_son_argument_positionnel(self):
        # Seul `logs <app>` accepte encore un mot apres l'action : le parseur
        # ne doit pas casser cette forme en devenant strict.
        resultat = self._lancer("logs", "Fabtrack", "--help")

        self.assertEqual(resultat.returncode, 0, self._sortie(resultat))
        self.assertNotIn("unknown argument", resultat.stderr)


if __name__ == "__main__":
    unittest.main()
