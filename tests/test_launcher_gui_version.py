"""Tests du choix d'interface du lanceur Windows (`run_fabsuite_ssh.ps1`).

L'interface est toujours telechargee depuis le canal installe dans un dossier
temporaire : une copie locale posee a cote du raccourci ne peut plus gagner,
meme si elle porte un numero plus recent. Hors ligne, seul le secours du bon
canal est utilise, avec un message clair.

Ces tests executent le vrai script sous `pwsh` avec un faux `python` qui note
le fichier lance et les variables d'environnement recues.
"""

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
PWSH = shutil.which("pwsh")


class _Handler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def index_html(version, extra=""):
    return (
        "<!DOCTYPE html>\n<html><body>\n"
        f"<span>interface v{version} &middot; 27/12/2026</span>{extra}\n"
        "</body></html>\n"
    )


def ecrire_stub(chemin):
    chemin.write_text(
        "#!/bin/sh\n"
        'printf "%s\\n" "$@" > "$ARGS_LOG"\n'
        'printf "%s|%s|%s\\n" '
        '"$FABSUITE_LAUNCH_CHANNEL" "$FABSUITE_LAUNCH_SOURCE" '
        '"$FABSUITE_LAUNCH_VERSION" > "$LAUNCH_LOG"\n'
        "exit 0\n",
        encoding="utf-8",
    )
    chemin.chmod(0o755)


@unittest.skipUnless(PWSH, "pwsh absent : choix de version non execute")
@unittest.skipUnless(
    sys.platform.startswith("linux"), "stubs shell : execution prevue sous Linux"
)
class ChoixInterfaceTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.localappdata = self.tmp / "localappdata"
        self.localappdata.mkdir()
        self.tempdir = self.tmp / "temp"
        self.tempdir.mkdir()
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.args_log = self.tmp / "args.txt"
        self.launch_log = self.tmp / "launch.txt"
        self.webroot = self.tmp / "webroot"
        self.webroot.mkdir()

        # Le script est copie dans un dossier isole : ce dossier contient la
        # « copie locale » que le lanceur ne doit jamais utiliser en ligne.
        self.script = self.tmp / "run_fabsuite_ssh.ps1"
        shutil.copy(SCRIPT, self.script)

        self.serveur = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            lambda *args, **kwargs: _Handler(
                *args, directory=str(self.webroot), **kwargs
            ),
        )
        self.port = self.serveur.server_address[1]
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

        self.script_text = SCRIPT.read_text(encoding="utf-8-sig")
        self.obligatoires = liste_tableau(self.script_text, "requiredFiles")
        self.optionnels = liste_tableau(self.script_text, "optionalFiles")
        self.fichiers = self.obligatoires + self.optionnels
        self.ecrire_distant("main", "2.44")
        self.ecrire_distant("beta", "2.44", "<!-- canal beta -->")

    def base(self, branch):
        return f"http://127.0.0.1:{self.port}/{branch}"

    def ecrire_distant(self, branche, version, extra=""):
        for rel in self.fichiers:
            fichier = self.webroot / branche / rel
            fichier.parent.mkdir(parents=True, exist_ok=True)
            contenu = (
                index_html(version, extra)
                if rel == "web/index.html"
                else f"{branche}:{rel}\n"
            )
            fichier.write_text(contenu, encoding="utf-8")

    def ecrire_copie_locale(self, version):
        for rel in self.fichiers:
            fichier = self.tmp / rel
            if rel == "web/index.html":
                fichier.parent.mkdir(parents=True, exist_ok=True)
                fichier.write_text(index_html(version), encoding="utf-8")
            elif rel == "run_fabsuite_ssh.ps1":
                continue
            else:
                fichier.parent.mkdir(parents=True, exist_ok=True)
                fichier.write_text("copie locale", encoding="utf-8")

    def lancer(self, branch="main"):
        ecrire_stub(self.bin / "python")
        env = os.environ.copy()
        env["LOCALAPPDATA"] = str(self.localappdata)
        env["TMPDIR"] = str(self.tempdir)
        env["TMP"] = str(self.tempdir)
        env["TEMP"] = str(self.tempdir)
        env["PATH"] = str(self.bin)
        env["ARGS_LOG"] = str(self.args_log)
        env["LAUNCH_LOG"] = str(self.launch_log)
        commande = [
            PWSH,
            "-NoProfile",
            "-File",
            str(self.script),
            "-RawBase",
            self.base(branch),
        ]
        if branch != "main":
            commande += ["-Branch", branch]
        resultat = subprocess.run(
            commande,
            cwd=str(self.tmp),
            capture_output=True,
            text=True,
            timeout=120,
            env=env,
        )
        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
        return resultat

    def gui_lance(self):
        return self.args_log.read_text(encoding="utf-8").splitlines()[0]

    def infos_lancement(self):
        canal, source, version = (
            self.launch_log.read_text(encoding="utf-8").strip().split("|")
        )
        return {"canal": canal, "source": source, "version": version}

    def test_copie_locale_plus_recente_jamais_utilisee_en_ligne(self):
        self.ecrire_copie_locale("2.99")
        resultat = self.lancer()
        gui = Path(self.gui_lance())
        self.assertEqual(gui.name, "fabsuite_ssh_gui.py")
        self.assertTrue(gui.parent.name.startswith("FabSuite-lancement-"), gui)
        self.assertNotEqual(gui.parent, self.tmp)
        self.assertEqual(
            self.infos_lancement(),
            {"canal": "stable", "source": "telecharge", "version": "2.44"},
        )
        self.assertIn("Interface v2.44 telechargee et verifiee", resultat.stdout)
        self.assertNotIn("2.99", resultat.stdout)
        self.assertFalse(gui.parent.exists(), "temporaire supprime apres le GUI")

    def test_canal_beta_et_version_multi_chiffres(self):
        self.ecrire_distant("beta", "2.100", "<!-- canal beta -->")
        self.ecrire_copie_locale("2.37")
        resultat = self.lancer("beta")
        self.assertEqual(
            self.infos_lancement(),
            {"canal": "beta", "source": "telecharge", "version": "2.100"},
        )
        self.assertIn("v2.100", resultat.stdout)
        manifeste = json.loads(
            (
                self.localappdata
                / "FabSuite"
                / "secours-hors-ligne"
                / "secours.json"
            ).read_text(encoding="utf-8-sig")
        )
        self.assertEqual(manifeste["channel"], "beta")
        self.assertEqual(manifeste["version"], "2.100")

    def test_hors_ligne_utilise_le_secours_avec_un_message_clair(self):
        self.lancer("main")
        self.serveur.shutdown()
        self.serveur.server_close()
        resultat = self.lancer("main")
        self.assertIn("Pas de reseau : interface locale v2.44 utilisee", resultat.stdout)
        self.assertIn("non verifiee", resultat.stdout)
        gui = Path(self.gui_lance())
        self.assertEqual(gui.parent.name, "secours-hors-ligne")
        self.assertTrue(gui.is_file())
        self.assertEqual(
            self.infos_lancement(),
            {"canal": "stable", "source": "offline", "version": "2.44"},
        )


if __name__ == "__main__":
    unittest.main()
