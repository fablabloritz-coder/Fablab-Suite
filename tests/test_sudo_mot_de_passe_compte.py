"""Essai du mot de passe du compte comme mot de passe administrateur (sudo).

Le lanceur essaie d'abord le champ « Sudo » s'il est renseigne, sinon le mot
de passe du compte utilise pour ouvrir la session (en memoire seulement), une
seule fois par action. Ces tests verifient l'ordre, l'absence d'ecriture dans
les fichiers, le message clair en cas d'echec (sans fuite du mot de passe) et
le vrai script `fabsuite-ubuntu.sh` avec un sudo simule.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

if "eel" not in sys.modules:
    eel_stub = types.ModuleType("eel")
    eel_stub.expose = lambda fonction: fonction
    sys.modules["eel"] = eel_stub
if "paramiko" not in sys.modules:
    sys.modules["paramiko"] = types.ModuleType("paramiko")

import fabsuite_ssh_gui as gui  # noqa: E402
from support_env import BASH, exiger_shell_posix  # noqa: E402

COMPTE = "Compte-Secret_1"
SUDO = "Sudo-Secret_2"


class SudoMotDePasseCompteTest(unittest.TestCase):
    def setUp(self):
        self.backend = gui.FabSuiteBackend()
        self.backend.state.update(
            {
                "remote_dir": "/home/steven/fabsuite-installer",
                "repo_url": gui.DEFAULT_MONOREPO_URL,
                "sudo_password": "",
                "password": "",
                "auth": "password",
            }
        )
        self.backend._session_account_password = ""
        self.backend._registration_host_for_server = lambda: ""

    def test_mot_de_passe_du_compte_essaye_quand_sudo_absent(self):
        self.backend.state["password"] = COMPTE

        self.assertEqual(self.backend._mot_de_passe_sudo(), (COMPTE, "compte"))
        commande = self.backend._helper_command("install-maintenance-timer")
        self.assertIn(f"SUDO_PASSWORD={shlex.quote(COMPTE)}", commande)
        self.assertIn("FABSUITE_SUDO_SOURCE=compte", commande)
        prefixe = self.backend._core_env_prefix()
        self.assertIn(f"SUDO_PASSWORD={shlex.quote(COMPTE)}", prefixe)
        self.assertIn("FABSUITE_SUDO_SOURCE=compte", prefixe)

    def test_mot_de_passe_sudo_memorise_prioritaire_sans_essai_compte(self):
        self.backend.state["sudo_password"] = SUDO
        self.backend.state["password"] = COMPTE

        self.assertEqual(self.backend._mot_de_passe_sudo(), (SUDO, "sudo"))
        commande = self.backend._helper_command("install-maintenance-timer")
        self.assertIn(f"SUDO_PASSWORD={shlex.quote(SUDO)}", commande)
        self.assertNotIn(COMPTE, commande)
        self.assertNotIn("FABSUITE_SUDO_SOURCE=compte", commande)

    def test_aucun_mot_de_passe_ne_met_pas_de_sudo_dans_la_commande(self):
        self.assertEqual(self.backend._mot_de_passe_sudo(), ("", ""))
        commande = self.backend._helper_command("backup")
        self.assertNotIn("SUDO_PASSWORD=", commande)
        self.assertNotIn("FABSUITE_SUDO_SOURCE", commande)

    def test_memoire_de_session_utilisee_apres_bascule_cle(self):
        self.backend.state["auth"] = "key"
        self.backend.state["password"] = ""
        self.backend._session_account_password = COMPTE

        self.assertEqual(self.backend._mot_de_passe_sudo(), (COMPTE, "compte"))
        commande = self.backend._helper_command("install-maintenance-timer")
        self.assertIn(f"SUDO_PASSWORD={shlex.quote(COMPTE)}", commande)
        self.assertIn("FABSUITE_SUDO_SOURCE=compte", commande)

    def test_phrase_de_cle_chiffree_n_est_jamais_essayee_pour_sudo(self):
        self.backend.state["auth"] = "key"
        self.backend.state["password"] = "phrase-de-cle-privee"
        self.backend._session_account_password = ""

        self.assertEqual(self.backend._mot_de_passe_sudo(), ("", ""))
        commande = self.backend._helper_command("install-maintenance-timer")
        self.assertNotIn("SUDO_PASSWORD=", commande)
        self.assertNotIn("phrase-de-cle-privee", commande)
        self.assertEqual(self.backend.state["sudo_password"], "")

    def test_aucune_ecriture_dans_le_fichier_de_configuration(self):
        with tempfile.TemporaryDirectory() as tmp:
            chemin = Path(tmp) / "config.json"
            backend = gui.FabSuiteBackend()
            backend.state.update(
                {
                    "host": "192.168.1.50",
                    "user": "steven",
                    "target": "steven@192.168.1.50",
                    "password": COMPTE,
                    "sudo_password": "",
                    "remote_dir": "/home/steven/fabsuite-installer",
                    "repo_url": gui.DEFAULT_MONOREPO_URL,
                }
            )
            with mock.patch.object(gui, "CONFIG_PATH", chemin):
                backend._save_config()
                avant = chemin.read_text(encoding="utf-8")
                backend._mot_de_passe_sudo()
                backend._helper_command("install-maintenance-timer")
                apres = chemin.read_text(encoding="utf-8")

        self.assertEqual(avant, apres)
        donnees = json.loads(avant)
        self.assertNotIn(COMPTE, avant)
        self.assertNotIn("password", donnees)
        self.assertNotIn("sudo_password", donnees)
        # L'essai ne recopie jamais le mot de passe du compte dans le champ Sudo.
        self.assertEqual(backend.state["sudo_password"], "")

    def test_echec_sudo_du_compte_donne_un_message_clair_sans_fuite(self):
        commande = (
            f"SUDO_PASSWORD={shlex.quote(COMPTE)} "
            "FABSUITE_SUDO_SOURCE=compte ./fabsuite-ubuntu.sh "
            "install-maintenance-timer"
        )
        sortie = (
            "Le mot de passe du compte n'a pas permis l'administration du "
            "serveur.\n" + gui.PHRASE_SUDO_CHAMP_AVANCE + "\n"
        )

        with self.assertRaises(gui.SudoMotDePasseRefuse) as contexte:
            self.backend._verifier_refus_sudo(commande, 1, sortie)

        message = str(contexte.exception)
        self.assertIn("mot de passe du compte", message)
        self.assertIn("champ « Sudo »", message)
        self.assertIn("section Avancé", message)
        self.assertNotIn(COMPTE, message)

    def test_echec_sudo_sans_essai_de_compte_garde_le_message_habituel(self):
        commande = "NON_INTERACTIVE=1 ./fabsuite-ubuntu.sh install-maintenance-timer"

        with self.assertRaises(gui.SudoMotDePasseRefuse) as contexte:
            self.backend._verifier_refus_sudo(
                commande, 1, "Mot de passe administrateur requis.\n"
                + gui.PHRASE_SUDO_CHAMP_AVANCE
            )

        self.assertIn("Mot de passe administrateur requis", str(contexte.exception))
        self.assertIn("champ « Sudo »", str(contexte.exception))

    def test_succes_sudo_ne_leve_pas_et_ne_contient_pas_de_secret(self):
        commande = "FABSUITE_SUDO_SOURCE=compte ./fabsuite-ubuntu.sh backup"
        self.backend._verifier_refus_sudo(
            commande, 0, gui.MESSAGE_SUDO_COMPTE_REUSSI
        )

    def test_le_journal_masque_les_mots_de_passe_du_compte_et_sudo(self):
        self.backend.state["password"] = COMPTE
        self.backend.state["sudo_password"] = SUDO
        self.backend._session_account_password = COMPTE
        lignes = []
        faux_eel = types.SimpleNamespace(
            log_append=lambda ligne, tag: (lambda: lignes.append(ligne))
        )

        with mock.patch.object(gui, "eel", faux_eel):
            self.backend._log(f"essai {COMPTE} et {SUDO}")

        texte = "\n".join(lignes)
        self.assertNotIn(COMPTE, texte)
        self.assertNotIn(SUDO, texte)
        self.assertIn("***", texte)

    def test_les_actions_de_dossiers_utilisent_le_mot_de_passe_du_compte(self):
        self.backend.remote_home = "/home/steven"
        self.backend.state["password"] = COMPTE
        self.backend._require_connection = lambda: None
        self.backend._scan_dirs_worker = lambda: None
        commandes = []
        self.backend._exec_remote_logged = (
            lambda commande, allow_failure=False: commandes.append(commande)
        )

        self.backend._fix_permissions_dir_worker("/home/steven/suite-x")
        self.backend._archive_dir_worker("/home/steven/suite-x")
        self.backend._delete_dir_worker("/home/steven/suite-x")

        self.assertEqual(len(commandes), 3)
        for commande in commandes:
            self.assertIn(f"sudo_pass={shlex.quote(COMPTE)}", commande)
            self.assertIn("sudo_compte=1", commande)
            self.assertIn("sudo_fourni=1", commande)

        commandes.clear()
        self.backend.state["sudo_password"] = SUDO
        self.backend._fix_permissions_dir_worker("/home/steven/suite-x")
        self.assertIn(f"sudo_pass={shlex.quote(SUDO)}", commandes[0])
        self.assertIn("sudo_compte=0", commandes[0])
        self.assertNotIn(COMPTE, commandes[0])

    def test_reparation_redemarrage_docker_essaie_le_mot_de_passe_du_compte(self):
        self.backend.state["password"] = COMPTE
        appels = []

        def capture(script, timeout_sec=90, stdin_data=None, log_output=True):
            appels.append((script, stdin_data))
            return 0, ""

        self.backend._exec_remote_capture = capture
        ok, message = self.backend._repair_start_docker({})

        self.assertTrue(ok)
        self.assertEqual(appels[0][1], COMPTE + "\n")
        self.assertIn("sudo_fourni=1", appels[0][0])
        self.assertIn("sudo_compte=1", appels[0][0])
        self.assertIn(gui.MESSAGE_SUDO_COMPTE_REUSSI, message)

    def test_echec_sudo_pendant_reparation_est_clair(self):
        def refuser(*args, **kwargs):
            raise gui.SudoMotDePasseRefuse(gui.MESSAGE_SUDO_REFUSE_COMPTE)

        self.backend._exec_remote_capture = refuser
        ok, message = self.backend._repair_resync_time({})

        self.assertFalse(ok)
        self.assertIn("champ « Sudo »", message)
        self.assertIn("section Avancé", message)
        self.assertNotIn(COMPTE, message)

    def test_https_local_garde_le_message_clair_si_le_timer_echoue(self):
        sortie = (
            "[https-local] configured=1\n"
            "[https-local] enabled=1\n"
            "[https-local] timer=0\n"
            + gui.MESSAGE_SUDO_REFUSE_COMPTE
            + "\n"
        )
        self.backend._registration_host_for_server = lambda: "192.168.1.50"
        self.backend._run_helper_action_capture = (
            lambda action, extra_args=None, timeout_sec=None: (0, sortie)
        )

        message, action = self.backend._simple_enable_https_local()

        self.assertIn("mot de passe du compte", message)
        self.assertIn("certificat reste valable un an", message)
        self.assertEqual(action, gui.PHRASE_SUDO_CHAMP_AVANCE)

    def test_https_local_dit_quand_le_mot_de_passe_du_compte_a_servi(self):
        sortie = (
            "[https-local] configured=1\n"
            "[https-local] enabled=1\n"
            "[https-local] timer=1\n"
            + gui.MESSAGE_SUDO_COMPTE_REUSSI
            + "\n"
        )
        self.backend._registration_host_for_server = lambda: "192.168.1.50"
        self.backend._run_helper_action_capture = (
            lambda action, extra_args=None, timeout_sec=None: (0, sortie)
        )

        message, action = self.backend._simple_enable_https_local()

        self.assertIn(gui.MESSAGE_SUDO_COMPTE_REUSSI, message)
        self.assertEqual(action, "")


class HelperSudoCompteReelTest(unittest.TestCase):
    """Le vrai script bash : un seul essai en cas d'echec, message de succes."""

    SUDO_STUB = (
        "#!/bin/sh\n"
        "printf '%s\\n' \"$*\" >> \"$FAKE_SUDO_LOG\"\n"
        "if [ \"${FAKE_SUDO_FAIL:-0}\" = \"1\" ]; then exit 1; fi\n"
        "while [ $# -gt 0 ]; do\n"
        "  case \"$1\" in\n"
        "    -S|-n|-k) shift ;;\n"
        "    -p) shift 2 ;;\n"
        "    -v) exit 0 ;;\n"
        "    *) break ;;\n"
        "  esac\n"
        "done\n"
        "exec \"$@\"\n"
    )

    def setUp(self):
        exiger_shell_posix()
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            raise unittest.SkipTest("root ignore sudo : test non pertinent")
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.script_dir = self.base / "repo"
        self.script_dir.mkdir()
        for nom in (
            "fabsuite-ubuntu.sh",
            "fabsuite-ubuntu.env.example",
            "suite_entretien.py",
        ):
            shutil.copy2(ROOT / nom, self.script_dir / nom)
        self.home = self.base / "home"
        self.home.mkdir()
        self.backups = self.home / "backup-fabsuite"
        self.unites = self.base / "systemd"
        self.unites.mkdir()
        self.bin = self.base / "bin"
        self.bin.mkdir()
        (self.bin / "sudo").write_text(self.SUDO_STUB, encoding="utf-8")
        (self.bin / "sudo").chmod(0o755)
        (self.bin / "systemctl").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        (self.bin / "systemctl").chmod(0o755)
        (self.bin / "docker").write_text(
            "#!/bin/sh\necho 'Total reclaimed space: 0B'\nexit 0\n",
            encoding="utf-8",
        )
        (self.bin / "docker").chmod(0o755)
        self.journal_sudo = self.base / "sudo.log"

    def _lancer(self, *args, **extra_env):
        env = os.environ.copy()
        env["HOME"] = str(self.home)
        env["FABSUITE_BACKUP_DIR"] = str(self.backups)
        env["FABSUITE_SYSTEMD_UNIT_DIR"] = str(self.unites)
        env["PATH"] = str(self.bin) + os.pathsep + env.get("PATH", "")
        env["NON_INTERACTIVE"] = "1"
        env["FAKE_SUDO_LOG"] = str(self.journal_sudo)
        env.update(extra_env)
        return subprocess.run(
            [BASH, str(self.script_dir / "fabsuite-ubuntu.sh"), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
            env=env,
        )

    def _sortie(self, resultat):
        return (resultat.stdout or "") + (resultat.stderr or "")

    def test_mauvais_mot_de_passe_du_compte_un_seul_essai_et_message_clair(self):
        resultat = self._lancer(
            "install-maintenance-timer",
            SUDO_PASSWORD="Mauvais-Secret_9",
            FABSUITE_SUDO_SOURCE="compte",
            FAKE_SUDO_FAIL="1",
        )
        sortie = self._sortie(resultat)

        self.assertNotEqual(resultat.returncode, 0, sortie)
        self.assertIn(
            "Le mot de passe du compte n'a pas permis l'administration du serveur.",
            sortie,
        )
        self.assertIn("champ « Sudo » de la section Avancé", sortie)
        self.assertNotIn("Mauvais-Secret_9", sortie)
        self.assertFalse(
            (self.unites / "fabsuite-maintenance.timer").exists(),
            "le timer ne doit pas etre installe apres un refus sudo",
        )
        # Un seul appel a sudo, sans cache : pas de nouvel essai en boucle et
        # le mot de passe est reellement verifie.
        lignes = self.journal_sudo.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lignes), 1, lignes)
        self.assertIn("-k", lignes[0])

    def test_bon_mot_de_passe_du_compte_reussit_et_le_dit(self):
        resultat = self._lancer(
            "install-maintenance-timer",
            SUDO_PASSWORD=COMPTE,
            FABSUITE_SUDO_SOURCE="compte",
        )
        sortie = self._sortie(resultat)

        self.assertEqual(resultat.returncode, 0, sortie)
        self.assertIn(gui.MESSAGE_SUDO_COMPTE_REUSSI, sortie)
        self.assertEqual(sortie.count(gui.MESSAGE_SUDO_COMPTE_REUSSI), 1, sortie)
        self.assertNotIn(COMPTE, sortie)
        self.assertTrue(
            (self.unites / "fabsuite-maintenance.timer").is_file(), sortie
        )

    def test_mot_de_passe_sudo_memorise_refuse_garde_le_message_habituel(self):
        resultat = self._lancer(
            "install-maintenance-timer",
            SUDO_PASSWORD="Mauvais-Sudo_8",
            FAKE_SUDO_FAIL="1",
        )
        sortie = self._sortie(resultat)

        self.assertNotEqual(resultat.returncode, 0, sortie)
        self.assertIn("Le mot de passe administrateur a été refusé.", sortie)
        self.assertNotIn("mot de passe du compte n'a pas permis", sortie)
        self.assertIn("champ « Sudo » de la section Avancé", sortie)
        self.assertNotIn("Mauvais-Sudo_8", sortie)


if __name__ == "__main__":
    unittest.main()
