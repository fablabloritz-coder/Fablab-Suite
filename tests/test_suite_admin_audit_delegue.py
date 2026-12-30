"""Audit du reset admin : écriture déléguée à l'application, sans sudo.

Sur servlefchr, les applications tournent en uid 100:gid 101 et audit.log leur
appartient. Le helper lancé par le compte SSH ne peut pas ajouter la ligne
d'audit : il la fait écrire par le conteneur de l'application, avec le même
uid/gid, sans chmod ni chown. Si l'écriture déléguée n'est pas possible, le
reset reste un succès et le message ne propose plus de commande sudo.

Aucun réseau ni vrai Docker : la commande `docker exec` est simulée.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import suite_admin  # noqa: E402
from werkzeug.security import generate_password_hash  # noqa: E402


def resultat(code, sortie=""):
    return subprocess.CompletedProcess([], code, stdout=sortie, stderr="")


class AuditJsonDelegueTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.data = self.root / "FabHome" / "data"
        self.data.mkdir(parents=True)
        self.auth = self.data / "admin_auth.json"
        self.hash_ancien = generate_password_hash("ancien-pass")
        self.auth.write_text(
            json.dumps(
                {
                    "username": "admin",
                    "password_hash": self.hash_ancien,
                    "must_change_password": False,
                    "session_version": 1,
                }
            ),
            encoding="utf-8",
        )
        self.audit = self.data / "audit.log"
        self.audit.write_text(
            json.dumps({"event": "connexion_admin"}) + "\n", encoding="utf-8"
        )

    def test_audit_delegue_au_conteneur_avec_l_uid_des_apps(self):
        commandes = []

        def faux_docker(commande, **kwargs):
            commandes.append((commande, kwargs))
            if commande[:2] == ["docker", "exec"]:
                self.assertEqual(commande[3:5], ["--user", "100:101"])
                self.assertEqual(commande[5], "fabhome")
                self.assertEqual(commande[7], "-c")
                self.assertIn("/app/data/audit.log", commande)
                with open(self.audit, "a", encoding="utf-8") as journal:
                    journal.write(kwargs["input"])
                return resultat(0)
            raise AssertionError("commande inattendue : " + repr(commande))

        chmods = []
        chowns = []
        vrai_chmod = os.chmod
        vrai_chown = os.chown

        def noter_chmod(chemin, mode, **kwargs):
            if Path(chemin).name == "audit.log":
                chmods.append((str(chemin), mode))
            return vrai_chmod(chemin, mode, **kwargs)

        def noter_chown(chemin, uid, gid, **kwargs):
            if Path(chemin).name == "audit.log":
                chowns.append((str(chemin), uid, gid))
            return vrai_chown(chemin, uid, gid, **kwargs)

        with mock.patch.object(
            suite_admin, "_peut_ecrire_audit_directement", return_value=False
        ), mock.patch.object(
            suite_admin, "_target_owner", return_value=(100, 101)
        ), mock.patch.object(
            suite_admin.shutil, "which", return_value="/usr/bin/docker"
        ), mock.patch.object(
            suite_admin.subprocess, "run", side_effect=faux_docker
        ), mock.patch.object(
            suite_admin.os, "chmod", side_effect=noter_chmod
        ), mock.patch.object(
            suite_admin.os, "chown", side_effect=noter_chown
        ):
            resultat_reset = suite_admin._reset_json(
                self.root, "fabhome", "nouveau-pass", True, False
            )

        self.assertNotIn("audit_error", resultat_reset)
        self.assertEqual(resultat_reset["session_version"], 2)
        self.assertEqual(len(commandes), 1)
        journal = self.audit.read_text(encoding="utf-8")
        self.assertIn('"event": "auth_reset_cli"', journal)
        self.assertNotIn("nouveau-pass", journal)
        self.assertNotIn("password_hash", journal)
        self.assertEqual(chmods, [])
        self.assertEqual(chowns, [])
        donnees = json.loads(self.auth.read_text(encoding="utf-8"))
        self.assertEqual(donnees["session_version"], 2)
        # La copie .bak-* garde l'ancien mot de passe et reste lisible.
        sauvegardes = list(self.data.glob("admin_auth.json.bak-*"))
        self.assertEqual(len(sauvegardes), 1)
        self.assertEqual(
            json.loads(sauvegardes[0].read_text(encoding="utf-8"))[
                "password_hash"
            ],
            self.hash_ancien,
        )

    def test_audit_refuse_sans_docker_message_sans_sudo_et_mot_de_passe_garde(self):
        sortie = io.StringIO()
        erreur = io.StringIO()
        with mock.patch.object(
            suite_admin, "_peut_ecrire_audit_directement", return_value=False
        ), mock.patch.object(
            suite_admin.shutil, "which", return_value=None
        ), mock.patch.object(
            suite_admin.subprocess, "run"
        ) as run, mock.patch("sys.stdin", io.StringIO("nouveau-pass\n")), mock.patch.dict(
            os.environ, {"FABINVENTORY_DB_PATH": str(self.root / "absent.db")}, clear=False
        ), contextlib.redirect_stdout(sortie), contextlib.redirect_stderr(erreur):
            code = suite_admin.main(
                [
                    "auth",
                    "reset",
                    "--app",
                    "fabhome",
                    "--yes",
                    "--password-stdin",
                    "--root",
                    str(self.root),
                    "--json",
                ]
            )

        self.assertEqual(code, 0, erreur.getvalue())
        run.assert_not_called()
        resultat_reset = json.loads(sortie.getvalue())["results"][0]
        message = resultat_reset["audit_error"]
        self.assertIn("audit non écrit", message)
        self.assertIn(str(self.audit), message)
        self.assertIn("Propriétaire :", message)
        self.assertIn("nouveau mot de passe est bien appliqué", message)
        self.assertIn("journal de l'application continue de fonctionner", message)
        self.assertIn("aucune action nécessaire", message.lower())
        self.assertNotIn("sudo", message)
        self.assertNotIn("chmod", message)
        self.assertNotIn("chown", message)
        donnees = json.loads(self.auth.read_text(encoding="utf-8"))
        self.assertEqual(donnees["session_version"], 2)
        # Le journal existant de l'application n'a pas ete modifie ni recree.
        self.assertEqual(
            self.audit.read_text(encoding="utf-8"),
            json.dumps({"event": "connexion_admin"}) + "\n",
        )

    def test_commande_docker_exec_reelle_avec_un_faux_docker(self):
        # Faux exécutable `docker` sur le PATH : il rejoue la vraie commande
        # `python3 -c <script> <chemin>` avec l'entrée standard UTF-8, sans
        # réseau ni vrai conteneur. Le chemin du conteneur est ramené au
        # fichier temporaire du test.
        faux = self.root / "bin"
        faux.mkdir()
        journal_appels = self.root / "docker-appels.txt"
        script_docker = faux / "docker"
        script_docker.write_text(
            "#!/usr/bin/env python3\n"
            "import json, os, subprocess, sys\n"
            "args = sys.argv[1:]\n"
            "with open(os.environ['FAKE_DOCKER_JOURNAL'], 'a', encoding='utf-8') as f:\n"
            "    f.write(json.dumps(args) + '\\n')\n"
            "if args[:2] != ['exec', '-i']:\n"
            "    sys.exit(2)\n"
            "i = 2\n"
            "while args[i].startswith('--'):\n"
            "    if args[i] == '--user':\n"
            "        i += 2\n"
            "    else:\n"
            "        i += 1\n"
            "commande = args[i + 1:]\n"
            "cible = os.environ['FAKE_AUDIT_TARGET']\n"
            "commande = [a.replace('/app/data/audit.log', cible) for a in commande]\n"
            "sys.exit(subprocess.call(commande))\n",
            encoding="utf-8",
        )
        script_docker.chmod(0o755)
        self.audit.chmod(0o644)
        env = {
            "PATH": str(faux) + os.pathsep + os.environ.get("PATH", ""),
            "FAKE_DOCKER_JOURNAL": str(journal_appels),
            "FAKE_AUDIT_TARGET": str(self.audit),
        }
        with mock.patch.object(
            suite_admin, "_peut_ecrire_audit_directement", return_value=False
        ), mock.patch.object(
            suite_admin, "_target_owner", return_value=(100, 101)
        ), mock.patch.dict(os.environ, env, clear=False):
            suite_admin._append_audit(
                self.data, "fabhome", 2, True, (100, 101)
            )

        appels = [
            json.loads(ligne)
            for ligne in journal_appels.read_text(encoding="utf-8").splitlines()
        ]
        self.assertEqual(len(appels), 1)
        self.assertEqual(appels[0][:2], ["exec", "-i"])
        self.assertEqual(appels[0][2:4], ["--user", "100:101"])
        self.assertEqual(appels[0][4], "fabhome")
        self.assertEqual(appels[0][5:7], ["python3", "-c"])
        self.assertEqual(appels[0][-1], "/app/data/audit.log")
        journal = self.audit.read_text(encoding="utf-8")
        self.assertIn('"event": "auth_reset_cli"', journal)
        self.assertIn('"session_version": 2', journal)
        self.assertIn('"force_change": true', journal)
        self.assertEqual(stat.S_IMODE(self.audit.stat().st_mode), 0o644)

    def test_docker_exec_en_echec_donne_un_avertissement_sans_sudo(self):
        with mock.patch.object(
            suite_admin, "_peut_ecrire_audit_directement", return_value=False
        ), mock.patch.object(
            suite_admin, "_target_owner", return_value=(100, 101)
        ), mock.patch.object(
            suite_admin.shutil, "which", return_value="/usr/bin/docker"
        ), mock.patch.object(
            suite_admin.subprocess,
            "run",
            return_value=resultat(1, "Error: No such container: fabhome"),
        ):
            resultat_reset = suite_admin._reset_json(
                self.root, "fabhome", "nouveau-pass", True, False
            )

        self.assertEqual(resultat_reset["session_version"], 2)
        message = resultat_reset["audit_error"]
        self.assertIn("audit non écrit", message)
        self.assertNotIn("sudo", message)
        self.assertIn("aucune action nécessaire", message.lower())

    def test_docker_exec_en_timeout_ne_perd_pas_le_mot_de_passe(self):
        with mock.patch.object(
            suite_admin, "_peut_ecrire_audit_directement", return_value=False
        ), mock.patch.object(
            suite_admin, "_target_owner", return_value=(100, 101)
        ), mock.patch.object(
            suite_admin.shutil, "which", return_value="/usr/bin/docker"
        ), mock.patch.object(
            suite_admin.subprocess,
            "run",
            side_effect=subprocess.TimeoutExpired("docker", 30),
        ):
            resultat_reset = suite_admin._reset_json(
                self.root, "fabhome", "nouveau-pass", True, False
            )

        self.assertEqual(resultat_reset["session_version"], 2)
        self.assertIn("audit non écrit", resultat_reset["audit_error"])
        donnees = json.loads(self.auth.read_text(encoding="utf-8"))
        self.assertEqual(donnees["password_hash"] != self.hash_ancien, True)

    def test_audit_direct_sans_docker_quand_le_compte_est_proprietaire(self):
        # Cas local : le dossier appartient au compte courant, l'audit passe
        # directement et Docker n'est jamais appele.
        with mock.patch.object(
            suite_admin.subprocess, "run"
        ) as run, mock.patch.object(
            suite_admin.shutil, "which", return_value=None
        ):
            self.assertTrue(
                suite_admin._peut_ecrire_audit_directement(
                    self.audit, self.data
                )
            )
            suite_admin._append_audit(
                self.data, "fabhome", 2, True, (100, 101)
            )

        run.assert_not_called()
        journal = self.audit.read_text(encoding="utf-8")
        self.assertIn('"event": "auth_reset_cli"', journal)


class AuditFabInventoryDelegueTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.inv_dir = self.root / "FabInventory" / "docker-data" / "data"
        self.inv_dir.mkdir(parents=True)
        self.db = self.inv_dir / "fabinventory.db"
        connexion = suite_admin.sqlite3.connect(self.db)
        connexion.executescript(
            """
            CREATE TABLE admin_users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                is_active INTEGER DEFAULT 1
            );
            CREATE TABLE app_meta (key TEXT PRIMARY KEY, value TEXT DEFAULT '');
            CREATE TABLE audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT,
                user_id INTEGER,
                action TEXT,
                target_type TEXT,
                target_id INTEGER,
                target_label TEXT,
                summary TEXT,
                ip TEXT
            );
            INSERT INTO admin_users (username, password_hash) VALUES ('admin', 'ancien');
            INSERT INTO app_meta (key, value) VALUES ('auth_epoch', '1');
            """
        )
        connexion.commit()
        connexion.close()

    def _run(self, trigger=None):
        if trigger:
            connexion = suite_admin.sqlite3.connect(self.db)
            connexion.execute(trigger)
            connexion.commit()
            connexion.close()
        sortie = io.StringIO()
        erreur = io.StringIO()
        with mock.patch("sys.stdin", io.StringIO("nouveau-pass\n")), mock.patch.dict(
            os.environ, {"FABINVENTORY_DB_PATH": str(self.db)}, clear=False
        ), contextlib.redirect_stdout(sortie), contextlib.redirect_stderr(erreur):
            code = suite_admin.main(
                [
                    "auth",
                    "reset",
                    "--app",
                    "fabinventory",
                    "--yes",
                    "--password-stdin",
                    "--root",
                    str(self.root),
                    "--json",
                ]
            )
        return code, json.loads(sortie.getvalue())["results"][0], erreur.getvalue()

    def test_audit_fabinventory_refuse_pour_droits_delegue_au_conteneur(self):
        commandes = []

        def faux_docker(commande, **kwargs):
            commandes.append((commande, kwargs))
            if commande[:2] == ["docker", "exec"]:
                self.assertEqual(commande[3:5], ["--user", "100:101"])
                self.assertEqual(commande[5], "fabinventory")
                donnees = json.loads(kwargs["input"])
                self.assertEqual(donnees["db"], "/data/fabinventory.db")
                self.assertNotIn("nouveau-pass", kwargs["input"])
                self.assertNotIn("password_hash", kwargs["input"])
                valeurs = donnees["values"]
                connexion = suite_admin.sqlite3.connect(self.db)
                connexion.execute("DROP TRIGGER refuse_audit")
                noms = list(valeurs)
                connexion.execute(
                    "INSERT INTO audit_log ("
                    + ", ".join(noms)
                    + ") VALUES ("
                    + ", ".join("?" for _ in noms)
                    + ")",
                    [valeurs[nom] for nom in noms],
                )
                connexion.commit()
                connexion.close()
                return resultat(0)
            raise AssertionError("commande inattendue : " + repr(commande))

        with mock.patch.object(
            suite_admin, "_est_erreur_droits_sqlite", return_value=True
        ), mock.patch.object(
            suite_admin, "_target_owner", return_value=(100, 101)
        ), mock.patch.object(
            suite_admin.shutil, "which", return_value="/usr/bin/docker"
        ), mock.patch.object(
            suite_admin.subprocess, "run", side_effect=faux_docker
        ):
            code, resultat_reset, erreur = self._run(
                "CREATE TRIGGER refuse_audit BEFORE INSERT ON audit_log "
                "BEGIN SELECT RAISE(ABORT, 'attempt to write a readonly database'); END"
            )

        self.assertEqual(code, 0, erreur)
        self.assertNotIn("audit_error", resultat_reset)
        self.assertEqual(len(commandes), 1)
        connexion = suite_admin.sqlite3.connect(self.db)
        try:
            lignes = connexion.execute(
                "SELECT action, username FROM audit_log"
            ).fetchall()
            meta = connexion.execute(
                "SELECT value FROM app_meta WHERE key = 'auth_epoch'"
            ).fetchone()[0]
        finally:
            connexion.close()
        self.assertEqual(lignes, [("auth_reset_cli", "cli")])
        self.assertEqual(meta, "2")

    def test_audit_fabinventory_refuse_message_sans_sudo(self):
        with mock.patch.object(
            suite_admin.shutil, "which", return_value=None
        ), mock.patch.object(suite_admin.subprocess, "run") as run:
            code, resultat_reset, erreur = self._run(
                "CREATE TRIGGER refuse_audit BEFORE INSERT ON audit_log "
                "BEGIN SELECT RAISE(ABORT, 'attempt to write a readonly database'); END"
            )

        self.assertEqual(code, 0, erreur)
        run.assert_not_called()
        message = resultat_reset["audit_error"]
        self.assertIn("audit non écrit", message)
        self.assertIn("journal d'audit FabInventory", message)
        self.assertIn("nouveau mot de passe est bien appliqué", message)
        self.assertIn("journal de l'application continue de fonctionner", message)
        self.assertNotIn("sudo", message)
        self.assertNotIn("chmod", message)
        self.assertNotIn("chown", message)
        connexion = suite_admin.sqlite3.connect(self.db)
        try:
            hash_ecrit = connexion.execute(
                "SELECT password_hash FROM admin_users WHERE username = 'admin'"
            ).fetchone()[0]
        finally:
            connexion.close()
        self.assertEqual(hash_ecrit != "ancien", True)

    def test_script_sqlite_delegue_lit_le_json_utf8(self):
        valeurs = suite_admin._audit_valeurs_fabinventory(1, "admin", True, 2)
        payload = json.dumps(
            {"db": str(self.db), "values": valeurs}, ensure_ascii=False
        )
        resultat = subprocess.run(
            [sys.executable, "-c", suite_admin.AUDIT_CONTAINER_SCRIPT_SQLITE],
            input=payload,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        connexion = suite_admin.sqlite3.connect(self.db)
        try:
            resume = connexion.execute(
                "SELECT summary FROM audit_log"
            ).fetchone()[0]
        finally:
            connexion.close()
        self.assertIn("Réinitialisation CLI", resume)

    def test_copie_bak_garde_l_ancien_mot_de_passe(self):
        code, _, erreur = self._run()
        self.assertEqual(code, 0, erreur)
        sauvegardes = list(self.inv_dir.glob("fabinventory.db.bak-*"))
        self.assertEqual(len(sauvegardes), 1)
        connexion = suite_admin.sqlite3.connect(sauvegardes[0])
        try:
            ancien = connexion.execute(
                "SELECT password_hash FROM admin_users WHERE username = 'admin'"
            ).fetchone()[0]
        finally:
            connexion.close()
        self.assertEqual(ancien, "ancien")
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(sauvegardes[0].stat().st_mode), 0o600)


if __name__ == "__main__":
    unittest.main()
