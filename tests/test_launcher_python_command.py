"""Tests du resolveur Python du lanceur Windows (`run_fabsuite_ssh.ps1`).

Defaut P31 : quand seul `python` est installe, `Resolve-PythonCommand`
renvoyait `@("python")`. PowerShell deroule un tableau d'un element en chaine,
donc `$pythonCmd` valait `"python"` et `$pythonCmd[0]` valait `"p"` : le
lancement echouait sur un poste sans le lanceur `py`.

Ces tests executent le vrai script sous pwsh avec un PATH simule et un faux
`python` qui enregistre ses arguments. L'environnement de build n'a pas de
Windows : la semantique PowerShell est verifiee sous Linux, pas l'ouverture de
la fenetre Windows.
"""

import hashlib
import json
import os
import re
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
GUI = ROOT / "fabsuite_ssh_gui.py"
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
        # Le schema est lu dans le script : une valeur figee ici rendait le cache
        # perime des qu'il changeait, et le lanceur retéléchargeait alors le GUI
        # depuis GitHub. Le test dependait donc du reseau et echouait des qu'un
        # fichier obligatoire n'existait pas encore sur `main`.
        schema = re.search(r"\$cacheSchemaVersion\s*=\s*(\d+)", script)
        self.assertIsNotNone(schema, "$cacheSchemaVersion introuvable")

        # Cache complet : le script ne telecharge rien et le garde-fou des
        # modules ne doit pas masquer le resolveur.
        cache = self.localappdata / "FabSuite" / "ssh-gui"
        for rel in obligatoires + optionnels:
            fichier = cache / rel
            fichier.parent.mkdir(parents=True, exist_ok=True)
            fichier.write_text("", encoding="utf-8")
        # Le depot local (2.46) doit gagner contre ce cache ancien : le test
        # verifie le resolveur Python, pas le choix de version.
        index = cache / "web" / "index.html"
        index.write_text(contenu, encoding="utf-8")
        lignes = []
        for rel in obligatoires + optionnels:
            octets = (
                contenu.encode("utf-8") if rel == "web/index.html" else b""
            )
            lignes.append(f"{rel}={hashlib.sha256(octets).hexdigest()}")
        empreinte = hashlib.sha256("\n".join(lignes).encode("utf-8")).hexdigest()
        (cache / "cache-manifest.json").write_text(
            json.dumps(
                {
                    "schema_version": int(schema.group(1)),
                    "raw_base": self.raw_base,
                    "channel": "stable",
                    "version": "0.1",
                    "interface_sha256": hashlib.sha256(index.read_bytes()).hexdigest(),
                    "fingerprint": empreinte,
                    "file_count": len(obligatoires) + len(optionnels),
                }
            ),
            encoding="utf-8",
        )

    def lancer(self, commandes):
        for nom in commandes:
            ecrire_stub(self.bin / nom)
        env = os.environ.copy()
        env["LOCALAPPDATA"] = str(self.localappdata)
        env["PATH"] = str(self.bin)
        env["ARGS_LOG"] = str(self.args_log)
        # Le canal lance doit suivre la branche du depot : sur une copie de
        # `beta`, le lanceur ecarte sinon la copie locale au profit du cache.
        head = ROOT / ".git" / "HEAD"
        branche = "main"
        if head.is_file() and "refs/heads/beta" in head.read_text(encoding="utf-8"):
            branche = "beta"
        resultat = subprocess.run(
            [
                PWSH,
                "-NoProfile",
                "-File",
                str(SCRIPT),
                "-Branch",
                branche,
                "-RawBase",
                self.raw_base,
            ],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=120,
            env=env,
        )
        # Le cache du test est complet : le lanceur ne doit rien telecharger.
        self.assertNotIn(
            "Mise a jour du cache",
            resultat.stdout,
            "cache du test perime : le lanceur a telecharge le GUI",
        )
        return resultat

    def args_appeles(self):
        return self.args_log.read_text(encoding="utf-8").splitlines()

    def test_python_seul_recoit_le_gui(self):
        resultat = self.lancer(["python"])
        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
        self.assertEqual(self.args_appeles(), [str(GUI)])

    def test_py_present_garde_loption_trois(self):
        resultat = self.lancer(["py"])
        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
        self.assertEqual(self.args_appeles(), ["-3", str(GUI)])

    def test_py_prioritaire_si_les_deux_existent(self):
        resultat = self.lancer(["py", "python"])
        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
        self.assertEqual(self.args_appeles(), ["-3", str(GUI)])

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


if __name__ == "__main__":
    unittest.main()
