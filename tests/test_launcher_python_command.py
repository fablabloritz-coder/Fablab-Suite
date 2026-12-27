"""Tests du resolveur Python du lanceur Windows (`run_fabsuite_ssh.ps1`).

Defaut P31 : quand seul `python` est installe, `Resolve-PythonCommand`
renvoyait `@("python")`. PowerShell deroule un tableau d'un element en chaine,
donc `$pythonCmd` valait `"python"` et `$pythonCmd[0]` valait `"p"` : le
lancement echouait sur un poste sans le lanceur `py`.

Depuis l'interface v2.70, le lanceur telecharge toujours l'interface dans un
dossier temporaire : ces tests servent un webroot local complet et notent le
chemin temporaire recu par le faux `python`. L'environnement de build n'a pas
de Windows : la semantique PowerShell est verifiee sous Linux.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from test_launcher_cache_modules import liste_tableau

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "run_fabsuite_ssh.ps1"
PWSH = shutil.which("pwsh")


class _Handler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def ecrire_stub(chemin):
    """Faux Python : note ses arguments puis reussit."""
    chemin.write_text(
        "#!/bin/sh\n"
        'printf "%s\\n" "$@" > "$ARGS_LOG"\n'
        "exit 0\n",
        encoding="utf-8",
    )
    chemin.chmod(0o755)


@unittest.skipUnless(PWSH, "pwsh absent : resolveur Python non execute")
@unittest.skipUnless(
    sys.platform.startswith("linux"), "stubs shell : execution prevue sous Linux"
)
class ResolveurPythonTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.localappdata = self.tmp / "localappdata"
        self.localappdata.mkdir()
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.args_log = self.tmp / "args.txt"
        self.webroot = self.tmp / "webroot"
        distant = self.webroot / "main" / "web" / "index.html"
        distant.parent.mkdir(parents=True)
        contenu = "interface v0.1"
        distant.write_text(contenu, encoding="utf-8")
        self.serveur = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            lambda *args, **kwargs: _Handler(
                *args, directory=str(self.webroot), **kwargs
            ),
        )
        self.port = self.serveur.server_address[1]
        self.raw_base = f"http://127.0.0.1:{self.port}/main"
        self.thread = threading.Thread(
            target=self.serveur.serve_forever, daemon=True
        )
        self.thread.start()

        def arreter():
            try:
                self.serveur.shutdown()
            except Exception:
                pass
            try:
                self.serveur.server_close()
            except Exception:
                pass

        self.addCleanup(arreter)

        script = SCRIPT.read_text(encoding="utf-8-sig")
        obligatoires = liste_tableau(script, "requiredFiles")
        optionnels = liste_tableau(script, "optionalFiles")
        # Webroot complet du canal stable : chaque lancement telecharge ces
        # fichiers dans un dossier temporaire avant de lancer le faux python.
        for rel in obligatoires + optionnels:
            fichier = self.webroot / "main" / rel
            fichier.parent.mkdir(parents=True, exist_ok=True)
            fichier.write_text(
                contenu if rel == "web/index.html" else "", encoding="utf-8"
            )
        self.tempdir = self.tmp / "temp"
        self.tempdir.mkdir()

    def lancer(self, commandes):
        for nom in commandes:
            ecrire_stub(self.bin / nom)
        env = os.environ.copy()
        env["LOCALAPPDATA"] = str(self.localappdata)
        env["TMPDIR"] = str(self.tempdir)
        env["TMP"] = str(self.tempdir)
        env["TEMP"] = str(self.tempdir)
        env["PATH"] = str(self.bin)
        env["ARGS_LOG"] = str(self.args_log)
        resultat = subprocess.run(
            [
                PWSH,
                "-NoProfile",
                "-File",
                str(SCRIPT),
                "-Branch",
                "main",
                "-RawBase",
                self.raw_base,
                "-Update",
            ],
            cwd=str(self.tmp),
            capture_output=True,
            text=True,
            timeout=120,
            env=env,
        )
        self.assertIn("Telechargement de l'interface", resultat.stdout)
        return resultat

    def args_appeles(self):
        return self.args_log.read_text(encoding="utf-8").splitlines()

    def gui_temporaire(self, args):
        chemin = args[-1]
        self.assertEqual(Path(chemin).name, "fabsuite_ssh_gui.py")
        self.assertTrue(
            Path(chemin).parent.name.startswith("FabSuite-lancement-"), chemin
        )
        self.assertFalse(
            Path(chemin).parent.exists(),
            "le dossier temporaire du GUI doit etre supprime apres le lancement",
        )
        return chemin

    def test_python_seul_recoit_le_gui(self):
        resultat = self.lancer(["python"])
        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
        args = self.args_appeles()
        self.assertEqual(len(args), 1)
        self.gui_temporaire(args)
        self.assertEqual(list(self.tempdir.glob("FabSuite-lancement-*")), [])

    def test_py_present_garde_loption_trois(self):
        resultat = self.lancer(["py"])
        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
        args = self.args_appeles()
        self.assertEqual(args[0], "-3")
        self.assertEqual(len(args), 2)
        self.gui_temporaire(args)

    def test_py_prioritaire_si_les_deux_existent(self):
        resultat = self.lancer(["py", "python"])
        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
        args = self.args_appeles()
        self.assertEqual(args[0], "-3")
        self.assertEqual(len(args), 2)
        self.gui_temporaire(args)

    def test_aucun_python_message_lisible(self):
        resultat = self.lancer([])
        sortie = resultat.stdout + resultat.stderr
        self.assertEqual(resultat.returncode, 1)
        self.assertIn(
            "[ERREUR] Python introuvable. Installe Python 3 puis relance.",
            resultat.stdout,
        )
        self.assertEqual(resultat.stderr, "")
        self.assertNotIn("Traceback (most recent call last)", sortie)
        self.assertNotIn("Exception:", sortie)
        self.assertNotIn("CategoryInfo", sortie)
        self.assertNotIn("n'est pas reconnu", sortie)
        self.assertFalse(self.args_log.exists())
        self.assertEqual(
            list(self.tempdir.glob("FabSuite-Lancement-*"))
            + list(self.tempdir.glob("FabSuite-lancement-*")),
            [],
            "le dossier temporaire doit etre nettoye meme sans Python",
        )


if __name__ == "__main__":
    unittest.main()
