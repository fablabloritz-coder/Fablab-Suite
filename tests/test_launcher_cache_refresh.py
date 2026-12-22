"""Tests du rafraichissement du cache du lanceur par canal (schema 65).

A chaque lancement, sans dependre de `-Update` ni d'une empreinte deja posee,
le lanceur compare la version et l'empreinte de `web/index.html` du bon canal
avec le cache local. Un numero identique sur `main` et `beta` ne masque donc
plus l'autre canal.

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
        f"<span>interface v{version} &middot; 20/12/2026</span>{extra}\n"
        "</body></html>\n"
    )


@unittest.skipUnless(PWSH, "pwsh absent : rafraichissement du cache non execute")
class RafraichissementCacheTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.localappdata = self.tmp / "localappdata"
        self.localappdata.mkdir()
        self.webroot = self.tmp / "web"
        self.webroot.mkdir()
        self.cache = self.localappdata / "FabSuite" / "ssh-gui"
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

    def lancer(self, canal="main", base=None, update=True, exiger_succes=True):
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
            "-RefreshOnly",
        ]
        if update:
            commande.append("-Update")
        env = os.environ.copy()
        env["LOCALAPPDATA"] = str(self.localappdata)
        # Aucun Python ni Git : -RefreshOnly doit s'arreter avant leur lecture.
        env["PATH"] = ""
        resultat = subprocess.run(
            commande,
            cwd=str(self.tmp),
            capture_output=True,
            text=True,
            timeout=120,
            env=env,
        )
        if exiger_succes:
            self.assertEqual(
                resultat.returncode, 0, resultat.stdout + resultat.stderr
            )
        return resultat

    def manifeste(self):
        return json.loads(
            (self.cache / "cache-manifest.json").read_text(encoding="utf-8-sig")
        )

    def test_presence_pwsh_et_script(self):
        self.assertIn("$cacheSchemaVersion = 65", self.script_text)
        self.assertEqual(self.script_text.count("Get-RemoteInterface -Base"), 1)
        self.assertIn("[switch]$RefreshOnly", self.script_text)
        self.assertIn("if ($RefreshOnly)", self.script_text)

    def test_premier_telechargement_ecrit_version_empreinte_et_canal(self):
        resultat = self.lancer("main")
        self.assertIn("Mise a jour du cache GUI", resultat.stdout)
        manifeste = self.manifeste()
        self.assertEqual(manifeste["schema_version"], 65)
        self.assertEqual(manifeste["channel"], "stable")
        self.assertEqual(manifeste["version"], "2.58")
        self.assertEqual(manifeste["raw_base"], self.base("main"))
        self.assertEqual(
            manifeste["interface_sha256"],
            hashlib.sha256(
                (self.webroot / "main" / "web" / "index.html").read_bytes()
            ).hexdigest(),
        )
        self.assertTrue(manifeste["fingerprint"])
        self.assertEqual(
            (self.cache / "fabsuite_ssh_gui.py").read_text(encoding="utf-8"),
            "main:fabsuite_ssh_gui.py\n",
        )

    def test_cache_a_jour_ne_telecharge_pas(self):
        self.lancer("main")
        _Handler.requetes = []
        # Sans -Update : la verification distante a lieu quand meme, une fois.
        resultat = self.lancer("main", update=False)
        self.assertNotIn("Mise a jour du cache GUI", resultat.stdout)
        self.assertIn("Cache deja pret", resultat.stdout)
        self.assertEqual(self.manifeste()["version"], "2.58")
        self.assertEqual(
            _Handler.requetes.count("/main/web/index.html"),
            1,
            _Handler.requetes,
        )

    def test_distant_plus_recent_sans_update_rafraichit(self):
        self.lancer("main")
        # Cache a jour et complet, mais le distant passe a 2.59 : le lancement
        # suivant, meme sans -Update, doit telecharger la nouvelle version.
        self.ecrire_index("main", index_html("2.59"))
        resultat = self.lancer("main", update=False)
        self.assertIn("Mise a jour du cache GUI", resultat.stdout)
        self.assertEqual(self.manifeste()["version"], "2.59")

    def test_meme_version_empreinte_differente_rafraichit(self):
        self.lancer("main")
        self.ecrire_index("main", index_html("2.58", "<!-- correctif -->"))
        resultat = self.lancer("main")
        self.assertIn("Mise a jour du cache GUI", resultat.stdout)
        manifeste = self.manifeste()
        self.assertEqual(manifeste["version"], "2.58")
        self.assertEqual(
            manifeste["interface_sha256"],
            hashlib.sha256(
                (self.webroot / "main" / "web" / "index.html").read_bytes()
            ).hexdigest(),
        )
        self.assertIn(
            "correctif",
            (self.cache / "web" / "index.html").read_text(encoding="utf-8"),
        )

    def test_nouvelle_version_rafraichit(self):
        self.lancer("main")
        self.ecrire_index("main", index_html("2.59"))
        resultat = self.lancer("main")
        self.assertIn("Mise a jour du cache GUI", resultat.stdout)
        self.assertEqual(self.manifeste()["version"], "2.59")

    def test_cache_main_remplace_quand_le_canal_installe_est_beta(self):
        self.lancer("main")
        self.assertEqual(self.manifeste()["channel"], "stable")
        # Meme numero 2.58 sur les deux canaux : le canal et l'empreinte
        # forcent le rafraichissement depuis beta.
        resultat = self.lancer("beta")
        self.assertIn("Mise a jour du cache GUI", resultat.stdout)
        self.assertIn("canal", resultat.stdout)
        manifeste = self.manifeste()
        self.assertEqual(manifeste["channel"], "beta")
        self.assertEqual(manifeste["raw_base"], self.base("beta"))
        self.assertEqual(manifeste["version"], "2.58")
        self.assertIn(
            "carte Keycloak",
            (self.cache / "web" / "index.html").read_text(encoding="utf-8"),
        )

    def test_fichier_dans_sous_dossier_du_cache_est_telecharge(self):
        resultat = self.lancer("beta")
        self.assertIn(
            "Telechargement: keycloak/docker-compose.keycloak.yml", resultat.stdout
        )
        chemin = self.cache / "keycloak" / "docker-compose.keycloak.yml"
        self.assertTrue(chemin.is_file())
        self.assertEqual(
            chemin.read_text(encoding="utf-8"),
            "beta:keycloak/docker-compose.keycloak.yml\n",
        )
        self.assertEqual(self.manifeste()["schema_version"], 65)
        self.assertEqual(self.manifeste()["file_count"], len(self.fichiers))

    def test_raccourci_scriptblock_accepte_le_lanceur_sans_bom(self):
        # Le raccourci Bureau execute le script brut via [scriptblock]::Create.
        # Un BOM UTF-8 au debut du script casse le bloc param : ce test suit
        # exactement ce chemin, sans passer par -File.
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
        env = os.environ.copy()
        env["LOCALAPPDATA"] = str(self.localappdata)
        env["PATH"] = ""
        resultat = subprocess.run(
            commande,
            cwd=str(self.tmp),
            capture_output=True,
            text=True,
            timeout=120,
            env=env,
        )
        self.assertEqual(
            resultat.returncode, 0, resultat.stdout + resultat.stderr
        )
        self.assertTrue(
            (self.cache / "keycloak" / "docker-compose.keycloak.yml").is_file()
        )
        self.assertEqual(self.manifeste()["schema_version"], 65)

    @unittest.skipIf(os.name == "nt", "script python factice POSIX")
    def test_code_retour_python_non_nul_affiche_erreur_sans_pause(self):
        self.lancer("beta")
        fakebin = self.tmp / "fakebin"
        fakebin.mkdir()
        faux_python = fakebin / "python"
        faux_python.write_text("#!/bin/sh\nexit 42\n", encoding="utf-8")
        faux_python.chmod(0o755)
        env = os.environ.copy()
        env["LOCALAPPDATA"] = str(self.localappdata)
        env["PATH"] = str(fakebin)
        commande = [
            PWSH,
            "-NoProfile",
            "-File",
            str(SCRIPT),
            "-Branch",
            "beta",
            "-RawBase",
            self.base("beta"),
            "-Update",
        ]
        resultat = subprocess.run(
            commande,
            cwd=str(self.tmp),
            capture_output=True,
            text=True,
            timeout=120,
            env=env,
        )
        self.assertEqual(resultat.returncode, 42)
        sortie = resultat.stdout + resultat.stderr
        self.assertIn("[ERREUR]", sortie)
        self.assertIn("code 42", sortie)
        self.assertNotIn("Appuie sur Entree", sortie)

    def test_fichier_sous_dossier_absent_message_clair_sans_pause(self):
        (self.webroot / "beta" / "keycloak" / "docker-compose.keycloak.yml").unlink()
        resultat = self.lancer("beta", exiger_succes=False)
        self.assertNotEqual(resultat.returncode, 0)
        sortie = resultat.stdout + resultat.stderr
        self.assertIn("[ERREUR]", sortie)
        self.assertIn("keycloak/docker-compose.keycloak.yml", sortie)
        self.assertIn("telechargement impossible", sortie)
        # Sortie redirigee : le lanceur ne doit jamais attendre une touche.
        self.assertNotIn("Appuie sur Entree", sortie)

    def test_verification_distante_impossible_garde_le_cache(self):
        self.lancer("beta")
        avant = self.manifeste()
        # Meme adresse de canal, serveur coupe : la verification distante
        # echoue et le lanceur demarre sur le cache local, en le disant clair.
        self.serveur.shutdown()
        self.serveur.server_close()
        resultat = self.lancer("beta", update=False)
        self.assertIn("Verification distante impossible", resultat.stdout)
        self.assertIn("Derniere version non reconnue", resultat.stdout)
        self.assertIn("interface v2.58", resultat.stdout)
        self.assertNotIn("Mise a jour du cache GUI", resultat.stdout)
        self.assertEqual(self.manifeste(), avant)

    def test_distant_injoignable_sans_cache_echoue_clairement(self):
        self.serveur.shutdown()
        self.serveur.server_close()
        resultat = self.lancer("beta", update=False, exiger_succes=False)
        sortie = resultat.stdout + resultat.stderr
        self.assertNotEqual(resultat.returncode, 0)
        self.assertIn("Verification distante impossible", sortie)
        self.assertIn("Aucun cache local utilisable", sortie)
        self.assertIn("canal", sortie)
        self.assertNotIn("Cache du lanceur a jour", sortie)

    def test_distant_injoignable_avec_cache_autre_canal_refuse(self):
        self.lancer("main")
        avant = self.manifeste()
        self.serveur.shutdown()
        self.serveur.server_close()
        resultat = self.lancer("beta", update=False, exiger_succes=False)
        sortie = resultat.stdout + resultat.stderr
        self.assertNotEqual(resultat.returncode, 0)
        self.assertIn("Verification distante impossible", sortie)
        self.assertIn("Aucun cache local utilisable", sortie)
        self.assertIn("cache du canal stable", sortie)
        self.assertEqual(self.manifeste(), avant)


class LanceurSansBomTest(unittest.TestCase):
    def test_lanceur_sans_bom_et_ascii_pour_scriptblock(self):
        raw = SCRIPT.read_bytes()
        self.assertFalse(
            raw.startswith(b"\xef\xbb\xbf"),
            "Le lanceur ne doit pas commencer par un BOM UTF-8 : "
            "[scriptblock]::Create casse alors le bloc param.",
        )
        raw.decode("ascii")
        texte = raw.decode("utf-8")
        self.assertIn("Show-ErreurLanceur", texte)
        self.assertIn("Le GUI s'est arrete", texte)
        self.assertIn("trap {", texte)
        self.assertIn("[Console]::IsOutputRedirected", texte)
        self.assertIn("Read-Host", texte)


if __name__ == "__main__":
    unittest.main()
