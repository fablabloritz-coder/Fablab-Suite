"""Le helper distant « reset-suite-admin » sur une fausse installation.

Ces tests lancent le vrai `fabsuite-ubuntu.sh` (bash), pas un mock : c'est le
seul moyen de voir que `set -e` ne coupe pas le script quand `suite_admin.py`
sort en 1, et que le pré-vol refuse avant la moindre écriture.

Le second cas est celui de servlefchr : les dossiers de données appartiennent
à root, le compte SSH n'a pas sudo, et `docker` marche sans sudo. Un faux
`docker` reproduit le privilège de root (il rend les dossiers montés
inscriptibles), ce qui permet de tester la décision et la commande exacte.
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

FAUX_DOCKER = '''#!/usr/bin/env python3
"""Faux Docker : même arguments, même sortie, privilège de root simulé."""
import os
import stat
import subprocess
import sys

MODE = os.environ.get("FAKE_DOCKER_MODE", "ok")
JOURNAL = os.environ.get("FAKE_DOCKER_JOURNAL")
IMAGE = os.environ.get("FAKE_DOCKER_IMAGE", "fabhome-test")
args = sys.argv[1:]
if JOURNAL:
    with open(JOURNAL, "a", encoding="utf-8") as sortie:
        sortie.write(" ".join(args) + "\\n")
if not args:
    sys.exit(2)
commande = args[0]
if commande == "info":
    if MODE == "no-info":
        sys.stderr.write(
            "permission denied while trying to connect to the Docker daemon socket\\n"
        )
        sys.exit(1)
    if MODE == "down":
        sys.stderr.write(
            "Cannot connect to the Docker daemon at unix:///var/run/docker.sock\\n"
        )
        sys.exit(1)
    sys.exit(0)
if commande == "inspect":
    print("" if MODE == "no-image" else IMAGE)
    sys.exit(0)
if commande == "image":
    if MODE == "no-image":
        sys.exit(0)
    if args[1:2] == ["inspect"]:
        sys.exit(0)
    print(IMAGE)
    sys.exit(0)
if commande != "run":
    sys.exit(0)

# `docker run` : le vrai moteur écrit en root. Le faux reproduit ce droit en
# rendant inscriptibles les dossiers montés avant de lancer la commande.
programme = None
montages = []
environnement = {}
command = []
i = 1
indice_image = None
while i < len(args):
    option = args[i]
    if option in ("-u", "-w", "--network", "-e", "-v", "--entrypoint"):
        valeur = args[i + 1] if i + 1 < len(args) else ""
        if option == "-v":
            montages.append(valeur)
        elif option == "-e":
            cle, _, val = valeur.partition("=")
            environnement[cle] = val
        elif option == "--entrypoint":
            programme = valeur
        i += 2
        continue
    if option in ("--rm", "-i"):
        i += 1
        continue
    indice_image = i
    break
if indice_image is None:
    sys.exit(2)
command = args[indice_image + 1:]

for spec in montages:
    source = spec.split(":")[0]
    if os.path.isdir(source):
        for racine, _dossiers, fichiers in os.walk(source):
            os.chmod(racine, os.stat(racine).st_mode | stat.S_IRWXU)
            for fichier in fichiers:
                chemin = os.path.join(racine, fichier)
                os.chmod(
                    chemin,
                    os.stat(chemin).st_mode | stat.S_IRUSR | stat.S_IWUSR,
                )
    elif os.path.isfile(source):
        os.chmod(source, os.stat(source).st_mode | stat.S_IRUSR | stat.S_IWUSR)

module = os.environ.get("FAKE_DOCKER_MODULE", "")
command = [
    module if argument.startswith("/opt/fabsuite/") else argument
    for argument in command
]
environnement_complet = dict(os.environ)
environnement_complet.update(environnement)
sys.exit(subprocess.call([programme or "python3"] + command, env=environnement_complet))
'''


def preparer_installation(base: Path):
    """Fausse installation : cinq dossiers de données et un module."""
    home = base / "home"
    install = home / "fablab-suite"
    work = base / "script"
    install.mkdir(parents=True)
    work.mkdir()
    shutil.copy(SCRIPT, work / "fabsuite-ubuntu.sh")
    shutil.copy(ADMIN, work / "suite_admin.py")
    shutil.copy(ADMIN, install / "suite_admin.py")
    for app, rel in DOSSIERS.items():
        dossier = install / app / rel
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
    inv = install / "FabInventory" / "docker-data" / "data"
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
    return home, install, work


def path_sans_docker(base: Path) -> str:
    """PATH complet, sauf la commande `docker`."""
    dossier = base / "bin-sans-docker"
    dossier.mkdir()
    for entree in os.environ.get("PATH", "").split(":"):
        if not entree or not os.path.isdir(entree):
            continue
        for nom in os.listdir(entree):
            if nom == "docker":
                continue
            cible = dossier / nom
            if cible.exists():
                continue
            try:
                cible.symlink_to(Path(entree) / nom)
            except OSError:
                pass
    return str(dossier)


class ResetSuiteAdminHelperTest(unittest.TestCase):
    def setUp(self):
        self.temp = Path(tempfile.mkdtemp(prefix="fabsuite-helper-"))
        self.home, self.install, self.work = preparer_installation(self.temp)

    def tearDown(self):
        shutil.rmtree(self.temp, ignore_errors=True)

    def _lancer(self, args=None, stdin=None):
        env = dict(os.environ)
        env["HOME"] = str(self.home)
        commande = [
            BASH,
            str(self.work / "fabsuite-ubuntu.sh"),
            "reset-suite-admin",
            "--confirm",
            *(args if args is not None else ["--generate"]),
        ]
        return subprocess.run(
            commande,
            input=stdin,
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

    def test_identifiant_et_mot_de_passe_par_stdin_unifient_les_cinq(self):
        resultat = self._lancer(
            ["--username", "secours.fablab", "--password-stdin"],
            stdin="Nouveau-Secret_123\n",
        )

        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
        self.assertNotIn("Nouveau-Secret_123", resultat.stdout)
        self.assertEqual(resultat.stdout.count('"app"'), 5)
        for app, rel in DOSSIERS.items():
            donnees = json.loads(
                (self.install / app / rel / "admin_auth.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertEqual(donnees["username"], "secours.fablab", app)
        etat = subprocess.run(
            [
                BASH,
                str(self.work / "fabsuite-ubuntu.sh"),
                "suite-admin-state",
                "--json",
            ],
            capture_output=True,
            text=True,
            timeout=120,
            cwd=str(self.work),
            env={**os.environ, "HOME": str(self.home)},
        )
        self.assertEqual(etat.returncode, 0, etat.stdout + etat.stderr)
        lignes = [
            ligne[len("[suite-admin] ") :]
            for ligne in etat.stdout.splitlines()
            if ligne.startswith("[suite-admin] ")
        ]
        donnees = json.loads("\n".join(lignes))
        self.assertTrue(donnees["unified"])
        self.assertEqual(donnees["username"], "secours.fablab")
        self.assertEqual(len(donnees["apps"]), 5)
        self.assertNotIn("Nouveau-Secret_123", etat.stdout)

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


class ResetSuiteAdminDockerTest(unittest.TestCase):
    """Le cas réel : dossiers root, compte SSH sans sudo, docker utilisable."""

    def setUp(self):
        self.temp = Path(tempfile.mkdtemp(prefix="fabsuite-docker-"))
        self.home, self.install, self.work = preparer_installation(self.temp)
        self.bin = self.temp / "bin"
        self.bin.mkdir()
        self.docker = self.bin / "docker"
        self.docker.write_text(FAUX_DOCKER, encoding="utf-8")
        self.docker.chmod(0o755)
        self.journal = self.temp / "docker.log"
        # Fichiers écrits par les conteneurs : root, droits serrés. Le compte
        # SSH ne peut ni les lire ni les remplacer.
        for app, rel in DOSSIERS.items():
            dossier = self.install / app / rel
            for fichier in dossier.iterdir():
                fichier.chmod(0o444)
            dossier.chmod(0o555)
        self.inv = self.install / "FabInventory" / "docker-data" / "data"
        for fichier in self.inv.iterdir():
            fichier.chmod(0o444)
        self.inv.chmod(0o555)

    def tearDown(self):
        # Les liens de `path_sans_docker` pointent vers les vrais binaires :
        # un chmod les suivrait et rendrait `python3` inutilisable.
        for racine, dossiers, fichiers in os.walk(self.temp):
            if os.path.islink(racine):
                continue
            try:
                os.chmod(racine, 0o755)
            except OSError:
                pass
            for fichier in fichiers:
                chemin = os.path.join(racine, fichier)
                if os.path.islink(chemin):
                    continue
                try:
                    os.chmod(chemin, 0o644)
                except OSError:
                    pass
        shutil.rmtree(self.temp, ignore_errors=True)

    def _rendre_hote_inscriptible(self):
        """Les comptes JSON redeviennent accessibles au compte SSH."""
        for app, rel in DOSSIERS.items():
            dossier = self.install / app / rel
            dossier.chmod(0o755)
            for fichier in dossier.iterdir():
                fichier.chmod(0o644)

    def _lancer(self, mode="ok", avec_docker=True):
        env = dict(os.environ)
        env["HOME"] = str(self.home)
        env["FAKE_DOCKER_MODE"] = mode
        env["FAKE_DOCKER_JOURNAL"] = str(self.journal)
        env["FAKE_DOCKER_MODULE"] = str(self.install / "suite_admin.py")
        env["PATH"] = (
            f"{self.bin}:{os.environ.get('PATH', '')}"
            if avec_docker
            else path_sans_docker(self.temp)
        )
        return subprocess.run(
            [
                BASH,
                str(self.work / "fabsuite-ubuntu.sh"),
                "reset-suite-admin",
                "--confirm",
                "--generate",
            ],
            capture_output=True,
            text=True,
            timeout=180,
            cwd=str(self.work),
            env=env,
        )

    def test_un_compte_sans_sudo_reinitialise_par_docker(self):
        resultat = self._lancer()

        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
        self.assertIn("Méthode : Docker", resultat.stdout)
        journal = self.journal.read_text(encoding="utf-8")
        self.assertIn("/opt/fabsuite/suite_admin.py", journal)
        # Les drapeaux qui font tout le travail : root, aucun réseau, le
        # module, et chaque dossier monté au même chemin.
        self.assertIn("-u 0", journal)
        self.assertIn("--network none", journal)
        self.assertIn("--entrypoint python3", journal)
        for app, rel in DOSSIERS.items():
            dossier = str(self.install / app / rel)
            self.assertIn(f"-v {dossier}:{dossier}", journal, app)
        self.assertIn(f"-v {self.inv}:{self.inv}", journal)
        for app, rel in DOSSIERS.items():
            chemin = self.install / app / rel / "admin_auth.json"
            donnees = json.loads(chemin.read_text(encoding="utf-8"))
            self.assertEqual(donnees["session_version"], 2, app)
            self.assertNotEqual(donnees["password_hash"], "hash-ancien", app)
        connexion = sqlite3.connect(self.inv / "fabinventory.db")
        try:
            meta = connexion.execute(
                "SELECT value FROM app_meta WHERE key = 'auth_epoch'"
            ).fetchone()[0]
            self.assertEqual(meta, "2")
        finally:
            connexion.close()
        self.assertEqual(resultat.stdout.count('"app"'), 5)
        self.assertEqual(resultat.stdout.count('"password"'), 5)

    def test_une_base_sqlite_en_lecture_seule_passe_aussi_par_docker(self):
        # Seule la base FabInventory reste à root : les comptes JSON sont
        # lisibles, donc Docker n'est choisi que pour la base.
        self._rendre_hote_inscriptible()
        resultat = self._lancer()

        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
        self.assertNotIn("readonly database", resultat.stdout)
        self.assertIn("fabinventory", resultat.stdout)

    def test_sans_docker_le_helper_dit_le_dossier_et_l_action(self):
        avant = (self.install / "FabHome" / "data" / "admin_auth.json").read_bytes()

        resultat = self._lancer(avec_docker=False)

        self.assertEqual(resultat.returncode, 1)
        self.assertIn("docker est absent", resultat.stdout)
        self.assertIn("sudo chown", resultat.stdout)
        self.assertIn(str(self.install / "FabHome" / "data"), resultat.stdout)
        self.assertIn("Rien n'a été modifié", resultat.stdout)
        self.assertEqual(
            (self.install / "FabHome" / "data" / "admin_auth.json").read_bytes(), avant
        )

    def test_sans_droit_sur_docker_le_helper_nomme_le_groupe_docker(self):
        resultat = self._lancer(mode="no-info")

        self.assertEqual(resultat.returncode, 1)
        self.assertIn("groupe docker", resultat.stdout)
        self.assertIn("Rien n'a été modifié", resultat.stdout)

    def test_un_moteur_arrete_n_est_pas_un_refus_de_droit(self):
        resultat = self._lancer(mode="down")

        self.assertEqual(resultat.returncode, 1)
        self.assertIn("moteur Docker ne répond pas", resultat.stdout)
        self.assertIn("systemctl start docker", resultat.stdout)
        self.assertNotIn("groupe docker", resultat.stdout)

    def test_sans_image_le_helper_dit_de_construire_les_images(self):
        resultat = self._lancer(mode="no-image")

        self.assertEqual(resultat.returncode, 1)
        self.assertIn("aucune image", resultat.stdout)
        self.assertIn("install", resultat.stdout)
        self.assertIn("Rien n'a été modifié", resultat.stdout)

    def test_le_mot_de_passe_ne_finit_pas_dans_la_commande(self):
        resultat = self._lancer()

        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
        commandes = self.journal.read_text(encoding="utf-8")
        self.assertIn("--generate", commandes)
        self.assertNotIn("--password-stdin", commandes)


if __name__ == "__main__":
    unittest.main()
