"""Tests du canal beta : boutons du GUI, script distant et compose.

Le canal beta doit installer une version de test dans un dossier separe, sans
jamais toucher au stable. Ces tests verifient la logique testable sans serveur :
ports +100, environnement beta, refus lisibles, surcouches compose et branchement
des deux boutons dans l'interface.
"""

import json
import os
import re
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

import fabsuite_beta as beta  # noqa: E402
import fabsuite_fiche as fiche_mod  # noqa: E402

ENV_STABLE = """\
# Configuration stable de reference
GIT_REPO_URL=https://example.invalid/suite.git
INSTALL_DIR=/home/steven/fablab-suite
TZ=Europe/Paris
FLASK_SECRET_KEY=secret-stable
FABSUITE_SESSION_SECRET=secret-session-stable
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
            self.valeurs["FABHOME_URL"], "http://host.docker.internal:3101"
        )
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

    def test_secret_de_session_partagee_propre_a_la_beta(self):
        # Le cookie commun n'est pas limite au port : la beta doit avoir son
        # propre secret, sinon une session du stable ouvrirait la beta.
        self.assertNotEqual(
            self.valeurs["FABSUITE_SESSION_SECRET"], "secret-session-stable"
        )
        self.assertGreaterEqual(
            len(self.valeurs["FABSUITE_SESSION_SECRET"]), 32
        )
        self.assertEqual(self.texte.count("FABSUITE_SESSION_SECRET="), 1)

    def test_agent_des_mots_de_passe_propre_a_la_beta(self):
        self.assertEqual(
            self.valeurs["FABSUITE_ADMIN_AGENT_CONTAINER_NAME"],
            "fabsuite-admin-agent-beta",
        )
        # Le stable ne doit pas fournir cette valeur a la beta.
        stable = ENV_STABLE + "FABSUITE_ADMIN_AGENT_CONTAINER_NAME=fabsuite-admin-agent\n"
        texte = beta.beta_env(stable, BETA_DIR)
        self.assertEqual(
            beta.parse_env(texte)["FABSUITE_ADMIN_AGENT_CONTAINER_NAME"],
            "fabsuite-admin-agent-beta",
        )
        self.assertEqual(texte.count("FABSUITE_ADMIN_AGENT_CONTAINER_NAME="), 1)

    def test_aucune_valeur_sso_reprise(self):
        self.assertNotIn("FABSUITE_OIDC_", self.texte)
        self.assertNotIn("FABHOME_OIDC_", self.texte)

    def test_environnement_suit_la_branche_installee(self):
        valeurs = beta.parse_env(beta.beta_env(ENV_STABLE, BETA_DIR, "main"))
        self.assertEqual(valeurs["GIT_BRANCH"], "main")
        # Le canal reste beta : bandeau et conteneurs separes.
        self.assertEqual(valeurs["FABSUITE_CHANNEL"], "beta")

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

    def test_refus_nomme_le_dossier_absent(self):
        faits = dict(
            self.PRET,
            beta_stable="absent",
            beta_stable_dir="/home/steven/fablab-suite",
            beta_stable_env="/home/steven/fabsuite-installer/fabsuite-ubuntu.env",
            beta_stable_code="absent",
            beta_stable_env_fichier="ok",
        )
        titre, message = beta.refus(faits)
        self.assertIn("le dossier stable /home/steven/fablab-suite", message)
        self.assertNotIn("le fichier d'environnement", message)
        self.assertIn("« Installer »", message)

    def test_refus_reglages_seuls_manquants_propose_repair_env(self):
        faits = dict(
            self.PRET,
            beta_stable="absent",
            beta_stable_dir="/home/steven/fablab-suite",
            beta_stable_env="/home/steven/fabsuite-installer/fabsuite-ubuntu.env",
            beta_stable_code="ok",
            beta_stable_env_fichier="absent",
        )
        titre, message = beta.refus(faits)
        self.assertIn("réglages", titre)
        self.assertIn("/home/steven/fabsuite-installer/fabsuite-ubuntu.env", message)
        self.assertIn("Repair env", message)
        self.assertNotIn("dossier stable /home/steven/fablab-suite", message)

    def test_refus_docker_absent(self):
        titre, message = beta.refus(dict(self.PRET, beta_docker="absent"))
        self.assertIn("Docker", titre)
        self.assertIn("Préparer hôte", message)

    def test_refus_reseau(self):
        titre, message = beta.refus(dict(self.PRET, beta_reseau="absent"))
        self.assertIn("réseau", titre)
        self.assertIn("ACTION", message)

    def test_la_beta_part_de_la_branche_beta(self):
        # `main` reste le stable ; la beta installe la branche d'integration.
        for valeur in ("ok", "absente", "inconnue"):
            faits = dict(self.PRET, beta_branche=valeur,
                         beta_branche_etat="a_jour")
            self.assertIsNone(beta.refus(faits))
            self.assertEqual(beta.branche_a_installer(faits), "beta")

    def test_refus_beta_en_retard_explique(self):
        faits = dict(
            self.PRET, beta_branche_etat="en_retard",
            beta_retard_commits="19",
        )
        titre, message = beta.refus(faits)
        self.assertIn("retard", titre)
        self.assertIn("19 commit", message)
        self.assertIn("PR de main vers beta", message)
        self.assertIn("Rien n'a été installé", message)

    def test_refus_beta_divergente_explique(self):
        faits = dict(
            self.PRET, beta_branche_etat="divergente",
            beta_retard_commits="3", beta_avance_commits="2",
        )
        titre, message = beta.refus(faits)
        self.assertIn("diverg", titre)
        self.assertIn("2 commit", message)
        self.assertIn("3 commit", message)
        self.assertIn("fusionne main dans beta", message)

    def test_refus_beta_absente_explique(self):
        faits = dict(self.PRET, beta_branche_etat="beta_absente")
        titre, message = beta.refus(faits)
        self.assertIn("n'existe pas", titre)
        self.assertIn("crée la branche beta depuis main", message)

    def test_refus_dossier_occupe_nomme_le_chemin(self):
        titre, message = beta.refus(dict(self.PRET, beta_dossier="occupe"))
        self.assertIn("dossier", titre)
        self.assertIn(BETA_DIR, message)
        self.assertIn("Dossiers", message)

    def test_beta_sur_beta_est_acceptee(self):
        faits = dict(
            self.PRET,
            beta_branche_etat="a_jour",
            beta_dossier="present",
            beta_branche_actuelle="beta",
            beta_commit="d72fc30",
            beta_distant_commit="d72fc303d47ae0e699ac1d5131aa9e0d49282d83",
            beta_ecart="0",
            beta_etat="actif",
        )
        self.assertIsNone(beta.refus(faits))
        self.assertTrue(beta.beta_deja_a_jour(faits, "beta"))
        self.assertFalse(beta.beta_deja_a_jour(faits, "main"))

    def test_beta_en_retard_sur_origin_n_est_pas_a_jour(self):
        # Meme commit court lisible, mais 3 commits de `origin/beta` manquent.
        faits = dict(
            self.PRET,
            beta_dossier="present",
            beta_branche_actuelle="beta",
            beta_commit="d72fc30",
            beta_ecart="3",
            beta_etat="actif",
        )
        self.assertFalse(beta.beta_deja_a_jour(faits, "beta"))

    def test_fetch_rate_n_annonce_pas_beta_a_jour(self):
        # Sans lecture de `origin/beta`, aucune preuve : on ne dit pas « a jour ».
        for valeur in ("", None):
            faits = dict(
                self.PRET,
                beta_dossier="present",
                beta_branche_actuelle="beta",
                beta_commit="d72fc30",
                beta_distant_commit="d72fc30",
                beta_ecart=valeur,
                beta_etat="actif",
            )
            self.assertFalse(beta.beta_deja_a_jour(faits, "beta"), valeur)

    def test_beta_en_avance_sur_main_est_acceptee(self):
        # La beta d'integration porte des commits absents de main : c'est
        # normal, elle installe justement ces commits a tester.
        faits = dict(
            self.PRET, beta_branche_etat="beta_en_avance",
            beta_avance_commits="2",
        )
        self.assertIsNone(beta.refus(faits))

    def test_beta_en_avance_par_arbre_ou_contenu_est_acceptee(self):
        # Meme contenu livre des deux cotes malgre un historique divergent
        # (squash-merges sur main) : le script publie ces etats, le GUI
        # n'affiche aucun refus.
        for etat in (
            "beta_en_avance_fusions",
            "beta_en_avance_identique",
            "beta_en_avance_contenu",
        ):
            with self.subTest(etat=etat):
                faits = dict(
                    self.PRET, beta_branche_etat=etat,
                    beta_avance_commits="2", beta_retard_commits="3",
                )
                self.assertIsNone(beta.refus(faits))

    def test_beta_arretee_n_est_pas_deja_a_jour(self):
        faits = dict(
            self.PRET,
            beta_dossier="present",
            beta_branche_actuelle="beta",
            beta_commit="d72fc30",
            beta_ecart="0",
            beta_etat="arrete",
        )
        self.assertFalse(beta.beta_deja_a_jour(faits, "beta"))

    def test_branche_autre_est_mise_a_jour_sans_refus(self):
        faits = dict(
            self.PRET,
            beta_dossier="branche_autre",
            beta_branche_actuelle="fix/essai",
            beta_commit="abc1234",
            beta_branche_etat="a_jour",
        )
        self.assertIsNone(beta.refus(faits))
        self.assertFalse(beta.beta_deja_a_jour(faits, "beta"))

    def test_dossier_etranger_ne_conseille_pas_de_renommer(self):
        titre, message = beta.refus(dict(self.PRET, beta_dossier="etranger"))
        self.assertIn("pas une installation FabLab Suite", message)
        self.assertIn("Dossiers", message)
        self.assertNotIn("renomme", message.lower())

    def test_dossier_du_stable_est_nomme(self):
        titre, message = beta.refus(dict(self.PRET, beta_dossier="autre_canal"))
        self.assertIn("canal stable", message)
        self.assertIn("Ne le renomme pas", message)

    def test_message_beta_a_jour_donne_branche_et_commit(self):
        faits = dict(
            self.PRET,
            beta_branche_actuelle="beta",
            beta_commit="d72fc30",
        )
        message = beta.message_beta_a_jour(faits)
        self.assertIn("beta", message)
        self.assertIn("d72fc30", message)
        self.assertIn("Rien n'a été modifié", message)

    def test_refus_ports_occupes_nomme_les_ports(self):
        titre, message = beta.refus(
            dict(self.PRET, beta_ports="occupe:3101,5655")
        )
        self.assertIn("ports", titre)
        self.assertIn("3101,5655", message)
        self.assertIn("Revenir au stable", message)

    def test_preflight_compare_la_beta_a_origin_apres_un_fetch(self):
        # La fraicheur se lit contre la reference distante, jamais contre
        # l'autre dossier local : fetch explicite puis rev-list HEAD..origin.
        texte = (ROOT / "fabsuite_beta.sh").read_text(encoding="utf-8")
        preflight = texte.split("cmd_preflight()", 1)[1].split(
            "cmd_prepare()", 1
        )[0]
        self.assertIn('fetch --quiet origin "$BRANCHE_SOURCE"', preflight)
        self.assertIn(
            'rev-list --count "HEAD..origin/$BRANCHE_SOURCE"', preflight
        )
        self.assertIn('echo "beta_ecart=', preflight)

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
        self.assertIn("classer_dossier_beta", self.script)
        self.assertIn("beta_dossier=$(classer_dossier_beta", self.script)

    def test_copie_les_donnees_sans_ecraser(self):
        self.assertIn("donnees: conservees", self.script)
        self.assertIn("chemin identique au stable", self.script)

    def test_tuiles_fabhome_reecrites_vers_la_beta(self):
        self.assertIn("corriger_urls_fabhome", self.script)
        self.assertIn("FROM suite_apps", self.script)

    def test_aucun_journal_wal_copie_seul(self):
        self.assertIn("*-wal|*-shm) continue", self.script)
        self.assertIn("source.backup(cible)", self.script)

    def test_environnement_stable_cherche_hors_du_dossier_de_code(self):
        self.assertIn("FABSUITE_STABLE_ENV", self.script)
        self.assertIn("fabsuite-installer/fabsuite-ubuntu.env", self.script)
        self.assertIn("beta_stable_env_fichier", self.script)
        self.assertIn("beta_stable_code", self.script)

    def test_donnees_relatives_au_dossier_stable(self):
        self.assertIn('resolve_path "$STABLE_DIR/$app"', self.script)

    def test_conteneurs_beta(self):
        for nom in ("fabhome-beta", "fabtrack-beta", "pretgo-beta",
                    "fabboard-beta", "fabinventory-beta"):
            self.assertIn(nom, self.script)

    def test_garde_fou_accepte_arbre_identique_ou_contenu_deja_present(self):
        modele = (
            ROOT / "scripts" / "modeles" / "fabsuite_beta.sh.in"
        ).read_text(encoding="utf-8")
        for nom in (
            "arbres_beta_main_identiques",
            "delta_main_est_deja_dans_beta",
            "beta_en_avance_identique",
            "beta_en_avance_contenu",
        ):
            with self.subTest(nom=nom):
                self.assertIn(nom, self.script)
                self.assertIn(nom, modele)


class CanalActifBetaTest(unittest.TestCase):
    """Installer ou demarrer la beta ne vole pas le canal actif stable."""

    @classmethod
    def setUpClass(cls):
        if not shutil.which("bash"):
            raise unittest.SkipTest("bash absent")
        cls.script = (ROOT / "fabsuite_beta.sh").read_text(encoding="utf-8")
        cls.corps = _corps_fonction(cls.script, "ecrire_fiche_beta")

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.home = Path(self._tmp.name)
        self.beta_dir = self.home / "fablab-suite-beta"
        self.beta_dir.mkdir()
        self.env = self.beta_dir / ".env"
        self.env.write_text(
            "DOCKER_HOST=unix:///run/snap.docker/docker.sock\n"
            "FABSUITE_CHANNEL=beta\n"
            f"INSTALL_DIR={self.beta_dir}\n",
            encoding="utf-8",
        )
        self.marqueur = self.home / "fabsuite-active-channel"
        self.fiche = self.home / "fabsuite-install-state.json"

    def tearDown(self):
        self._tmp.cleanup()

    def _ecrire_fiche(self, canal, dossier):
        donnees = fiche_mod.construire_fiche(
            {"DOCKER_HOST": "unix:///run/snap.docker/docker.sock"},
            str(dossier),
            canal,
        )
        fiche_mod.ecrire_fiche(donnees, str(self.fiche))

    def _lancer(self):
        commande = (
            f"HOME_DIR={shlex.quote(str(self.home))}\n"
            f"BETA_DIR={shlex.quote(str(self.beta_dir))}\n"
            f"BETA_ENV={shlex.quote(str(self.env))}\n"
            f"SCRIPT_DIR={shlex.quote(str(ROOT))}\n"
            "log() { printf '[beta] %s\\n' \"$*\"; }\n"
            + self.corps
            + "\necrire_fiche_beta\n"
        )
        return subprocess.run(
            ["bash", "-c", commande],
            capture_output=True, text=True, timeout=30,
        )

    def test_stable_actif_demarrage_beta_laisse_canal_et_fiche_stable(self):
        self.marqueur.write_text("stable\n", encoding="utf-8")
        self._ecrire_fiche("stable", self.home / "fablab-suite")
        fiche_avant = self.fiche.read_text(encoding="utf-8")
        resultat = self._lancer()
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        self.assertEqual(self.marqueur.read_text(encoding="utf-8").strip(), "stable")
        self.assertEqual(self.fiche.read_text(encoding="utf-8"), fiche_avant)
        self.assertEqual(
            json.loads(self.fiche.read_text(encoding="utf-8"))["channel"],
            "stable",
        )
        self.assertIn("canal actif inchangé : stable", resultat.stdout)

    def test_fiche_stable_sans_marqueur_reste_active(self):
        self._ecrire_fiche("stable", self.home / "fablab-suite")
        fiche_avant = self.fiche.read_text(encoding="utf-8")
        resultat = self._lancer()
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        self.assertFalse(self.marqueur.exists())
        self.assertEqual(self.fiche.read_text(encoding="utf-8"), fiche_avant)
        self.assertIn("canal actif inchangé : stable", resultat.stdout)

    def test_beta_active_demarrage_beta_garde_beta(self):
        self.marqueur.write_text("beta\n", encoding="utf-8")
        self._ecrire_fiche("beta", self.beta_dir)
        resultat = self._lancer()
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        self.assertEqual(self.marqueur.read_text(encoding="utf-8").strip(), "beta")
        fiche = json.loads(self.fiche.read_text(encoding="utf-8"))
        self.assertEqual(fiche["channel"], "beta")
        self.assertEqual(fiche["apps"]["fabhome"]["port"], 3101)
        self.assertIn("canal actif : beta", resultat.stdout)

    def test_sans_fiche_ni_marqueur_beta_devient_active(self):
        resultat = self._lancer()
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        self.assertEqual(self.marqueur.read_text(encoding="utf-8").strip(), "beta")
        self.assertTrue(self.fiche.is_file(), resultat.stdout + resultat.stderr)
        fiche = json.loads(self.fiche.read_text(encoding="utf-8"))
        self.assertEqual(fiche["channel"], "beta")
        self.assertEqual(fiche["install_dir"], str(self.beta_dir))
        self.assertIn("canal actif : beta", resultat.stdout)


class DemonDockerTest(unittest.TestCase):
    """Deux demons Docker peuvent coexister : choisir celui qui sert la suite.

    Cas de `servlefchr` le 11 decembre 2026 : apt prend /var/run/docker.sock, la
    suite reste dans le demon du snap. Le controle des ports prenait alors les
    conteneurs beta pour un occupant inconnu.
    """

    def setUp(self):
        import socket

        if not hasattr(socket, "AF_UNIX"):
            self.skipTest("socket UNIX indisponible sous Windows")

        self._tmp = tempfile.TemporaryDirectory()
        self.dossier = Path(self._tmp.name)
        self.bin = self.dossier / "bin"
        self.bin.mkdir()
        self.socket_snap = self.dossier / "snap.docker.sock"
        self.socket_apt = self.dossier / "docker.sock"
        self.socket_autre = self.dossier / "aucun.sock"
        for chemin in (self.socket_snap, self.socket_apt, self.socket_autre):
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            sock.bind(str(chemin))
            sock.close()
        faux = self.bin / "docker"
        # Seuls les sockets du test montrent la suite : la CI a un vrai
        # /var/run/docker.sock, qui ne doit pas produire de faux positif.
        # FAUX_SANS_SUITE=1 coupe les conteneurs de la suite (arret complet) ;
        # FAUX_KEYCLOAK=snap|apt ajoute Keycloak sur le demon indique.
        faux.write_text(
            "#!/bin/sh\n"
            'case "$DOCKER_HOST" in\n'
            '  "unix://$FAUX_SNAP")\n'
            '    if [ "${FAUX_KEYCLOAK:-}" = "snap" ]; then echo fabsuite-keycloak; fi\n'
            '    if [ "${FAUX_SANS_SUITE:-0}" != "1" ]; then echo fabhome-beta; fi ;;\n'
            '  "unix://$FAUX_APT")\n'
            '    if [ "${FAUX_KEYCLOAK:-}" = "apt" ]; then echo fabsuite-keycloak; fi\n'
            '    if [ "${FAUX_SANS_SUITE:-0}" != "1" ]; then echo fabhome; fi ;;\n'
            "  *) exit 0 ;;\n"
            "esac\n",
            encoding="utf-8",
        )
        faux.chmod(0o755)

    def tearDown(self):
        self._tmp.cleanup()

    def _lancer(self, beta=False, **extra):
        environ = dict(os.environ)
        environ["PATH"] = f"{self.bin}{os.pathsep}{environ.get('PATH', '')}"
        environ.pop("DOCKER_HOST", None)
        environ.pop("FABSUITE_DOCKER_HOST", None)
        environ["FAUX_SNAP"] = str(self.socket_snap)
        environ["FAUX_APT"] = str(self.socket_apt)
        environ.update(extra)
        commande = ["sh", str(ROOT / "scripts" / "docker_suite_host.sh")]
        if beta:
            commande.append("--beta")
        return subprocess.run(
            commande,
            capture_output=True,
            text=True,
            env=environ,
            timeout=30,
        )

    def test_demon_nomme_par_l_operateur_est_retenu(self):
        hote = f"unix://{self.socket_snap}"
        resultat = self._lancer(FABSUITE_DOCKER_HOST=hote)
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        self.assertEqual(resultat.stdout.strip(), hote)

    def test_docker_host_deja_defini_est_retenu(self):
        hote = f"unix://{self.socket_apt}"
        resultat = self._lancer(DOCKER_HOST=hote)
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        self.assertEqual(resultat.stdout.strip(), hote)

    def test_mode_beta_ecarte_un_demon_qui_ne_montre_que_le_stable(self):
        snap = f"unix://{self.socket_snap}"
        apt = f"unix://{self.socket_apt}"
        resultat = self._lancer(beta=True, DOCKER_HOST=snap, FABSUITE_DOCKER_HOST=apt)
        self.assertEqual(resultat.stdout.strip(), snap)

    def test_sans_mode_beta_le_premier_demon_suffit(self):
        snap = f"unix://{self.socket_snap}"
        apt = f"unix://{self.socket_apt}"
        resultat = self._lancer(DOCKER_HOST=snap, FABSUITE_DOCKER_HOST=apt)
        self.assertEqual(resultat.stdout.strip(), apt)

    def test_socket_absent_est_ignore(self):
        resultat = self._lancer(FABSUITE_DOCKER_HOST="unix:///tmp/absent.sock")
        self.assertNotEqual(resultat.returncode, 0)
        self.assertEqual(resultat.stdout.strip(), "")

    def test_aucun_conteneur_de_la_suite(self):
        resultat = self._lancer(
            FABSUITE_DOCKER_HOST=f"unix://{self.socket_autre}"
        )
        self.assertNotEqual(resultat.returncode, 0)
        self.assertEqual(resultat.stdout.strip(), "")

    def test_arret_complet_garde_le_demon_de_keycloak(self):
        # Aucun conteneur de la suite (fabhome...), seul Keycloak tourne sur
        # le snap : le selecteur doit rendre le socket du snap, pas echouer.
        snap = f"unix://{self.socket_snap}"
        apt = f"unix://{self.socket_apt}"
        resultat = self._lancer(
            FAUX_SANS_SUITE="1", FAUX_KEYCLOAK="snap",
            FABSUITE_DOCKER_SOCKETS=f"{snap} {apt}",
        )
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        self.assertEqual(resultat.stdout.strip(), snap)

    def test_demon_de_keycloak_prefere_a_un_demon_qui_montre_la_suite(self):
        # apt montre la suite, mais Keycloak est sur le snap : c'est le snap
        # qui est retenu, comme pour un demarrage depuis l'arret complet.
        snap = f"unix://{self.socket_snap}"
        resultat = self._lancer(
            FABSUITE_DOCKER_HOST=f"unix://{self.socket_apt}",
            FABSUITE_DOCKER_SOCKETS=snap,
            FAUX_KEYCLOAK="snap",
        )
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        self.assertEqual(resultat.stdout.strip(), snap)

    def test_les_deux_scripts_choisissent_le_demon(self):
        for nom in ("fabsuite_beta.sh", "fabsuite-ubuntu.sh"):
            texte = (ROOT / nom).read_text(encoding="utf-8")
            self.assertIn("docker_suite_host.sh", texte)
            self.assertIn("choisir_demon_suite", texte)

    def test_beta_choisit_avant_le_controle_des_ports(self):
        texte = (ROOT / "fabsuite_beta.sh").read_text(encoding="utf-8")
        self.assertIn("docker_suite_host.sh\" --beta", texte)
        preflight = texte.split("cmd_preflight()", 1)[1].split(
            "cmd_prepare()", 1
        )[0]
        self.assertIn("choisir_demon_suite", preflight)
        self.assertLess(
            preflight.index("choisir_demon_suite"),
            preflight.index("port_occupe"),
        )


class DecouverteStableTest(unittest.TestCase):
    """Le fichier d'environnement stable peut vivre hors du dossier de code.

    Cas de Steven : code stable dans ~/fablab-suite, reglages dans
    ~/fabsuite-installer. Le script est lance avec un HOME simule et des
    commandes docker/git/curl factices : aucun serveur, aucun conteneur.
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.home = Path(self._tmp.name)
        self.bin = self.home / "bin"
        self.bin.mkdir()
        for nom in ("docker", "curl"):
            execut = self.bin / nom
            execut.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            execut.chmod(0o755)
        # Garde-fou beta/main : les deux refs factices sont au meme commit.
        git = self.bin / "git"
        git.write_text(
            "#!/bin/sh\n"
            "case \"$*\" in\n"
            "  *ls-remote*)\n"
            "    printf '%s\\t%s\\n' same refs/heads/main\n"
            "    printf '%s\\t%s\\n' same refs/heads/beta ;;\n"
            "  *'rev-parse --verify -q refs/remotes/origin/'*) echo same ;;\n"
            "  *) exit 0 ;;\n"
            "esac\n",
            encoding="utf-8",
        )
        git.chmod(0o755)

    def tearDown(self):
        self._tmp.cleanup()

    def _code(self, dossier):
        dossier.mkdir(parents=True, exist_ok=True)
        (dossier / "docker-compose.yml").write_text(
            "services: {}\n", encoding="utf-8"
        )

    def _env(self, chemin, install_dir, port=5555):
        chemin.parent.mkdir(parents=True, exist_ok=True)
        chemin.write_text(
            f"INSTALL_DIR={install_dir}\n"
            f"FABTRACK_PORT={port}\n"
            "GIT_REPO_URL=https://example.invalid/suite.git\n",
            encoding="utf-8",
        )

    def _lancer(self, action, **extra):
        environ = dict(os.environ)
        environ["HOME"] = str(self.home)
        environ["PATH"] = f"{self.bin}:{environ.get('PATH', '')}"
        environ.pop("FABSUITE_STABLE_DIR", None)
        environ.pop("FABSUITE_STABLE_ENV", None)
        environ.update(extra)
        return subprocess.run(
            ["bash", str(ROOT / "fabsuite_beta.sh"), action],
            capture_output=True,
            text=True,
            env=environ,
            timeout=120,
        )

    def _preflight(self, **extra):
        resultat = self._lancer("preflight", **extra)
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        return beta.parse_preflight(resultat.stdout)

    def test_env_dans_le_dossier_stable(self):
        code = self.home / "fablab-suite"
        self._code(code)
        self._env(code / "fabsuite-ubuntu.env", code)
        faits = self._preflight()
        self.assertEqual(faits["beta_stable"], "ok")
        self.assertEqual(faits["beta_stable_dir"], str(code))
        self.assertEqual(
            faits["beta_stable_env"], str(code / "fabsuite-ubuntu.env")
        )

    def test_env_dans_fabsuite_installer(self):
        code = self.home / "fablab-suite"
        self._code(code)
        env = self.home / "fabsuite-installer" / "fabsuite-ubuntu.env"
        self._env(env, code)
        faits = self._preflight()
        self.assertEqual(faits["beta_stable"], "ok")
        self.assertEqual(faits["beta_stable_dir"], str(code))
        self.assertEqual(faits["beta_stable_env"], str(env))

    def test_env_installer_prioritaire_sur_la_copie_du_depot(self):
        code = self.home / "fablab-suite"
        self._code(code)
        self._env(code / "fabsuite-ubuntu.env", code, port=6000)
        env = self.home / "fabsuite-installer" / "fabsuite-ubuntu.env"
        self._env(env, code, port=5555)
        faits = self._preflight()
        self.assertEqual(faits["beta_stable_env"], str(env))
        self.assertEqual(faits["beta_stable"], "ok")

    def test_aucun_env_refuse(self):
        code = self.home / "fablab-suite"
        self._code(code)
        faits = self._preflight()
        self.assertEqual(faits["beta_stable"], "absent")
        refus = beta.refus(faits)
        self.assertIsNotNone(refus)
        self.assertIn(
            str(self.home / "fabsuite-installer" / "fabsuite-ubuntu.env"),
            refus[1],
        )

    def test_variable_env_prioritaire(self):
        code = self.home / "fablab-suite"
        self._code(code)
        self._env(self.home / "fabsuite-installer" / "fabsuite-ubuntu.env", code)
        autre = self.home / "ailleurs" / "stable.env"
        self._env(autre, code, port=6000)
        faits = self._preflight(FABSUITE_STABLE_ENV=str(autre))
        self.assertEqual(faits["beta_stable_env"], str(autre))
        self.assertEqual(faits["beta_stable"], "ok")

    def test_install_dir_du_fichier_trouve(self):
        code = self.home / "mon-stable"
        self._code(code)
        self._env(
            self.home / "fabsuite-installer" / "fabsuite-ubuntu.env", code
        )
        faits = self._preflight()
        self.assertEqual(faits["beta_stable_dir"], str(code))
        self.assertEqual(faits["beta_stable"], "ok")

    def test_install_dir_ignore_sans_docker_compose(self):
        code = self.home / "fablab-suite"
        self._code(code)
        self._env(
            self.home / "fabsuite-installer" / "fabsuite-ubuntu.env",
            self.home / "dossier-fantome",
        )
        faits = self._preflight()
        self.assertEqual(faits["beta_stable_dir"], str(code))
        self.assertEqual(faits["beta_stable"], "ok")

    def test_dossier_stable_fourni_par_variable(self):
        code = self.home / "autre-stable"
        self._code(code)
        self._env(code / "fabsuite-ubuntu.env", code)
        faits = self._preflight(FABSUITE_STABLE_DIR=str(code))
        self.assertEqual(faits["beta_stable_dir"], str(code))
        self.assertEqual(
            faits["beta_stable_env"], str(code / "fabsuite-ubuntu.env")
        )

    def test_variable_env_inexistante_retombe_sur_le_defaut(self):
        code = self.home / "fablab-suite"
        self._code(code)
        env = self.home / "fabsuite-installer" / "fabsuite-ubuntu.env"
        self._env(env, code)
        faits = self._preflight(FABSUITE_STABLE_ENV="/tmp/absent.env")
        self.assertEqual(faits["beta_stable_env"], str(env))
        self.assertEqual(faits["beta_stable"], "ok")

    def test_reglages_trouves_sans_code_dossier(self):
        # Le fichier existe mais INSTALL_DIR designe un dossier vide : le
        # preflight doit le dire, pas annoncer un fichier absent.
        self._env(
            self.home / "fabsuite-installer" / "fabsuite-ubuntu.env",
            self.home / "dossier-fantome",
        )
        faits = self._preflight()
        self.assertEqual(faits["beta_stable"], "absent")
        self.assertEqual(faits["beta_stable_code"], "absent")
        self.assertEqual(faits["beta_stable_env_fichier"], "ok")
        titre, message = beta.refus(faits)
        self.assertIn("le dossier stable", message)
        self.assertIn("« Installer »", message)
        self.assertNotIn("réglages du stable", titre)

    def test_copie_des_donnees_depuis_le_dossier_stable(self):
        # Les donnees stables sont resolues dans $STABLE_DIR/$app, meme quand
        # le fichier d'environnement est dans ~/fabsuite-installer.
        code = self.home / "fablab-suite"
        self._code(code)
        source = code / "FabHome" / "data"
        source.mkdir(parents=True)
        (source / "donnees.txt").write_text("stable\n", encoding="utf-8")
        env_stable = self.home / "fabsuite-installer" / "fabsuite-ubuntu.env"
        self._env(env_stable, code)
        # Garde-fou beta/main : un depot local avec les deux branches au meme
        # commit, pour ne pas dependre du reseau dans ce test.
        origine = self.home / "origine.git"
        subprocess.run(["git", "init", "-q", "--bare", str(origine)], check=True)
        graine = self.home / "graine"
        subprocess.run(["git", "clone", "-q", str(origine), str(graine)], check=True)
        subprocess.run(
            ["git", "-C", str(graine), "-c", "user.email=t@example.invalid",
             "-c", "user.name=test", "commit", "-q", "--allow-empty", "-m", "base"],
            check=True,
        )
        subprocess.run(["git", "-C", str(graine), "push", "-q", "origin", "HEAD:main"], check=True)
        subprocess.run(["git", "-C", str(graine), "push", "-q", "origin", "HEAD:beta"], check=True)
        env_stable.write_text(
            env_stable.read_text(encoding="utf-8").replace(
                "GIT_REPO_URL=https://example.invalid/suite.git",
                f"GIT_REPO_URL={origine}",
            ),
            encoding="utf-8",
        )
        beta_dir = self.home / "fablab-suite-beta"
        (beta_dir / ".git").mkdir(parents=True)
        (beta_dir / ".env").write_text(
            "TZ=Europe/Paris\nFABSUITE_CHANNEL=beta\nINSTALL_DIR=%s\n" % beta_dir,
            encoding="utf-8",
        )
        for app in APPS:
            self._code(beta_dir / app)

        resultat = self._lancer("install")
        self.assertEqual(
            resultat.returncode, 0, resultat.stdout + resultat.stderr
        )
        copie = beta_dir / "FabHome" / "data" / "donnees.txt"
        self.assertTrue(copie.is_file(), resultat.stdout + resultat.stderr)
        self.assertEqual(copie.read_text(encoding="utf-8"), "stable\n")
        self.assertEqual(
            (source / "donnees.txt").read_text(encoding="utf-8"), "stable\n"
        )


def _corps_fonction(script, nom):
    debut = script.index("%s() {" % nom)
    fin = script.index("\n}\n", debut) + 2
    return script[debut:fin]


class ClassementDossierBetaTest(unittest.TestCase):
    """La garde reconnait une beta installee par fabsuite_beta.sh."""

    @classmethod
    def setUpClass(cls):
        cls.script = (ROOT / "fabsuite_beta.sh").read_text(encoding="utf-8")

    def _classer(self, dossier):
        corps = "\n".join(
            _corps_fonction(self.script, nom)
            for nom in ("env_value", "classer_dossier_beta")
        )
        commande = 'BETA_BRANCH=beta\n%s\nclasser_dossier_beta "$1"\n' % corps
        return subprocess.run(
            ["bash", "-c", commande, "bash", str(dossier)],
            capture_output=True, text=True, timeout=20,
        )

    def _beta(self, base, branche="main", canal="beta", surcouche=True):
        dossier = Path(base) / "fablab-suite-beta"
        (dossier / "FabHome").mkdir(parents=True)
        subprocess.run(["git", "init", "-q", "-b", branche, str(dossier)],
                       check=True, capture_output=True)
        subprocess.run(
            ["git", "-C", str(dossier), "-c", "user.name=test",
             "-c", "user.email=test@example.invalid",
             "commit", "-q", "--allow-empty", "-m", "init"],
            check=True, capture_output=True,
        )
        (dossier / "docker-compose.yml").write_text("services: {}\n",
                                                     encoding="utf-8")
        if surcouche:
            (dossier / "FabHome" / "docker-compose.beta.yml").write_text(
                "services: {}\n", encoding="utf-8"
            )
        (dossier / ".env").write_text(
            "FABSUITE_CHANNEL=%s\n" % canal, encoding="utf-8"
        )
        return dossier

    def test_beta_sur_main_est_presente(self):
        if not shutil.which("bash") or not shutil.which("git"):
            self.skipTest("bash ou git absent")
        with tempfile.TemporaryDirectory() as base:
            dossier = self._beta(base)
            resultat = self._classer(dossier)
            self.assertEqual(resultat.stdout.strip(), "present", resultat.stderr)

    def test_beta_sur_beta_est_presente(self):
        if not shutil.which("bash") or not shutil.which("git"):
            self.skipTest("bash ou git absent")
        with tempfile.TemporaryDirectory() as base:
            dossier = self._beta(base, branche="beta")
            self.assertEqual(self._classer(dossier).stdout.strip(), "present")

    def test_autre_branche_est_signalee(self):
        if not shutil.which("bash") or not shutil.which("git"):
            self.skipTest("bash ou git absent")
        with tempfile.TemporaryDirectory() as base:
            dossier = self._beta(base, branche="fix/essai")
            self.assertEqual(self._classer(dossier).stdout.strip(), "branche_autre")

    def test_canal_stable_dans_le_dossier_beta_est_signale(self):
        if not shutil.which("bash") or not shutil.which("git"):
            self.skipTest("bash ou git absent")
        with tempfile.TemporaryDirectory() as base:
            dossier = self._beta(base, canal="stable")
            self.assertEqual(self._classer(dossier).stdout.strip(), "autre_canal")

    def test_dossier_sans_surcouche_beta_est_signale(self):
        if not shutil.which("bash") or not shutil.which("git"):
            self.skipTest("bash ou git absent")
        with tempfile.TemporaryDirectory() as base:
            dossier = self._beta(base, surcouche=False)
            self.assertEqual(self._classer(dossier).stdout.strip(), "autre_canal")

    def test_dossier_etranger_est_signale(self):
        if not shutil.which("bash"):
            self.skipTest("bash absent")
        with tempfile.TemporaryDirectory() as base:
            dossier = Path(base) / "beta"
            dossier.mkdir()
            (dossier / "notes.txt").write_text("x", encoding="utf-8")
            self.assertEqual(self._classer(dossier).stdout.strip(), "etranger")

    def test_dossier_absent_est_libre(self):
        if not shutil.which("bash"):
            self.skipTest("bash absent")
        with tempfile.TemporaryDirectory() as base:
            self.assertEqual(
                self._classer(Path(base) / "absent").stdout.strip(), "libre"
            )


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
        # Les boutons d'installation et de retour vivent dans le mode simple.
        self.assertNotIn('data-action="action_install_beta"', self.html)
        self.assertNotIn('data-action="action_back_to_stable"', self.html)
        self.assertIn('id="betaGoSimple"', self.html)
        self.assertIn("Changer de version dans le mode simple", self.html)
        self.assertIn('id="simpleSwitchButton"', self.html)

    def test_les_actions_sont_exposees(self):
        self.assertIn("def action_install_beta(self, depuis_main=False):", self.gui)
        self.assertIn("def action_back_to_stable(self):", self.gui)
        self.assertIn("self.action_install_beta(bool(depuis_main))", self.gui)
        self.assertIn("self.action_back_to_stable()", self.gui)

    def test_confirmation_avant_action(self):
        self.assertIn('if (action === "action_install_beta")', self.js)
        self.assertIn('if (action === "action_back_to_stable")', self.js)
        self.assertIn('eel.action_install_beta();', self.js)
        self.assertIn('eel.action_back_to_stable();', self.js)

    def test_version_gui_incremente(self):
        self.assertIn(">v2.74<", self.html)

    def test_beta_deja_a_jour_ne_reconstruit_rien(self):
        self.assertIn("beta_deja_a_jour", self.gui)
        self.assertIn("Bêta déjà à jour", self.gui)
        self.assertIn("branche_a_installer", self.gui)
        self.assertIn("def action_install_beta(depuis_main=False):", self.gui)
        self.assertIn("prepare {branche}", self.gui)

    def test_la_fenetre_ne_parle_plus_d_une_branche_beta(self):
        # La source est main : plus de confirmation « branche beta absente ».
        self.assertNotIn("beta_confirm_main", self.js)
        self.assertNotIn("beta_main_refusee", self.js)
        self.assertNotIn("Installer la branche beta", self.js)
        self.assertNotIn("Installer la branche beta", self.html)


class LanceurBetaTest(unittest.TestCase):
    def test_fichiers_beta_dans_le_telechargement(self):
        script = (ROOT / "run_fabsuite_ssh.ps1").read_text(
            encoding="utf-8-sig"
        )
        bloc = re.search(r"\$requiredFiles\s*=\s*@\((.*?)\)", script, re.S)
        self.assertIsNotNone(bloc)
        self.assertIn("fabsuite_beta.py", bloc.group(1))
        self.assertIn("fabsuite_beta.sh", bloc.group(1))
        schema = re.search(r"\$cacheSchemaVersion\s*=\s*(\d+)", script)
        self.assertIsNotNone(schema)
        self.assertEqual(int(schema.group(1)), 71)

    def test_le_script_beta_suit_beta(self):
        script = (ROOT / "fabsuite_beta.sh").read_text(encoding="utf-8")
        self.assertIn('BRANCHE_SOURCE="beta"', script)
        self.assertIn('branche="$BRANCHE_SOURCE"', script)
        self.assertIn("refuser_si_beta_decalee", script)
        self.assertIn("commit ${sha:-inconnu}", script)


class PrepareBrancheTest(unittest.TestCase):
    """`prepare` accepte main quand la branche beta n'existe plus.

    git est remplace par un faux executable : aucun reseau, aucun depot.
    """

    FAUX_GIT = """#!/bin/sh
printf '%s\\n' "$*" >> "$GIT_LOG"
case "$*" in
  *clone*)
    for a in "$@"; do dernier="$a"; done
    mkdir -p "$dernier/.git"
    exit "${FAUX_CLONE_CODE:-0}"
    ;;
  *ls-remote*)
    [ -n "${FAUX_LS_VIDE:-}" ] && exit 0
    printf '%s\t%s\n' "${FAUX_MAIN_SHA-same}" refs/heads/main
    case "${FAUX_BETA_SHA-__defaut__}" in
      "") ;;
      *) printf '%s\t%s\n' "${FAUX_BETA_SHA-same}" refs/heads/beta ;;
    esac
    exit "${FAUX_LS_CODE:-0}"
    ;;
  *"rev-parse --verify -q refs/remotes/origin/beta"*) echo "${FAUX_BETA_SHA-same}" ;;
  *"rev-parse --verify -q refs/remotes/origin/main"*) echo "${FAUX_MAIN_SHA-same}" ;;
  *"merge-base --is-ancestor"*)
    case "$*" in
      *"${FAUX_MAIN_SHA-same} ${FAUX_BETA_SHA-same}"*) exit "${FAUX_MAIN_ANCESTRE-1}" ;;
      *) exit "${FAUX_BETA_ANCESTRE-1}" ;;
    esac
    ;;
  *"rev-list --count"*) echo "${FAUX_COUNT:-0}" ;;
  *init*) exit 0 ;;
  *fetch*) exit "${FAUX_FETCH_CODE:-0}" ;;
  *"rev-parse --abbrev-ref HEAD"*) echo "${FAUX_BRANCHE:-beta}" ;;
  *checkout*) exit "${FAUX_CHECKOUT_CODE:-0}" ;;
  *) exit 0 ;;
esac
"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.home = Path(self._tmp.name)
        self.bin = self.home / "bin"
        self.bin.mkdir()
        self.log = self.home / "git.log"
        git = self.bin / "git"
        git.write_text(self.FAUX_GIT, encoding="utf-8")
        git.chmod(0o755)
        self.beta_dir = self.home / "fablab-suite-beta"

    def tearDown(self):
        self._tmp.cleanup()

    def _lancer(self, *args, **extra):
        environ = dict(os.environ)
        environ["HOME"] = str(self.home)
        environ["PATH"] = f"{self.bin}:{environ.get('PATH', '')}"
        environ["GIT_LOG"] = str(self.log)
        for cle in ("FABSUITE_BETA_DIR", "FABSUITE_STABLE_DIR",
                    "FABSUITE_STABLE_ENV"):
            environ.pop(cle, None)
        environ.update(extra)
        return subprocess.run(
            ["bash", str(ROOT / "fabsuite_beta.sh"), "prepare", *args],
            capture_output=True,
            text=True,
            env=environ,
            timeout=120,
        )

    def _journal(self):
        if not self.log.exists():
            return ""
        return self.log.read_text(encoding="utf-8")

    def test_prepare_sans_argument_clone_la_branche_beta(self):
        resultat = self._lancer()
        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
        journal = self._journal()
        self.assertIn("clone --quiet --branch beta --single-branch", journal)

    def test_prepare_accepte_main_pour_un_ancien_gui(self):
        # Un ancien GUI passe encore `main` : la source reste beta.
        resultat = self._lancer("main")
        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
        journal = self._journal()
        self.assertIn("clone --quiet --branch beta --single-branch", journal)

    def test_prepare_bascule_un_dossier_beta_sur_beta(self):
        (self.beta_dir / ".git").mkdir(parents=True)
        resultat = self._lancer("main", FAUX_BRANCHE="fix/essai")
        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
        self.assertIn("checkout --quiet -B beta FETCH_HEAD", self._journal())

    def test_beta_en_retard_refusee_avant_toute_modification(self):
        (self.beta_dir / ".git").mkdir(parents=True)
        resultat = self._lancer(
            FAUX_BETA_SHA="bbb", FAUX_MAIN_SHA="mmm",
            FAUX_BETA_ANCESTRE="0", FAUX_COUNT="19",
        )
        self.assertEqual(resultat.returncode, 6)
        self.assertIn("en retard de 19 commit", resultat.stdout)
        self.assertIn("PR de main vers beta", resultat.stdout)
        self.assertNotIn("checkout", self._journal())

    def test_beta_divergente_refusee_avant_toute_modification(self):
        resultat = self._lancer(
            FAUX_BETA_SHA="bbb", FAUX_MAIN_SHA="mmm",
            FAUX_BETA_ANCESTRE="1", FAUX_MAIN_ANCESTRE="1",
            FAUX_COUNT="3",
        )
        self.assertEqual(resultat.returncode, 6)
        self.assertIn("a diverge de main", resultat.stdout)
        self.assertIn("Fusionne main dans beta", resultat.stdout)
        self.assertNotIn("clone", self._journal())

    def test_branche_beta_absente_dit_la_branche(self):
        (self.beta_dir / ".git").mkdir(parents=True)
        resultat = self._lancer(
            FAUX_BETA_SHA="", FAUX_MAIN_SHA="mmm",
            FAUX_LS_CODE="0", FAUX_LS_VIDE="1",
        )
        self.assertEqual(resultat.returncode, 6)
        self.assertIn("la branche beta n'existe pas", resultat.stdout)
        self.assertNotIn("ne joint pas le depot", resultat.stdout)
        self.assertNotIn("proposera main", resultat.stdout)

    def test_reseau_coupe_dit_le_reseau(self):
        (self.beta_dir / ".git").mkdir(parents=True)
        resultat = self._lancer(FAUX_FETCH_CODE="1", FAUX_LS_CODE="128")
        self.assertEqual(resultat.returncode, 6)
        self.assertIn("ne joint pas le depot", resultat.stdout)

    def test_branche_inconnue_refusee(self):
        resultat = self._lancer("feature")
        self.assertEqual(resultat.returncode, 2)
        self.assertIn("branche inconnue", resultat.stdout)
        self.assertEqual(self._journal(), "")


class PrepareSourceMainTest(unittest.TestCase):
    """`prepare` installe le `main` du moment, meme si `beta` est en retard.

    Un vrai depot git local sert d'origine : `beta` reste sur un ancien
    commit, `main` avance. La beta doit finir sur le commit de main, et le
    journal doit afficher ce SHA.
    """

    def setUp(self):
        if not shutil.which("git"):
            self.skipTest("git indisponible")
        self._tmp = tempfile.TemporaryDirectory()
        self.home = Path(self._tmp.name)
        self.origine = self.home / "origine"
        self._git("init", "-q", "-b", "main", str(self.origine))
        self._git("-C", str(self.origine), "commit", "-q", "--allow-empty", "-m", "base")
        self.vieux = self._sha("HEAD")
        self._git("-C", str(self.origine), "checkout", "-q", "-b", "beta")
        self._git("-C", str(self.origine), "commit", "-q", "--allow-empty", "-m", "integration beta")
        self.main = self._sha("HEAD")
        self._git("-C", str(self.origine), "checkout", "-q", "main")
        self.beta_dir = self.home / "fablab-suite-beta"
        self.stable_env = self.home / "fabsuite-ubuntu.env"
        self.stable_env.write_text(
            f"GIT_REPO_URL={self.origine}\n", encoding="utf-8"
        )

    def tearDown(self):
        self._tmp.cleanup()

    def _git(self, *args):
        subprocess.run(
            ["git", "-c", "user.name=test",
             "-c", "user.email=test@example.invalid", *args],
            check=True, capture_output=True, text=True,
        )

    def _sha(self, ref):
        return subprocess.run(
            ["git", "-C", str(self.origine), "rev-parse", ref],
            check=True, capture_output=True, text=True,
        ).stdout.strip()

    def _preparer(self):
        environ = dict(os.environ)
        environ["HOME"] = str(self.home)
        environ["FABSUITE_STABLE_ENV"] = str(self.stable_env)
        environ["FABSUITE_BETA_DIR"] = str(self.beta_dir)
        return subprocess.run(
            ["bash", str(ROOT / "fabsuite_beta.sh"), "prepare"],
            capture_output=True, text=True, env=environ, timeout=120,
        )

    def _git_beta(self, *args):
        return subprocess.run(
            ["git", "-C", str(self.beta_dir), *args],
            check=True, capture_output=True, text=True,
        ).stdout.strip()

    def test_installation_neuve_part_de_beta(self):
        resultat = self._preparer()
        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
        self.assertEqual(self._git_beta("rev-parse", "HEAD"), self.main)
        self.assertIn("beta sur beta", resultat.stdout)
        self.assertIn(f"commit {self.main[:7]}", resultat.stdout)

    def test_dossier_beta_ancien_remonte_sur_beta(self):
        # Le dossier suivait `beta` avant son commit d'integration :
        # prepare le remet sur le sommet de beta.
        self._git(
            "clone", "-q", "--branch", "beta", "--single-branch",
            str(self.origine), str(self.beta_dir),
        )
        self._git_beta("reset", "-q", "--hard", self.vieux)
        resultat = self._preparer()
        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
        self.assertEqual(self._git_beta("rev-parse", "HEAD"), self.main)
        self.assertEqual(self._git_beta("rev-parse", "--abbrev-ref", "HEAD"), "beta")
        self.assertIn(f"commit {self.main[:7]}", resultat.stdout)

    def test_beta_en_retard_est_refusee_sans_installation(self):
        # main avance sur la meme ligne que beta : beta est seulement en retard.
        self._git("-C", str(self.origine), "merge", "-q", "--ff-only", "beta")
        self._git("-C", str(self.origine), "commit", "-q", "--allow-empty", "-m", "main avance")
        resultat = self._preparer()
        self.assertEqual(resultat.returncode, 6, resultat.stdout + resultat.stderr)
        self.assertIn("en retard de 1 commit", resultat.stdout)
        self.assertIn("PR de main vers beta", resultat.stdout)
        self.assertFalse(self.beta_dir.exists())

    def test_beta_divergente_est_refusee_sans_installation(self):
        (self.origine / "main.txt").write_text("main\n", encoding="utf-8")
        self._git("-C", str(self.origine), "add", "main.txt")
        self._git("-C", str(self.origine), "commit", "-q", "-m", "main avance")
        self._git("-C", str(self.origine), "checkout", "-q", "beta")
        (self.origine / "beta.txt").write_text("beta\n", encoding="utf-8")
        self._git("-C", str(self.origine), "add", "beta.txt")
        self._git("-C", str(self.origine), "commit", "-q", "-m", "beta avance")
        resultat = self._preparer()
        self.assertEqual(resultat.returncode, 6, resultat.stdout + resultat.stderr)
        self.assertIn("a diverge de main", resultat.stdout)
        self.assertFalse(self.beta_dir.exists())


class PrepareFusionsMainTest(unittest.TestCase):
    """`prepare` avance quand main n'a que des fusions deja dans beta.

    Cas du 14/12/2026 : beta 25 commits devant main, 3 derriere, mais ces 3
    commits sont des fusions de beta dans main. Refuser obligerait Steven a
    passer par un terminal ; avancer n'ecrase aucun travail.
    """

    def setUp(self):
        if not shutil.which("git"):
            self.skipTest("git indisponible")
        self._tmp = tempfile.TemporaryDirectory()
        self.home = Path(self._tmp.name)
        self.origine = self.home / "origine"
        self._git("init", "-q", "-b", "main", str(self.origine))
        self._git("-C", str(self.origine), "commit", "-q", "--allow-empty", "-m", "base")
        self._git("-C", str(self.origine), "checkout", "-q", "-b", "beta")
        self._git("-C", str(self.origine), "commit", "-q", "--allow-empty", "-m", "integration beta")
        self._git("-C", str(self.origine), "checkout", "-q", "main")
        self._git(
            "-C", str(self.origine), "merge", "-q", "--no-ff", "beta",
            "-m", "fusion de beta dans main",
        )
        self._git("-C", str(self.origine), "checkout", "-q", "beta")
        self._git("-C", str(self.origine), "commit", "-q", "--allow-empty", "-m", "beta avance")
        self.beta = self._sha("beta")
        self.beta_dir = self.home / "fablab-suite-beta"
        self.stable_env = self.home / "fabsuite-ubuntu.env"
        self.stable_env.write_text(
            f"GIT_REPO_URL={self.origine}\n", encoding="utf-8"
        )

    def tearDown(self):
        self._tmp.cleanup()

    def _git(self, *args):
        subprocess.run(
            ["git", "-c", "user.name=test",
             "-c", "user.email=test@example.invalid", *args],
            check=True, capture_output=True, text=True,
        )

    def _sha(self, ref):
        return subprocess.run(
            ["git", "-C", str(self.origine), "rev-parse", ref],
            check=True, capture_output=True, text=True,
        ).stdout.strip()

    def _preparer(self):
        environ = dict(os.environ)
        environ["HOME"] = str(self.home)
        environ["FABSUITE_STABLE_ENV"] = str(self.stable_env)
        environ["FABSUITE_BETA_DIR"] = str(self.beta_dir)
        return subprocess.run(
            ["bash", str(ROOT / "fabsuite_beta.sh"), "prepare"],
            capture_output=True, text=True, env=environ, timeout=120,
        )

    def test_beta_en_avance_avec_fusions_seulement_est_acceptee(self):
        resultat = self._preparer()
        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
        self.assertIn("fusions deja presentes dans beta", resultat.stdout)
        head = subprocess.run(
            ["git", "-C", str(self.beta_dir), "rev-parse", "HEAD"],
            check=True, capture_output=True, text=True,
        ).stdout.strip()
        self.assertEqual(head, self.beta)

    def test_commit_ordinaire_dans_main_reste_refuse(self):
        self._git("-C", str(self.origine), "checkout", "-q", "main")
        (self.origine / "main.txt").write_text("main\n", encoding="utf-8")
        self._git("-C", str(self.origine), "add", "main.txt")
        self._git("-C", str(self.origine), "commit", "-q", "-m", "main avance")
        resultat = self._preparer()
        self.assertEqual(resultat.returncode, 6, resultat.stdout + resultat.stderr)
        self.assertIn("a diverge de main", resultat.stdout)
        self.assertFalse(self.beta_dir.exists())


class PrepareContenuDejaPresentTest(unittest.TestCase):
    """`prepare` accepte une beta qui contient deja tout le contenu de main.

    Cas de servlefchr le 1er janvier 2027 : sur main, les PR sont
    squash-mergees (un seul parent) et une PR de synchro porte le meme
    contenu dans beta. L'arbre de beta est identique a celui de main, mais
    aucun commit de main n'est ancetre de beta : l'ancien garde-fou refusait.
    """

    def setUp(self):
        if not shutil.which("git"):
            self.skipTest("git indisponible")
        self._tmp = tempfile.TemporaryDirectory()
        self.home = Path(self._tmp.name)
        self.origine = self.home / "origine"
        self._git("init", "-q", "-b", "main", str(self.origine))
        (self.origine / "contrat.txt").write_text("base\n", encoding="utf-8")
        (self.origine / "notes.txt").write_text("base\n", encoding="utf-8")
        self._git("-C", str(self.origine), "add", ".")
        self._git("-C", str(self.origine), "commit", "-q", "-m", "base")
        self._git("-C", str(self.origine), "checkout", "-q", "-b", "beta")
        self.beta_dir = self.home / "fablab-suite-beta"
        self.stable_env = self.home / "fabsuite-ubuntu.env"
        self.stable_env.write_text(
            f"GIT_REPO_URL={self.origine}\n", encoding="utf-8"
        )

    def tearDown(self):
        self._tmp.cleanup()

    def _git(self, *args):
        subprocess.run(
            ["git", "-c", "user.name=test",
             "-c", "user.email=test@example.invalid", *args],
            check=True, capture_output=True, text=True,
        )

    def _sha(self, ref):
        return subprocess.run(
            ["git", "-C", str(self.origine), "rev-parse", ref],
            check=True, capture_output=True, text=True,
        ).stdout.strip()

    def _committer(self, branche, fichiers, message):
        self._git("-C", str(self.origine), "checkout", "-q", branche)
        for nom, contenu in fichiers.items():
            chemin = self.origine / nom
            if contenu is None:
                chemin.unlink()
            else:
                chemin.write_text(contenu, encoding="utf-8")
        self._git("-C", str(self.origine), "add", "-A")
        self._git("-C", str(self.origine), "commit", "-q", "-m", message)

    def _preparer(self):
        environ = dict(os.environ)
        environ["HOME"] = str(self.home)
        environ["FABSUITE_STABLE_ENV"] = str(self.stable_env)
        environ["FABSUITE_BETA_DIR"] = str(self.beta_dir)
        return subprocess.run(
            ["bash", str(ROOT / "fabsuite_beta.sh"), "prepare"],
            capture_output=True, text=True, env=environ, timeout=120,
        )

    def _head_beta(self):
        return subprocess.run(
            ["git", "-C", str(self.beta_dir), "rev-parse", "HEAD"],
            check=True, capture_output=True, text=True,
        ).stdout.strip()

    def test_arbre_identique_accepte_meme_sans_ancetre(self):
        contenu = {"contrat.txt": "main\n", "ajout.txt": "nouveau\n"}
        self._committer("main", contenu, "squash PR sur main")
        self._committer("beta", contenu, "contenu porte dans beta")
        self.assertNotEqual(self._sha("main"), self._sha("beta"))
        resultat = self._preparer()
        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
        self.assertIn("arbre est identique a celui de main", resultat.stdout)
        self.assertEqual(self._head_beta(), self._sha("beta"))

    def test_squash_deja_dans_beta_avec_fichier_propre_accepte(self):
        self._committer(
            "main",
            {"contrat.txt": "main\n", "ajout.txt": "nouveau\n"},
            "squash PR sur main",
        )
        self._committer(
            "beta",
            {"contrat.txt": "main\n", "ajout.txt": "nouveau\n",
             "beta.txt": "propre\n"},
            "contenu beta plus avance",
        )
        resultat = self._preparer()
        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
        self.assertIn("contient deja le contenu des", resultat.stdout)
        self.assertEqual(self._head_beta(), self._sha("beta"))

    def test_merge_dont_le_second_parent_n_est_pas_dans_beta_accepte(self):
        # Forme de la PR #650 : un commit de topic puis une fusion sur main,
        # dont le second parent (topic) n'est pas dans beta. Le contenu est
        # deja porte dans beta : l'installation doit passer.
        contenu = {"contrat.txt": "main\n", "ajout.txt": "nouveau\n"}
        self._git("-C", str(self.origine), "checkout", "-q", "-b", "topic", "beta")
        for nom, valeur in contenu.items():
            (self.origine / nom).write_text(valeur, encoding="utf-8")
        self._git("-C", str(self.origine), "add", "-A")
        self._git("-C", str(self.origine), "commit", "-q", "-m", "topic PR")
        self._git("-C", str(self.origine), "checkout", "-q", "main")
        self._git(
            "-C", str(self.origine), "merge", "-q", "--no-ff", "topic",
            "-m", "Merge pull request #650",
        )
        self._committer(
            "beta", {**contenu, "beta.txt": "propre\n"},
            "contenu porte dans beta",
        )
        resultat = self._preparer()
        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
        self.assertIn("contient deja le contenu des", resultat.stdout)
        self.assertEqual(self._head_beta(), self._sha("beta"))

    def test_suppression_reproduite_dans_beta_acceptee(self):
        self._committer("main", {"notes.txt": None}, "suppression sur main")
        self._committer(
            "beta", {"notes.txt": None, "beta.txt": "propre\n"},
            "suppression reproduite dans beta",
        )
        resultat = self._preparer()
        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
        self.assertIn("contient deja le contenu des", resultat.stdout)

    def test_fichier_de_main_modifie_differemment_reste_refuse(self):
        self._committer(
            "main",
            {"contrat.txt": "main\n", "ajout.txt": "nouveau\n"},
            "squash PR sur main",
        )
        self._committer(
            "beta",
            {"contrat.txt": "autre\n", "ajout.txt": "nouveau\n"},
            "contenu different dans beta",
        )
        resultat = self._preparer()
        self.assertEqual(resultat.returncode, 6, resultat.stdout + resultat.stderr)
        self.assertIn("a diverge de main", resultat.stdout)
        self.assertFalse(self.beta_dir.exists())

    def test_fichier_ajoute_dans_main_absent_de_beta_reste_refuse(self):
        self._committer("main", {"ajout.txt": "nouveau\n"}, "ajout sur main")
        self._committer("beta", {"beta.txt": "propre\n"}, "beta propre")
        resultat = self._preparer()
        self.assertEqual(resultat.returncode, 6, resultat.stdout + resultat.stderr)
        self.assertIn("a diverge de main", resultat.stdout)
        self.assertFalse(self.beta_dir.exists())

    def test_suppression_non_reproduite_dans_beta_reste_refusee(self):
        self._committer("main", {"notes.txt": None}, "suppression sur main")
        self._committer("beta", {"beta.txt": "propre\n"}, "beta propre")
        resultat = self._preparer()
        self.assertEqual(resultat.returncode, 6, resultat.stdout + resultat.stderr)
        self.assertIn("a diverge de main", resultat.stdout)
        self.assertFalse(self.beta_dir.exists())


if __name__ == "__main__":
    unittest.main()


class MessageMoteurDockerTest(unittest.TestCase):
    """Moteur Docker injoignable : le message nomme le socket, pas les ports.

    Cas de `servlefchr` le 11 decembre 2026 : `install` a refuse les cinq
    applications sur leurs propres ports, puis a affiche l'erreur d'API du
    socket absent.
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dossier = Path(self._tmp.name)
        self.bin = self.dossier / "bin"
        self.bin.mkdir()
        self.faux = self.bin / "docker"
        self.faux.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        self.faux.chmod(0o755)
        self.bash = shutil.which("bash") or shutil.which("sh")

    def tearDown(self):
        self._tmp.cleanup()

    def _texte(self, nom_script="fabsuite-ubuntu.sh"):
        return (ROOT / nom_script).read_text(encoding="utf-8").replace("\r\n", "\n")

    def _fonction(self, nom, nom_script="fabsuite-ubuntu.sh"):
        motif = re.compile(
            "^" + re.escape(nom) + r"\(\) \{\n.*?^\}\n", re.MULTILINE | re.DOTALL
        )
        trouve = motif.search(self._texte(nom_script))
        self.assertIsNotNone(trouve, f"fonction {nom} absente de {nom_script}")
        return trouve.group(0)

    def _lancer(self, fonctions, appel, **extra):
        script = self.dossier / "verif.sh"
        script.write_text(
            "#!/bin/sh\n" + "".join(fonctions) + appel + "\n", encoding="utf-8"
        )
        environ = dict(os.environ)
        environ["PATH"] = f"{self.bin}{os.pathsep}{environ.get('PATH', '')}"
        environ.pop("FABSUITE_DOCKER_HOST", None)
        environ.pop("DOCKER_HOST", None)
        environ.update(extra)
        return subprocess.run(
            [self.bash, str(script)],
            capture_output=True,
            text=True,
            env=environ,
            timeout=30,
        )

    def test_message_nomme_le_socket_et_non_les_ports(self):
        resultat = self._lancer(
            [
                self._fonction("socket_docker_vise"),
                self._fonction("moteur_docker_repond"),
                self._fonction("verifier_moteur_docker"),
            ],
            "verifier_moteur_docker",
            DOCKER_HOST="unix:///run/snap.docker/docker.sock",
        )
        self.assertEqual(resultat.returncode, 1, resultat.stderr)
        self.assertIn("moteur Docker injoignable", resultat.stdout)
        self.assertIn("unix:///run/snap.docker/docker.sock", resultat.stdout)
        self.assertIn("FABSUITE_DOCKER_HOST", resultat.stdout)
        self.assertNotIn("is already in use", resultat.stdout)
        self.assertNotIn("occupes par", resultat.stdout)

    def test_le_controle_des_ports_nomme_le_moteur_avant_ss(self):
        texte = self._texte()
        debut = texte.index("check_port_free()")
        corps = texte[debut : texte.index("start_app()", debut)]
        self.assertIn("moteur_docker_repond", corps)
        self.assertIn("moteur Docker injoignable", corps)
        self.assertLess(corps.index("moteur_docker_repond"), corps.index("ss -ltn"))

    def test_install_verifie_le_moteur_avant_de_demarrer(self):
        texte = self._texte()
        debut = texte.index("run_install()")
        corps = texte[debut : texte.index("run_bootstrap()", debut)]
        self.assertIn("verifier_moteur_docker", corps)
        self.assertLess(corps.index("verifier_moteur_docker"), corps.index("start_app"))

    def test_la_beta_verifie_le_moteur_avant_ses_ports(self):
        texte = self._texte("fabsuite_beta.sh")
        self.assertIn("moteur_docker_repond", texte)
        self.assertIn("beta_ports=injoignable", texte)
        install = texte.index("cmd_install()")
        self.assertLess(
            texte.index("verifier_moteur_docker", install),
            texte.index("compose_app", install),
        )

    def test_choix_du_moteur_sans_le_dossier_scripts(self):
        """Le helper du GUI est copie seul : le choix doit tenir sans scripts/."""
        import socket as module_socket

        if not hasattr(module_socket, "AF_UNIX"):
            self.skipTest("socket UNIX indisponible sous Windows")

        chemin = self.dossier / "snap.docker.sock"
        prise = module_socket.socket(module_socket.AF_UNIX, module_socket.SOCK_STREAM)
        prise.bind(str(chemin))
        prise.close()
        self.faux.write_text(
            "#!/bin/sh\n"
            'case "$2" in\n'
            '  "unix://$FAUX_SNAP") echo fabhome ;;\n'
            "  *) exit 1 ;;\n"
            "esac\n",
            encoding="utf-8",
        )
        self.faux.chmod(0o755)
        hote = f"unix://{chemin}"
        resultat = self._lancer(
            [
                self._fonction("demon_montre_suite"),
                self._fonction("choisir_demon_suite_sans_script"),
            ],
            "choisir_demon_suite_sans_script",
            FAUX_SNAP=str(chemin),
            FABSUITE_DOCKER_SOCKETS=hote,
        )
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        self.assertEqual(resultat.stdout.strip(), hote)

    def test_les_deux_scripts_choisissent_sans_le_dossier_scripts(self):
        for nom in ("fabsuite-ubuntu.sh", "fabsuite_beta.sh"):
            texte = self._texte(nom)
            self.assertIn("choisir_demon_suite_sans_script", texte)
            self.assertIn("FABSUITE_DOCKER_SOCKETS", texte)

    def test_arret_complet_sans_scripts_choisit_le_demon_de_keycloak(self):
        """Tous les conteneurs arretes, seul Keycloak tourne : le demon snap
        est retenu par le helper et par le script beta, sans dossier scripts/."""
        import socket as module_socket

        if not hasattr(module_socket, "AF_UNIX"):
            self.skipTest("socket UNIX indisponible sous Windows")
        chemin = self.dossier / "snap.docker.sock"
        prise = module_socket.socket(module_socket.AF_UNIX, module_socket.SOCK_STREAM)
        prise.bind(str(chemin))
        prise.close()
        self.faux.write_text(
            "#!/bin/sh\n"
            'case "$2" in\n'
            '  "unix://$FAUX_SNAP") echo fabsuite-keycloak ;;\n'
            "  *) exit 1 ;;\n"
            "esac\n",
            encoding="utf-8",
        )
        self.faux.chmod(0o755)
        hote = f"unix://{chemin}"
        absent = self.dossier / "sans-scripts"
        cas = (
            (
                "fabsuite-ubuntu.sh",
                ["demon_montre_suite", "choisir_demon_suite_sans_script", "choisir_demon_suite"],
                "",
            ),
            (
                "fabsuite_beta.sh",
                ["demon_montre", "choisir_demon_suite_sans_script", "choisir_demon_suite"],
                "log() { :; }; ",
            ),
        )
        for script, fonctions, prefixe in cas:
            corps = "".join(self._fonction(nom, script) for nom in fonctions)
            script_test = self.dossier / "choix.sh"
            script_test.write_text(
                "#!/bin/sh\n"
                + corps
                + prefixe
                + f"SCRIPT_DIR={absent.as_posix()}\n"
                + "choisir_demon_suite\n"
                + "printf '%s\\n' \"${DOCKER_HOST:-}\"\n",
                encoding="utf-8",
            )
            environ = dict(os.environ)
            environ["PATH"] = f"{self.bin}{os.pathsep}{environ.get('PATH', '')}"
            environ.pop("FABSUITE_DOCKER_HOST", None)
            environ.pop("DOCKER_HOST", None)
            environ["FAUX_SNAP"] = str(chemin)
            environ["FABSUITE_DOCKER_SOCKETS"] = hote
            resultat = subprocess.run(
                [self.bash, str(script_test)],
                capture_output=True,
                text=True,
                env=environ,
                timeout=30,
            )
            self.assertEqual(resultat.returncode, 0, resultat.stderr)
            self.assertEqual(resultat.stdout.strip().splitlines()[-1], hote)

    def test_le_profil_snap_est_detecte_sans_le_dossier_scripts(self):
        texte = self._texte()
        debut = texte.index("ensure_docker_security_profile()")
        corps = texte[debut : texte.index("valeur_trusted_proxies_fichier()", debut)]
        self.assertIn("docker_snap_check.sh", corps)
        self.assertIn("/snap/docker", corps)
        self.assertIn('FABSUITE_NO_NEW_PRIVILEGES="false"', corps)

    def test_message_du_moteur_tient_en_une_ligne(self):
        resultat = self._lancer(
            [
                self._fonction("socket_docker_vise"),
                self._fonction("moteur_docker_repond"),
                self._fonction("verifier_moteur_docker"),
            ],
            "verifier_moteur_docker",
            DOCKER_HOST="unix:///run/snap.docker/docker.sock",
        )
        lignes = [ligne for ligne in resultat.stdout.splitlines() if ligne.strip()]
        self.assertEqual(len(lignes), 1, resultat.stdout)
        self.assertIn("moteur Docker injoignable", lignes[0])
        self.assertIn("FABSUITE_DOCKER_HOST", lignes[0])

    def test_moteur_retenu_ecrit_une_fois_puis_se_tait(self):
        """DOCKER_HOST va dans le fichier : une ecriture, un message, puis rien."""
        env = self.dossier / "fabsuite.env"
        env.write_text("INSTALL_DIR=/srv/suite\n", encoding="utf-8")
        corps = "".join(
            self._fonction(nom)
            for nom in (
                "set_env_var",
                "valeur_env_fichier",
                "retenir_moteur_docker",
            )
        )
        script = self.dossier / "retenir.sh"
        script.write_text(
            "#!/bin/sh\n%sENV_FILE=%s\nretenir_moteur_docker\nretenir_moteur_docker\n"
            % (corps, shlex.quote(env.as_posix())),
            encoding="utf-8",
        )
        resultat = subprocess.run(
            [self.bash, str(script)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
            env={
                **os.environ,
                "DOCKER_HOST": "unix:///run/snap.docker/docker.sock",
            },
        )
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        texte = env.read_text(encoding="utf-8")
        self.assertEqual(texte.count("DOCKER_HOST="), 1)
        self.assertIn("DOCKER_HOST=unix:///run/snap.docker/docker.sock", texte)
        self.assertEqual(resultat.stdout.count("moteur Docker retenu"), 1)

    def test_profil_snap_ne_dit_rien_quand_la_valeur_est_bonne(self):
        """Deja `false` dans le fichier : aucune ecriture, aucune ligne."""
        env = self.dossier / "fabsuite.env"
        env.write_text("FABSUITE_NO_NEW_PRIVILEGES=false\n", encoding="utf-8")
        base = self.dossier / "installeur"
        (base / "scripts").mkdir(parents=True)
        detecteur = base / "scripts" / "docker_snap_check.sh"
        detecteur.write_text("#!/bin/sh\necho snap\n", encoding="utf-8")
        corps = "".join(
            self._fonction(nom)
            for nom in (
                "set_env_var",
                "valeur_env_fichier",
                "ensure_docker_security_profile",
            )
        )
        script = self.dossier / "profil.sh"
        script.write_text(
            "#!/bin/sh\n%sENV_FILE=%s\nSCRIPT_DIR=%s\nensure_docker_security_profile\n"
            % (corps, shlex.quote(env.as_posix()), shlex.quote(base.as_posix())),
            encoding="utf-8",
        )
        resultat = subprocess.run(
            [self.bash, str(script)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
        )
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        self.assertEqual(resultat.stdout.strip(), "")
        self.assertEqual(
            env.read_text(encoding="utf-8"), "FABSUITE_NO_NEW_PRIVILEGES=false\n"
        )

    def test_scripts_absents_signales_une_seule_fois(self):
        corps = self._fonction("choisir_demon_suite")
        self.assertIn("dossier scripts/ absent", corps)
        self.assertIn("FABSUITE_SCRIPTS_SIGNALES", corps)

class ReseauxBetaTest(unittest.TestCase):
    """Le script fixe lui-meme le sous-reseau beta, quelle que soit la branche.

    Incident du 11/12/2026 : la branche beta ne portait pas les sections
    `networks` des surcouches. Compose reprenait 10.83.1.0/24, deja pris par le
    stable, et FabHome echouait sur « invalid pool request: Pool overlaps ».
    """

    PLAGES = {
        "FabHome": "10.83.21.0/24",
        "Fabtrack": "10.83.22.0/24",
        "PretGo": "10.83.23.0/24",
        "FabBoard": "10.83.24.0/24",
        "FabInventory": "10.83.25.0/24",
    }
    STABLE = {
        "FabHome": "10.83.1.0/24",
        "Fabtrack": "10.83.2.0/24",
        "PretGo": "10.83.3.0/24",
        "FabBoard": "10.83.4.0/24",
        "FabInventory": "10.83.5.0/24",
    }

    @classmethod
    def setUpClass(cls):
        cls.script = (ROOT / "fabsuite_beta.sh").read_text(encoding="utf-8")

    def _appel(self, fonction, argument, env=None):
        commande = "\n".join(
            _corps_fonction(self.script, nom)
            for nom in ("sous_reseau_beta", "fragment_reseaux_beta")
        )
        commande += '\n%s "$1"\n' % fonction
        return subprocess.run(
            ["bash", "-c", commande, "bash", argument],
            capture_output=True, text=True, timeout=20,
            env={**os.environ, **(env or {})},
        )

    def test_sous_reseau_beta_par_application(self):
        if not shutil.which("bash"):
            self.skipTest("bash absent")
        for app, attendu in self.PLAGES.items():
            with self.subTest(app=app):
                resultat = self._appel("sous_reseau_beta", app)
                self.assertEqual(
                    resultat.stdout.strip(), attendu, resultat.stderr
                )

    def test_les_plages_beta_restent_dans_10_83_0_0(self):
        import ipaddress

        plage = ipaddress.ip_network("10.83.0.0/16")
        beta = [ipaddress.ip_network(v) for v in self.PLAGES.values()]
        stable = [ipaddress.ip_network(v) for v in self.STABLE.values()]
        self.assertEqual(len(set(beta)), len(beta))
        for reseau in beta:
            self.assertTrue(reseau.subnet_of(plage))
            for autre in stable:
                self.assertFalse(reseau.overlaps(autre))

    def test_fragment_ecrit_le_sous_reseau_beta(self):
        if not shutil.which("bash"):
            self.skipTest("bash absent")
        with tempfile.TemporaryDirectory() as base:
            resultat = self._appel(
                "fragment_reseaux_beta", "FabHome", {"XDG_CACHE_HOME": base}
            )
            self.assertEqual(resultat.returncode, 0, resultat.stderr)
            chemin = Path(resultat.stdout.strip())
            self.assertTrue(chemin.is_file(), chemin)
            texte = chemin.read_text(encoding="utf-8")
            self.assertIn("subnet: 10.83.21.0/24", texte)
            self.assertNotIn("10.83.1.0/24", texte)

    def test_compose_app_passe_le_fragment(self):
        corps = _corps_fonction(self.script, "compose_app")
        self.assertIn('fragment_reseaux_beta "$app"', corps)
        self.assertIn('fichiers+=(-f "$reseaux")', corps)

    def test_le_depot_et_le_script_annoncent_les_memes_plages(self):
        for app, attendu in self.PLAGES.items():
            with self.subTest(app=app):
                texte = (ROOT / app / "docker-compose.beta.yml").read_text(
                    encoding="utf-8"
                )
                self.assertIn("subnet: %s" % attendu, texte)


class CopieDonneesBetaTest(unittest.TestCase):
    """Copie des donnees stable -> beta quels que soient les proprietaires.

    Sur servlefchr, les conteneurs recreent les bases en uid 100, gid 101,
    mode 600 : l'operateur (uid 1000) ne peut pas les lire. La copie doit
    alors passer par un conteneur Docker root, source montee en lecture
    seule, et un echec doit remonter en code non nul (jamais « copiees »).
    Sans Docker, ou quand tout est lisible, le chemin direct reste utilise.
    """

    FONCTIONS = (
        "moteur_docker_repond",
        "beta_suite_admin_image",
        "copie_directe_possible",
        "copier_dossier_direct",
        "copier_dossier_docker",
        "verifier_base_copie",
        "verifier_copie_dossier",
        "copier_dossier",
    )

    FAUX_DOCKER = '''#!/usr/bin/env python3
import os
import subprocess
import sys

args = sys.argv[1:]
journal = os.environ.get("DOCKER_LOG")
if journal:
    with open(journal, "a", encoding="utf-8") as handle:
        handle.write(" ".join(args) + "\\n")
if not args:
    sys.exit(0)
commande = args[0]
if commande == "info":
    print("28.0.0")
    sys.exit(0)
if commande == "inspect":
    print("fabhome-fabhome:latest")
    sys.exit(0)
if commande == "image":
    if args[1:2] == ["ls"]:
        print("fabhome-fabhome:latest")
    sys.exit(0)
if commande != "run":
    sys.exit(0)
if os.environ.get("FAUX_DOCKER_ECHEC"):
    sys.stderr.write("simulation echec copie\\n")
    sys.exit(3)
montages = []
i = 0
while i < len(args):
    if args[i] == "-v" and i + 1 < len(args):
        montages.append(args[i + 1])
        i += 2
    else:
        i += 1
correspondance = []
for montage in montages:
    morceaux = montage.split(":")
    if len(morceaux) >= 2:
        correspondance.append((morceaux[1], morceaux[0]))
correspondance.sort(key=lambda paire: len(paire[0]), reverse=True)
script = sys.stdin.read()
if "-" not in args:
    sys.stderr.write("script absent de la commande docker\\n")
    sys.exit(2)
idx = args.index("-")
argv = []
for valeur in args[idx + 1 :]:
    traduit = valeur
    for conteneur, hote in correspondance:
        if valeur == conteneur:
            traduit = hote
            break
        if valeur.startswith(conteneur.rstrip("/") + "/"):
            traduit = os.path.join(hote, valeur[len(conteneur.rstrip("/")) + 1 :])
            break
    argv.append(traduit)
resultat = subprocess.run(
    [sys.executable, "-c", script, *argv],
    capture_output=True,
    text=True,
)
sys.stdout.write(resultat.stdout)
sys.stderr.write(resultat.stderr)
sys.exit(resultat.returncode)
'''

    FAUX_FIND = '''#!/bin/sh
if [ -n "${FAUX_NON_LISIBLE:-}" ] && [ "$1" = "${FAUX_FIND_CIBLE:-}" ]; then
  case " $* " in
    *" -readable "*)
      printf '%s\\n' "$FAUX_NON_LISIBLE"
      exit 0 ;;
  esac
fi
exec __REAL_FIND__ "$@"
'''

    @classmethod
    def setUpClass(cls):
        if not shutil.which("bash"):
            raise unittest.SkipTest("bash absent")
        script = (ROOT / "fabsuite_beta.sh").read_text(encoding="utf-8")
        debut = script.index("_SCRIPT_COPIE_BETA_CONTENEUR='")
        marque = "_SCRIPT_COPIE_BETA_CONTENEUR='"
        fin = script.index("'\n", debut + len(marque))
        cls.script_conteneur = script[debut + len(marque) : fin]
        cls.bloc_script = script[debut : fin + 2]
        cls.fonctions = "\n".join(
            _corps_fonction(script, nom) for nom in cls.FONCTIONS
        )

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.docker_log = self.root / "docker.log"
        docker = self.bin / "docker"
        docker.write_text(self.FAUX_DOCKER, encoding="utf-8")
        docker.chmod(0o755)
        find = self.bin / "find"
        find.write_text(
            self.FAUX_FIND.replace(
                "__REAL_FIND__", shutil.which("find") or "/usr/bin/find"
            ),
            encoding="utf-8",
        )
        find.chmod(0o755)
        self.src = self.root / "stable" / "data"
        self.dst = self.root / "beta" / "data"
        self.src.mkdir(parents=True)

    def tearDown(self):
        self._tmp.cleanup()

    def _base(self, chemin, lignes=("a", "b")):
        conn = sqlite3.connect(chemin)
        try:
            conn.execute("CREATE TABLE fiches (id INTEGER PRIMARY KEY, nom TEXT)")
            conn.executemany(
                "INSERT INTO fiches (nom) VALUES (?)", [(n,) for n in lignes]
            )
            conn.commit()
        finally:
            conn.close()

    def _lancer(self, appel='copier_dossier "$SRC" "$DST"', **extra):
        script = self.root / "copie.sh"
        script.write_text(
            "#!/bin/bash\n"
            "set -u\n"
            'log() { echo "[beta] $*"; }\n'
            'echec() { echo "[beta] ECHEC: $*"; return 1; }\n'
            + self.bloc_script
            + "\n"
            + self.fonctions
            + "\n"
            + appel
            + "\n",
            encoding="utf-8",
        )
        environ = dict(os.environ)
        environ["PATH"] = f"{self.bin}{os.pathsep}{environ.get('PATH', '')}"
        environ["SRC"] = str(self.src)
        environ["DST"] = str(self.dst)
        environ["DOCKER_LOG"] = str(self.docker_log)
        environ.pop("FAUX_NON_LISIBLE", None)
        environ.pop("FAUX_FIND_CIBLE", None)
        environ.pop("FAUX_DOCKER_ECHEC", None)
        environ.pop("FABSUITE_ADMIN_IMAGE", None)
        environ.pop("DOCKER_HOST", None)
        environ.pop("FABSUITE_DOCKER_HOST", None)
        environ.update(extra)
        return subprocess.run(
            ["bash", str(script)],
            capture_output=True,
            text=True,
            env=environ,
            timeout=120,
        )

    def _journal_docker(self):
        if not self.docker_log.exists():
            return ""
        return self.docker_log.read_text(encoding="utf-8")

    def test_chemin_direct_conserve_quand_les_fichiers_sont_lisibles(self):
        (self.src / "notes.txt").write_text("bonjour\n", encoding="utf-8")
        self._base(self.src / "fabhome.db")
        (self.src / "uploads").mkdir()
        (self.src / "uploads" / "photo.png").write_bytes(b"image")
        resultat = self._lancer()
        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
        self.assertIn("donnees: copiees", resultat.stdout)
        self.assertEqual(self._journal_docker(), "")
        self.assertEqual(
            (self.dst / "notes.txt").read_text(encoding="utf-8"), "bonjour\n"
        )
        self.assertEqual(
            (self.dst / "uploads" / "photo.png").read_bytes(), b"image"
        )
        conn = sqlite3.connect(self.dst / "fabhome.db")
        try:
            lignes = [r[0] for r in conn.execute("SELECT nom FROM fiches")]
        finally:
            conn.close()
        self.assertEqual(sorted(lignes), ["a", "b"])

    def test_fichier_0600_d_un_autre_uid_copie_par_docker(self):
        # Simule un fichier 0600 appartenant a un autre uid : find le declare
        # illisible pour l'operateur, le faux conteneur (root) peut le lire.
        db = self.src / "fabhome.db"
        self._base(db)
        (self.src / "secret.txt").write_text("donnees\n", encoding="utf-8")
        if os.name == "posix":
            os.chmod(db, 0o600)
            os.chmod(self.src / "secret.txt", 0o600)
        resultat = self._lancer(
            FAUX_NON_LISIBLE=str(db), FAUX_FIND_CIBLE=str(self.src)
        )
        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
        self.assertIn("donnees: copiees", resultat.stdout)
        journal = self._journal_docker()
        self.assertTrue(
            any(ligne.startswith("run ") for ligne in journal.splitlines()),
            journal,
        )
        self.assertIn("--user 0:0", journal)
        self.assertIn(f"{self.src}:/beta/src:ro", journal)
        self.assertIn(f"{self.dst}:/beta/dst", journal)
        self.assertEqual(
            (self.dst / "secret.txt").read_text(encoding="utf-8"), "donnees\n"
        )
        # La source garde ses droits.
        if os.name == "posix":
            self.assertEqual(db.stat().st_mode & 0o777, 0o600)
        conn = sqlite3.connect(self.dst / "fabhome.db")
        try:
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM fiches").fetchone()[0], 2
            )
        finally:
            conn.close()

    def test_echec_copie_conteneur_remonte_en_erreur(self):
        db = self.src / "fabhome.db"
        self._base(db)
        resultat = self._lancer(
            FAUX_NON_LISIBLE=str(db),
            FAUX_FIND_CIBLE=str(self.src),
            FAUX_DOCKER_ECHEC="1",
        )
        self.assertNotEqual(resultat.returncode, 0)
        self.assertIn("ECHEC", resultat.stdout)
        self.assertIn("simulation echec copie", resultat.stdout)
        self.assertNotIn("donnees: copiees", resultat.stdout)
        self.assertEqual(list(self.dst.iterdir()), [])

    def test_echec_copie_directe_remonte_en_erreur(self):
        (self.src / "notes.txt").write_text("bonjour\n", encoding="utf-8")
        cp = self.bin / "cp"
        cp.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        cp.chmod(0o755)
        resultat = self._lancer()
        self.assertNotEqual(resultat.returncode, 0)
        self.assertIn("ECHEC", resultat.stdout)
        self.assertIn("copie impossible", resultat.stdout)
        self.assertNotIn("donnees: copiees", resultat.stdout)
        self.assertEqual(list(self.dst.iterdir()), [])

    def test_verification_refuse_fichier_manquant_taille_differente_et_base_corrompue(self):
        (self.src / "notes.txt").write_text("bonjour\n", encoding="utf-8")
        db = self.src / "fabhome.db"
        self._base(db)
        appel = 'verifier_copie_dossier "$SRC" "$DST"'

        self.dst.mkdir(parents=True)
        self._base(self.dst / "fabhome.db")
        manquant = self._lancer(appel)
        self.assertNotEqual(manquant.returncode, 0)
        self.assertIn("fichier manquant", manquant.stdout)

        (self.dst / "notes.txt").write_text("court\n", encoding="utf-8")
        taille = self._lancer(appel)
        self.assertNotEqual(taille.returncode, 0)
        self.assertIn("taille differente", taille.stdout)

        (self.dst / "notes.txt").write_text("bonjour\n", encoding="utf-8")
        (self.dst / "fabhome.db").write_bytes(b"pas une base sqlite")
        corrompue = self._lancer(appel)
        self.assertNotEqual(corrompue.returncode, 0)
        self.assertIn("integrity_check", corrompue.stdout)

    def test_script_verifie_avant_d_annoncer_copiees(self):
        self.assertIn("PRAGMA integrity_check", self.script_conteneur)
        self.assertIn("/beta/src:ro", self.fonctions)
        corps = _corps_fonction(
            (ROOT / "fabsuite_beta.sh").read_text(encoding="utf-8"),
            "copier_dossier",
        )
        self.assertLess(
            corps.index("verifier_copie_dossier"),
            corps.index("donnees: copiees"),
        )
        self.assertIn("copie_directe_possible", corps)


class CorrigerUrlsFabHomeTest(unittest.TestCase):
    """L'ajustement des URL FabHome tourne dans le conteneur beta.

    Sur servlefchr, la base appartient au compte app du conteneur (0600,
    autre uid) : SQLite depuis l'hote echoue, et l'ancien script continuait
    avec un simple log. Le SQL passe maintenant par `docker exec --user app`
    dans fabhome-beta, et un echec bloque l'installation.
    """

    FONCTIONS = (
        "env_value",
        "container_beta",
        "port_beta",
        "corriger_urls_fabhome",
    )

    FAUX_DOCKER = '''#!/usr/bin/env python3
import os
import subprocess
import sys

args = sys.argv[1:]
journal = os.environ.get("DOCKER_LOG")
if journal:
    with open(journal, "a", encoding="utf-8") as handle:
        handle.write(" ".join(args) + "\\n")
if not args or args[0] != "exec":
    sys.stderr.write("commande docker inattendue\\n")
    sys.exit(2)
if os.environ.get("FAUX_DOCKER_ECHEC"):
    sys.stderr.write("Error response from daemon: container is not running\\n")
    sys.exit(1)
script = sys.stdin.read()
try:
    idx = args.index("python")
except ValueError:
    sys.stderr.write("python absent de la commande exec\\n")
    sys.exit(2)
argv = []
for valeur in args[idx + 1 :]:
    if valeur == "/app/data/fabhome.db":
        valeur = os.environ["DB_CONTENEUR"]
    argv.append(valeur)
if not argv or argv[0] != "-":
    sys.stderr.write("script python attendu sur l'entree standard\\n")
    sys.exit(2)
resultat = subprocess.run(
    [sys.executable, "-c", script, *argv[1:]],
    capture_output=True,
    text=True,
)
sys.stdout.write(resultat.stdout)
sys.stderr.write(resultat.stderr)
sys.exit(resultat.returncode)
'''

    @classmethod
    def setUpClass(cls):
        if not shutil.which("bash"):
            raise unittest.SkipTest("bash absent")
        script = (ROOT / "fabsuite_beta.sh").read_text(encoding="utf-8")
        cls.script = script
        cls.fonctions = "\n".join(
            _corps_fonction(script, nom) for nom in cls.FONCTIONS
        )

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        docker = self.bin / "docker"
        docker.write_text(self.FAUX_DOCKER, encoding="utf-8")
        docker.chmod(0o755)
        self.docker_log = self.root / "docker.log"
        self.beta_dir = self.root / "fablab-suite-beta"
        self.db_hote = self.beta_dir / "FabHome" / "data" / "fabhome.db"
        self.db_hote.parent.mkdir(parents=True)
        self.db_conteneur = self.root / "fabhome-conteneur.db"

    def tearDown(self):
        self._tmp.cleanup()

    def _base(self, chemin):
        conn = sqlite3.connect(chemin)
        try:
            conn.execute("CREATE TABLE suite_apps (id INTEGER PRIMARY KEY, url TEXT)")
            conn.executemany(
                "INSERT INTO suite_apps (id, url) VALUES (?, ?)",
                [
                    (1, "http://192.168.1.65:5555"),
                    (2, "http://192.168.1.65:5000"),
                    (3, "http://192.168.1.65:5580"),
                    (4, "http://192.168.1.65:5590"),
                ],
            )
            conn.commit()
        finally:
            conn.close()

    def _urls(self, chemin):
        conn = sqlite3.connect(chemin)
        try:
            return dict(conn.execute("SELECT id, url FROM suite_apps").fetchall())
        finally:
            conn.close()

    def _lancer(self, **extra):
        script = self.root / "urls.sh"
        script.write_text(
            "#!/bin/bash\n"
            "set -u\n"
            "APPS=(FabHome Fabtrack PretGo FabBoard FabInventory)\n"
            f"STABLE_ENV={shlex.quote(str(self.root / 'absent.env'))}\n"
            f"BETA_DIR={shlex.quote(str(self.beta_dir))}\n"
            'log() { echo "[beta] $*"; }\n'
            'echec() { echo "[beta] ECHEC: $*"; return 1; }\n'
            + self.fonctions
            + "\ncorriger_urls_fabhome\n",
            encoding="utf-8",
        )
        environ = dict(os.environ)
        environ["PATH"] = f"{self.bin}{os.pathsep}{environ.get('PATH', '')}"
        environ["DOCKER_LOG"] = str(self.docker_log)
        environ["DB_CONTENEUR"] = str(self.db_conteneur)
        environ.pop("FAUX_DOCKER_ECHEC", None)
        environ.update(extra)
        return subprocess.run(
            ["bash", str(script)],
            capture_output=True,
            text=True,
            env=environ,
            timeout=30,
        )

    def test_chemin_nominal_ajuste_dans_le_conteneur_avec_le_compte_app(self):
        self._base(self.db_conteneur)
        resultat = self._lancer()
        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
        self.assertIn("4 application(s) FabHome pointent vers la beta", resultat.stdout)
        journal = self.docker_log.read_text(encoding="utf-8")
        self.assertIn("exec -i --user app fabhome-beta python -", journal)
        self.assertIn("/app/data/fabhome.db", journal)
        self.assertIn(
            "3001:3101 5555:5655 5000:5100 5580:5680 5590:5690", journal
        )
        self.assertEqual(
            self._urls(self.db_conteneur),
            {
                1: "http://192.168.1.65:5655",
                2: "http://192.168.1.65:5100",
                3: "http://192.168.1.65:5680",
                4: "http://192.168.1.65:5690",
            },
        )
        # La base cote hote n'est jamais ouverte ni modifiee par le script.
        self.assertFalse(self.db_hote.exists())

    def test_echec_dans_le_conteneur_bloque_avec_un_message_explicite(self):
        self._base(self.db_conteneur)
        avant = self._urls(self.db_conteneur)
        resultat = self._lancer(FAUX_DOCKER_ECHEC="1")
        self.assertNotEqual(resultat.returncode, 0)
        self.assertIn("ECHEC: urls: ajustement FabHome impossible", resultat.stdout)
        self.assertIn("container is not running", resultat.stdout)
        self.assertIn("elles doivent pointer vers", resultat.stdout)
        self.assertIn("Fabtrack:5655", resultat.stdout)
        self.assertIn("FabInventory:5690", resultat.stdout)
        self.assertEqual(self._urls(self.db_conteneur), avant)

    def test_install_bloque_si_l_ajustement_echoue(self):
        install = self.script.split("cmd_install()", 1)[1].split("cmd_start()", 1)[0]
        self.assertIn("attendre_ports || return 4", install)
        self.assertIn("corriger_urls_fabhome || return 5", install)
        self.assertLess(
            install.index("attendre_ports || return 4"),
            install.index("corriger_urls_fabhome || return 5"),
        )
        self.assertNotIn('|| log "urls: ajustement', self.script)
