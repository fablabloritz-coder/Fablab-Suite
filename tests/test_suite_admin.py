"""Tests du CLI local de récupération admin (`suite_admin.py`).

Le CLI doit rester utilisable sans Flask, conserver l'ancien mot de passe dans
une sauvegarde, incrémenter la version de session et ne jamais écrire de secret
dans le journal d'audit.
"""

import errno
import io
import json
import os
import sqlite3
import stat
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from werkzeug.security import check_password_hash, generate_password_hash  # noqa: E402

import suite_admin  # noqa: E402


class HachageTest(unittest.TestCase):
    def test_format_werkzeug_et_verification(self):
        hashed = suite_admin.hash_password("motdepasse")
        methode, salt, digest = hashed.split("$")
        self.assertEqual(methode, "scrypt:32768:8:1")
        self.assertEqual(len(salt), suite_admin.SALT_LENGTH)
        self.assertEqual(len(digest), 128)
        self.assertTrue(check_password_hash(hashed, "motdepasse"))
        self.assertFalse(check_password_hash(hashed, "autre"))

    def test_deux_hachages_du_meme_mot_de_passe_differents(self):
        self.assertNotEqual(
            suite_admin.hash_password("motdepasse"),
            suite_admin.hash_password("motdepasse"),
        )


class JsonResetTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.path = self.root / "FabHome" / "data" / "admin_auth.json"
        self.path.parent.mkdir(parents=True)
        self.ancien_hash = generate_password_hash("ancien-pass")
        self.path.write_text(
            json.dumps(
                {
                    "username": "admin",
                    "password_hash": self.ancien_hash,
                    "must_change_password": False,
                }
            ),
            encoding="utf-8",
        )

    def _run(self, args, stdin=None):
        sortie = io.StringIO()
        erreur = io.StringIO()
        contexte = mock.patch("sys.stdin", io.StringIO(stdin)) if stdin else mock.patch(
            "sys.stdin", io.StringIO("")
        )
        with contexte, redirect_stdout(sortie), redirect_stderr(erreur):
            code = suite_admin.main(args)
        return code, sortie.getvalue(), erreur.getvalue()

    def test_reset_legacy_cree_une_sauvegarde_et_incremente_la_version(self):
        code, sortie, erreur = self._run(
            [
                "auth",
                "reset",
                "--app",
                "fabhome",
                "--yes",
                "--password-stdin",
                "--root",
                str(self.root),
            ],
            stdin="nouveau-pass\n",
        )
        self.assertEqual(code, 0, erreur)
        self.assertIn("version 1", sortie)

        donnees = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(donnees["session_version"], 1)
        self.assertTrue(donnees["must_change_password"])
        self.assertTrue(check_password_hash(donnees["password_hash"], "nouveau-pass"))

        sauvegardes = list(self.path.parent.glob("admin_auth.json.bak-*"))
        self.assertEqual(len(sauvegardes), 1)
        ancienne = json.loads(sauvegardes[0].read_text(encoding="utf-8"))
        self.assertEqual(ancienne["password_hash"], self.ancien_hash)
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(sauvegardes[0].stat().st_mode), 0o600)

    def test_reset_ecrit_l_evenement_d_audit_sans_secret(self):
        code, _, erreur = self._run(
            [
                "auth",
                "reset",
                "--app",
                "fabhome",
                "--yes",
                "--password-stdin",
                "--root",
                str(self.root),
            ],
            stdin="nouveau-pass\n",
        )
        self.assertEqual(code, 0, erreur)
        journal = (self.path.parent / "audit.log").read_text(encoding="utf-8")
        self.assertIn('"event": "auth_reset_cli"', journal)
        self.assertIn('"actor": "cli"', journal)
        self.assertNotIn("nouveau-pass", journal)
        self.assertNotIn("password_hash", journal)

    def test_status_ne_divulgue_pas_le_hash(self):
        code, sortie, erreur = self._run(
            ["auth", "status", "--app", "fabhome", "--root", str(self.root)]
        )
        self.assertEqual(code, 0, erreur)
        self.assertIn("fabhome", sortie)
        self.assertIn(" 0 ", sortie)
        self.assertNotIn(self.ancien_hash, sortie)
        self.assertNotIn("password_hash", sortie)

    def test_dry_run_ne_modifie_rien(self):
        avant = self.path.read_bytes()
        code, sortie, erreur = self._run(
            [
                "auth",
                "reset",
                "--app",
                "fabhome",
                "--yes",
                "--password-stdin",
                "--root",
                str(self.root),
                "--dry-run",
            ]
        )
        self.assertEqual(code, 0, erreur)
        self.assertIn("dry-run", sortie)
        self.assertEqual(self.path.read_bytes(), avant)
        self.assertEqual(list(self.path.parent.glob("*.bak-*")), [])

    def test_all_exige_yes(self):
        code, _, erreur = self._run(
            [
                "auth",
                "reset",
                "--app",
                "all",
                "--password-stdin",
                "--root",
                str(self.root),
            ],
            stdin="nouveau-pass\n",
        )
        self.assertEqual(code, 1)
        self.assertIn("--yes", erreur)
        self.assertNotIn(
            "session_version", json.loads(self.path.read_text(encoding="utf-8"))
        )

    def test_reset_refuse_sans_confirmation(self):
        avant = self.path.read_bytes()
        code, _, erreur = self._run(
            [
                "auth",
                "reset",
                "--app",
                "fabhome",
                "--password-stdin",
                "--root",
                str(self.root),
            ],
            stdin="nouveau-pass\n",
        )
        self.assertEqual(code, 1)
        self.assertIn("--confirm", erreur)
        self.assertEqual(self.path.read_bytes(), avant)
        self.assertEqual(list(self.path.parent.glob("*.bak-*")), [])

    def test_data_dir_prend_le_dossier_docker(self):
        docker_data = self.root / "PretGo" / "docker-data" / "data"
        docker_data.mkdir(parents=True)
        docker_auth = docker_data / "admin_auth.json"
        docker_auth.write_text(
            json.dumps(
                {
                    "username": "admin",
                    "password_hash": self.ancien_hash,
                    "must_change_password": False,
                }
            ),
            encoding="utf-8",
        )
        code, sortie, erreur = self._run(
            [
                "auth",
                "reset",
                "--app",
                "pretgo",
                "--data-dir",
                str(docker_data),
                "--yes",
                "--password-stdin",
            ],
            stdin="nouveau-pass\n",
        )
        self.assertEqual(code, 0, erreur)
        self.assertIn("pretgo", sortie)
        donnees = json.loads(docker_auth.read_text(encoding="utf-8"))
        self.assertTrue(check_password_hash(donnees["password_hash"], "nouveau-pass"))
        self.assertEqual(donnees["session_version"], 1)
        self.assertFalse(
            (self.root / "PretGo" / "data" / "admin_auth.json").exists()
        )

    def test_audit_refuse_garde_le_mot_de_passe_et_la_version(self):
        # Cause du defaut : l'audit est ecrit apres le mot de passe. Un refus
        # d'ecriture ne doit pas effacer ce qui est deja reussi.
        with mock.patch(
            "suite_admin._append_audit",
            side_effect=PermissionError(
                13, "Permission denied", str(self.path.parent / "audit.log")
            ),
        ):
            resultat = suite_admin._reset_json(
                self.root, "fabhome", "nouveau-pass", True, False
            )

        self.assertEqual(resultat["session_version"], 1)
        self.assertIn("audit non écrit", resultat["audit_error"])
        self.assertIn(str(self.path.parent), resultat["audit_error"])
        donnees = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertTrue(
            check_password_hash(donnees["password_hash"], "nouveau-pass")
        )

    def test_chmod_refuse_ne_perd_pas_le_mot_de_passe(self):
        vrai_chmod = os.chmod

        def refuser_les_fichiers_ecrits(path, mode, **kwargs):
            if ".admin_auth-" in str(path) or ".bak-" in str(path):
                raise PermissionError(13, "Permission denied", str(path))
            return vrai_chmod(path, mode, **kwargs)

        with mock.patch(
            "suite_admin.os.chmod", side_effect=refuser_les_fichiers_ecrits
        ):
            resultat = suite_admin._reset_json(
                self.root, "fabhome", "nouveau-pass", True, False
            )

        self.assertEqual(resultat["session_version"], 1)
        donnees = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertTrue(
            check_password_hash(donnees["password_hash"], "nouveau-pass")
        )

    def test_un_fichier_reecrit_garde_son_proprietaire(self):
        # Docker tourne en root : sans chown, admin_auth.json reste 0600 et
        # appartient a root. L'application, qui tourne en `app`, ne peut plus
        # le lire. Le fichier doit revenir a son proprietaire d'origine.
        appels = []

        def noter(chemin, uid, gid):
            appels.append((str(chemin), uid, gid))

        with mock.patch("suite_admin.os.chown", side_effect=noter):
            resultat = suite_admin._reset_json(
                self.root, "fabhome", "nouveau-pass", True, False
            )

        self.assertEqual(resultat["session_version"], 1)
        info = self.path.stat()
        cibles = [appel for appel in appels if appel[0] == str(self.path)]
        self.assertTrue(cibles)
        self.assertEqual(cibles[-1][1:], (info.st_uid, info.st_gid))
        noms = {Path(appel[0]).name for appel in appels}
        self.assertIn("audit.log", noms)
        self.assertTrue(any(nom.startswith("admin_auth.json.bak-") for nom in noms))

    def test_un_compte_cree_reprend_le_proprietaire_du_dossier(self):
        self.path.unlink()
        appels = []
        with mock.patch(
            "suite_admin.os.chown",
            side_effect=lambda chemin, uid, gid: appels.append((str(chemin), uid, gid)),
        ):
            suite_admin._reset_json(self.root, "fabhome", "nouveau-pass", True, False)

        dossier = self.path.parent.stat()
        cibles = [appel for appel in appels if appel[0] == str(self.path)]
        self.assertTrue(cibles)
        self.assertEqual(cibles[-1][1:], (dossier.st_uid, dossier.st_gid))

    def test_un_chown_refuse_en_root_est_signale(self):
        # En root (conteneur Docker), un chown rate laisse un fichier 0600
        # illisible pour l'application : le resultat doit le dire.
        with mock.patch(
            "suite_admin.os.chown", side_effect=PermissionError(1, "refus") 
        ), mock.patch("suite_admin.os.geteuid", return_value=0, create=True):
            resultat = suite_admin._reset_json(
                self.root, "fabhome", "nouveau-pass", True, False
            )

        self.assertIn("owner_error", resultat)
        self.assertIn("sudo chown", resultat["owner_error"])
        self.assertEqual(resultat["session_version"], 1)

    def test_generate_json_exige_show_password(self):
        code, _, erreur = self._run(
            [
                "auth",
                "reset",
                "--app",
                "fabhome",
                "--generate",
                "--json",
                "--root",
                str(self.root),
            ]
        )
        self.assertEqual(code, 1)
        self.assertIn("--show-password", erreur)


class CinqBasesTest(unittest.TestCase):
    """Un seul geste pour les cinq apps, memes dossiers que le compose."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.ancien_hash = generate_password_hash("ancien-pass")
        self.dirs = {}
        for app, rel in (
            ("fabhome", "FabHome/data"),
            ("fabtrack", "Fabtrack/docker-data/data"),
            ("pretgo", "PretGo/docker-data/data"),
            ("fabboard", "FabBoard/docker-data/data"),
        ):
            dossier = self.root / rel
            dossier.mkdir(parents=True)
            (dossier / "admin_auth.json").write_text(
                json.dumps(
                    {
                        "username": "admin",
                        "password_hash": self.ancien_hash,
                        "must_change_password": False,
                        "session_version": 1,
                    }
                ),
                encoding="utf-8",
            )
            self.dirs[app] = dossier
        self.inv_dir = self.root / "FabInventory/docker-data/data"
        self.inv_dir.mkdir(parents=True)
        self.db_path = self.inv_dir / "fabinventory.db"
        connexion = sqlite3.connect(self.db_path)
        connexion.executescript(
            """
            CREATE TABLE admin_users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                is_active INTEGER DEFAULT 1
            );
            CREATE TABLE app_meta (key TEXT PRIMARY KEY, value TEXT DEFAULT '');
            CREATE TABLE materiels (id INTEGER PRIMARY KEY, nom TEXT);
            INSERT INTO admin_users (username, password_hash) VALUES ('admin', 'ancien');
            INSERT INTO app_meta (key, value) VALUES ('auth_epoch', '1');
            INSERT INTO materiels (nom) VALUES ('Perceuse');
            """
        )
        connexion.commit()
        connexion.close()

    def _args(self, *extra):
        cartographie = ",".join(
            f"{app}={dossier}" for app, dossier in self.dirs.items()
        )
        return [
            "auth",
            "reset",
            "--app",
            "all",
            "--data-dirs",
            cartographie,
            "--yes",
            "--json",
            *extra,
        ]

    def _run(self, extra, stdin="nouveau-pass\n", env=None):
        sortie = io.StringIO()
        erreur = io.StringIO()
        with mock.patch("sys.stdin", io.StringIO(stdin)), mock.patch.dict(
            os.environ, env or {}, clear=False
        ), redirect_stdout(sortie), redirect_stderr(erreur):
            code = suite_admin.main(self._args(*extra))
        donnees = {}
        if sortie.getvalue().strip():
            donnees = json.loads(sortie.getvalue())
        return code, donnees, erreur.getvalue()

    def _env_fabinventory(self):
        return {"FABINVENTORY_DB_PATH": str(self.db_path)}

    def _run_app(self, app, password, username="secours.fablab"):
        cartographie = ",".join(
            f"{cle}={dossier}" for cle, dossier in self.dirs.items()
        )
        sortie = io.StringIO()
        erreur = io.StringIO()
        args = [
            "auth",
            "reset",
            "--app",
            app,
            "--data-dirs",
            cartographie,
            "--username",
            username,
            "--password-stdin",
            "--yes",
            "--no-force-change",
            "--i-know",
            "--json",
        ]
        with mock.patch("sys.stdin", io.StringIO(password + "\n")), mock.patch.dict(
            os.environ, self._env_fabinventory(), clear=False
        ), redirect_stdout(sortie), redirect_stderr(erreur):
            code = suite_admin.main(args)
        donnees = {}
        if sortie.getvalue().strip():
            donnees = json.loads(sortie.getvalue())
        return code, donnees, erreur.getvalue()

    def test_les_cinq_bases_recoivent_le_meme_mot_de_passe(self):
        code, donnees, erreur = self._run(
            ["--password-stdin"], env=self._env_fabinventory()
        )

        self.assertEqual(code, 0, erreur)
        self.assertEqual(donnees["errors"], [])
        self.assertEqual(
            sorted(resultat["app"] for resultat in donnees["results"]),
            ["fabboard", "fabhome", "fabinventory", "fabtrack", "pretgo"],
        )
        for app, dossier in self.dirs.items():
            contenu = json.loads(
                (dossier / "admin_auth.json").read_text(encoding="utf-8")
            )
            self.assertTrue(
                check_password_hash(contenu["password_hash"], "nouveau-pass"), app
            )
            self.assertEqual(contenu["session_version"], 2, app)
            self.assertRegex(
                contenu["password_changed_at"], r"\.\d{6}\+00:00$", app
            )
            self.assertEqual(
                len(list(dossier.glob("admin_auth.json.bak-*"))), 1, app
            )

        connexion = sqlite3.connect(self.db_path)
        connexion.row_factory = sqlite3.Row
        try:
            compte = connexion.execute(
                "SELECT password_hash FROM admin_users WHERE username = 'admin'"
            ).fetchone()
            self.assertTrue(
                check_password_hash(compte["password_hash"], "nouveau-pass")
            )
            meta = {
                ligne["key"]: ligne["value"]
                for ligne in connexion.execute("SELECT key, value FROM app_meta")
            }
            self.assertEqual(meta["auth_epoch"], "2")
            self.assertGreater(float(meta["auth_epoch_changed_at"]), 0)
            self.assertEqual(
                connexion.execute("SELECT COUNT(*) FROM materiels").fetchone()[0],
                1,
            )
        finally:
            connexion.close()

    def test_reset_fonctionne_sans_application_demarree(self):
        # Aucune commande n'est lancee : ce reset ne depend ni de Docker ni
        # d'une application en marche, seulement des fichiers sur le disque.
        with mock.patch("subprocess.run") as run, mock.patch(
            "subprocess.Popen"
        ) as popen:
            code, donnees, erreur = self._run(
                ["--password-stdin"], env=self._env_fabinventory()
            )

        self.assertEqual(code, 0, erreur)
        self.assertEqual(len(donnees["results"]), 5)
        run.assert_not_called()
        popen.assert_not_called()

    def _state(self):
        sortie = io.StringIO()
        erreur = io.StringIO()
        cartographie = ",".join(
            f"{app}={dossier}" for app, dossier in self.dirs.items()
        )
        with mock.patch.dict(
            os.environ, self._env_fabinventory(), clear=False
        ), redirect_stdout(sortie), redirect_stderr(erreur):
            code = suite_admin.main(
                [
                    "auth",
                    "state",
                    "--app",
                    "all",
                    "--data-dirs",
                    cartographie,
                    "--json",
                ]
            )
        donnees = json.loads(sortie.getvalue()) if sortie.getvalue().strip() else {}
        return code, donnees, erreur.getvalue()

    def test_reset_unifie_identifiant_et_marqueur_sur_les_cinq(self):
        code, donnees, erreur = self._run(
            ["--password-stdin", "--username", "secours.fablab"],
            env=self._env_fabinventory(),
        )

        self.assertEqual(code, 0, erreur)
        self.assertEqual(donnees["errors"], [])
        marqueurs = set()
        for app, dossier in self.dirs.items():
            contenu = json.loads(
                (dossier / "admin_auth.json").read_text(encoding="utf-8")
            )
            self.assertEqual(contenu["username"], "secours.fablab", app)
            self.assertTrue(contenu["suite_credential_id"], app)
            marqueurs.add(contenu["suite_credential_id"])
        connexion = sqlite3.connect(self.db_path)
        connexion.row_factory = sqlite3.Row
        try:
            compte = connexion.execute(
                "SELECT username, password_hash FROM admin_users "
                "WHERE username = 'secours.fablab'"
            ).fetchone()
            self.assertIsNotNone(compte)
            self.assertTrue(
                check_password_hash(compte["password_hash"], "nouveau-pass")
            )
            meta = {
                ligne["key"]: ligne["value"]
                for ligne in connexion.execute(
                    "SELECT key, value FROM app_meta WHERE key IN "
                    "('suite_admin_username', 'suite_credential_id')"
                )
            }
            self.assertEqual(meta["suite_admin_username"], "secours.fablab")
            self.assertTrue(meta["suite_credential_id"])
            marqueurs.add(meta["suite_credential_id"])
        finally:
            connexion.close()
        self.assertEqual(len(marqueurs), 1)
        self.assertTrue(
            all(resultat.get("verified") for resultat in donnees["results"])
        )

        code, etat, erreur = self._state()
        self.assertEqual(code, 0, erreur)
        self.assertTrue(etat["unified"])
        self.assertFalse(etat["different"])
        self.assertEqual(etat["username"], "secours.fablab")
        self.assertEqual(len(etat["apps"]), 5)
        self.assertEqual(etat["errors"], [])
        texte = json.dumps(etat, ensure_ascii=False)
        self.assertNotIn("nouveau-pass", texte)
        self.assertNotIn("password_hash", texte)
        self.assertNotIn("suite_credential_id", texte)

    def test_reprise_partielle_garde_le_marqueur_si_le_compte_est_identique(self):
        code, _, erreur = self._run(
            ["--password-stdin", "--username", "secours.fablab"],
            env=self._env_fabinventory(),
        )
        self.assertEqual(code, 0, erreur)

        code, donnees, erreur = self._run_app("fabhome", "nouveau-pass")
        self.assertEqual(code, 0, erreur)
        self.assertEqual(donnees["errors"], [])
        code, etat, erreur = self._state()
        self.assertEqual(code, 0, erreur)
        self.assertTrue(etat["unified"])
        self.assertFalse(etat["different"])

    def test_reprise_partielle_avec_un_autre_mot_de_passe_devient_differente(self):
        code, _, erreur = self._run(
            ["--password-stdin", "--username", "secours.fablab"],
            env=self._env_fabinventory(),
        )
        self.assertEqual(code, 0, erreur)

        code, _, erreur = self._run_app("fabhome", "autre-pass-9")
        self.assertEqual(code, 0, erreur)
        code, etat, erreur = self._state()
        self.assertEqual(code, 0, erreur)
        self.assertFalse(etat["unified"])
        self.assertTrue(etat["different"])

    def test_state_signale_des_comptes_differents(self):
        code, etat, erreur = self._state()

        self.assertEqual(code, 0, erreur)
        self.assertFalse(etat["unified"])
        self.assertTrue(etat["different"])
        self.assertEqual(etat["username"], "")
        self.assertEqual(
            sorted(app["app"] for app in etat["apps"]),
            ["fabboard", "fabhome", "fabinventory", "fabtrack", "pretgo"],
        )

    def test_verify_accepte_l_identifiant_unifie(self):
        code, _, erreur = self._run(
            ["--password-stdin", "--username", "secours.fablab"],
            env=self._env_fabinventory(),
        )
        self.assertEqual(code, 0, erreur)
        sortie = io.StringIO()
        cartographie = ",".join(
            f"{app}={dossier}" for app, dossier in self.dirs.items()
        )
        with mock.patch("sys.stdin", io.StringIO("nouveau-pass\n")), mock.patch.dict(
            os.environ, self._env_fabinventory(), clear=False
        ), redirect_stdout(sortie):
            code = suite_admin.main(
                [
                    "auth",
                    "verify",
                    "--app",
                    "all",
                    "--data-dirs",
                    cartographie,
                    "--username",
                    "secours.fablab",
                    "--password-stdin",
                    "--json",
                ]
            )
        resultat = json.loads(sortie.getvalue())
        self.assertEqual(code, 0)
        self.assertEqual(resultat["errors"], [])
        self.assertEqual(len(resultat["results"]), 5)
        self.assertTrue(all(r["ok"] for r in resultat["results"]))

    def test_identifiant_invalide_refuse_sans_ecriture(self):
        avant = {
            app: (dossier / "admin_auth.json").read_bytes()
            for app, dossier in self.dirs.items()
        }
        code, donnees, erreur = self._run(
            ["--password-stdin", "--username", "nom invalide!"],
            env=self._env_fabinventory(),
        )

        self.assertNotEqual(code, 0)
        self.assertEqual(donnees, {})
        self.assertIn("identifiant", erreur.lower())
        for app, dossier in self.dirs.items():
            self.assertEqual(
                (dossier / "admin_auth.json").read_bytes(), avant[app], app
            )

    def test_cli_audit_refuse_rend_quand_meme_le_mot_de_passe(self):
        with mock.patch(
            "suite_admin._append_audit",
            side_effect=PermissionError(
                13, "Permission denied", "audit.log"
            ),
        ):
            code, donnees, erreur = self._run(
                ["--generate", "--show-password"], env=self._env_fabinventory()
            )

        self.assertEqual(code, 0, erreur)
        self.assertEqual(donnees["errors"], [])
        self.assertTrue(donnees["results"][0]["audit_error"])
        self.assertTrue(donnees["results"][0]["password"])

    def test_dossier_non_inscriptible_dit_le_dossier_le_proprietaire_et_l_action(self):
        original = suite_admin._write_json_atomic

        def refuser_fabhome(path, donnees):
            if "FabHome" in str(path):
                raise PermissionError(13, "Permission denied", str(path))
            return original(path, donnees)

        with mock.patch(
            "suite_admin._write_json_atomic", side_effect=refuser_fabhome
        ), mock.patch(
            "suite_admin._owner_label",
            return_value="root:root (uid 0, gid 0)",
        ):
            code, donnees, erreur = self._run(
                ["--password-stdin"], env=self._env_fabinventory()
            )

        self.assertEqual(code, 1)
        self.assertEqual(
            [resultat["app"] for resultat in donnees["results"]],
            ["fabtrack", "pretgo", "fabboard", "fabinventory"],
        )
        self.assertEqual([echec["app"] for echec in donnees["errors"]], ["fabhome"])
        message = donnees["errors"][0]["error"]
        self.assertIn(str(self.dirs["fabhome"]), message)
        self.assertIn("Propriétaire :", message)
        self.assertIn("Action :", message)
        self.assertIn("docker run", message)
        ancien = json.loads(
            (self.dirs["fabhome"] / "admin_auth.json").read_text(encoding="utf-8")
        )
        self.assertEqual(ancien["session_version"], 1)

    def test_disque_plein_n_est_pas_un_probleme_de_droits(self):
        with mock.patch(
            "suite_admin._write_json_atomic",
            side_effect=OSError(errno.ENOSPC, "No space left on device"),
        ):
            code, donnees, erreur = self._run(
                ["--password-stdin"], env=self._env_fabinventory()
            )

        self.assertEqual(code, 1)
        message = donnees["errors"][0]["error"]
        self.assertIn("disque plein", message)
        self.assertNotIn("droits root", message)

    def test_mot_de_passe_trop_court_refuse(self):
        avant = {
            app: (dossier / "admin_auth.json").read_bytes()
            for app, dossier in self.dirs.items()
        }

        code, _, erreur = self._run(
            ["--password-stdin"], stdin="12345\n", env=self._env_fabinventory()
        )

        self.assertEqual(code, 1)
        self.assertIn(
            f"au moins {suite_admin.MIN_PASSWORD_LENGTH} caracteres", erreur
        )
        for app, dossier in self.dirs.items():
            self.assertEqual((dossier / "admin_auth.json").read_bytes(), avant[app])
            self.assertEqual(list(dossier.glob("*.bak-*")), [])

    def test_un_dossier_absent_est_une_erreur_pas_une_ecriture_ailleurs(self):
        cartographie = ",".join(
            f"{app}={dossier}"
            for app, dossier in self.dirs.items()
            if app != "fabboard"
        )
        sortie = io.StringIO()
        with mock.patch("sys.stdin", io.StringIO("nouveau-pass\n")), mock.patch.dict(
            os.environ, self._env_fabinventory(), clear=False
        ), redirect_stdout(sortie):
            code = suite_admin.main(
                [
                    "auth",
                    "reset",
                    "--app",
                    "all",
                    "--data-dirs",
                    cartographie,
                    "--yes",
                    "--json",
                    "--password-stdin",
                ]
            )

        donnees = json.loads(sortie.getvalue())
        self.assertEqual(code, 1)
        self.assertEqual([e["app"] for e in donnees["errors"]], ["fabboard"])
        self.assertFalse(
            (self.root / "FabBoard" / "data" / "admin_auth.json").exists()
        )


class FabInventoryResetTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.db_path = self.root / "FabInventory" / "FabInventory" / "fabinventory.db"
        self.db_path.parent.mkdir(parents=True)
        connexion = sqlite3.connect(self.db_path)
        connexion.executescript(
            """
            CREATE TABLE admin_users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                role TEXT DEFAULT 'admin',
                is_active INTEGER DEFAULT 1
            );
            CREATE TABLE app_meta (key TEXT PRIMARY KEY, value TEXT DEFAULT '');
            CREATE TABLE audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                username TEXT NOT NULL DEFAULT '',
                user_id INTEGER,
                action TEXT NOT NULL,
                target_type TEXT NOT NULL DEFAULT '',
                target_id INTEGER,
                target_label TEXT NOT NULL DEFAULT '',
                summary TEXT NOT NULL DEFAULT '',
                ip TEXT NOT NULL DEFAULT ''
            );
            INSERT INTO admin_users (username, password_hash)
                VALUES ('admin', 'ancien');
            INSERT INTO app_meta (key, value)
                VALUES ('admin_password_is_default', '0');
            """
        )
        connexion.commit()
        connexion.close()

    def test_reset_met_a_jour_le_hash_et_l_epoch_sans_toucher_au_drapeau(self):
        sortie = io.StringIO()
        erreur = io.StringIO()
        with mock.patch("sys.stdin", io.StringIO("nouveau-pass\n")), redirect_stdout(
            sortie
        ), redirect_stderr(erreur):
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
        self.assertEqual(code, 0, erreur.getvalue())
        resultat = json.loads(sortie.getvalue())["results"][0]
        self.assertEqual(resultat["session_version"], 1)

        connexion = sqlite3.connect(self.db_path)
        connexion.row_factory = sqlite3.Row
        try:
            compte = connexion.execute(
                "SELECT password_hash, is_active FROM admin_users WHERE username = 'admin'"
            ).fetchone()
            self.assertTrue(check_password_hash(compte["password_hash"], "nouveau-pass"))
            self.assertEqual(compte["is_active"], 1)
            meta = {
                ligne["key"]: ligne["value"]
                for ligne in connexion.execute("SELECT key, value FROM app_meta")
            }
            self.assertEqual(meta["auth_epoch"], "1")
            self.assertGreater(float(meta["auth_epoch_changed_at"]), 0)
            # Le drapeau n'est plus ecrit : la valeur existante reste intacte.
            self.assertEqual(meta["admin_password_is_default"], "0")
            audit = connexion.execute(
                "SELECT action, username, ip FROM audit_log"
            ).fetchone()
            self.assertEqual(audit["action"], "auth_reset_cli")
            self.assertEqual(audit["username"], "cli")
            self.assertEqual(audit["ip"], "local")
        finally:
            connexion.close()

        sauvegardes = list(self.db_path.parent.glob("fabinventory.db.bak-*"))
        self.assertEqual(len(sauvegardes), 1)
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(sauvegardes[0].stat().st_mode), 0o600)

    def test_audit_refuse_ne_perd_pas_le_mot_de_passe_fabinventory(self):
        connexion = sqlite3.connect(self.db_path)
        connexion.execute(
            "CREATE TRIGGER refuse_audit BEFORE INSERT ON audit_log "
            "BEGIN SELECT RAISE(ABORT, 'audit refuse'); END;"
        )
        connexion.commit()
        connexion.close()

        sortie = io.StringIO()
        with mock.patch("sys.stdin", io.StringIO("nouveau-pass\n")), redirect_stdout(
            sortie
        ):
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

        self.assertEqual(code, 0)
        resultat = json.loads(sortie.getvalue())["results"][0]
        self.assertIn("audit non écrit", resultat["audit_error"])
        connexion = sqlite3.connect(self.db_path)
        connexion.row_factory = sqlite3.Row
        try:
            compte = connexion.execute(
                "SELECT password_hash FROM admin_users WHERE username = 'admin'"
            ).fetchone()
            self.assertTrue(
                check_password_hash(compte["password_hash"], "nouveau-pass")
            )
            meta = connexion.execute(
                "SELECT value FROM app_meta WHERE key = 'auth_epoch'"
            ).fetchone()
            self.assertEqual(meta["value"], "1")
        finally:
            connexion.close()

    def test_base_non_accessible_dit_le_dossier_et_l_action(self):
        sortie = io.StringIO()
        with mock.patch(
            "suite_admin._connect_sqlite",
            side_effect=sqlite3.OperationalError("unable to open database file"),
        ), mock.patch("sys.stdin", io.StringIO("nouveau-pass\n")), redirect_stdout(
            sortie
        ):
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

        donnees = json.loads(sortie.getvalue())
        self.assertEqual(code, 1)
        message = donnees["errors"][0]["error"]
        self.assertIn(str(self.db_path.parent), message)
        self.assertIn("Propriétaire :", message)
        self.assertIn("Action :", message)

    def test_status_lit_l_epoch_sqlite(self):
        sortie = io.StringIO()
        with redirect_stdout(sortie):
            code = suite_admin.main(
                ["auth", "status", "--app", "fabinventory", "--root", str(self.root)]
            )
        self.assertEqual(code, 0)
        self.assertIn("fabinventory", sortie.getvalue())
        self.assertNotIn("password_hash", sortie.getvalue())


class SidecarsLectureHoteTest(unittest.TestCase):
    """Une lecture hote de FabInventory ne laisse pas de -wal/-shm bloquants.

    `suite_admin.py auth state` tourne sur l'hote sous l'operateur : SQLite
    cree un `-wal` vide et un `-shm` a son uid sur une base WAL du conteneur
    `app`, qui ne peut plus ecrire ensuite (`attempt to write a readonly
    database`).
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        dossier = self.root / "FabInventory" / "docker-data" / "data"
        dossier.mkdir(parents=True)
        self.db_path = dossier / "fabinventory.db"
        connexion = sqlite3.connect(self.db_path)
        try:
            connexion.execute("PRAGMA journal_mode=WAL")
            connexion.executescript(
                """
                CREATE TABLE admin_users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    is_active INTEGER DEFAULT 1
                );
                CREATE TABLE app_meta (key TEXT PRIMARY KEY, value TEXT DEFAULT '');
                INSERT INTO admin_users (username, password_hash)
                    VALUES ('admin', 'hash');
                INSERT INTO app_meta (key, value)
                    VALUES ('auth_epoch', '2');
                """
            )
            connexion.commit()
        finally:
            connexion.close()
        self._sans_sidecars()

    def _sans_sidecars(self):
        for suffixe in ("-wal", "-shm"):
            Path(str(self.db_path) + suffixe).unlink(missing_ok=True)

    def _sidecars(self):
        return [
            suffixe
            for suffixe in ("-wal", "-shm")
            if Path(str(self.db_path) + suffixe).exists()
        ]

    def test_lectures_hote_sans_sidecar(self):
        self.assertEqual(self._sidecars(), [])
        with mock.patch.dict(
            os.environ, {"FABINVENTORY_DB_PATH": str(self.db_path)}, clear=False
        ):
            entree = suite_admin._state_fabinventory(self.db_path)
            self.assertEqual(self._sidecars(), [])
            self.assertEqual(entree["username"], "admin")
            self.assertEqual(entree["error"], "")
            statut = suite_admin._status_fabinventory("fabinventory", self.db_path)
            self.assertEqual(self._sidecars(), [])
            self.assertEqual(statut["session_version"], 2)
            self.assertFalse(
                suite_admin._verify_fabinventory(self.db_path, "mauvais", 5)
            )
            self.assertEqual(self._sidecars(), [])

    def test_cli_auth_state_ne_laisse_pas_de_sidecar(self):
        sortie = io.StringIO()
        with mock.patch.dict(
            os.environ, {"FABINVENTORY_DB_PATH": str(self.db_path)}, clear=False
        ), redirect_stdout(sortie):
            code = suite_admin.main(
                [
                    "auth",
                    "state",
                    "--app",
                    "fabinventory",
                    "--root",
                    str(self.root),
                    "--json",
                ]
            )
        self.assertEqual(code, 0)
        self.assertEqual(self._sidecars(), [])

    def test_sidecars_operateur_bloquants(self):
        self.assertEqual(
            suite_admin._sidecars_operateur_bloquants(
                100, 1000, {"-wal": (1000, 0), "-shm": (1000, 32768)}
            ),
            {"-wal", "-shm"},
        )
        self.assertEqual(
            suite_admin._sidecars_operateur_bloquants(
                100, 1000, {"-wal": (1000, 4096), "-shm": (1000, 32768)}
            ),
            set(),
        )
        self.assertEqual(
            suite_admin._sidecars_operateur_bloquants(
                1000, 1000, {"-wal": (1000, 0), "-shm": (1000, 32768)}
            ),
            set(),
        )
        self.assertEqual(
            suite_admin._sidecars_operateur_bloquants(
                100, 1000, {"-shm": (1000, 32768)}
            ),
            {"-shm"},
        )


if __name__ == "__main__":
    unittest.main()
