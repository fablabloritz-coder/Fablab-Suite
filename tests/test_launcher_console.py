"""Fermeture de la console Windows avec le GUI du lanceur.

Le raccourci du Bureau ouvre Windows PowerShell, qui lance le GUI Python.
Quand le GUI s'arrete (croix, Quitter, plantage ou processus tue), PowerShell
doit rendre la main sans pause pour que la console du raccourci se ferme.
Un deuxieme lancement doit refermer sa console sans ouvrir un autre GUI.
"""
import os
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent


class ConsoleFermetureStatiqueTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.script = (ROOT / "run_fabsuite_ssh.ps1").read_text(encoding="ascii")
        cls.gui = (ROOT / "fabsuite_ssh_gui.py").read_text(encoding="utf-8")

    def test_meme_verrou_des_deux_cotes(self):
        import fabsuite_modes as modes
        import fabsuite_ssh_gui as gui

        self.assertIn(r'$guiMutexName = "Local\FabLabSuiteGui"', self.script)
        self.assertEqual(modes.GUI_MUTEX_NAME, r"Local\FabLabSuiteGui")
        self.assertEqual(gui.GUI_INSTANCE_MUTEX_NAME, modes.GUI_MUTEX_NAME)

    def test_powershell_verifie_le_gui_deja_ouvert(self):
        self.assertIn("function Test-GuiDejaOuvert", self.script)
        self.assertIn("[System.Threading.Mutex]::TryOpenExisting", self.script)
        self.assertIn("if (-not $RefreshOnly -and (Test-GuiDejaOuvert))", self.script)
        self.assertIn("Cette fenetre se ferme.", self.script)

    def test_powershell_ne_met_plus_de_pause_apres_le_gui(self):
        debut = self.script.index("& $pythonCmd @pythonArgs $guiToRun")
        fin = self.script.index("exit $guiCode", debut) + len("exit $guiCode")
        bloc = self.script[debut:fin]
        self.assertIn("[ERREUR] Le GUI s'est arrete avec le code $guiCode", bloc)
        self.assertNotIn("Show-ErreurLanceur", bloc)
        self.assertNotIn("Read-Host", bloc)

    def test_on_close_passe_par_le_quitter_gui(self):
        debut = self.gui.index("    def on_close(page, sockets):")
        fin = self.gui.index("\n    try:", debut)
        bloc = self.gui[debut:fin]
        self.assertIn("quitter_gui(backend)", bloc)

    def test_gui_arrete_vraiment_le_processus_dans_on_close(self):
        debut = self.gui.index("def quitter_gui(backend):")
        fin = self.gui.index("\ndef main():", debut)
        bloc = self.gui[debut:fin]
        self.assertIn("backend._closing = True", bloc)
        self.assertIn("backend.disconnect_ssh", bloc)
        self.assertIn('"silent": True', bloc)
        self.assertIn("daemon=True", bloc)
        self.assertIn("fermeture.join(timeout=", bloc)
        self.assertIn("finally:", bloc)
        self.assertIn("os._exit(0)", bloc)

    def test_gui_prend_le_verrou_avant_eel(self):
        debut = self.gui.index("    if not acquerir_instance_unique():")
        suite = self.gui[debut:]
        self.assertLess(
            suite.index("acquerir_instance_unique()"),
            suite.index("eel.init(web_dir)"),
        )

    def test_linux_ne_bloque_pas_au_nom_du_verrou(self):
        import fabsuite_ssh_gui as gui

        with mock.patch.object(gui.platform, "system", return_value="Linux"):
            self.assertTrue(gui.acquerir_instance_unique())

    def test_deconnexion_pendant_fermeture_saute_les_appels_eel(self):
        import fabsuite_ssh_gui as gui

        class FauxEel:
            def __init__(self):
                self.appeles = []

            def __getattr__(self, nom):
                def appeler(*_args, **_kwargs):
                    self.appeles.append(nom)
                    return lambda: None

                return appeler

        backend = object.__new__(gui.FabSuiteBackend)
        backend._action_running = False
        client = mock.Mock()
        backend.client = client
        backend.remote_home = "/home/test"
        backend._session_account_password = "secret"
        backend._closing = True
        backend._actions_locked = False
        backend.state = {"run_mode": "ssh"}
        faux_eel = FauxEel()
        with mock.patch.object(gui, "eel", faux_eel):
            gui.FabSuiteBackend.disconnect_ssh(backend, silent=True)
        client.close.assert_called_once()
        self.assertEqual(backend._session_account_password, "")
        self.assertEqual(faux_eel.appeles, [])

    def test_deconnexion_normale_garde_les_appels_eel(self):
        import fabsuite_ssh_gui as gui

        class FauxEel:
            def __init__(self):
                self.appeles = []

            def __getattr__(self, nom):
                def appeler(*_args, **_kwargs):
                    self.appeles.append(nom)
                    return lambda: None

                return appeler

        backend = object.__new__(gui.FabSuiteBackend)
        backend._action_running = False
        backend.client = mock.Mock()
        backend.remote_home = "/home/test"
        backend._session_account_password = "secret"
        backend._closing = False
        backend._actions_locked = False
        backend.state = {"run_mode": "ssh"}
        faux_eel = FauxEel()
        with mock.patch.object(gui, "eel", faux_eel):
            gui.FabSuiteBackend.disconnect_ssh(backend, silent=True)
        self.assertIn("set_connection_status", faux_eel.appeles)

    def test_quitter_gui_ferme_meme_si_deconnexion_bloque(self):
        import fabsuite_ssh_gui as gui

        class BackendBloquant:
            _closing = False
            silent = None

            def disconnect_ssh(self, silent=False):
                type(self).silent = silent
                time.sleep(1)

        backend = BackendBloquant()
        with mock.patch.object(gui, "GUI_CLOSE_DISCONNECT_TIMEOUT", 0.05), \
                mock.patch.object(gui.os, "_exit", side_effect=SystemExit(0)) as sortie:
            with self.assertRaises(SystemExit):
                gui.quitter_gui(backend)
        self.assertTrue(backend._closing)
        self.assertTrue(BackendBloquant.silent)
        sortie.assert_called_once_with(0)


@unittest.skipUnless(sys.platform == "win32", "verrou nomme Windows uniquement")
class VerrouInstanceWindowsTests(unittest.TestCase):
    def test_deuxieme_gui_refuse_puis_libere(self):
        import fabsuite_ssh_gui as gui

        nom = f"Local\\FabLabSuiteGuiTest-{os.getpid()}"
        self.addCleanup(gui.liberer_instance_unique)
        self.assertTrue(gui.acquerir_instance_unique(nom))
        self.assertFalse(gui.acquerir_instance_unique(nom))
        gui.liberer_instance_unique()
        self.assertTrue(gui.acquerir_instance_unique(nom))


if __name__ == "__main__":
    unittest.main()
