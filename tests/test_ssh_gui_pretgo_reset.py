"""Tests du bouton GUI de réinitialisation du compte admin PretGo.

Les tests couvrent la confirmation explicite, le passage du secret par stdin,
l'absence de mot de passe dans les journaux et l'affichage unique du mot de
passe temporaire. Aucun serveur ni connexion SSH réelle n'est utilisé.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Le module GUI importe Eel et paramiko au chargement. Les stubs suffisent :
# ces tests n'ouvrent aucune session et n'affichent aucune fenêtre.
if "eel" not in sys.modules:
    eel_stub = types.ModuleType("eel")
    eel_stub.expose = lambda fonction: fonction
    sys.modules["eel"] = eel_stub
if "paramiko" not in sys.modules:
    sys.modules["paramiko"] = types.ModuleType("paramiko")

import fabsuite_ssh_gui  # noqa: E402

SORTIE_GENEREE = (
    "[reset-password] Compte admin PretGo\n"
    "[reset-password] Données : /opt/fabsuite/PretGo/docker-data/data\n"
    "[OK] pretgo : version 3, sauvegarde "
    "/opt/fabsuite/PretGo/docker-data/data/admin_auth.json.bak-20261206-120000\n"
    "Mot de passe généré (affiché une seule fois) : temp-Secret_123\n"
)
SORTIE_SAISIE = (
    "[reset-password] Compte admin PretGo\n"
    "[OK] pretgo : version 4, sauvegarde "
    "/opt/fabsuite/PretGo/docker-data/data/admin_auth.json.bak-20261206-130000\n"
)
SORTIE_SANS_COMPTE = (
    "ERREUR: compte administrateur introuvable : "
    "/opt/fabsuite/PretGo/docker-data/data/admin_auth.json\n"
    "Restaurez une sauvegarde avant de réinitialiser le mot de passe.\n"
)


class _FakeChannel:
    def __init__(self, sortie):
        self.sortie = sortie.encode("utf-8")
        self.position = 0
        self.envoye = b""
        self.ferme_ecriture = False
        self.commande = ""
        self.ferme = False

    def settimeout(self, _timeout):
        pass

    def exec_command(self, commande):
        self.commande = commande

    def sendall(self, donnees):
        self.envoye += donnees

    def shutdown_write(self):
        self.ferme_ecriture = True

    def recv_ready(self):
        return self.position < len(self.sortie)

    def recv(self, taille):
        morceau = self.sortie[self.position:self.position + taille]
        self.position += len(morceau)
        return morceau

    def recv_stderr_ready(self):
        return False

    def recv_stderr(self, _taille):
        return b""

    def exit_status_ready(self):
        return True

    def recv_exit_status(self):
        return 0

    def close(self):
        self.ferme = True


class _FakeTransport:
    def __init__(self, canal):
        self.canal = canal

    def open_session(self):
        return self.canal

    def is_active(self):
        return True


class _FakeClient:
    def __init__(self, transport):
        self.transport = transport

    def get_transport(self):
        return self.transport


class PretgoGuiResetTest(unittest.TestCase):
    def setUp(self):
        self.backend = fabsuite_ssh_gui.FabSuiteBackend()
        self.backend.state["run_mode"] = "ssh"
        self.backend.state["remote_dir"] = "/opt/fabsuite"
        self.backend.state["repo_url"] = fabsuite_ssh_gui.DEFAULT_MONOREPO_URL
        self.backend._is_local_mode = lambda: False
        self.backend._require_connection = lambda: None
        self.backend._ensure_remote_helper_ready = lambda: "/opt/fabsuite"
        self.alertes = []
        self.logs = []
        self.resultats = []
        self.backend._show_alert = (
            lambda titre, message: self.alertes.append((titre, message))
        )
        self.backend._log = self.logs.append
        self.backend._show_pretgo_reset_result = self.resultats.append

    def _preparer_action(self):
        appels = []
        self.backend._run_async = (
            lambda label, target: appels.append((label, target))
        )
        return appels

    def _appeler_action(
        self, mode="generated", password="", password_confirm="", confirmation="PretGo"
    ):
        self.backend.action_reset_pretgo_password(
            mode, password, password_confirm, confirmation
        )

    def _executer_worker(self, mode, password, code, sortie):
        appels = []

        def capturer(commande, **kwargs):
            appels.append((commande, kwargs))
            return code, sortie

        self.backend._exec_remote_capture = capturer
        self.backend._reset_pretgo_password_worker(mode, password)
        return appels

    def test_bouton_et_modales_presents_et_proteges(self):
        html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
        bouton = next(
            ligne
            for ligne in html.splitlines()
            if 'id="pretgoResetOpen"' in ligne
        )

        self.assertIn("ssh-btn", bouton)
        self.assertIn("Réinitialiser le mot de passe admin PretGo", bouton)
        self.assertNotIn("data-action=", bouton)
        self.assertIn('id="pretgoResetModal"', html)
        self.assertIn('id="pretgoResetConfirmation"', html)
        self.assertIn('id="pretgoResetModeGenerated"', html)
        self.assertIn('id="pretgoResetModeTyped"', html)
        self.assertIn('id="pretgoResetPassword"', html)
        self.assertIn('type="password"', html)
        self.assertIn('id="pretgoResetResultModal"', html)
        self.assertIn('data-bs-backdrop="static"', html)
        self.assertIn('id="pretgoResetCopy"', html)
        self.assertIn("reset-password --confirm", html)
        self.assertIn("GUI est inaccessible", html)
        self.assertIn("sessions admin existantes", html)

    def test_javascript_expose_le_resultat_et_efface_le_secret(self):
        javascript = (ROOT / "web" / "js" / "app.js").read_text(encoding="utf-8")

        self.assertIn("eel.expose(show_pretgo_reset_result)", javascript)
        self.assertIn('getModal("pretgoResetResultModal").show()', javascript)
        self.assertIn("clearPretgoResetResult", javascript)
        self.assertIn("hide.bs.modal", javascript)
        self.assertIn('form.reset()', javascript)
        self.assertIn('eel.action_reset_pretgo_password(', javascript)
        self.assertIn("navigator.clipboard.writeText", javascript)
        self.assertIn("6 caractères", javascript)
        self.assertIn("Saisissez exactement ", javascript)
        self.assertIn("${PRETGO_LABEL} pour confirmer", javascript)

    def test_refuse_sans_confirmation_explicite(self):
        appels = self._preparer_action()

        self._appeler_action(confirmation="oui")

        self.assertEqual(appels, [])
        self.assertEqual(self.alertes[0][0], "Confirmation refusée")
        self.assertIn("Aucune modification", self.alertes[0][1])
        self.assertIn("PretGo", self.alertes[0][1])

    def test_refuse_en_mode_local_sans_appeler_le_worker(self):
        appels = self._preparer_action()
        self.backend._is_local_mode = lambda: True

        self._appeler_action()

        self.assertEqual(appels, [])
        self.assertEqual(
            self.alertes[0][0], "Réinitialisation du compte admin PretGo"
        )
        self.assertIn("mode SSH", self.alertes[0][1])

    def test_refuse_sans_connexion_ssh(self):
        appels = self._preparer_action()

        def refuser():
            raise fabsuite_ssh_gui.NonConnecte("Non connecte : clique sur Connecter")

        self.backend._require_connection = refuser

        self._appeler_action()

        self.assertEqual(appels, [])
        self.assertEqual(self.alertes[0][0], "Non connecté")
        self.assertIn("Connecter", self.alertes[0][1])

    def test_refuse_un_mot_de_passe_trop_court_ou_different(self):
        appels = self._preparer_action()

        self._appeler_action("typed", "court", "court")
        self._appeler_action("typed", "mot-de-passe-solide", "autre-mot-de-passe")

        self.assertEqual(appels, [])
        self.assertEqual(len(self.alertes), 2)
        self.assertIn("6 caractères", self.alertes[0][1])
        self.assertIn("ne correspondent pas", self.alertes[1][1])

    def test_accepte_la_generation_apres_confirmation(self):
        appels = self._preparer_action()

        self._appeler_action("generated")

        self.assertEqual(len(appels), 1)
        self.assertEqual(appels[0][0], "Réinitialisation admin PretGo")

    def test_accepte_un_mot_de_passe_saisi_apres_confirmation(self):
        appels = self._preparer_action()

        self._appeler_action("typed", "mot-de-passe-solide", "mot-de-passe-solide")

        self.assertEqual(len(appels), 1)
        self.assertEqual(appels[0][0], "Réinitialisation admin PretGo")

    def test_generation_affiche_le_mot_de_passe_une_seule_fois_sans_le_loguer(self):
        appels = self._executer_worker("generated", "", 0, SORTIE_GENEREE)

        self.assertEqual(len(appels), 1)
        commande, kwargs = appels[0]
        self.assertIn("reset-password --confirm --generate", commande)
        self.assertNotIn("temp-Secret_123", commande)
        self.assertIsNone(kwargs["stdin_data"])
        self.assertFalse(kwargs["log_output"])

        self.assertEqual(len(self.resultats), 1)
        resultat = self.resultats[0]
        self.assertTrue(resultat["ok"])
        self.assertEqual(resultat["password"], "temp-Secret_123")
        self.assertEqual(resultat["version"], "3")
        self.assertIn("admin_auth.json.bak-20261206-120000", resultat["sauvegarde"])
        self.assertEqual(resultat["detail"], "")

        self.assertNotIn("temp-Secret_123", "\n".join(self.logs))
        self.assertNotIn("Mot de passe généré", "\n".join(self.logs))
        self.assertNotIn("temp-Secret_123", repr(self.backend.state))

    def test_mot_de_passe_saisi_part_sur_stdin_et_jamais_dans_la_commande(self):
        secret = "mot-de-passe-solide"
        appels = self._executer_worker("typed", secret, 0, SORTIE_SAISIE)

        self.assertEqual(len(appels), 1)
        commande, kwargs = appels[0]
        self.assertIn("reset-password --confirm --password-stdin", commande)
        self.assertNotIn(secret, commande)
        self.assertEqual(kwargs["stdin_data"], secret + "\n")
        self.assertFalse(kwargs["log_output"])

        resultat = self.resultats[0]
        self.assertTrue(resultat["ok"])
        self.assertEqual(resultat["password"], "")
        self.assertEqual(resultat["version"], "4")

        self.assertNotIn(secret, "\n".join(self.logs))
        self.assertNotIn(secret, "\n".join(message for _, message in self.alertes))

    def test_compte_absent_affiche_la_restauration_et_ne_modifie_rien(self):
        appels = self._executer_worker("generated", "", 1, SORTIE_SANS_COMPTE)

        self.assertEqual(len(appels), 1)
        resultat = self.resultats[0]
        self.assertFalse(resultat["ok"])
        self.assertEqual(resultat["password"], "")
        self.assertIn("admin_auth.json", resultat["detail"])
        self.assertIn("Restaurez une sauvegarde", resultat["detail"])
        self.assertEqual(len(self.resultats), 1)
        self.assertNotIn("Mot de passe généré", "\n".join(self.logs))

    def test_echec_sans_sortie_exploitable_est_signale(self):
        self._executer_worker("typed", "mot-de-passe-solide", 2, "sortie inconnue\n")

        resultat = self.resultats[0]
        self.assertFalse(resultat["ok"])
        self.assertIn("code 2", resultat["detail"])
        self.assertEqual(resultat["password"], "")

    def test_generation_sans_mot_de_passe_recu_est_un_echec(self):
        sortie = (
            "[OK] pretgo : version 5, sauvegarde "
            "/opt/fabsuite/PretGo/docker-data/data/admin_auth.json.bak-20261206-140000\n"
        )

        self._executer_worker("generated", "", 0, sortie)

        resultat = self.resultats[0]
        self.assertFalse(resultat["ok"])
        self.assertEqual(resultat["password"], "")
        self.assertIn("aucune valeur", resultat["detail"])

    def test_exec_remote_capture_transmet_stdin_sans_loguer_la_sortie(self):
        secret = "secret-stdin-42"
        canal = _FakeChannel("Mot de passe généré : " + secret + "\n")
        self.backend.client = _FakeClient(_FakeTransport(canal))

        code, sortie = self.backend._exec_remote_capture(
            "reset-password --confirm --password-stdin",
            stdin_data=secret + "\n",
            log_output=False,
        )

        self.assertEqual(code, 0)
        self.assertIn(secret, sortie)
        self.assertEqual(canal.envoye, (secret + "\n").encode("utf-8"))
        self.assertTrue(canal.ferme_ecriture)
        self.assertNotIn(secret, "\n".join(self.logs))
        # log_output=False n'ecrit rien du tout, pas meme le code de sortie.
        self.assertEqual(self.logs, [])


@unittest.skipIf(os.name == "nt", "le helper est teste sur un shell POSIX")
class HelperPasswordStdinTest(unittest.TestCase):
    """Vérifie la variante `--password-stdin` du helper sans vrai compte."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.install = self.root / "install"
        self.data = self.install / "PretGo" / "docker-data" / "data"
        self.data.mkdir(parents=True)
        (self.data / "admin_auth.json").write_text(
            '{"username": "admin"}', encoding="utf-8"
        )
        self.capture = self.root / "captured.txt"
        self.backup = self.data / "admin_auth.json.bak-test"
        (self.install / "suite_admin.py").write_text(
            "import os\n"
            "import sys\n"
            "secret = sys.stdin.readline().rstrip('\\n')\n"
            "with open(os.environ['FAKE_CAPTURE'], 'w', encoding='utf-8') as handle:\n"
            "    handle.write(secret)\n"
            "print('[OK] pretgo : version 9, sauvegarde ' + os.environ['FAKE_BACKUP'])\n",
            encoding="utf-8",
        )
        self.env_file = self.root / "fabsuite.env"
        self.env_file.write_text(
            f"INSTALL_DIR={self.install}\n", encoding="utf-8"
        )

    def _run(self, *args, stdin=""):
        env = os.environ.copy()
        env["FAKE_CAPTURE"] = str(self.capture)
        env["FAKE_BACKUP"] = str(self.backup)
        return subprocess.run(
            [
                shutil.which("bash") or "bash",
                str(ROOT / "fabsuite-ubuntu.sh"),
                *args,
                "--env-file",
                str(self.env_file),
            ],
            cwd=ROOT,
            env=env,
            input=stdin,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
        )

    def test_mot_de_passe_saisi_arrive_sur_stdin_du_cli(self):
        secret = "MotDePasse-Test-42"
        processus = self._run(
            "reset-password",
            "--confirm",
            "--password-stdin",
            stdin=secret + "\n",
        )
        sortie = processus.stdout + processus.stderr

        self.assertEqual(processus.returncode, 0, sortie)
        self.assertEqual(self.capture.read_text(encoding="utf-8"), secret)
        self.assertIn("[OK] pretgo : version 9", sortie)
        self.assertNotIn(secret, sortie)

    def test_generate_et_password_stdin_sont_exclusifs(self):
        processus = self._run(
            "reset-password",
            "--confirm",
            "--generate",
            "--password-stdin",
        )
        sortie = processus.stdout + processus.stderr

        self.assertEqual(processus.returncode, 1, sortie)
        self.assertIn("pas les deux", sortie)
        self.assertFalse(self.capture.exists())


if __name__ == "__main__":
    unittest.main()
