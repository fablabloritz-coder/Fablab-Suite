"""Tests du choix d'interface du lanceur Windows (`run_fabsuite_ssh.ps1`).

Defaut : une copie locale ancienne posee a cote du raccourci gagnait contre le
cache fraichement telecharge. La fenetre affichait alors une ancienne version
et « Canal non lu », comme si les corrections n'etaient pas arrivees.

Ces tests executent le vrai script sous pwsh avec un faux `python` qui note le
fichier lance et les variables d'environnement recues. L'environnement de build
n'a pas de Windows : la semantique PowerShell est verifiee sous Linux.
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
PWSH = shutil.which("pwsh")


class _Handler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def ecrire_stub(chemin):
    """Faux Python : note ses arguments et les infos de lancement."""
    chemin.write_text(
        "#!/bin/sh\n"
        'printf "%s\\n" "$@" > "$ARGS_LOG"\n'
        'printf "%s|%s|%s|%s\\n" '
        '"$FABSUITE_LAUNCH_CHANNEL" "$FABSUITE_LAUNCH_SOURCE" '
        '"$FABSUITE_LAUNCH_VERSION" "$FABSUITE_LAUNCH_LOCAL_IGNORED" '
        '> "$LAUNCH_LOG"\n'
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
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.args_log = self.tmp / "args.txt"
        self.launch_log = self.tmp / "launch.txt"
        self.webroot = self.tmp / "webroot"
        self.webroot.mkdir()

        # Le script est copie dans un dossier isole : ce dossier devient la
        # « copie locale » posee a cote du lanceur.
        self.script = self.tmp / "run_fabsuite_ssh.ps1"
        shutil.copy(SCRIPT, self.script)
        self.cache = self.localappdata / "FabSuite" / "ssh-gui"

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
        schema = re.search(r"\$cacheSchemaVersion\s*=\s*(\d+)", self.script_text)
        self.assertIsNotNone(schema, "$cacheSchemaVersion introuvable")
        self.schema = int(schema.group(1))

    def base(self, branch):
        return f"http://127.0.0.1:{self.port}/{branch}"

    def empreinte_cache(self, contenu_index):
        lignes = []
        for rel in self.obligatoires + self.optionnels:
            contenu = (
                contenu_index.encode("utf-8")
                if rel == "web/index.html"
                else b""
            )
            lignes.append(f"{rel}={hashlib.sha256(contenu).hexdigest()}")
        return hashlib.sha256("\n".join(lignes).encode("utf-8")).hexdigest()

    def ecrire_cache(self, version, branch="main", channel=""):
        for rel in self.obligatoires + self.optionnels:
            fichier = self.cache / rel
            fichier.parent.mkdir(parents=True, exist_ok=True)
            fichier.write_text("", encoding="utf-8")
        contenu = f"interface v{version}" if version else "aucune version ici"
        index = self.cache / "web" / "index.html"
        index.write_text(contenu, encoding="utf-8")
        # Le distant du test sert exactement le meme index : la verification
        # systematique ne declenche aucun telechargement.
        distant = self.webroot / branch / "web" / "index.html"
        distant.parent.mkdir(parents=True, exist_ok=True)
        distant.write_text(contenu, encoding="utf-8")
        manifeste = {
            "schema_version": self.schema,
            "raw_base": self.base(branch),
            "channel": channel or ("beta" if branch == "beta" else "stable"),
            "version": version or "",
            "interface_sha256": hashlib.sha256(index.read_bytes()).hexdigest(),
            "fingerprint": self.empreinte_cache(contenu),
            "file_count": len(self.obligatoires) + len(self.optionnels),
        }
        (self.cache / "cache-manifest.json").write_text(
            json.dumps(manifeste), encoding="utf-8"
        )

    def ecrire_local(self, version, branch=""):
        (self.tmp / "fabsuite_ssh_gui.py").write_text("", encoding="utf-8")
        (self.tmp / "fabsuite-ubuntu.sh").write_text("", encoding="utf-8")
        (self.tmp / "web").mkdir(exist_ok=True)
        contenu = f"interface v{version}" if version else "aucune version ici"
        (self.tmp / "web" / "index.html").write_text(contenu, encoding="utf-8")
        if branch:
            (self.tmp / ".git").mkdir(exist_ok=True)
            (self.tmp / ".git" / "HEAD").write_text(
                f"ref: refs/heads/{branch}\n", encoding="utf-8"
            )

    def lancer(self, branch="main"):
        ecrire_stub(self.bin / "python")
        env = os.environ.copy()
        env["LOCALAPPDATA"] = str(self.localappdata)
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
        self.assertNotIn(
            "Mise a jour du cache",
            resultat.stdout,
            "cache du test perime : le lanceur a telecharge le GUI",
        )
        return resultat

    def gui_lance(self):
        return self.args_log.read_text(encoding="utf-8").splitlines()[0]

    def infos_lancement(self):
        canal, source, version, ignoree = (
            self.launch_log.read_text(encoding="utf-8").strip().split("|")
        )
        return {
            "canal": canal,
            "source": source,
            "version": version,
            "ignoree": ignoree,
        }

    def test_copie_locale_plus_ancienne_est_ignoree(self):
        self.ecrire_cache("2.44")
        self.ecrire_local("2.37")
        resultat = self.lancer()

        self.assertEqual(self.gui_lance(), str(self.cache / "fabsuite_ssh_gui.py"))
        self.assertIn(
            "Copie locale en 2.37 ignoree, interface 2.44 du cache utilisee.",
            resultat.stdout,
        )
        self.assertEqual(
            self.infos_lancement(),
            {"canal": "stable", "source": "cache", "version": "2.44", "ignoree": "2.37"},
        )

    def test_copie_locale_plus_recente_est_utilisee(self):
        self.ecrire_cache("2.44")
        self.ecrire_local("2.46")
        resultat = self.lancer()

        self.assertEqual(self.gui_lance(), str(self.tmp / "fabsuite_ssh_gui.py"))
        self.assertIn("plus recente que le cache v2.44", resultat.stdout)
        self.assertEqual(
            self.infos_lancement(),
            {"canal": "stable", "source": "local", "version": "2.46", "ignoree": ""},
        )

    def test_egalite_prefere_le_cache(self):
        self.ecrire_cache("2.44")
        self.ecrire_local("2.44")
        resultat = self.lancer()

        self.assertEqual(self.gui_lance(), str(self.cache / "fabsuite_ssh_gui.py"))
        self.assertIn("identique au cache", resultat.stdout)
        self.assertEqual(self.infos_lancement()["source"], "cache")

    def test_versions_multi_chiffres_comparees_en_nombres(self):
        self.ecrire_cache("2.99")
        self.ecrire_local("2.100")
        self.lancer()
        self.assertEqual(self.gui_lance(), str(self.tmp / "fabsuite_ssh_gui.py"))
        self.assertEqual(self.infos_lancement()["version"], "2.100")

        self.ecrire_cache("2.100")
        self.ecrire_local("2.99")
        self.lancer()
        self.assertEqual(self.gui_lance(), str(self.cache / "fabsuite_ssh_gui.py"))
        self.assertEqual(self.infos_lancement()["version"], "2.100")

    def test_cache_sans_version_ignore_la_copie_locale(self):
        self.ecrire_cache(None)
        self.ecrire_local("2.37")
        resultat = self.lancer()

        self.assertEqual(self.gui_lance(), str(self.cache / "fabsuite_ssh_gui.py"))
        self.assertIn(
            "Version du cache illisible : copie locale en 2.37 ignoree",
            resultat.stdout,
        )
        self.assertEqual(
            self.infos_lancement(),
            {"canal": "stable", "source": "cache", "version": "", "ignoree": "2.37"},
        )

    def test_copie_locale_sans_version_est_ignoree(self):
        self.ecrire_cache("2.45")
        self.ecrire_local(None)
        resultat = self.lancer()

        self.assertEqual(self.gui_lance(), str(self.cache / "fabsuite_ssh_gui.py"))
        self.assertIn(
            "Copie locale sans version lisible ignoree, interface 2.45 du cache utilisee.",
            resultat.stdout,
        )
        self.assertEqual(
            self.infos_lancement(),
            {
                "canal": "stable",
                "source": "cache",
                "version": "2.45",
                "ignoree": "sans version lisible",
            },
        )

    def test_canal_beta_est_transmis_a_la_fenetre(self):
        self.ecrire_cache("2.45", branch="beta")
        self.ecrire_local("2.37")
        self.lancer(branch="beta")

        self.assertEqual(self.infos_lancement()["canal"], "beta")
        self.assertEqual(self.infos_lancement()["version"], "2.45")

    def test_copie_locale_stable_meme_version_ignoree_pour_beta(self):
        # Meme numero 2.58 sur les deux canaux : la copie locale stable doit
        # etre ignoree pour la bêta. Le canal passe avant le numero, sinon la
        # version stable masquerait la version beta.
        self.ecrire_cache("2.58", branch="beta")
        self.ecrire_local("2.58", branch="main")
        resultat = self.lancer(branch="beta")

        self.assertEqual(self.gui_lance(), str(self.cache / "fabsuite_ssh_gui.py"))
        self.assertIn(
            "Copie locale du canal stable ignoree pour le canal beta : cache utilise.",
            resultat.stdout,
        )
        self.assertEqual(
            self.infos_lancement(),
            {
                "canal": "beta",
                "source": "cache",
                "version": "2.58",
                "ignoree": "2.58 (stable)",
            },
        )

    def test_cache_beta_gagne_sur_copie_locale_stable(self):
        self.ecrire_cache("2.58", branch="beta")
        self.ecrire_local("2.50", branch="main")
        resultat = self.lancer(branch="beta")

        self.assertEqual(self.gui_lance(), str(self.cache / "fabsuite_ssh_gui.py"))
        self.assertIn(
            "Copie locale du canal stable ignoree pour le canal beta : cache utilise.",
            resultat.stdout,
        )
        self.assertEqual(
            self.infos_lancement(),
            {
                "canal": "beta",
                "source": "cache",
                "version": "2.58",
                "ignoree": "2.50 (stable)",
            },
        )
