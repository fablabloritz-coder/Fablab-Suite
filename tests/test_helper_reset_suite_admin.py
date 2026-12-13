"""Le helper distant « reset-suite-admin » sur une fausse installation.

Ces tests lancent le vrai `fabsuite-ubuntu.sh` (bash), pas un mock : c'est le
seul moyen de voir que `set -e` ne coupe pas le script quand `suite_admin.py`
sort en 1, et que le pré-vol refuse avant la moindre écriture.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from support_env import BASH  # noqa: E402

SCRIPT = ROOT / "fabsuite-ubuntu.sh"
ADMIN = ROOT / "suite_admin.py"

DOSSIERS = {
    "FabHome": "data",
    "Fabtrack": "docker-data/data",
    "PretGo": "docker-data/data",
    "FabBoard": "docker-data/data",
}


class ResetSuiteAdminHelperTest(unittest.TestCase):
    def setUp(self):
        self.temp = Path(tempfile.mkdtemp(prefix="fabsuite-helper-"))
        self.home = self.temp / "home"
        self.install = self.home / "fablab-suite"
        self.work = self.temp / "script"
        self.install.mkdir(parents=True)
        self.work.mkdir()
        shutil.copy(SCRIPT, self.work / "fabsuite-ubuntu.sh")
        shutil.copy(ADMIN, self.work / "suite_admin.py")
        shutil.copy(ADMIN, self.install / "suite_admin.py")
        for app, rel in DOSSIERS.items():
            dossier = self.install / app / rel
            dossier.mkdir(parents=True)
            (dossier / "admin_auth.json").write_text(
                json.dumps(
                    {
                        "username": "admin",
                        "password_hash": "hash-ancien",
                        "must_change_password": False,
                        "session_version": 1,
                    }
                ),
                encoding="utf-8",
            )
        inv = self.install / "FabInventory" / "docker-data" / "data"
        inv.mkdir(parents=True)
        connexion = sqlite3.connect(inv / "fabinventory.db")
        connexion.executescript(
            "CREATE TABLE admin_users (id INTEGER PRIMARY KEY, "
            "username TEXT UNIQUE, password_hash TEXT, is_active INTEGER "
            "DEFAULT 1);"
            "CREATE TABLE app_meta (key TEXT PRIMARY KEY, value TEXT);"
            "CREATE TABLE materiels (id INTEGER PRIMARY KEY, nom TEXT);"
            "INSERT INTO admin_users (username, password_hash) "
            "VALUES ('admin', 'ancien');"
            "INSERT INTO app_meta VALUES ('auth_epoch', '1');"
            "INSERT INTO materiels (nom) VALUES ('Perceuse');"
        )
        connexion.commit()
        connexion.close()

    def tearDown(self):
        shutil.rmtree(self.temp, ignore_errors=True)

    def _lancer(self):
        env = dict(os.environ)
        env["HOME"] = str(self.home)
        return subprocess.run(
            [BASH, str(self.work / "fabsuite-ubuntu.sh"), "reset-suite-admin", "--confirm"],
            capture_output=True,
            text=True,
            timeout=120,
            cwd=str(self.work),
            env=env,
        )

    def test_les_cinq_apps_recoivent_le_meme_mot_de_passe(self):
        resultat = self._lancer()

        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
        self.assertEqual(resultat.stdout.count('"app"'), 5)
        mots_de_passe = {
            ligne.split('"password": "', 1)[1].split('"', 1)[0]
            for ligne in resultat.stdout.splitlines()
            if '"password": "' in ligne
        }
        self.assertEqual(len(mots_de_passe), 1)
        mot_de_passe = mots_de_passe.pop()
        self.assertGreaterEqual(len(mot_de_passe), 6)
        for app, rel in DOSSIERS.items():
            donnees = json.loads(
                (self.install / app / rel / "admin_auth.json").read_text(encoding="utf-8")
            )
            self.assertEqual(donnees["session_version"], 2, app)
            self.assertNotEqual(donnees["password_hash"], "hash-ancien", app)
            self.assertTrue(
                list((self.install / app / rel).glob("admin_auth.json.bak-*")), app
            )
        connexion = sqlite3.connect(
            self.install / "FabInventory" / "docker-data" / "data" / "fabinventory.db"
        )
        try:
            meta = connexion.execute(
                "SELECT value FROM app_meta WHERE key = 'auth_epoch'"
            ).fetchone()[0]
            self.assertEqual(meta, "2")
            self.assertEqual(
                connexion.execute("SELECT COUNT(*) FROM materiels").fetchone()[0], 1
            )
        finally:
            connexion.close()

    def test_un_dossier_absent_refuse_avant_toute_ecriture(self):
        shutil.rmtree(self.install / "FabBoard" / "docker-data" / "data")
        avant = (self.install / "FabHome" / "data" / "admin_auth.json").read_bytes()

        resultat = self._lancer()

        self.assertEqual(resultat.returncode, 1)
        self.assertIn("FabBoard", resultat.stdout)
        self.assertIn("Rien n'a été modifié", resultat.stdout)
        self.assertEqual(
            (self.install / "FabHome" / "data" / "admin_auth.json").read_bytes(), avant
        )
        self.assertEqual(
            list((self.install / "FabHome" / "data").glob("admin_auth.json.bak-*")), []
        )


if __name__ == "__main__":
    unittest.main()
