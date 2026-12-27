"""Tests d'integration : sauvegarde des outils de diagnostic par le helper."""

from __future__ import annotations

import json
import os
import shlex
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from support_env import BASH, exiger_shell_posix


def setUpModule():
    exiger_shell_posix()


def _base_sqlite(path: Path, table: str, valeur: str = "x") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    try:
        conn.execute(f"CREATE TABLE {table} (id INTEGER PRIMARY KEY, nom TEXT)")
        conn.execute(f"INSERT INTO {table} (nom) VALUES (?)", (valeur,))
        conn.commit()
    finally:
        conn.close()


class BackupOutilsIntegrationTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.racine = Path(self._tmp.name)
        self.install = self.racine / "suite"
        self.install.mkdir()
        shutil.copy2(ROOT / "suite_backup.py", self.install / "suite_backup.py")
        _base_sqlite(self.install / "FabHome/data/fabhome.db", "settings")
        _base_sqlite(self.install / "Fabtrack/docker-data/data/fabtrack.db", "missions")
        uploads = self.install / "Fabtrack/docker-data/uploads"
        uploads.mkdir(parents=True)
        (uploads / "photo.bin").write_bytes(b"photo")

        self.healthchecks = self.racine / "healthchecks"
        _base_sqlite(self.healthchecks / "data/hc.sqlite", "api_check")
        self.fake_beszel = self.racine / "fake_beszel"
        _base_sqlite(self.fake_beszel / "data.db", "systems")
        _base_sqlite(self.fake_beszel / "auxiliary.db", "_logs")
        self.fake_agent = self.racine / "fake_agent"
        self.fake_agent.mkdir()
        (self.fake_agent / "fingerprint").write_text("fingerprint-test", encoding="utf-8")

        self.tmpdir = self.racine / "tmp"
        self.tmpdir.mkdir()
        self.backups = self.racine / "backups"

        self.installer = self.racine / "installer"
        self.installer.mkdir()
        shutil.copy2(
            ROOT / "fabsuite-ubuntu.sh", self.installer / "fabsuite-ubuntu.sh"
        )
        self.env_file = self.installer / "fabsuite-ubuntu.env"
        self.env_file.write_text(
            "\n".join(
                (
                    "GIT_REPO_URL=https://github.com/fablabloritz-coder/Fablab-Suite.git",
                    "GIT_BRANCH=main",
                    f"INSTALL_DIR={self.install}",
                    'APPS="FabHome Fabtrack PretGo FabBoard FabInventory"',
                    "FLASK_SECRET_KEY=test-secret",
                    "FABHOME_DATA_PATH=./data",
                    "FABHOME_ICONS_PATH=./icons",
                    f"FABSUITE_HEALTHCHECKS_DIR={self.healthchecks}",
                    f"FABSUITE_BACKUP_DIR={self.backups}",
                    "",
                )
            ),
            encoding="utf-8",
        )

        self.faux_bin = self.racine / "bin"
        self.faux_bin.mkdir()
        bash = shutil.which("bash") or "/bin/bash"
        faux_docker = self.faux_bin / "docker"
        faux_docker.write_text(
            f"#!{bash}\n"
            'if [[ "$1" == "compose" && "$2" == "version" ]]; then exit 0; fi\n'
            'if [[ "$1" == "ps" && "$2" == "-a" ]]; then\n'
            '  if [[ "${FAKE_AUCUN_OUTIL:-0}" == "1" ]]; then exit 1; fi\n'
            "  printf '%s\\n' glitchtip-postgres beszel beszel-agent\n"
            "  exit 0\n"
            "fi\n"
            'if [[ "$1" == "inspect" ]]; then\n'
            '  if [[ "$3" == "{{.State.Running}}" ]]; then\n'
            '    if [[ "$4" == "glitchtip-postgres" ]]; then\n'
            '      echo "${FAKE_GLITCHTIP_ACTIF:-true}"\n'
            "    else\n"
            "      echo true\n"
            "    fi\n"
            "    exit 0\n"
            "  fi\n"
            "  exit 1\n"
            "fi\n"
            'if [[ "$1" == "exec" ]]; then\n'
            '  if [[ " $* " == *" pg_dump "* ]]; then\n'
            "    printf '%s\\n' '-- PostgreSQL database dump' 'CREATE TABLE projects_project(id integer);'\n"
            "    exit 0\n"
            "  fi\n"
            "  exit 1\n"
            "fi\n"
            'if [[ "$1" == "cp" ]]; then\n'
            '  if [[ "${FAKE_CP_ECHEC:-0}" == "1" ]]; then exit 1; fi\n'
            '  case "$2" in\n'
            f"    beszel:*) cp -a {shlex.quote(str(self.fake_beszel))}/. \"$3\"; exit 0;;\n"
            f"    beszel-agent:*) cp -a {shlex.quote(str(self.fake_agent))}/. \"$3\"; exit 0;;\n"
            "  esac\n"
            "fi\n"
            "exit 1\n",
            encoding="utf-8",
        )
        faux_docker.chmod(0o755)

    def _executer(self, extra_env=None):
        env = os.environ.copy()
        env["PATH"] = f"{self.faux_bin}:{env['PATH']}"
        env["HOME"] = str(self.racine / "home")
        env["NON_INTERACTIVE"] = "1"
        env["TMPDIR"] = str(self.tmpdir)
        env["FABSUITE_HEALTHCHECKS_DIR"] = str(self.healthchecks)
        if extra_env:
            env.update(extra_env)
        return subprocess.run(
            [
                BASH,
                str(self.installer / "fabsuite-ubuntu.sh"),
                "backup",
                "--env-file",
                str(self.env_file),
            ],
            cwd=self.installer,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=90,
        )

    def _staging_restant(self):
        return list(self.tmpdir.glob("fabsuite-outils-backup-*"))

    def test_sauvegarde_inclut_les_outils_et_nettoie_le_staging(self):
        processus = self._executer()
        sortie = processus.stdout + processus.stderr
        self.assertEqual(processus.returncode, 0, sortie)
        self.assertIn("statut: ok", sortie)
        snapshots = list(self.backups.glob("suite-*"))
        self.assertEqual(len(snapshots), 1, sortie)
        snapshot = snapshots[0]
        for archive in (
            "GlitchTip-postgres.tgz",
            "Healthchecks-data.tgz",
            "Beszel-data.tgz",
            "Beszel-agent-data.tgz",
        ):
            self.assertTrue((snapshot / archive).is_file(), archive)
        manifeste = json.loads((snapshot / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifeste["status"], "ok")
        roles = {(source["app"], source["role"]) for source in manifeste["sources"]}
        self.assertIn(("GlitchTip", "postgres"), roles)
        self.assertIn(("Healthchecks", "data"), roles)
        self.assertIn(("Beszel", "data"), roles)
        self.assertIn(("Beszel", "agent-data"), roles)
        self.assertEqual(self._staging_restant(), [])

    def test_glitchtip_arrete_annule_le_snapshot(self):
        processus = self._executer({"FAKE_GLITCHTIP_ACTIF": "false"})
        sortie = processus.stdout + processus.stderr
        self.assertEqual(processus.returncode, 2, sortie)
        self.assertIn("glitchtip-postgres arrete", sortie)
        self.assertEqual(list(self.backups.glob("suite-*")), [])
        self.assertEqual(self._staging_restant(), [])

    def test_echec_copie_beszel_annule_et_nettoie_le_staging(self):
        processus = self._executer({"FAKE_CP_ECHEC": "1"})
        sortie = processus.stdout + processus.stderr
        self.assertEqual(processus.returncode, 2, sortie)
        self.assertIn("copie du volume Beszel", sortie)
        self.assertEqual(list(self.backups.glob("suite-*")), [])
        self.assertEqual(self._staging_restant(), [])

    def test_sans_conteneurs_outils_le_snapshot_reste_valide(self):
        processus = self._executer({"FAKE_AUCUN_OUTIL": "1"})
        sortie = processus.stdout + processus.stderr
        self.assertEqual(processus.returncode, 0, sortie)
        snapshots = list(self.backups.glob("suite-*"))
        self.assertEqual(len(snapshots), 1, sortie)
        self.assertFalse((snapshots[0] / "GlitchTip-postgres.tgz").exists())
        self.assertFalse((snapshots[0] / "Beszel-data.tgz").exists())
        self.assertTrue((snapshots[0] / "Healthchecks-data.tgz").is_file())
        self.assertEqual(self._staging_restant(), [])
