"""Cle SSH posee automatiquement et raccourci du bureau.

Controles :

- le script distant ajoute la cle sans jamais ecraser une ligne existante,
  sans doublon, et gere un fichier sans saut de ligne final ;
- la cle locale est creee une fois, avec des droits prives, puis reutilisee ;
- le raccourci du bureau n'existe que sur Windows, met a jour le meme fichier
  et lance le lanceur avec `-Update` (toujours la derniere version).

Aucun serveur SSH ni Windows reel : les commandes sont simulees.
"""

import base64
import os
import stat
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

if "eel" not in sys.modules:
    _eel_stub = types.ModuleType("eel")
    _eel_stub.expose = lambda fonction: fonction
    sys.modules["eel"] = _eel_stub
if "paramiko" not in sys.modules:
    sys.modules["paramiko"] = types.ModuleType("paramiko")

import fabsuite_ssh_gui  # noqa: E402

LIGNE = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAITEST fabsuite"


class _Flux:
    def __init__(self, donnees):
        self.donnees = donnees
        self.channel = None

    def read(self):
        return self.donnees


class _ClientCle:
    def __init__(self, sortie):
        self.sortie = sortie
        self.commandes = []

    def exec_command(self, commande, timeout=None):
        self.commandes.append(commande)
        return _Flux(b""), _Flux(self.sortie), _Flux(b"")


class ScriptCleTest(unittest.TestCase):
    def _executer(self, script, home):
        return subprocess.run(
            ["bash", "-c", script],
            env={**os.environ, "HOME": str(home)},
            capture_output=True,
            text=True,
        )

    def _home(self, contenu=None):
        dossier = tempfile.TemporaryDirectory()
        self.addCleanup(dossier.cleanup)
        home = Path(dossier.name)
        ssh = home / ".ssh"
        ssh.mkdir()
        fichier = ssh / "authorized_keys"
        if contenu is not None:
            fichier.write_text(contenu, encoding="utf-8")
        return home, fichier

    def test_ajoute_sans_ecraser_la_ligne_existante(self):
        home, fichier = self._home("ssh-rsa EXISTANTE commentaire\n")
        script = fabsuite_ssh_gui.FabSuiteBackend._script_cle_publique(LIGNE)

        proc = self._executer(script, home)

        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("AJOUTEE", proc.stdout)
        lignes = fichier.read_text(encoding="utf-8").splitlines()
        self.assertEqual(lignes, ["ssh-rsa EXISTANTE commentaire", LIGNE])

    def test_deuxieme_passage_ne_duplique_pas(self):
        home, fichier = self._home("ssh-rsa EXISTANTE\n")
        script = fabsuite_ssh_gui.FabSuiteBackend._script_cle_publique(LIGNE)
        self._executer(script, home)

        proc = self._executer(script, home)

        self.assertIn("DEJA", proc.stdout)
        contenu = fichier.read_text(encoding="utf-8")
        self.assertEqual(contenu.count(LIGNE), 1)
        self.assertIn("ssh-rsa EXISTANTE", contenu)

    def test_fichier_sans_saut_de_ligne_final(self):
        home, fichier = self._home("ssh-rsa EXISTANTE")
        script = fabsuite_ssh_gui.FabSuiteBackend._script_cle_publique(LIGNE)

        proc = self._executer(script, home)

        self.assertEqual(proc.returncode, 0, proc.stderr)
        lignes = fichier.read_text(encoding="utf-8").splitlines()
        self.assertEqual(lignes, ["ssh-rsa EXISTANTE", LIGNE])

    def test_cle_deja_presente_reste_une_seule_fois(self):
        home, fichier = self._home(LIGNE + "\n")
        script = fabsuite_ssh_gui.FabSuiteBackend._script_cle_publique(LIGNE)

        proc = self._executer(script, home)

        self.assertIn("DEJA", proc.stdout)
        self.assertEqual(fichier.read_text(encoding="utf-8").count(LIGNE), 1)


class InstallationCleTest(unittest.TestCase):
    def _backend(self):
        backend = object.__new__(fabsuite_ssh_gui.FabSuiteBackend)
        backend._cle_locale = lambda: (Path("/tmp/fabsuite_ed25519"), LIGNE)
        return backend

    def test_ajout_confirme(self):
        client = _ClientCle(b"AJOUTEE\n")
        resultat = self._backend()._installer_cle_publique(client)
        self.assertTrue(resultat["ok"])
        self.assertTrue(resultat["installed"])
        self.assertFalse(resultat["already"])
        commande = client.commandes[0]
        self.assertIn("grep -qxF", commande)
        self.assertIn(">>", commande)
        self.assertNotIn(' > "$HOME/.ssh/authorized_keys"', commande)

    def test_deja_present_ne_propose_rien(self):
        resultat = self._backend()._installer_cle_publique(_ClientCle(b"DEJA\n"))
        self.assertTrue(resultat["ok"])
        self.assertFalse(resultat["installed"])
        self.assertTrue(resultat["already"])

    def test_reponse_inattendue_est_un_echec_non_bloquant(self):
        resultat = self._backend()._installer_cle_publique(_ClientCle(b"ERREUR\n"))
        self.assertFalse(resultat["ok"])
        self.assertIn("pas confirmé", resultat["error"])


class CleLocaleTest(unittest.TestCase):
    def test_cle_creee_une_fois_et_reutilisee(self):
        try:
            import cryptography  # noqa: F401
        except ImportError:
            self.skipTest("cryptography absent : generation non testee ici")
        backend = object.__new__(fabsuite_ssh_gui.FabSuiteBackend)
        dossier = tempfile.TemporaryDirectory()
        self.addCleanup(dossier.cleanup)
        backend._dossier_cle_locale = lambda: Path(dossier.name) / ".ssh"

        privee, ligne = backend._cle_locale()
        self.assertTrue(privee.is_file())
        self.assertTrue(ligne.startswith("ssh-ed25519 "))
        self.assertEqual(stat.S_IMODE(privee.stat().st_mode), 0o600)
        premier = privee.read_bytes()

        privee2, ligne2 = backend._cle_locale()
        self.assertEqual(privee2, privee)
        self.assertEqual(privee2.read_bytes(), premier)
        self.assertEqual(ligne2, ligne)


class RaccourciTest(unittest.TestCase):
    def _backend(self, chemin):
        backend = object.__new__(fabsuite_ssh_gui.FabSuiteBackend)
        backend._raccourci_path = lambda: chemin
        return backend

    def test_non_windows_ne_propose_rien(self):
        with mock.patch.object(
            fabsuite_ssh_gui.platform, "system", return_value="Linux"
        ):
            etat = self._backend(Path("/tmp/FabLab Suite.lnk")).desktop_shortcut_status()
        self.assertFalse(etat["available"])

    def test_windows_detecte_le_fichier_existant(self):
        with tempfile.TemporaryDirectory() as dossier:
            chemin = Path(dossier) / "FabLab Suite.lnk"
            chemin.write_text("", encoding="utf-8")
            with mock.patch.object(
                fabsuite_ssh_gui.platform, "system", return_value="Windows"
            ):
                etat = self._backend(chemin).desktop_shortcut_status()
        self.assertTrue(etat["available"])
        self.assertTrue(etat["exists"])

    def test_le_script_lance_toujours_la_derniere_version(self):
        script = fabsuite_ssh_gui.FabSuiteBackend._script_raccourci(
            Path("/tmp/FabLab Suite.lnk")
        )
        self.assertIn("CreateShortcut", script)
        self.assertIn("run_fabsuite_ssh.ps1", script)
        self.assertIn("-Update", script)
        self.assertIn("$lnk.Save()", script)

    def test_creation_met_a_jour_le_meme_fichier(self):
        with tempfile.TemporaryDirectory() as dossier:
            chemin = Path(dossier) / "FabLab Suite.lnk"
            backend = self._backend(chemin)
            with mock.patch.object(
                fabsuite_ssh_gui.platform, "system", return_value="Windows"
            ), mock.patch.object(
                fabsuite_ssh_gui.subprocess, "run"
            ) as lance:
                lance.return_value = types.SimpleNamespace(
                    returncode=0, stdout="", stderr=""
                )
                resultat = backend.create_desktop_shortcut()
                backend.create_desktop_shortcut()
        self.assertTrue(resultat["ok"])
        self.assertEqual(resultat["path"], str(chemin))
        self.assertEqual(lance.call_count, 2)
        arguments = lance.call_args[0][0]
        encode = arguments[arguments.index("-EncodedCommand") + 1]
        script = base64.b64decode(encode).decode("utf-16-le")
        self.assertIn("CreateShortcut", script)
        self.assertIn("-Update", script)


if __name__ == "__main__":
    unittest.main()
