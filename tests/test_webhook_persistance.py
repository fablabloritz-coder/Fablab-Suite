"""Le webhook Discord enregistre survit-il au deuxieme lancement du GUI ?

Deux instances neuves de `FabSuiteBackend` sur une fausse installation : un
faux transport SSH execute le vrai `fabsuite-ubuntu.sh` en local. La premiere
enregistre le webhook, la seconde relit l'etat comme le fait l'ecran au
demarrage (`simple_backup_settings` -> `notify_status`).

Aucune adresse reelle n'apparait ici : l'URL de test est assemblee a
l'execution, et les assertions verifient qu'elle ne finit jamais dans le
journal ni dans une ligne de commande.
"""

from __future__ import annotations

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

from support_env import BASH, exiger_shell_posix  # noqa: E402

URL_TEST = "https://" + "discord.com" + "/api/webhooks/" + "123456789" + "/jeton-factice"
JETON = "jeton-factice"


def setUpModule():
    exiger_shell_posix()


def _backend():
    """Importe le backend GUI sans Eel ni paramiko (comme les autres tests)."""
    stubs = {}
    if "eel" not in sys.modules:
        eel_stub = types.ModuleType("eel")
        eel_stub.expose = lambda fonction: fonction
        stubs["eel"] = eel_stub
    if "paramiko" not in sys.modules:
        stubs["paramiko"] = types.ModuleType("paramiko")
    sys.modules.update(stubs)
    import fabsuite_ssh_gui

    return fabsuite_ssh_gui.FabSuiteBackend


class _Flux:
    """Flux Paramiko minimal : `read()` et le canal pour le code de sortie."""

    def __init__(self, donnees, canal):
        self._donnees = donnees
        self.channel = canal

    def read(self):
        return self._donnees


class _Canal:
    """Canal qui execute la commande recue en local, avec le vrai helper."""

    def __init__(self, env, cwd):
        self._env = env
        self._cwd = cwd
        self._sortie = b""
        self._erreur = b""
        self.code = 0
        self.commandes = []

    def settimeout(self, secondes):
        pass

    def exec_command(self, commande):
        self.commandes.append(commande)
        processus = subprocess.run(
            [BASH, "-c", commande],
            cwd=self._cwd,
            env=self._env,
            capture_output=True,
            timeout=180,
        )
        self._sortie = processus.stdout
        self._erreur = processus.stderr
        self.code = processus.returncode

    def recv_ready(self):
        return bool(self._sortie)

    def recv(self, taille):
        morceau, self._sortie = self._sortie[:taille], self._sortie[taille:]
        return morceau

    def recv_stderr_ready(self):
        return bool(self._erreur)

    def recv_stderr(self, taille):
        morceau, self._erreur = self._erreur[:taille], self._erreur[taille:]
        return morceau

    def exit_status_ready(self):
        return True

    def recv_exit_status(self):
        return self.code

    def shutdown_write(self):
        pass

    def sendall(self, donnees):
        pass

    def close(self):
        pass


class _Transport:
    def __init__(self, client):
        self.client = client
        self.actif = True

    def is_active(self):
        return self.actif

    def set_keepalive(self, secondes):
        pass

    def open_session(self):
        return self.client.nouveau_canal()


class _FichierSftp:
    def __init__(self, chemin, mode):
        self._fichier = open(chemin, mode + ("b" if "b" not in mode else ""))

    def read(self):
        return self._fichier.read()

    def write(self, donnees):
        self._fichier.write(donnees)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self._fichier.close()

    def close(self):
        self._fichier.close()


class _Sftp:
    """SFTP local : l'ecriture du GUI touche le vrai fichier d'environnement."""

    def open(self, chemin, mode="r"):
        return _FichierSftp(chemin, mode)

    def chmod(self, chemin, mode):
        os.chmod(chemin, mode)

    def stat(self, chemin):
        return os.stat(chemin)

    def close(self):
        pass


class _Client:
    def __init__(self, env, cwd):
        self.env = env
        self.cwd = cwd
        self.commandes = []
        self.transport = _Transport(self)

    def get_transport(self):
        return self.transport

    def nouveau_canal(self):
        canal = _Canal(self.env, self.cwd)
        self.commandes.append(canal)
        return canal

    def exec_command(self, commande, timeout=None):
        canal = self.nouveau_canal()
        canal.exec_command(commande)
        return (_Flux(b"", canal), _Flux(canal._sortie, canal), _Flux(canal._erreur, canal))

    def open_sftp(self):
        return _Sftp()

    def close(self):
        pass


class WebhookPersistanceTest(unittest.TestCase):
    """Une valeur ecrite par un lancement doit etre relue par le suivant."""

    def setUp(self):
        self.racine = Path(tempfile.mkdtemp(prefix="fabsuite-webhook-"))
        self.addCleanup(shutil.rmtree, self.racine, True)
        self.scripts = self.racine / "scripts"
        self.scripts.mkdir()
        for nom in ("fabsuite-ubuntu.sh", "fabsuite-ubuntu.env.example", "suite_backup.py"):
            shutil.copy2(ROOT / nom, self.scripts / nom)
        (self.scripts / "fabsuite-ubuntu.sh").chmod(0o755)
        (self.racine / "home").mkdir()
        (self.racine / "install").mkdir()
        self.env_file = self.scripts / "fabsuite-ubuntu.env"
        self.env_file.write_text(
            f"INSTALL_DIR={self.racine / 'install'}\n"
            'APPS="FabHome Fabtrack PretGo FabBoard FabInventory"\n'
            "FLASK_SECRET_KEY=test-secret\n",
            encoding="utf-8",
        )
        self.journal = []
        self.clients = []

    def _lancement(self):
        """Une instance neuve, avec son propre client SSH simule."""
        env = os.environ.copy()
        env["HOME"] = str(self.racine / "home")
        env["NON_INTERACTIVE"] = "1"
        client = _Client(env, str(self.scripts))
        self.clients.append(client)
        backend = _backend()()
        backend.client = client
        backend.state["remote_dir"] = str(self.scripts)
        backend.state["repo_url"] = (
            "https://github.com/fablabloritz-coder/Fablab-Suite.git"
        )
        backend.state["run_mode"] = "ssh"
        backend.remote_home = str(self.racine / "home")
        backend._log = self.journal.append
        return backend

    def _notify_du_serveur(self, backend):
        etat = backend.simple_backup_settings()
        self.assertNotIn("error", etat, etat)
        return etat["notify"]

    def test_le_webhook_ecrit_est_relu_par_un_backend_neuf(self):
        premier = self._lancement()
        enregistrement = premier.health_save_env(
            {
                "FABSUITE_NOTIFY_WEBHOOK_URL": URL_TEST,
                "FABSUITE_NOTIFY_FORMAT": "discord",
            }
        )
        self.assertTrue(enregistrement.get("ok"), enregistrement)

        second = self._lancement()
        notify = self._notify_du_serveur(second)

        self.assertTrue(notify["webhook"], notify)
        self.assertEqual(notify["format"], "discord")
        self.assertFalse(notify["email"])

    def test_le_bouton_enregistrer_garde_le_webhook_si_un_timer_echoue(self):
        premier = self._lancement()
        resultat = premier.simple_save_backup_settings(
            {
                "enabled": True,
                "channel": "discord",
                "webhook": URL_TEST,
                "email": "",
                "prefix": "",
                "suffix": "",
                "backup_time": "03:30",
                "verify_time": "04:30",
            }
        )
        # Sans systemd, le timer echoue : l'alerte doit rester enregistree et
        # le resultat doit le dire, sinon l'ecran annonce une perte.
        self.assertFalse(resultat.get("ok"), resultat)
        self.assertTrue(resultat.get("saved"), resultat)
        self.assertIn("timer_error", resultat)
        self.assertIn("FABSUITE_NOTIFY_WEBHOOK_URL", self.env_file.read_text(encoding="utf-8"))

        second = self._lancement()
        notify = self._notify_du_serveur(second)
        self.assertTrue(notify["webhook"], notify)

    def test_l_adresse_ne_finit_ni_dans_le_journal_ni_dans_une_commande(self):
        premier = self._lancement()
        premier.health_save_env(
            {"FABSUITE_NOTIFY_WEBHOOK_URL": URL_TEST, "FABSUITE_NOTIFY_FORMAT": "discord"}
        )
        second = self._lancement()
        self._notify_du_serveur(second)

        self.assertNotIn(JETON, " ".join(self.journal))
        for client in self.clients:
            for canal in client.commandes:
                for commande in canal.commandes:
                    self.assertNotIn(JETON, commande)


if __name__ == "__main__":
    unittest.main()
