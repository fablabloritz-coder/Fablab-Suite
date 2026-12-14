"""L'écran de mot de passe d'une application, branché sur l'agent.

Ces tests utilisent une petite application Flask qui appelle exactement
``init_admin_auth`` comme les cinq applications, et le vrai agent sur cinq
dossiers temporaires :

- l'écran annonce « Ce mot de passe sera celui des cinq applications. » ;
- un mot de passe trop court est refusé, rien n'est écrit ;
- un changement réussi ferme les sessions des cinq applications ;
- le mode SSO ne touche que le compte de secours local ;
- un échec partiel nomme l'application et propose « Réessayer ces
  applications », puis la reprise termine le travail.
"""

from __future__ import annotations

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

RACINE = Path(__file__).resolve().parents[2]
APP_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_DIR))

from flask import Flask  # noqa: E402

from fabsuite_core import auth as auth_module  # noqa: E402

SUITE_ADMIN = RACINE / "suite_admin.py"
AGENT = RACINE / "fabsuite_admin_agent.py"
APPS = ("fabhome", "fabtrack", "pretgo", "fabboard", "fabinventory")
DEPART = "Depart-1234!"
NOUVEAU = "Phrase-Partagee-9"


def lancer_suite(args, mot_de_passe):
    process = subprocess.run(
        [sys.executable, str(SUITE_ADMIN), *args],
        input=(mot_de_passe + "\n").encode("utf-8"),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=120,
    )
    return process.returncode, process.stdout.decode(), process.stderr.decode()


class EcranMotDePasse(unittest.TestCase):
    def setUp(self):
        self.dossier = Path(tempfile.mkdtemp(prefix="fabsuite-ui-"))
        self.donnees = self.dossier / "donnees"
        for app in APPS:
            (self.donnees / app).mkdir(parents=True)
        self._base_inventaire()
        self.dirs = ",".join(
            f"{app}={self.donnees / app}" for app in APPS if app != "fabinventory"
        )
        os.environ["FABINVENTORY_DB_PATH"] = str(
            self.donnees / "fabinventory" / "fabinventory.db"
        )
        code, sortie, erreur = self._reset(DEPART)
        self.assertEqual(code, 0, sortie + erreur)
        self.agent = None
        self.app = self._faire_app()
        self.client = self.app.test_client()

    def tearDown(self):
        if self.agent and self.agent.poll() is None:
            self.agent.terminate()
            try:
                self.agent.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.agent.kill()
        for cle in (
            "FABSUITE_ADMIN_SOCKET",
            "FABSUITE_ADMIN_TOKEN_FILE",
            "FABSUITE_OIDC_ENABLED",
            "FABINVENTORY_DB_PATH",
        ):
            os.environ.pop(cle, None)
        shutil.rmtree(self.dossier, ignore_errors=True)

    # ── Outils ────────────────────────────────────────────────────────────

    def _base_inventaire(self):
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
                username TEXT, user_id INTEGER, action TEXT,
                target_type TEXT, target_id INTEGER, target_label TEXT,
                summary TEXT, ip TEXT
            );
            """
        )
        connexion.commit()
        connexion.close()

    def _reset(self, mot_de_passe, app="all"):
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

    def _verify(self, mot_de_passe):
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

    def _versions(self):
        valeurs = {}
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
                valeurs[app] = int(ligne[0]) if ligne else 0
            else:
                with open(self.donnees / app / "admin_auth.json", encoding="utf-8") as handle:
                    valeurs[app] = int(json.load(handle).get("session_version", 0))
        return valeurs

    def _faire_app(self):
        app = Flask("fabsuite-test", template_folder=str(APP_DIR / "templates"))
        app.secret_key = "cle-de-test"
        app.config["TESTING"] = True
        auth_module.init_admin_auth(
            app,
            data_dir=str(self.donnees / "fabhome"),
            app_name="fabhome",
            brand="FabHome",
            login_redirect="/",
        )

        @app.route("/")
        def accueil():
            return "accueil"

        return app

    def _agent(self, jeton=None):
        base = self.dossier / "suite-admin"
        (base / "run").mkdir(parents=True, exist_ok=True)
        socket_path = base / "run" / "admin.sock"
        token = base / "run" / "token"
        if jeton is not None:
            token.write_text(jeton, encoding="utf-8")
            os.chmod(token, 0o600)
        self.agent = subprocess.Popen(
            [
                sys.executable,
                str(AGENT),
                "--socket",
                str(socket_path),
                "--token-file",
                str(token),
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
            if socket_path.exists() and token.exists():
                os.environ["FABSUITE_ADMIN_SOCKET"] = str(socket_path)
                os.environ["FABSUITE_ADMIN_TOKEN_FILE"] = str(token)
                return
            time.sleep(0.05)
        self.fail("l'agent n'a pas ouvert sa socket")

    def _connexion(self, client=None):
        client = client or self.client
        reponse = client.post(
            "/admin/login",
            data={"username": "admin", "password": DEPART},
            follow_redirects=True,
        )
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse.request.path, "/")

    # ── Tests ─────────────────────────────────────────────────────────────

    def test_ecran_annonce_les_cinq_applications(self):
        self._agent()
        self._connexion()
        reponse = self.client.get("/admin/password")
        self.assertIn("Ce mot de passe sera celui des cinq applications.", reponse.text)
        self.assertIn("🔑", reponse.text)

    def test_mot_de_passe_trop_court_refuse_sans_ecriture(self):
        self._agent()
        self._connexion()
        avant = self._versions()
        reponse = self.client.post(
            "/admin/password",
            data={
                "current_password": DEPART,
                "new_password": "1234",
                "confirm_password": "1234",
            },
        )
        self.assertIn("au moins 6 caractères", reponse.text)
        self.assertEqual(self._versions(), avant)
        code, _, _ = self._verify(DEPART)
        self.assertEqual(code, 0)

    def test_changement_ferme_les_sessions_des_cinq(self):
        self._agent()
        self._connexion()
        # Une seconde session ouverte avant le changement doit tomber.
        autre = self.app.test_client()
        self._connexion(autre)
        avant = self._versions()
        reponse = self.client.post(
            "/admin/password",
            data={
                "current_password": DEPART,
                "new_password": NOUVEAU,
                "confirm_password": NOUVEAU,
            },
        )
        self.assertIn("Les sessions ouvertes sur les cinq applications sont fermées.", reponse.text)
        apres = self._versions()
        for app in APPS:
            self.assertEqual(apres[app], avant[app] + 1, f"{app} non incrémenté")
        code, sortie, erreur = self._verify(NOUVEAU)
        self.assertEqual(code, 0, sortie + erreur)
        # La session de l'application qui a changé le mot de passe reste ouverte
        # (elle est tout de suite réécrite avec la nouvelle version).
        self.assertEqual(self.client.get("/admin/password").status_code, 200)

    def test_mode_sso_touche_seulement_le_secours_local(self):
        os.environ["FABSUITE_OIDC_ENABLED"] = "1"
        self._agent()
        self._connexion()
        reponse = self.client.get("/admin/password")
        self.assertIn("Le SSO est actif.", reponse.text)
        avant = self._versions()
        reponse = self.client.post(
            "/admin/password",
            data={
                "current_password": DEPART,
                "new_password": NOUVEAU,
                "confirm_password": NOUVEAU,
            },
        )
        self.assertIn("compte de secours local", reponse.text)
        # FabHome a changé, les quatre autres non.
        code, _, _ = self._verify(DEPART)
        self.assertNotEqual(code, 0)
        apres = self._versions()
        for app in ("fabtrack", "pretgo", "fabboard", "fabinventory"):
            self.assertEqual(apres[app], avant[app], f"{app} ne devait pas changer")

    def test_echec_partiel_puis_bouton_reessayer(self):
        self._agent()
        self._connexion()
        cible = self.donnees / "pretgo" / "admin_auth.json"
        cible.write_text("pas du json", encoding="utf-8")
        reponse = self.client.post(
            "/admin/password",
            data={
                "current_password": DEPART,
                "new_password": NOUVEAU,
                "confirm_password": NOUVEAU,
            },
        )
        self.assertIn("Réessayer ces applications", reponse.text)
        self.assertIn("PretGo", reponse.text)
        # Réparation de la seule application en échec.
        cible.unlink()
        code, sortie, erreur = self._reset(DEPART, app="pretgo")
        self.assertEqual(code, 0, sortie + erreur)
        reprise = self.client.post(
            "/admin/password/retry",
            data={"new_password": NOUVEAU, "confirm_password": NOUVEAU},
        )
        self.assertIn("Les sessions ouvertes sur les cinq applications sont fermées.", reprise.text)
        code, sortie, erreur = self._verify(NOUVEAU)
        self.assertEqual(code, 0, sortie + erreur)

    def test_agent_absent_dit_la_cause_et_l_action(self):
        os.environ["FABSUITE_ADMIN_SOCKET"] = str(self.dossier / "absent.sock")
        os.environ["FABSUITE_ADMIN_TOKEN_FILE"] = str(self.dossier / "absent-token")
        self._connexion()
        reponse = self.client.post(
            "/admin/password",
            data={
                "current_password": DEPART,
                "new_password": NOUVEAU,
                "confirm_password": NOUVEAU,
            },
        )
        self.assertIn("pas installé", reponse.text)
        self.assertIn("Mettre à jour la suite", reponse.text)
        self.assertNotIn("code 2", reponse.text)


if __name__ == "__main__":
    unittest.main()
