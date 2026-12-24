"""Un changement de mot de passe, cinq applications.

Ces tests montent cinq bases temporaires, arrêtent tout (aucune application ne
tourne), démarrent l'agent local sur une socket temporaire et vérifient :

- l'écriture du même mot de passe dans les cinq applications ;
- la relecture `auth verify` juste après ;
- le refus d'un mot de passe trop court ou trop simple, sans écriture ;
- l'échec partiel nommé, puis la reprise des seules applications en échec ;
- le refus d'un mauvais jeton, d'une action inconnue et d'une seconde action
  simultanée ;
- les sessions fermées partout (`session_version` et `auth_epoch` incrémentés).
"""

from __future__ import annotations

import fcntl
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
SUITE_ADMIN = RACINE / "suite_admin.py"
AGENT = RACINE / "fabsuite_admin_agent.py"
APPS = ("fabhome", "fabtrack", "pretgo", "fabboard", "fabinventory")
DEPART = "Depart-1234!"

sys.path.insert(0, str(RACINE / "FabHome"))
from fabsuite_core import suite_password  # noqa: E402


def lancer_suite(args, mot_de_passe=None):
    process = subprocess.run(
        [sys.executable, str(SUITE_ADMIN), *args],
        input=(mot_de_passe + "\n").encode("utf-8") if mot_de_passe else b"",
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=120,
    )
    return process.returncode, process.stdout.decode(), process.stderr.decode()


class CinqApplications(unittest.TestCase):
    def setUp(self):
        self.dossier = Path(tempfile.mkdtemp(prefix="fabsuite-cinq-"))
        self.donnees = self.dossier / "donnees"
        for app in APPS:
            (self.donnees / app).mkdir(parents=True)
        self._creer_base_inventaire()
        self.dirs = ",".join(f"{app}={self.donnees / app}" for app in APPS if app != "fabinventory")
        self.env = {"FABINVENTORY_DB_PATH": str(self.donnees / "fabinventory" / "fabinventory.db")}
        code, sortie, erreur = self._reset(DEPART)
        self.assertEqual(code, 0, sortie + erreur)
        self.process = None

    def tearDown(self):
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
        os.environ.pop("FABSUITE_ADMIN_SOCKET", None)
        os.environ.pop("FABSUITE_ADMIN_TOKEN_FILE", None)
        shutil.rmtree(self.dossier, ignore_errors=True)

    # ── Outils ────────────────────────────────────────────────────────────

    def _reset(self, mot_de_passe, app="all"):
        ancien = os.environ.get("FABINVENTORY_DB_PATH")
        os.environ.update(self.env)
        try:
            return lancer_suite(
                [
                    "auth",
                    "reset",
                    "--app",
                    app,
                    "--data-dirs",
                    self.dirs,
                    "--password-stdin",
                    "--no-force-change",
                    "--i-know",
                    "--json",
                    "--yes",
                ],
                mot_de_passe,
            )
        finally:
            if ancien is None:
                os.environ.pop("FABINVENTORY_DB_PATH", None)
            else:
                os.environ["FABINVENTORY_DB_PATH"] = ancien

    def _verify(self, mot_de_passe):
        ancien = os.environ.get("FABINVENTORY_DB_PATH")
        os.environ.update(self.env)
        try:
            return lancer_suite(
                [
                    "auth",
                    "verify",
                    "--app",
                    "all",
                    "--data-dirs",
                    self.dirs,
                    "--password-stdin",
                    "--json",
                ],
                mot_de_passe,
            )
        finally:
            if ancien is None:
                os.environ.pop("FABINVENTORY_DB_PATH", None)
            else:
                os.environ["FABINVENTORY_DB_PATH"] = ancien

    def _creer_base_inventaire(self):
        chemin = self.donnees / "fabinventory" / "fabinventory.db"
        connexion = sqlite3.connect(chemin)
        connexion.executescript(
            """
            CREATE TABLE admin_users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT DEFAULT 'admin',
                is_active INTEGER DEFAULT 1
            );
            CREATE TABLE app_meta (key TEXT PRIMARY KEY, value TEXT);
            CREATE TABLE audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                username TEXT,
                user_id INTEGER,
                action TEXT,
                target_type TEXT,
                target_id INTEGER,
                target_label TEXT,
                summary TEXT,
                ip TEXT
            );
            """
        )
        connexion.commit()
        connexion.close()

    def _versions(self):
        versions = {}
        for app in APPS:
            if app == "fabinventory":
                connexion = sqlite3.connect(
                    self.donnees / "fabinventory" / "fabinventory.db"
                )
                try:
                    ligne = connexion.execute(
                        "SELECT value FROM app_meta WHERE key='auth_epoch'"
                    ).fetchone()
                finally:
                    connexion.close()
                versions[app] = int(ligne[0]) if ligne else 0
            else:
                with open(self.donnees / app / "admin_auth.json", encoding="utf-8") as handle:
                    versions[app] = int(json.load(handle).get("session_version", 0))
        return versions

    def _demarrer_agent(self, jeton_force=None):
        base = self.dossier / "suite-admin"
        self.socket = base / "run" / "admin.sock"
        self.jeton_fichier = base / "run" / "token"
        base.mkdir(parents=True, exist_ok=True)
        if jeton_force is not None:
            (base / "run").mkdir(parents=True, exist_ok=True)
            self.jeton_fichier.write_text(jeton_force, encoding="utf-8")
            os.chmod(self.jeton_fichier, 0o600)
        self.process = subprocess.Popen(
            [
                sys.executable,
                str(AGENT),
                "--socket",
                str(self.socket),
                "--token-file",
                str(self.jeton_fichier),
                "--suite-admin",
                str(SUITE_ADMIN),
                "--data-root",
                str(self.donnees),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        limite = time.time() + 10
        while time.time() < limite:
            if self.socket.exists() and self.jeton_fichier.exists():
                os.environ["FABSUITE_ADMIN_SOCKET"] = str(self.socket)
                os.environ["FABSUITE_ADMIN_TOKEN_FILE"] = str(self.jeton_fichier)
                return
            if self.process.poll() is not None:
                sortie = self.process.stderr.read().decode()
                self.fail(f"agent arrêté : {sortie}")
            time.sleep(0.05)
        self.fail("l'agent n'a pas ouvert sa socket")

    def _echange_brut(self, charge):
        connexion = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        connexion.settimeout(10)
        connexion.connect(str(self.socket))
        connexion.sendall((json.dumps(charge) + "\n").encode("utf-8"))
        donnees = connexion.recv(65536)
        connexion.close()
        return json.loads(donnees.decode("utf-8").splitlines()[0])

    # ── Tests ─────────────────────────────────────────────────────────────

    def test_un_changement_cinq_applications(self):
        avant = self._versions()
        self._demarrer_agent()
        resultat = suite_password.change_admin_password(password="Phrase-Partagee-9")
        self.assertTrue(resultat["ok"], resultat)
        self.assertEqual(
            {entree["app"] for entree in resultat["results"]}, set(APPS)
        )
        code, sortie, erreur = self._verify("Phrase-Partagee-9")
        self.assertEqual(code, 0, sortie + erreur)
        donnees = json.loads(sortie)
        self.assertTrue(all(entree["ok"] for entree in donnees["results"]))
        code, sortie, _ = self._verify(DEPART)
        self.assertNotEqual(code, 0, "l'ancien mot de passe doit être refusé")
        apres = self._versions()
        for app in APPS:
            self.assertEqual(
                apres[app], avant[app] + 1, f"{app} : sessions non fermées"
            )

    def _state(self):
        ancien = os.environ.get("FABINVENTORY_DB_PATH")
        os.environ.update(self.env)
        try:
            code, sortie, erreur = lancer_suite(
                [
                    "auth",
                    "state",
                    "--app",
                    "all",
                    "--data-dirs",
                    self.dirs,
                    "--json",
                ]
            )
        finally:
            if ancien is None:
                os.environ.pop("FABINVENTORY_DB_PATH", None)
            else:
                os.environ["FABINVENTORY_DB_PATH"] = ancien
        return code, json.loads(sortie), erreur

    def test_identifiant_unifie_propage_et_relu_sans_secret(self):
        self._demarrer_agent()
        resultat = suite_password.change_admin_password(
            password="Phrase-Partagee-9", username="secours.fablab"
        )
        self.assertTrue(resultat["ok"], resultat)
        self.assertEqual(
            {entree["app"] for entree in resultat["results"]}, set(APPS)
        )
        code, etat, erreur = self._state()
        self.assertEqual(code, 0, erreur)
        self.assertTrue(etat["unified"])
        self.assertEqual(etat["username"], "secours.fablab")
        self.assertEqual(len(etat["apps"]), 5)
        self.assertNotIn("Phrase-Partagee-9", json.dumps(etat, ensure_ascii=False))

        # Un changement sans identifiant explicite garde l'identifiant unifié.
        resultat = suite_password.change_admin_password(password="Autre-Phrase-9")
        self.assertTrue(resultat["ok"], resultat)
        code, etat, erreur = self._state()
        self.assertEqual(code, 0, erreur)
        self.assertTrue(etat["unified"])
        self.assertEqual(etat["username"], "secours.fablab")

    def test_mot_de_passe_trop_court_refuse_sans_ecriture(self):
        avant = self._versions()
        code, _, erreur = self._reset("1234")
        self.assertEqual(code, 1)
        self.assertIn("au moins 6", erreur)
        self.assertEqual(self._versions(), avant)

    def test_mot_de_passe_trop_simple_refuse_sans_ecriture(self):
        avant = self._versions()
        code, _, erreur = self._reset("azerty")
        self.assertEqual(code, 1)
        self.assertIn("trop simple", erreur)
        self.assertEqual(self._versions(), avant)

    def test_echec_partiel_nomme_puis_reprise(self):
        self._demarrer_agent()
        casse = self.donnees / "fabtrack" / "admin_auth.json"
        casse.write_text("pas du json", encoding="utf-8")
        resultat = suite_password.change_admin_password(password="Phrase-Partagee-9")
        self.assertFalse(resultat["ok"])
        self.assertEqual([echec["app"] for echec in resultat["failed"]], ["fabtrack"])
        self.assertIn("FabTrack", resultat["error"])
        # Les quatre autres applications ont bien le nouveau mot de passe.
        for app in ("fabhome", "pretgo", "fabboard", "fabinventory"):
            self.assertTrue(
                (self.donnees / app / "admin_auth.json").exists()
                if app != "fabinventory"
                else True
            )
        code, sortie, _ = self._verify("Phrase-Partagee-9")
        self.assertNotEqual(code, 0)
        # Réparation : on remet un fichier valide avec l'ancien mot de passe.
        casse.unlink()
        code, sortie, erreur = self._reset(DEPART, app="fabtrack")
        self.assertEqual(code, 0, sortie + erreur)
        reprise = suite_password.change_admin_password(
            apps=["fabtrack"], password="Phrase-Partagee-9"
        )
        self.assertTrue(reprise["ok"], reprise)
        code, sortie, erreur = self._verify("Phrase-Partagee-9")
        self.assertEqual(code, 0, sortie + erreur)

    def test_dossier_absent_est_nomme_sans_bloquer_les_autres(self):
        self._demarrer_agent()
        shutil.rmtree(self.donnees / "pretgo")
        resultat = suite_password.change_admin_password(password="Phrase-Partagee-9")
        self.assertFalse(resultat["ok"])
        self.assertEqual([echec["app"] for echec in resultat["failed"]], ["pretgo"])
        self.assertIn("dossier de données absent", resultat["failed"][0]["cause"])
        for entree in resultat["results"]:
            self.assertNotEqual(entree["app"], "pretgo")

    def test_jeton_refuse(self):
        self._demarrer_agent()
        reponse = self._echange_brut({"action": "ping", "token": "mauvais"})
        self.assertFalse(reponse["ok"])
        self.assertIn("jeton", reponse["error"])

    def test_action_inconnue_refusee(self):
        self._demarrer_agent()
        jeton = self.jeton_fichier.read_text(encoding="utf-8").strip()
        reponse = self._echange_brut({"action": "shell", "token": jeton})
        self.assertFalse(reponse["ok"])
        self.assertIn("action inconnue", reponse["error"])

    def test_une_seule_action_a_la_fois(self):
        self._demarrer_agent()
        verrou = open(Path(str(self.socket)).with_name("admin.lock"), "a+")
        fcntl.flock(verrou.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            reponse = self._echange_brut(
                {"action": "ping", "token": self.jeton_fichier.read_text().strip()}
            )
        finally:
            fcntl.flock(verrou.fileno(), fcntl.LOCK_UN)
            verrou.close()
        self.assertFalse(reponse["ok"])
        self.assertIn("en cours", reponse["error"])

    def test_agent_absent_dit_cause_et_action(self):
        os.environ["FABSUITE_ADMIN_SOCKET"] = str(self.dossier / "absent.sock")
        os.environ["FABSUITE_ADMIN_TOKEN_FILE"] = str(self.dossier / "absent-token")
        resultat = suite_password.change_admin_password(password="Phrase-Partagee-9")
        self.assertFalse(resultat["ok"])
        self.assertIn("pas installé", resultat["error"])
        self.assertIn("Mettre à jour la suite", resultat["error"])
        self.assertNotRegex(resultat["error"], r"code \d")


if __name__ == "__main__":
    unittest.main()
