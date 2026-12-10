"""Tests des canaux stable / beta apres le deploiement reel du 10/12.

Trois defauts constates sur `servlefchr` :
1. `fabsuite-ubuntu.sh update` lance avec l'environnement beta a recree des
   conteneurs stables ;
2. `update` n'executait pas `repair-env` (migration TRUSTED_PROXIES) ;
3. `TRUSTED_PROXIES=10.83.0.0/24` ne couvrait pas les passerelles de la beta

Ces tests lisent les fichiers du depot et executent les gardes en bash reel.
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COMPOSE_FILES = (
    ROOT / "docker-compose.yml",
    ROOT / "FabHome/docker-compose.yml",
    ROOT / "Fabtrack/docker-compose.yml",
    ROOT / "PretGo/docker-compose.yml",
    ROOT / "FabBoard/docker-compose.yml",
    ROOT / "FabInventory/docker-compose.yml",
    ROOT / "FabInventory/FabInventory/docker-compose.yml",
)
DOCKERFILES = (
    ROOT / "FabHome/Dockerfile",
    ROOT / "Fabtrack/Dockerfile",
    ROOT / "PretGo/Dockerfile",
    ROOT / "FabBoard/Dockerfile",
    ROOT / "FabInventory/FabInventory/Dockerfile",
)
BETA_APPS = ("FabHome", "Fabtrack", "PretGo", "FabBoard", "FabInventory")
PROBE = ROOT / "scripts/verifier_cookie_secure.py"


def fonction(script, nom):
    """Corps d'une fonction bash, accolades comprises."""
    debut = script.index("%s() {" % nom)
    fin = script.index("\n}\n", debut) + 2
    return script[debut:fin]


class GardeStableTest(unittest.TestCase):
    """fabsuite-ubuntu.sh refuse un environnement beta, avant toute action."""

    @classmethod
    def setUpClass(cls):
        cls.script = (ROOT / "fabsuite-ubuntu.sh").read_text(encoding="utf-8")

    def _lancer(self, env):
        corps = "\n".join(
            fonction(self.script, nom)
            for nom in ("compter_ports_beta", "refuser_canal_beta")
        )
        with tempfile.NamedTemporaryFile("w", suffix=".sh", delete=False) as tmp:
            tmp.write(
                "SCRIPT_DIR=/tmp\nPORTS_BETA_DEFAUT=(3101 5655 5100 5680 5690)\n"
                + corps + "\nrefuser_canal_beta\n"
            )
            chemin = tmp.name
        try:
            return subprocess.run(
                ["bash", chemin], env={**os.environ, **env},
                capture_output=True, text=True, timeout=20,
            )
        finally:
            os.unlink(chemin)

    def test_refuse_un_environnement_beta(self):
        resultat = self._lancer({"FABSUITE_CHANNEL": "beta"})
        self.assertEqual(resultat.returncode, 2, resultat.stdout + resultat.stderr)
        self.assertIn("REFUS", resultat.stdout)
        self.assertIn("fabsuite_beta.sh", resultat.stdout)
        self.assertIn("Aucune action Docker", resultat.stdout)

    def test_refuse_aussi_par_le_dossier_de_sauvegarde_et_le_projet(self):
        for env in (
            {"FABSUITE_BACKUP_DIR": "/home/x/backup-fabsuite-beta"},
            {"FABSUITE_RESTORE_DIR": "/home/x/restore-fabsuite-beta"},
            {"COMPOSE_PROJECT_NAME": "fabsuite-beta-fabhome"},
            {"GIT_BRANCH": "beta"},
        ):
            with self.subTest(env=env):
                resultat = self._lancer(env)
                self.assertEqual(resultat.returncode, 2, env)
                self.assertIn("REFUS", resultat.stdout)

    def test_laisse_passer_le_stable(self):
        resultat = self._lancer({"FABSUITE_CHANNEL": "stable"})
        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
        self.assertNotIn("REFUS", resultat.stdout)

    def test_la_garde_lit_les_valeurs_pas_le_nom_du_dossier(self):
        corps = fonction(self.script, "refuser_canal_beta")
        for signal in ("FABSUITE_CHANNEL", "FABSUITE_BACKUP_DIR",
                       "COMPOSE_PROJECT_NAME", "GIT_BRANCH",
                       "compter_ports_beta"):
            self.assertIn(signal, corps)
        self.assertNotIn("basename", corps)
        self.assertNotIn("pwd", corps)

    def test_les_ports_beta_seuls_suffisent(self):
        resultat = self._lancer({
            "FABHOME_PORT": "3101", "FABTRACK_PORT": "5655",
            "PRETGO_PORT": "5100", "FABBOARD_PORT": "5680",
            "FABINVENTORY_PORT": "5690",
        })
        self.assertEqual(resultat.returncode, 2, resultat.stdout + resultat.stderr)
        self.assertIn("ports beta", resultat.stdout)

    def test_refus_appele_avant_le_dispatch(self):
        avant = self.script[:self.script.rindex('case "$ACTION" in')]
        position_garde = avant.rindex("\n  refuser_canal_beta\n")
        self.assertLess(
            avant.rindex("create_env_from_example\n      load_env"),
            position_garde,
        )
        self.assertLess(position_garde, avant.rindex("fi\n"))
        # repair-env charge son environnement lui-meme : la garde est dans la fonction.
        self.assertIn("refuser_canal_beta", fonction(self.script, "run_repair_env"))


class RefusAvantEcritureTest(unittest.TestCase):
    """Le refus arrive avant create_env_from_example (aucune cle ecrite)."""

    def test_update_refuse_sans_modifier_lenvironnement(self):
        if not shutil.which("bash"):
            self.skipTest("bash absent")
        with tempfile.TemporaryDirectory() as base:
            env = Path(base) / "beta.env"
            env.write_text(
                "INSTALL_DIR=%s/beta\nFABSUITE_CHANNEL=beta\n"
                "FABSUITE_BACKUP_DIR=%s/backup-fabsuite-beta\n" % (base, base),
                encoding="utf-8",
            )
            avant = env.read_bytes()
            resultat = subprocess.run(
                ["bash", str(ROOT / "fabsuite-ubuntu.sh"), "update",
                 "--env-file", str(env)],
                capture_output=True, text=True, timeout=60,
            )
            self.assertEqual(resultat.returncode, 2,
                             resultat.stdout + resultat.stderr)
            self.assertIn("REFUS", resultat.stdout)
            self.assertEqual(env.read_bytes(), avant)
            self.assertNotIn("FLASK_SECRET_KEY", env.read_text(encoding="utf-8"))

    def test_refuse_au_crlf_sans_modifier_le_fichier(self):
        if not shutil.which("bash"):
            self.skipTest("bash absent")
        with tempfile.TemporaryDirectory() as base:
            env = Path(base) / "beta.env"
            env.write_bytes(b"FABSUITE_CHANNEL=beta\r\nFABHOME_PORT=3101\r\n")
            avant = env.read_bytes()
            resultat = subprocess.run(
                ["bash", str(ROOT / "fabsuite-ubuntu.sh"), "update",
                 "--env-file", str(env)],
                capture_output=True, text=True, timeout=60,
            )
            self.assertEqual(resultat.returncode, 2, resultat.stdout + resultat.stderr)
            self.assertEqual(env.read_bytes(), avant)

    def test_repair_env_refuse_aussi(self):
        if not shutil.which("bash"):
            self.skipTest("bash absent")
        with tempfile.TemporaryDirectory() as base:
            env = Path(base) / "beta.env"
            env.write_text("FABSUITE_CHANNEL=beta\n", encoding="utf-8")
            resultat = subprocess.run(
                ["bash", str(ROOT / "fabsuite-ubuntu.sh"), "repair-env",
                 "--env-file", str(env)],
                capture_output=True, text=True, timeout=60,
            )
            self.assertEqual(resultat.returncode, 2)
            self.assertIn("REFUS", resultat.stdout)


class GardeBetaTest(unittest.TestCase):
    """fabsuite_beta.sh refuse un dossier ou un environnement stable."""

    @classmethod
    def setUpClass(cls):
        cls.script = (ROOT / "fabsuite_beta.sh").read_text(encoding="utf-8")

    def _lancer(self, dossier_beta, stable, contenu_env):
        base_home = os.path.dirname(dossier_beta)
        env = Path(dossier_beta) / ".env"
        env.write_text(contenu_env, encoding="utf-8")
        corps = "\n".join(
            fonction(self.script, nom)
            for nom in ("env_value", "resolve_path", "refuser_si_pas_beta")
        )
        commande = (
            "HOME_DIR=%s\nBETA_DIR=%s\nSTABLE_DIR=%s\nBETA_ENV=%s\n%s\n"
            "refuser_si_pas_beta\n"
            % (base_home, dossier_beta, stable, env, corps)
        )
        return subprocess.run(
            ["bash", "-c", commande], capture_output=True, text=True, timeout=20
        )

    def test_refuse_un_environnement_stable(self):
        with tempfile.TemporaryDirectory() as base:
            beta = os.path.join(base, "fablab-suite-beta")
            stable = os.path.join(base, "fablab-suite")
            os.makedirs(beta)
            os.makedirs(stable)
            resultat = self._lancer(beta, stable, "INSTALL_DIR=%s\n" % beta)
            self.assertEqual(resultat.returncode, 2, resultat.stdout + resultat.stderr)
            self.assertIn("REFUS", resultat.stdout)
            self.assertIn("fabsuite-ubuntu.sh", resultat.stdout)

    def test_refuse_le_meme_dossier(self):
        with tempfile.TemporaryDirectory() as base:
            resultat = self._lancer(base, base, "FABSUITE_CHANNEL=beta\n")
            self.assertEqual(resultat.returncode, 2)
            self.assertIn("meme dossier", resultat.stdout)

    def test_accepte_un_environnement_beta(self):
        with tempfile.TemporaryDirectory() as base:
            beta = os.path.join(base, "fablab-suite-beta")
            stable = os.path.join(base, "fablab-suite")
            os.makedirs(beta)
            os.makedirs(stable)
            env = "INSTALL_DIR=%s\nFABSUITE_CHANNEL=beta\n" % beta
            resultat = self._lancer(beta, stable, env)
            self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)

    def test_accepte_home_dans_install_dir(self):
        with tempfile.TemporaryDirectory() as base:
            beta = os.path.join(base, "fablab-suite-beta")
            stable = os.path.join(base, "fablab-suite")
            os.makedirs(beta)
            os.makedirs(stable)
            env = "INSTALL_DIR=$HOME/fablab-suite-beta\nFABSUITE_CHANNEL=beta\n"
            resultat = self._lancer(beta, stable, env)
            self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)

    def test_les_actions_appellent_la_garde(self):
        for action in ("cmd_prepare", "cmd_install", "cmd_stop", "cmd_backup"):
            with self.subTest(action=action):
                corps = fonction(self.script, action)
                self.assertIn("refuser_si_pas_beta", corps)


class ConteneursBetaTest(unittest.TestCase):
    def test_aucun_conteneur_beta_sans_suffixe(self):
        for app, service in zip(BETA_APPS, ("fabhome", "fabtrack", "pretgo",
                                            "fabboard", "fabinventory")):
            with self.subTest(app=app):
                texte = (ROOT / app / "docker-compose.beta.yml").read_text(
                    encoding="utf-8")
                noms = re.findall(r"container_name:\s*(\S+)", texte)
                self.assertEqual(noms, ["%s-beta" % service])
                self.assertNotIn("container_name: %s\n" % service, texte)

    def test_le_script_beta_nomme_ses_projets(self):
        texte = (ROOT / "fabsuite_beta.sh").read_text(encoding="utf-8")
        self.assertIn("--project-name", texte)
        self.assertIn('fabsuite-beta-fabhome', texte)
        self.assertIn("-f docker-compose.beta.yml", texte)


class UpdateRepairEnvTest(unittest.TestCase):
    def test_update_execute_repair_env_avant_de_redemarrer(self):
        texte = (ROOT / "fabsuite-ubuntu.sh").read_text(encoding="utf-8")
        corps = fonction(texte, "run_update")
        self.assertIn("run_repair_env", corps)
        self.assertLess(corps.index("run_repair_env"), corps.index('update_app "$app"'))
        self.assertLess(corps.index("bootstrap_repo"), corps.index("run_repair_env"))


class ConfianceProxyTest(unittest.TestCase):
    def test_les_sept_compose_couvrent_stable_et_beta(self):
        for chemin in COMPOSE_FILES:
            with self.subTest(fichier=str(chemin.relative_to(ROOT))):
                texte = chemin.read_text(encoding="utf-8")
                self.assertIn("TRUSTED_PROXIES:-10.83.0.0/16", texte)
                self.assertNotIn("TRUSTED_PROXIES:-10.83.0.0/24", texte)

    def test_les_images_ont_le_meme_defaut(self):
        for chemin in DOCKERFILES:
            with self.subTest(image=str(chemin.relative_to(ROOT))):
                texte = chemin.read_text(encoding="utf-8")
                self.assertIn("TRUSTED_PROXIES=10.83.0.0/16", texte)

    def test_la_migration_utilise_la_plage_large(self):
        texte = (ROOT / "fabsuite-ubuntu.sh").read_text(encoding="utf-8")
        self.assertIn('TRUSTED_PROXIES_DEFAULT="10.83.0.0/16"', texte)
        self.assertIn("TRUSTED_PROXIES_DEFAULT", fonction(
            texte, "ensure_trusted_proxies_network"))

    def test_le_panneau_fabhome_connait_les_cinq_passerelles(self):
        texte = (ROOT / "FabHome/routes/tls_access.py").read_text(encoding="utf-8")
        self.assertIn("TRUSTED_PROXIES_DEFAULT = '10.83.0.0/16'", texte)
        for passerelle in ("10.83.1.1", "10.83.5.1"):
            self.assertIn(passerelle, texte)


class DocumentationCanauxTest(unittest.TestCase):
    def test_les_trois_docs_donnent_les_deux_commandes(self):
        for nom in ("INSTALL_UBUNTU.md", "README.md", "docs/CANAL_BETA.md"):
            with self.subTest(document=nom):
                texte = (ROOT / nom).read_text(encoding="utf-8")
                self.assertIn("fabsuite-ubuntu.sh install", texte)
                self.assertIn("fabsuite_beta.sh install", texte)
                self.assertIn("fabsuite-ubuntu.sh update", texte)
                self.assertIn("fabsuite_beta.sh prepare", texte)
                self.assertIn("cohabit", texte)

    def test_la_doc_tls_explique_les_deux_reseaux(self):
        texte = (ROOT / "docs/ACCES_TLS.md").read_text(encoding="utf-8")
        self.assertIn("10.83.1.1", texte)
        self.assertIn("10.83.5.1", texte)
        self.assertIn("verifier_cookie_secure.py", texte)


class _CookieHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        if self.path == "/secure":
            self.send_header("Set-Cookie", "fabsuite_x_session=abc; Secure; HttpOnly")
        elif self.path == "/non-secure":
            self.send_header("Set-Cookie", "fabsuite_x_session=abc; HttpOnly")
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, *args):
        pass


class SondeCookieTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.serveur = ThreadingHTTPServer(("127.0.0.1", 0), _CookieHandler)
        cls.port = cls.serveur.server_address[1]
        cls.fil = threading.Thread(target=cls.serveur.serve_forever, daemon=True)
        cls.fil.start()

    @classmethod
    def tearDownClass(cls):
        cls.serveur.shutdown()
        cls.serveur.server_close()

    def _sonde(self, chemin):
        return subprocess.run(
            [sys.executable, str(PROBE), "--url",
             "http://127.0.0.1:%d%s" % (self.port, chemin)],
            capture_output=True, text=True, timeout=30,
        )

    def test_cookie_secure_code_zero(self):
        resultat = self._sonde("/secure")
        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
        self.assertIn("secure=oui", resultat.stdout)

    def test_cookie_sans_secure_code_un(self):
        resultat = self._sonde("/non-secure")
        self.assertEqual(resultat.returncode, 1, resultat.stdout + resultat.stderr)
        self.assertIn("secure=non", resultat.stdout)

    def test_sans_cookie_code_trois(self):
        resultat = self._sonde("/sans-cookie")
        self.assertEqual(resultat.returncode, 3, resultat.stdout + resultat.stderr)


if __name__ == "__main__":
    unittest.main()
