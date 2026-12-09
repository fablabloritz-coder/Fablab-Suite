"""Tests du canal beta : boutons du GUI, script distant et compose.

Le canal beta doit installer une version de test dans un dossier separe, sans
jamais toucher au stable. Ces tests verifient la logique testable sans serveur :
ports +100, environnement beta, refus lisibles, surcouches compose et branchement
des deux boutons dans l'interface.
"""

import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import fabsuite_beta as beta  # noqa: E402

ENV_STABLE = """\
# Configuration stable de reference
GIT_REPO_URL=https://example.invalid/suite.git
INSTALL_DIR=/home/steven/fablab-suite
TZ=Europe/Paris
FLASK_SECRET_KEY=secret-stable
PRETGO_API_TOKEN=jeton-partage
FABHOME_PORT=3001
FABTRACK_PORT=5555
PRETGO_PORT=5000
FABBOARD_PORT=5580
FABINVENTORY_PORT=5590
FABTRACK_DATA_PATH=./docker-data/data
PRETGO_URL=
FABSUITE_OIDC_ENABLED=1
FABSUITE_OIDC_ISSUER=https://sso.invalid/realms/fablab
FABHOME_OIDC_CLIENT_ID=fabhome
"""

BETA_DIR = "/home/steven/fablab-suite-beta"

APPS = ("FabHome", "Fabtrack", "PretGo", "FabBoard", "FabInventory")


class PortsBetaTest(unittest.TestCase):
    def test_ports_du_stable_plus_100(self):
        ports = beta.beta_ports(ENV_STABLE)
        self.assertEqual(ports["FABHOME_PORT"], 3101)
        self.assertEqual(ports["FABTRACK_PORT"], 5655)
        self.assertEqual(ports["PRETGO_PORT"], 5100)
        self.assertEqual(ports["FABBOARD_PORT"], 5680)
        self.assertEqual(ports["FABINVENTORY_PORT"], 5690)

    def test_ports_personnalises_suivent_le_stable(self):
        ports = beta.beta_ports("FABTRACK_PORT=6000\nPRETGO_PORT=6100\n")
        self.assertEqual(ports["FABTRACK_PORT"], 6100)
        self.assertEqual(ports["PRETGO_PORT"], 6200)
        self.assertEqual(ports["FABHOME_PORT"], 3101)

    def test_port_invalide_reprend_le_defaut(self):
        ports = beta.beta_ports("FABTRACK_PORT=abc\nFABBOARD_PORT=65500\n")
        self.assertEqual(ports["FABTRACK_PORT"], 5655)
        self.assertEqual(ports["FABBOARD_PORT"], 5680)


class EnvironnementBetaTest(unittest.TestCase):
    def setUp(self):
        self.texte = beta.beta_env(ENV_STABLE, BETA_DIR)
        self.valeurs = beta.parse_env(self.texte)

    def test_channel_et_branche(self):
        self.assertEqual(self.valeurs["FABSUITE_CHANNEL"], "beta")
        self.assertEqual(self.valeurs["GIT_BRANCH"], "beta")
        self.assertEqual(self.valeurs["INSTALL_DIR"], BETA_DIR)

    def test_les_donnees_vivent_dans_le_dossier_beta(self):
        for cle in ("FABHOME_DATA_PATH", "FABTRACK_DATA_PATH",
                    "FABBOARD_DATA_PATH", "FABINVENTORY_DATA_PATH"):
            self.assertTrue(
                self.valeurs[cle].startswith(BETA_DIR + "/"),
                f"{cle} devrait pointer dans {BETA_DIR}: {self.valeurs[cle]}",
            )
        self.assertNotIn("/home/steven/fablab-suite/", self.texte)
        self.assertNotIn("INSTALL_DIR=/home/steven/fablab-suite\n", self.texte)

    def test_urls_inter_apps_vers_les_ports_beta(self):
        self.assertEqual(
            self.valeurs["PRETGO_URL"], "http://host.docker.internal:5100"
        )
        self.assertEqual(
            self.valeurs["FABTRACK_URL"], "http://host.docker.internal:5655"
        )
        self.assertEqual(
            self.valeurs["FABBOARD_URL"], "http://host.docker.internal:5680"
        )
        self.assertEqual(
            self.valeurs["FABINVENTORY_URL"], "http://host.docker.internal:5690"
        )

    def test_ports_beta_dans_l_environnement(self):
        self.assertEqual(self.valeurs["FABTRACK_PORT"], "5655")

    def test_valeurs_partagees_reprises(self):
        self.assertEqual(self.valeurs["TZ"], "Europe/Paris")
        self.assertEqual(self.valeurs["PRETGO_API_TOKEN"], "jeton-partage")
        self.assertIn("GIT_REPO_URL=https://example.invalid/suite.git", self.texte)

    def test_secret_propre_a_la_beta(self):
        # Les cookies ne sont pas limites au port : un secret partage rendrait
        # une session du stable lisible dans la beta (et inversement).
        self.assertNotEqual(self.valeurs["FLASK_SECRET_KEY"], "secret-stable")
        self.assertGreaterEqual(len(self.valeurs["FLASK_SECRET_KEY"]), 32)
        self.assertEqual(self.texte.count("FLASK_SECRET_KEY="), 1)

    def test_aucune_valeur_sso_reprise(self):
        self.assertNotIn("FABSUITE_OIDC_", self.texte)
        self.assertNotIn("FABHOME_OIDC_", self.texte)

    def test_secret_genere_si_absent(self):
        texte = beta.beta_env("TZ=Europe/Paris\n", BETA_DIR)
        secret = beta.parse_env(texte)["FLASK_SECRET_KEY"]
        self.assertGreaterEqual(len(secret), 32)
        self.assertNotEqual(secret, beta.parse_env(
            beta.beta_env("TZ=Europe/Paris\n", BETA_DIR)
        )["FLASK_SECRET_KEY"])

    def test_sauvegardes_et_restaurations_hors_du_stable(self):
        self.assertTrue(
            self.valeurs["FABSUITE_BACKUP_DIR"].endswith("backup-fabsuite-beta")
        )
        self.assertTrue(
            self.valeurs["FABSUITE_RESTORE_DIR"].endswith("restore-fabsuite-beta")
        )
        self.assertNotIn(
            "FABSUITE_BACKUP_DIR=/home/steven/backup-fabsuite\n", self.texte
        )

    def test_urls_navigateur(self):
        urls = beta.urls_navigateur("192.168.1.20", beta.beta_ports(ENV_STABLE))
        self.assertEqual(urls["FabHome"], "http://192.168.1.20:3101")
        self.assertEqual(urls["FabInventory"], "http://192.168.1.20:5690")


class RefusBetaTest(unittest.TestCase):
    PRET = {
        "beta_dir": BETA_DIR,
        "beta_stable": "ok",
        "beta_docker": "ok",
        "beta_reseau": "ok",
        "beta_branche": "ok",
        "beta_dossier": "libre",
        "beta_ports": "ok",
    }

    def test_aucun_refus_quand_tout_est_pret(self):
        self.assertIsNone(beta.refus(dict(self.PRET)))

    def test_refus_stable_absent(self):
        faits = dict(self.PRET, beta_stable="absent")
        titre, message = beta.refus(faits)
        self.assertIn("stable", titre)
        self.assertIn("CAUSE", message)
        self.assertIn("ACTION", message)
        self.assertIn("Installer", message)

    def test_refus_docker_absent(self):
        titre, message = beta.refus(dict(self.PRET, beta_docker="absent"))
        self.assertIn("Docker", titre)
        self.assertIn("Préparer hôte", message)

    def test_refus_reseau(self):
        titre, message = beta.refus(dict(self.PRET, beta_reseau="absent"))
        self.assertIn("réseau", titre)
        self.assertIn("ACTION", message)

    def test_refus_branche_absente(self):
        titre, message = beta.refus(dict(self.PRET, beta_branche="absente"))
        self.assertIn("branche", titre)
        self.assertIn("ACTION", message)

    def test_refus_dossier_occupe_nomme_le_chemin(self):
        titre, message = beta.refus(dict(self.PRET, beta_dossier="occupe"))
        self.assertIn("dossier", titre)
        self.assertIn(BETA_DIR, message)
        self.assertIn("Dossiers", message)

    def test_refus_ports_occupes_nomme_les_ports(self):
        titre, message = beta.refus(
            dict(self.PRET, beta_ports="occupe:3101,5655")
        )
        self.assertIn("ports", titre)
        self.assertIn("3101,5655", message)
        self.assertIn("Revenir au stable", message)

    def test_parse_preflight(self):
        faits = beta.parse_preflight(
            "[beta] bavardage\nbeta_dir=/home/steven/fablab-suite-beta\n"
            "beta_ports=ok\n"
        )
        self.assertEqual(faits["beta_dir"], BETA_DIR)
        self.assertEqual(faits["beta_ports"], "ok")

    def test_cause_echec_lit_la_derniere_ligne(self):
        sortie = "[beta] etape\n[beta] ECHEC: le service PretGo ne demarre pas\n"
        self.assertEqual(
            beta.cause_echec(sortie), "le service PretGo ne demarre pas"
        )
        self.assertEqual(beta.cause_echec("rien"), "")


class ScriptBetaTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.script = (ROOT / "fabsuite_beta.sh").read_text(encoding="utf-8")

    def test_syntaxe_bash(self):
        resultat = subprocess.run(
            ["bash", "-n", str(ROOT / "fabsuite_beta.sh")],
            capture_output=True,
            text=True,
        )
        self.assertEqual(resultat.returncode, 0, resultat.stderr)

    def test_dossier_beta_separe_et_actions(self):
        self.assertIn("fablab-suite-beta", self.script)
        for action in ("preflight", "prepare", "install", "stop"):
            self.assertIn(f"  {action})", self.script)

    def test_refuse_un_dossier_occupe(self):
        self.assertIn("beta_dossier=occupe", self.script)

    def test_copie_les_donnees_sans_ecraser(self):
        self.assertIn("donnees: conservees", self.script)
        self.assertIn("chemin identique au stable", self.script)

    def test_tuiles_fabhome_reecrites_vers_la_beta(self):
        self.assertIn("corriger_urls_fabhome", self.script)
        self.assertIn("FROM suite_apps", self.script)

    def test_aucun_journal_wal_copie_seul(self):
        self.assertIn("*-wal|*-shm) continue", self.script)
        self.assertIn("source.backup(cible)", self.script)

    def test_conteneurs_beta(self):
        for nom in ("fabhome-beta", "fabtrack-beta", "pretgo-beta",
                    "fabboard-beta", "fabinventory-beta"):
            self.assertIn(nom, self.script)


class ComposeBetaTest(unittest.TestCase):
    def test_chaque_app_a_sa_surcouche(self):
        for app, service in (
            ("FabHome", "fabhome"),
            ("Fabtrack", "fabtrack"),
            ("PretGo", "pretgo"),
            ("FabBoard", "fabboard"),
            ("FabInventory", "fabinventory"),
        ):
            chemin = ROOT / app / "docker-compose.beta.yml"
            self.assertTrue(chemin.is_file(), f"surcouche absente : {chemin}")
            texte = chemin.read_text(encoding="utf-8")
            self.assertIn(f"container_name: {service}-beta", texte)
            self.assertIn("FABSUITE_CHANNEL: beta", texte)
            # Les ports restent ceux de docker-compose.yml, alimentes par
            # l'environnement beta : aucune seconde publication de port.
            self.assertNotIn("ports:", texte)

    def test_le_compose_stable_n_est_pas_modifie(self):
        for app in APPS:
            texte = (ROOT / app / "docker-compose.yml").read_text(encoding="utf-8")
            self.assertNotIn("FABSUITE_CHANNEL", texte)
            self.assertNotIn("-beta", texte)


class GuiBetaTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
        cls.js = (ROOT / "web" / "js" / "app.js").read_text(encoding="utf-8")
        cls.gui = (ROOT / "fabsuite_ssh_gui.py").read_text(encoding="utf-8")

    def test_les_deux_boutons_existent(self):
        self.assertIn('data-action="action_install_beta"', self.html)
        self.assertIn('data-action="action_back_to_stable"', self.html)
        self.assertIn("Installer la b", self.html)
        self.assertIn("Revenir au stable", self.html)

    def test_les_actions_sont_exposees(self):
        self.assertIn("def action_install_beta(self):", self.gui)
        self.assertIn("def action_back_to_stable(self):", self.gui)
        self.assertIn("self.action_install_beta()", self.gui)
        self.assertIn("self.action_back_to_stable()", self.gui)

    def test_confirmation_avant_action(self):
        self.assertIn('if (action === "action_install_beta")', self.js)
        self.assertIn('if (action === "action_back_to_stable")', self.js)
        self.assertIn('eel.action_install_beta();', self.js)
        self.assertIn('eel.action_back_to_stable();', self.js)

    def test_version_gui_incremente(self):
        self.assertIn(">v2.14<", self.html)


class LanceurBetaTest(unittest.TestCase):
    def test_fichiers_beta_dans_le_cache(self):
        script = (ROOT / "run_fabsuite_ssh.ps1").read_text(
            encoding="utf-8-sig"
        )
        bloc = re.search(r"\$requiredFiles\s*=\s*@\((.*?)\)", script, re.S)
        self.assertIsNotNone(bloc)
        self.assertIn("fabsuite_beta.py", bloc.group(1))
        self.assertIn("fabsuite_beta.sh", bloc.group(1))
        schema = re.search(r"\$cacheSchemaVersion\s*=\s*(\d+)", script)
        self.assertIsNotNone(schema)
        self.assertEqual(int(schema.group(1)), 16)


if __name__ == "__main__":
    unittest.main()
