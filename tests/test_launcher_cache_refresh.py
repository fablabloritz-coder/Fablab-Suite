"""Tests du lanceur sans cache persistant (interface v2.70).

En ligne, le lanceur telecharge TOUJOURS l'interface du canal installe dans un
dossier temporaire neuf, verifie la version et l'empreinte, puis supprime le
dossier a la sortie. Le seul repli conserve est le secours hors ligne
`secours-hors-ligne`, jamais lu quand GitHub repond.

Ces tests executent le vrai script sous `pwsh` contre un serveur HTTP local :
aucun acces reseau externe. L'environnement de build Windows n'a pas `pwsh` :
la semantique PowerShell est verifiee sous Linux (comme les autres tests du
lanceur).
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
    requetes = []

    def log_message(self, *args):
        pass

    def do_GET(self):
        type(self).requetes.append(self.path)
        return super().do_GET()

    def guess_type(self, path):
        if str(path).endswith(".ps1"):
            return "text/plain"
        return super().guess_type(path)


def index_html(version, extra=""):
    return (
        "<!DOCTYPE html>\n<html><body>\n"
        f"<span>interface v{version} &middot; 27/12/2026</span>{extra}\n"
        "</body></html>\n"
    )


@unittest.skipUnless(PWSH, "pwsh absent : lanceur non execute")
class LanceurSansCacheTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.localappdata = self.tmp / "localappdata"
        self.localappdata.mkdir()
        self.tempdir = self.tmp / "temp"
        self.tempdir.mkdir()
        self.webroot = self.tmp / "web"
        self.webroot.mkdir()
        self.app_root = self.localappdata / "FabSuite"
        self.fallback = self.app_root / "secours-hors-ligne"
        self.legacy_cache = self.app_root / "ssh-gui"
        self.legacy_workspace = self.app_root / "workspace"
        _Handler.requetes = []

        self.script_text = SCRIPT.read_text(encoding="utf-8-sig")
        self.obligatoires = liste_tableau(self.script_text, "requiredFiles")
        self.optionnels = liste_tableau(self.script_text, "optionalFiles")
        self.fichiers = self.obligatoires + self.optionnels
        schema = re.search(r"\$cacheSchemaVersion\s*=\s*(\d+)", self.script_text)
        self.assertIsNotNone(schema)
        self.schema = int(schema.group(1))

        for canal in ("main", "beta"):
            for rel in self.optionnels:
                self.ecrire_fichier(canal, rel, f"{canal}:{rel}\n")
            self.ecrire_index("main", index_html("2.58"))
            self.ecrire_index(
                "beta", index_html("2.58", "<!-- canal beta, carte Keycloak -->")
            )

        self.serveur = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            lambda *args, **kwargs: _Handler(
                *args, directory=str(self.webroot), **kwargs
            ),
        )
        self.port = self.serveur.server_address[1]
        self.thread = threading.Thread(target=self.serveur.serve_forever, daemon=True)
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

    def ecrire_fichier(self, canal, rel, contenu):
        chemin = self.webroot / canal / rel
        chemin.parent.mkdir(parents=True, exist_ok=True)
        chemin.write_text(contenu, encoding="utf-8")

    def ecrire_index(self, canal, contenu):
        for rel in self.fichiers:
            if rel != "web/index.html":
                self.ecrire_fichier(canal, rel, f"{canal}:{rel}\n")
        self.ecrire_fichier(canal, "web/index.html", contenu)

    def base(self, canal):
        return f"http://127.0.0.1:{self.port}/{canal}"

    def env_base(self, path=None):
        env = os.environ.copy()
        env["LOCALAPPDATA"] = str(self.localappdata)
        env["TMPDIR"] = str(self.tempdir)
        env["TMP"] = str(self.tempdir)
        env["TEMP"] = str(self.tempdir)
        if path is not None:
            env["PATH"] = path
        return env

    def lancer(
        self,
        canal="main",
        base=None,
        update=True,
        refresh=True,
        offline=False,
        exiger_succes=True,
        path="",
    ):
        branche = "beta" if canal == "beta" else "main"
        commande = [
            PWSH,
            "-NoProfile",
            "-File",
            str(SCRIPT),
            "-Branch",
            branche,
            "-RawBase",
            base or self.base(canal),
        ]
        if refresh:
            commande.append("-RefreshOnly")
        if update:
            commande.append("-Update")
        if offline:
            commande.append("-Offline")
        resultat = subprocess.run(
            commande,
            cwd=str(self.tmp),
            capture_output=True,
            text=True,
            timeout=120,
            env=self.env_base(path),
        )
        if exiger_succes:
            self.assertEqual(
                resultat.returncode, 0, resultat.stdout + resultat.stderr
            )
        return resultat

    def manifeste_secours(self):
        return json.loads(
            (self.fallback / "secours.json").read_text(encoding="utf-8-sig")
        )

    def test_presence_pwsh_et_script(self):
        self.assertIn("$cacheSchemaVersion = 71", self.script_text)
        self.assertEqual(self.script_text.count("Get-RemoteInterface -Base"), 1)
        self.assertIn("[switch]$RefreshOnly", self.script_text)
        self.assertIn("[switch]$Offline", self.script_text)
        self.assertIn('"secours-hors-ligne"', self.script_text)
        self.assertIn("if ($RefreshOnly)", self.script_text)

    def test_lancement_en_ligne_telecharge_et_ne_cree_aucun_cache_persistant(self):
        resultat = self.lancer("main")
        self.assertIn("Telechargement de l'interface", resultat.stdout)
        self.assertIn("Interface v2.58 telechargee et verifiee", resultat.stdout)
        self.assertIn("Interface du lanceur telechargee", resultat.stdout)

        self.assertFalse(self.legacy_cache.exists())
        manifests = list(self.app_root.glob("**/cache-manifest.json"))
        self.assertEqual(manifests, [], "aucun ancien cache ne doit etre recree")

        manifeste = self.manifeste_secours()
        self.assertEqual(manifeste["schema_version"], 71)
        self.assertEqual(manifeste["channel"], "stable")
        self.assertEqual(manifeste["version"], "2.58")
        self.assertEqual(
            manifeste["interface_sha256"],
            hashlib.sha256(
                (self.webroot / "main" / "web" / "index.html").read_bytes()
            ).hexdigest(),
        )
        self.assertTrue((self.fallback / "web" / "index.html").is_file())
        self.assertTrue((self.fallback / "run_fabsuite_ssh.ps1").is_file())
        self.assertIn(
            "interface v2.58",
            (self.fallback / "web" / "index.html").read_text(encoding="utf-8"),
        )
        self.assertEqual(list(self.tempdir.glob("FabSuite-lancement-*")), [])

    def test_chaque_lancement_retelecharge_meme_si_le_secours_existe(self):
        self.lancer("main")
        _Handler.requetes = []
        resultat = self.lancer("main", update=False)
        self.assertIn("Telechargement de l'interface", resultat.stdout)
        self.assertIn("Telechargement: fabsuite_ssh_gui.py", resultat.stdout)
        self.assertIn("/main/fabsuite_ssh_gui.py", _Handler.requetes)
        self.assertIn("/main/web/index.html", _Handler.requetes)
        self.assertGreaterEqual(
            len(_Handler.requetes), len(self.fichiers) + 1, _Handler.requetes
        )
        self.assertEqual(self.manifeste_secours()["version"], "2.58")

    def test_nouvelle_version_distante_remplace_le_secours(self):
        self.lancer("main")
        self.ecrire_index("main", index_html("2.59"))
        resultat = self.lancer("main")
        self.assertIn("Interface v2.59 telechargee et verifiee", resultat.stdout)
        self.assertEqual(self.manifeste_secours()["version"], "2.59")
        self.assertIn(
            "interface v2.59",
            (self.fallback / "web" / "index.html").read_text(encoding="utf-8"),
        )

    def test_meme_version_sur_deux_canaux_suit_le_canal_demande(self):
        self.lancer("main")
        self.assertEqual(self.manifeste_secours()["channel"], "stable")
        resultat = self.lancer("beta")
        self.assertIn("Interface v2.58 telechargee et verifiee (canal", resultat.stdout)
        manifeste = self.manifeste_secours()
        self.assertEqual(manifeste["channel"], "beta")
        self.assertEqual(manifeste["version"], "2.58")
        self.assertIn(
            "carte Keycloak",
            (self.fallback / "web" / "index.html").read_text(encoding="utf-8"),
        )

    def test_ancien_cache_et_workspace_locaux_sont_supprimes(self):
        self.legacy_cache.mkdir(parents=True)
        (self.legacy_cache / "web").mkdir()
        (self.legacy_cache / "web" / "index.html").write_text(
            "interface v2.1", encoding="utf-8"
        )
        (self.legacy_cache / "cache-manifest.json").write_text(
            json.dumps({"version": "2.1", "channel": "stable"}), encoding="utf-8"
        )
        self.legacy_workspace.mkdir(parents=True)
        (self.legacy_workspace / "README.md").write_text("vieux clone", encoding="utf-8")

        resultat = self.lancer("main")
        self.assertFalse(self.legacy_cache.exists())
        self.assertFalse(self.legacy_workspace.exists())
        self.assertEqual(self.manifeste_secours()["version"], "2.58")
        self.assertNotIn("interface v2.1", resultat.stdout)

    def test_hors_ligne_utilise_le_secours_et_le_dit_clairement(self):
        self.lancer("main")
        self.serveur.shutdown()
        self.serveur.server_close()
        resultat = self.lancer("main", update=False)
        sortie = resultat.stdout + resultat.stderr
        self.assertIn("Pas de reseau", sortie)
        self.assertIn("interface locale v2.58 utilisee", sortie)
        self.assertIn("non verifiee", sortie)
        self.assertIn("Interface locale du lanceur utilisee", sortie)
        self.assertNotIn("telechargee et verifiee", sortie)
        self.assertEqual(self.manifeste_secours()["version"], "2.58")

    def test_mode_offline_explicite_ne_tente_pas_le_reseau(self):
        self.lancer("main")
        self.serveur.shutdown()
        self.serveur.server_close()
        resultat = self.lancer("main", update=False, offline=True)
        sortie = resultat.stdout + resultat.stderr
        self.assertIn("Pas de reseau : interface locale v2.58 utilisee", sortie)
        self.assertIn("non verifiee", sortie)

    def test_hors_ligne_sans_secours_echoue_clairement(self):
        self.serveur.shutdown()
        self.serveur.server_close()
        resultat = self.lancer("beta", update=False, exiger_succes=False)
        sortie = resultat.stdout + resultat.stderr
        self.assertNotEqual(resultat.returncode, 0)
        self.assertIn("[ERREUR]", sortie)
        self.assertIn("Pas de reseau", sortie)
        self.assertIn("aucun secours local utilisable", sortie)
        self.assertIn("absent", sortie)
        self.assertNotIn("Appuie sur Entree", sortie)

    def test_hors_ligne_secours_autre_canal_refuse(self):
        self.lancer("main")
        self.serveur.shutdown()
        self.serveur.server_close()
        resultat = self.lancer("beta", update=False, exiger_succes=False)
        sortie = resultat.stdout + resultat.stderr
        self.assertNotEqual(resultat.returncode, 0)
        self.assertIn("Pas de reseau", sortie)
        self.assertIn("secours local du canal stable au lieu du canal beta", sortie)

    def test_secours_sans_canal_refuse_hors_ligne(self):
        self.lancer("main")
        manifeste = self.manifeste_secours()
        manifeste.pop("channel", None)
        (self.fallback / "secours.json").write_text(
            json.dumps(manifeste), encoding="utf-8-sig"
        )
        resultat = self.lancer("main", update=False, offline=True, exiger_succes=False)
        sortie = resultat.stdout + resultat.stderr
        self.assertNotEqual(resultat.returncode, 0)
        self.assertIn("aucun secours local utilisable", sortie)
        self.assertIn("(canal)", sortie)

    def test_secours_incomplet_sans_module_optionnel_refuse(self):
        self.lancer("main")
        (self.fallback / "deploy_core" / "models.py").unlink()
        resultat = self.lancer("main", update=False, offline=True, exiger_succes=False)
        sortie = resultat.stdout + resultat.stderr
        self.assertNotEqual(resultat.returncode, 0)
        self.assertIn("aucun secours local utilisable", sortie)
        self.assertIn("(incomplet)", sortie)

    def test_secours_ancien_schema_refuse_hors_ligne(self):
        self.lancer("main")
        manifeste = self.manifeste_secours()
        manifeste["schema_version"] = 60
        (self.fallback / "secours.json").write_text(
            json.dumps(manifeste), encoding="utf-8-sig"
        )
        resultat = self.lancer("main", update=False, offline=True, exiger_succes=False)
        sortie = resultat.stdout + resultat.stderr
        self.assertNotEqual(resultat.returncode, 0)
        self.assertIn("schema", sortie)

    def test_fichier_obligatoire_absent_nettoie_le_temporaire_et_explique(self):
        (self.webroot / "beta" / "keycloak" / "docker-compose.keycloak.yml").unlink()
        resultat = self.lancer("beta", update=False, exiger_succes=False)
        sortie = resultat.stdout + resultat.stderr
        self.assertNotEqual(resultat.returncode, 0)
        self.assertIn("[ERREUR]", sortie)
        self.assertIn("keycloak/docker-compose.keycloak.yml", sortie)
        self.assertIn("telechargement impossible", sortie)
        self.assertNotIn("Appuie sur Entree", sortie)
        self.assertFalse(self.legacy_cache.exists())
        self.assertEqual(list(self.tempdir.glob("FabSuite-lancement-*")), [])

    def test_fichier_distant_absent_apres_un_succes_bascule_sur_le_secours(self):
        self.lancer("beta")
        (self.webroot / "beta" / "keycloak" / "docker-compose.keycloak.yml").unlink()
        resultat = self.lancer("beta", update=False)
        sortie = resultat.stdout + resultat.stderr
        self.assertIn("Interface distante indisponible", sortie)
        self.assertIn("interface locale v2.58 utilisee", sortie)
        self.assertIn("non verifiee", sortie)
        self.assertNotIn("Pas de reseau", sortie)
        self.assertEqual(list(self.tempdir.glob("FabSuite-lancement-*")), [])

    @unittest.skipIf(os.name == "nt", "stub python POSIX")
    def test_gui_lance_dans_un_temporaire_puis_dossier_supprime(self):
        fakebin = self.tmp / "fakebin"
        fakebin.mkdir()
        faux_python = fakebin / "python"
        args_log = self.tmp / "args.txt"
        launch_log = self.tmp / "launch.txt"
        faux_python.write_text(
            "#!/bin/sh\n"
            'printf "%s\\n" "$@" > "$ARGS_LOG"\n'
            'if [ -f "$1" ]; then echo present > "$EXIST_LOG"; else echo absent > "$EXIST_LOG"; fi\n'
            'printf "%s|%s|%s\\n" "$FABSUITE_LAUNCH_CHANNEL" "$FABSUITE_LAUNCH_SOURCE" '
            '"$FABSUITE_LAUNCH_VERSION" > "$LAUNCH_LOG"\n'
            "exit 0\n",
            encoding="utf-8",
        )
        faux_python.chmod(0o755)
        env = self.env_base(str(fakebin))
        env["ARGS_LOG"] = str(args_log)
        env["LAUNCH_LOG"] = str(launch_log)
        env["EXIST_LOG"] = str(self.tmp / "exist.txt")
        resultat = subprocess.run(
            [
                PWSH, "-NoProfile", "-File", str(SCRIPT),
                "-Branch", "main", "-RawBase", self.base("main"), "-Update",
            ],
            cwd=str(self.tmp),
            capture_output=True,
            text=True,
            timeout=120,
            env=env,
        )
        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
        gui = Path(args_log.read_text(encoding="utf-8").strip())
        self.assertEqual(gui.name, "fabsuite_ssh_gui.py")
        self.assertTrue(gui.parent.name.startswith("FabSuite-lancement-"))
        self.assertEqual((self.tmp / "exist.txt").read_text().strip(), "present")
        self.assertFalse(gui.parent.exists(), "le dossier temporaire doit etre supprime")
        self.assertEqual(
            launch_log.read_text(encoding="utf-8").strip(),
            "stable|telecharge|2.58",
        )
        self.assertFalse(self.legacy_cache.exists())
        self.assertTrue((self.fallback / "secours.json").is_file())

    @unittest.skipIf(os.name == "nt", "stub python POSIX")
    def test_hors_ligne_lance_le_secours_avec_source_offline(self):
        fakebin = self.tmp / "fakebin"
        fakebin.mkdir()
        faux_python = fakebin / "python"
        args_log = self.tmp / "args.txt"
        launch_log = self.tmp / "launch.txt"
        faux_python.write_text(
            "#!/bin/sh\n"
            'printf "%s\\n" "$@" > "$ARGS_LOG"\n'
            'printf "%s|%s|%s\\n" "$FABSUITE_LAUNCH_CHANNEL" "$FABSUITE_LAUNCH_SOURCE" '
            '"$FABSUITE_LAUNCH_VERSION" > "$LAUNCH_LOG"\n'
            "exit 0\n",
            encoding="utf-8",
        )
        faux_python.chmod(0o755)
        # Premier lancement en ligne : cree le secours.
        self.lancer("main", path=str(fakebin))
        env = self.env_base(str(fakebin))
        env["ARGS_LOG"] = str(args_log)
        env["LAUNCH_LOG"] = str(launch_log)
        self.serveur.shutdown()
        self.serveur.server_close()
        resultat = subprocess.run(
            [PWSH, "-NoProfile", "-File", str(SCRIPT), "-RawBase", self.base("main")],
            cwd=str(self.tmp),
            capture_output=True,
            text=True,
            timeout=120,
            env=env,
        )
        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
        sortie = resultat.stdout + resultat.stderr
        self.assertIn("Pas de reseau : interface locale v2.58 utilisee", sortie)
        gui = Path(args_log.read_text(encoding="utf-8").strip())
        self.assertEqual(gui.parent.name, "secours-hors-ligne")
        self.assertTrue(gui.is_file())
        self.assertEqual(
            launch_log.read_text(encoding="utf-8").strip(),
            "stable|offline|2.58",
        )

    @unittest.skipIf(os.name == "nt", "script python factice POSIX")
    def test_code_retour_python_non_nul_affiche_erreur_sans_pause(self):
        fakebin = self.tmp / "fakebin"
        fakebin.mkdir()
        faux_python = fakebin / "python"
        faux_python.write_text("#!/bin/sh\nexit 42\n", encoding="utf-8")
        faux_python.chmod(0o755)
        resultat = subprocess.run(
            [
                PWSH, "-NoProfile", "-File", str(SCRIPT),
                "-Branch", "main", "-RawBase", self.base("main"), "-Update",
            ],
            cwd=str(self.tmp),
            capture_output=True,
            text=True,
            timeout=120,
            env=self.env_base(str(fakebin)),
        )
        self.assertEqual(resultat.returncode, 42)
        sortie = resultat.stdout + resultat.stderr
        self.assertIn("[ERREUR]", sortie)
        self.assertIn("code 42", sortie)
        self.assertNotIn("Appuie sur Entree", sortie)
        self.assertEqual(list(self.tempdir.glob("FabSuite-lancement-*")), [])

    def test_raccourci_scriptblock_accepte_le_lanceur_sans_bom(self):
        self.ecrire_fichier(
            "beta", "run_fabsuite_ssh.ps1", SCRIPT.read_text(encoding="utf-8")
        )
        url = f"{self.base('beta')}/run_fabsuite_ssh.ps1"
        commande = [
            PWSH,
            "-NoProfile",
            "-Command",
            (
                f"& ([scriptblock]::Create((Invoke-RestMethod '{url}'))) "
                f"-Branch beta -RawBase '{self.base('beta')}' -Update -RefreshOnly"
            ),
        ]
        resultat = subprocess.run(
            commande,
            cwd=str(self.tmp),
            capture_output=True,
            text=True,
            timeout=120,
            env=self.env_base(""),
        )
        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
        self.assertEqual(self.manifeste_secours()["channel"], "beta")
        self.assertTrue(
            (self.fallback / "keycloak" / "docker-compose.keycloak.yml").is_file()
        )


if __name__ == "__main__":
    unittest.main()
