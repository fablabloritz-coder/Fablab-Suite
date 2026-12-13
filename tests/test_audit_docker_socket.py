"""Audit serveur : socket Docker et rapport degrade, sans vrai moteur.

Le helper vise le socket que les autres actions utilisent deja. Si le moteur
reste injoignable, l'audit doit rendre les sections non Docker et sortir en 0,
au lieu de propager l'erreur de `docker ps`.
"""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import tempfile
import unittest
from pathlib import Path

from support_env import BASH, exiger_shell_posix

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "fabsuite-ubuntu.sh"


class AuditDockerSocketTest(unittest.TestCase):
    def setUp(self):
        exiger_shell_posix()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.installer = self.root / "installer"
        self.installer.mkdir()
        shutil.copy2(SCRIPT, self.installer / "fabsuite-ubuntu.sh")
        self.install = self.root / "install"
        self.install.mkdir()
        self.backups = self.root / "backups"
        self.backups.mkdir()
        self.units = self.root / "units"
        self.units.mkdir()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.log = self.root / "docker.log"
        self._ecrire_faux_docker()
        self._ecrire_faux_outils()
        self.env_file = self.installer / "fabsuite-ubuntu.env"
        self._ecrire_env()

    def _ecrire_faux_docker(self):
        script = self.bin / "docker"
        script.write_text(
            "#!/usr/bin/env bash\n"
            'printf \'%s\\n\' "${DOCKER_HOST:-}" >> "${FAUX_LOG:?}"\n'
            'case "$1" in\n'
            "  info)\n"
            '    if [[ "${FAUX_DOCKER_OK:-0}" == "1" ]]; then\n'
            "      printf '27.0.0\\n'\n"
            "      exit 0\n"
            "    fi\n"
            '    echo "failed to connect to the docker API at ${DOCKER_HOST:-unix:///var/run/docker.sock}; '
            'check if the path is correct and if the daemon is running: dial unix '
            '${DOCKER_HOST#unix://}: connect: no such file or directory" >&2\n'
            "    exit 1\n"
            "    ;;\n"
            "  ps)\n"
            '    if [[ "${FAUX_DOCKER_OK:-0}" == "1" ]]; then\n'
            "      printf 'NAMES\\tSTATUS\\tPORTS\\n'\n"
            "      exit 0\n"
            "    fi\n"
            "    exit 1\n"
            "    ;;\n"
            "  context)\n"
            '    if [[ -n "${FAUX_CONTEXTE:-}" ]]; then\n'
            '      if [[ "${3:-}" == "--format" ]]; then\n'
            '        printf \'%s\\n\' "$FAUX_CONTEXTE"\n'
            "      else\n"
            '        printf \'[{"Endpoints":{"docker":{"Host":"%s"}}}]\' "$FAUX_CONTEXTE"\n'
            "      fi\n"
            "      exit 0\n"
            "    fi\n"
            "    exit 1\n"
            "    ;;\n"
            "  compose)\n"
            "    exit 0\n"
            "    ;;\n"
            "  inspect|exec)\n"
            "    exit 1\n"
            "    ;;\n"
            "esac\n"
            "exit 0\n",
            encoding="utf-8",
        )
        script.chmod(0o755)

    def _ecrire_faux_outils(self):
        for nom, contenu in (
            ("curl", "#!/bin/sh\nexit 1\n"),
            ("ss", "#!/bin/sh\nexit 0\n"),
            ("sudo", '#!/usr/bin/env bash\nif [[ "${1:-}" == "-n" ]]; then shift; fi\nif [[ "${1:-}" == "-S" ]]; then shift; fi\nexec "$@"\n'),
        ):
            chemin = self.bin / nom
            chemin.write_text(contenu, encoding="utf-8")
            chemin.chmod(0o755)

    def _ecrire_env(self, docker_host: str = ""):
        lignes = [
            "GIT_REPO_URL=https://github.com/fablabloritz-coder/Fablab-Suite.git",
            f"INSTALL_DIR={self.install}",
            f"FABSUITE_BACKUP_DIR={self.backups}",
            f"FABSUITE_SYSTEMD_UNIT_DIR={self.units}",
        ]
        if docker_host:
            lignes.append(f"DOCKER_HOST={docker_host}")
        self.env_file.write_text("\n".join(lignes) + "\n", encoding="utf-8")

    def _lancer(self, **environ):
        env = os.environ.copy()
        env["PATH"] = f"{self.bin}:{env['PATH']}"
        env["HOME"] = str(self.root / "home")
        env["NON_INTERACTIVE"] = "1"
        env["FAUX_LOG"] = str(self.log)
        env["FAUX_DOCKER_OK"] = "1"
        env.pop("DOCKER_HOST", None)
        env.pop("FABSUITE_DOCKER_SOCKETS", None)
        env.pop("XDG_RUNTIME_DIR", None)
        env.update(environ)
        return subprocess.run(
            [
                BASH,
                str(self.installer / "fabsuite-ubuntu.sh"),
                "audit",
                "--env-file",
                str(self.env_file),
            ],
            cwd=self.installer,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=120,
        )

    def _creer_socket(self, nom: str) -> Path:
        chemin = self.root / nom
        prise = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        prise.bind(str(chemin))
        prise.close()
        self.addCleanup(lambda: chemin.unlink(missing_ok=True))
        return chemin

    @staticmethod
    def _sortie(processus):
        return processus.stdout + processus.stderr

    def test_socket_lu_dans_la_variable_d_environnement(self):
        self._ecrire_env()
        processus = self._lancer(DOCKER_HOST="unix:///tmp/audit-var.sock")

        sortie = self._sortie(processus)
        self.assertEqual(processus.returncode, 0, sortie)
        self.assertIn(
            "[audit] socket Docker retenu: unix:///tmp/audit-var.sock "
            "(variable DOCKER_HOST).",
            sortie,
        )
        self.assertIn("unix:///tmp/audit-var.sock", self.log.read_text(encoding="utf-8"))

    def test_socket_lu_dans_le_fichier_d_environnement(self):
        self._ecrire_env("unix:///run/snap.docker/docker.sock")
        processus = self._lancer()

        sortie = self._sortie(processus)
        self.assertEqual(processus.returncode, 0, sortie)
        self.assertIn(
            "[audit] socket Docker retenu: unix:///run/snap.docker/docker.sock "
            f"(fichier {self.env_file}).",
            sortie,
        )
        self.assertIn(
            "unix:///run/snap.docker/docker.sock",
            self.log.read_text(encoding="utf-8"),
        )

    def test_repli_sur_un_socket_present(self):
        self._ecrire_env()
        chemin = self._creer_socket("docker.sock")

        processus = self._lancer(
            FABSUITE_DOCKER_SOCKETS=f"unix://{chemin}",
        )

        sortie = self._sortie(processus)
        self.assertEqual(processus.returncode, 0, sortie)
        self.assertIn(
            f"[audit] socket Docker retenu: unix://{chemin} (socket présent {chemin}).",
            sortie,
        )

    def test_socket_par_defaut_remplace_par_un_socket_present(self):
        """Le bug du serveur : DOCKER_HOST=/var/run/docker.sock ne doit pas gagner."""
        self._ecrire_env("unix:///var/run/docker.sock")
        chemin = self._creer_socket("docker-reel.sock")

        processus = self._lancer(
            FABSUITE_DOCKER_SOCKETS=f"unix://{chemin}",
        )

        sortie = self._sortie(processus)
        self.assertEqual(processus.returncode, 0, sortie)
        self.assertIn(
            f"[audit] socket Docker retenu: unix://{chemin} (socket présent {chemin}).",
            sortie,
        )

    def test_repli_sur_le_contexte_docker(self):
        self._ecrire_env()
        processus = self._lancer(
            FABSUITE_DOCKER_SOCKETS="unix:///tmp/absent.sock",
            FAUX_CONTEXTE="unix:///run/context-docker.sock",
        )

        sortie = self._sortie(processus)
        self.assertEqual(processus.returncode, 0, sortie)
        self.assertIn(
            "[audit] socket Docker retenu: unix:///run/context-docker.sock "
            "(contexte docker).",
            sortie,
        )

    def test_audit_degrade_continue_et_sort_en_zero(self):
        self._ecrire_env()
        processus = self._lancer(
            FAUX_DOCKER_OK="0",
            FABSUITE_DOCKER_SOCKETS="unix:///tmp/absent.sock",
        )

        sortie = self._sortie(processus)
        self.assertEqual(processus.returncode, 0, sortie)
        self.assertIn("[KO] Moteur Docker injoignable.", sortie)
        self.assertIn("[audit] Cause : le socket", sortie)
        self.assertIn("[audit] Réparation :", sortie)
        self.assertIn("DOCKER_HOST=unix:///run/snap.docker/docker.sock", sortie)
        self.assertIn("===== FabSuite ports =====", sortie)
        self.assertIn("===== Sauvegardes =====", sortie)
        self.assertIn("===== Timers =====", sortie)
        self.assertIn("===== Notifications =====", sortie)
        self.assertNotIn(
            "traceback",
            sortie.lower(),
        )


if __name__ == "__main__":
    unittest.main()
