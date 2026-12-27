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
import hashlib
import os
import struct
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
    def _backend(self, chemin, dossier_icone=None):
        backend = object.__new__(fabsuite_ssh_gui.FabSuiteBackend)
        backend._raccourci_path = lambda: chemin
        backend._raccourcis_epingles_paths = lambda: []
        if dossier_icone is not None:
            backend._dossier_icone_local = lambda: Path(dossier_icone)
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

    def test_dossier_bureau_suit_le_dossier_connu_de_windows(self):
        with tempfile.TemporaryDirectory() as dossier:
            vrai = Path(dossier) / "BureauWindows"
            vrai.mkdir()
            onedrive = Path(dossier) / "OneDrive"
            (onedrive / "Desktop").mkdir(parents=True)
            backend = self._backend(Path(dossier) / "x.lnk")
            with mock.patch.object(
                fabsuite_ssh_gui.platform, "system", return_value="Windows"
            ), mock.patch.object(
                fabsuite_ssh_gui.FabSuiteBackend,
                "_bureau_windows",
                staticmethod(lambda: vrai),
            ), mock.patch.dict(os.environ, {"OneDrive": str(onedrive)}):
                self.assertEqual(backend._dossier_bureau(), vrai)

    def test_dossier_bureau_repli_si_windows_ne_repond_pas(self):
        with tempfile.TemporaryDirectory() as dossier:
            home = Path(dossier) / "home"
            bureau = home / "Desktop"
            bureau.mkdir(parents=True)
            absent = Path(dossier) / "absent"
            backend = self._backend(Path(dossier) / "x.lnk")
            with mock.patch.object(
                fabsuite_ssh_gui.platform, "system", return_value="Windows"
            ), mock.patch.object(
                fabsuite_ssh_gui.FabSuiteBackend,
                "_bureau_windows",
                staticmethod(lambda: absent),
            ), mock.patch.object(
                fabsuite_ssh_gui.Path, "home", return_value=home
            ), mock.patch.dict(os.environ, {"OneDrive": ""}):
                self.assertEqual(backend._dossier_bureau(), bureau)

    def test_dossier_bureau_repli_bureau_francais(self):
        with tempfile.TemporaryDirectory() as dossier:
            home = Path(dossier) / "home"
            bureau = home / "Bureau"
            bureau.mkdir(parents=True)
            backend = self._backend(Path(dossier) / "x.lnk")
            with mock.patch.object(
                fabsuite_ssh_gui.platform, "system", return_value="Linux"
            ), mock.patch.object(
                fabsuite_ssh_gui.Path, "home", return_value=home
            ), mock.patch.dict(os.environ, {"OneDrive": ""}):
                self.assertEqual(backend._dossier_bureau(), bureau)

    @unittest.skipUnless(
        fabsuite_ssh_gui.platform.system() == "Windows", "Windows requis"
    )
    def test_bureau_windows_est_un_dossier_existant(self):
        bureau = fabsuite_ssh_gui.FabSuiteBackend._bureau_windows()
        self.assertIsNotNone(bureau)
        self.assertTrue(bureau.is_dir())

    def test_le_script_lance_toujours_la_derniere_version(self):
        script = fabsuite_ssh_gui.FabSuiteBackend._script_raccourci(
            Path("/tmp/FabLab Suite.lnk")
        )
        self.assertIn("CreateShortcut", script)
        self.assertIn("run_fabsuite_ssh.ps1", script)
        self.assertIn("-Update", script)
        self.assertIn("$lnk.Save()", script)
        self.assertIn("$lnk.IconLocation = 'powershell.exe,0'", script)

    def test_le_script_pointe_vers_licone_locale(self):
        icone = Path(r"C:\Users\Steven\AppData\Local\FabLabSuite\fabsuite.ico")
        script = fabsuite_ssh_gui.FabSuiteBackend._script_raccourci(
            Path("C:/Users/Steven/Desktop/FabLab Suite.lnk"), icone
        )
        self.assertIn(
            "$lnk.IconLocation = '" + str(icone) + ",0'", script
        )
        self.assertNotIn("$lnk.IconLocation = 'powershell.exe,0'", script)

    def test_licone_embarquee_est_un_ico_multitailles_valide(self):
        contenu = fabsuite_ssh_gui.FabSuiteBackend._icone_fabsuite_bytes()
        self.assertEqual(len(contenu), 25006)
        self.assertEqual(
            hashlib.sha256(contenu).hexdigest(),
            "587bde61905bf10f909787b1a8f5616c614b2c1d4699e53f7ebaa4b1f83a2ea4",
        )
        reserve, type_ico, nombre = struct.unpack("<HHH", contenu[:6])
        self.assertEqual((reserve, type_ico, nombre), (0, 1, 7))
        tailles = []
        for index in range(nombre):
            debut = 6 + 16 * index
            largeur, hauteur, _, _, _, bits, taille, offset = struct.unpack(
                "<BBBBHHII", contenu[debut:debut + 16]
            )
            tailles.append(largeur or 256)
            self.assertEqual(largeur or 256, hauteur or 256)
            self.assertEqual(bits, 32)
            self.assertGreater(taille, 0)
            self.assertLessEqual(offset + taille, len(contenu))
            self.assertEqual(contenu[offset:offset + 8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(tailles, [16, 24, 32, 48, 64, 128, 256])

    def test_creation_met_a_jour_le_meme_fichier_et_ecrit_licone(self):
        with tempfile.TemporaryDirectory() as dossier:
            chemin = Path(dossier) / "FabLab Suite.lnk"
            dossier_icone = Path(dossier) / "FabLabSuite"
            backend = self._backend(chemin, dossier_icone)
            with mock.patch.object(
                fabsuite_ssh_gui.platform, "system", return_value="Windows"
            ), mock.patch.object(
                fabsuite_ssh_gui.subprocess, "run"
            ) as lance:
                lance.return_value = types.SimpleNamespace(
                    returncode=0, stdout="", stderr=""
                )
                resultat = backend.create_desktop_shortcut()
                icone = dossier_icone / "fabsuite.ico"
                self.assertTrue(icone.is_file())
                self.assertEqual(
                    icone.read_bytes(),
                    fabsuite_ssh_gui.FabSuiteBackend._icone_fabsuite_bytes(),
                )
                icone.write_bytes(b"ancienne icone")
                backend.create_desktop_shortcut()
                self.assertEqual(
                    icone.read_bytes(),
                    fabsuite_ssh_gui.FabSuiteBackend._icone_fabsuite_bytes(),
                )
        self.assertTrue(resultat["ok"])
        self.assertEqual(resultat["path"], str(chemin))
        self.assertEqual(lance.call_count, 2)
        arguments = lance.call_args[0][0]
        encode = arguments[arguments.index("-EncodedCommand") + 1]
        script = base64.b64decode(encode).decode("utf-16-le")
        self.assertIn("CreateShortcut", script)
        self.assertIn("-Update", script)
        self.assertIn(
            "$lnk.IconLocation = '" + str(dossier_icone / "fabsuite.ico") + ",0'",
            script,
        )

    def test_creation_repli_sur_powershell_si_licone_echoue(self):
        with tempfile.TemporaryDirectory() as dossier:
            chemin = Path(dossier) / "FabLab Suite.lnk"
            # Un fichier a la place du dossier d'icone force mkdir a echouer.
            dossier_icone = Path(dossier) / "FabLabSuite"
            dossier_icone.write_text("obstacle", encoding="utf-8")
            backend = self._backend(chemin, dossier_icone)
            with mock.patch.object(
                fabsuite_ssh_gui.platform, "system", return_value="Windows"
            ), mock.patch.object(
                fabsuite_ssh_gui.subprocess, "run"
            ) as lance:
                lance.return_value = types.SimpleNamespace(
                    returncode=0, stdout="", stderr=""
                )
                resultat = backend.create_desktop_shortcut()
                arguments = lance.call_args[0][0]
                encode = arguments[arguments.index("-EncodedCommand") + 1]
                script = base64.b64decode(encode).decode("utf-16-le")
        self.assertTrue(resultat["ok"])
        self.assertNotIn("error", resultat)
        self.assertIn("$lnk.IconLocation = 'powershell.exe,0'", script)

    def test_dossier_icone_suit_localappdata(self):
        with tempfile.TemporaryDirectory() as dossier:
            with mock.patch.dict(
                os.environ, {"LOCALAPPDATA": dossier}, clear=False
            ):
                attendu = Path(dossier) / "FabLabSuite"
                self.assertEqual(
                    fabsuite_ssh_gui.FabSuiteBackend._dossier_icone_local(),
                    attendu,
                )


if __name__ == "__main__":
    unittest.main()
