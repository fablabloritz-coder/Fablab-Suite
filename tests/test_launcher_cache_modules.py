"""Tests : le lanceur PowerShell telecharge tous les modules racine du GUI.

`run_fabsuite_ssh.ps1` telecharge a chaque lancement `fabsuite_ssh_gui.py` et
ses modules dans un dossier temporaire, verifie l'interface, puis supprime ce
dossier. Un module racine importe par le GUI mais absent de `$requiredFiles` /
`$optionalFiles` fait echouer le lanceur sur `ModuleNotFoundError` avant
l'ouverture de la fenetre : c'est ce qui s'est produit avec
`fabsuite_health.py`.

Ces tests lisent les listes telles qu'elles sont ecrites dans le script (pas une
copie) et les comparent aux imports de premier niveau de `fabsuite_ssh_gui.py`.
"""

import ast
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "run_fabsuite_ssh.ps1"
GUI = ROOT / "fabsuite_ssh_gui.py"


def liste_tableau(script, nom):
    """Entrees d'un tableau `$nom = @(\"a\", \"b\")` du script PowerShell."""
    bloc = re.search(r"\$" + nom + r"\s*=\s*@\((.*?)\)", script, re.S)
    if bloc is None:
        raise AssertionError("Tableau $" + nom + " introuvable dans " + SCRIPT.name)
    return re.findall(r'"([^"]+)"', bloc.group(1))


def imports_premier_niveau(chemin):
    """Modules importes au chargement du fichier (hors fonctions et classes)."""
    arbre = ast.parse(chemin.read_text(encoding="utf-8"))
    modules = []
    for noeud in arbre.body:
        if isinstance(noeud, ast.Import):
            modules.extend(alias.name for alias in noeud.names)
        elif isinstance(noeud, ast.ImportFrom) and noeud.level == 0 and noeud.module:
            modules.append(noeud.module)
    return modules


def fichiers_installateur(source_gui):
    """Fichiers envoyes par `_installer_local_files()` dans fabsuite_ssh_gui.py."""
    bloc = re.search(
        r"def _installer_local_files\(self\):(.*?)(?=\n    def )", source_gui, re.S
    )
    if bloc is None:
        raise AssertionError("methode _installer_local_files introuvable")
    return re.findall(r'_resolve_local_installer_file\(\s*"([^"]+)"', bloc.group(1))


class CacheModulesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.script = SCRIPT.read_text(encoding="utf-8-sig")
        cls.obligatoires = liste_tableau(cls.script, "requiredFiles")
        cls.optionnels = liste_tableau(cls.script, "optionalFiles")
        cls.source_gui = GUI.read_text(encoding="utf-8")
        # Modules installes par `_ensure_package` : ils ne viennent pas du cache.
        cls.auto_installes = set(
            re.findall(r'_ensure_package\(\s*["\']([^"\']+)', cls.source_gui)
        )
        stdlib = getattr(sys, "stdlib_module_names", frozenset())
        cls.modules_racine = sorted(
            {
                module.split(".")[0]
                for module in imports_premier_niveau(GUI)
                if module.split(".")[0] not in stdlib
                and module.split(".")[0] not in cls.auto_installes
            }
        )

    def test_extraction_trouve_les_modules_racine(self):
        self.assertIn("deploy_core", self.modules_racine)
        self.assertIn("fabsuite_health", self.modules_racine)
        self.assertNotIn("eel", self.modules_racine)
        self.assertNotIn("paramiko", self.modules_racine)

    def test_chaque_module_racine_est_dans_le_telechargement(self):
        fichiers = self.obligatoires + self.optionnels
        oublies = [
            module
            for module in self.modules_racine
            if not any(
                entree in fichiers
                for entree in (module + ".py", module + "/__init__.py")
            )
        ]
        self.assertEqual(
            oublies,
            [],
            "Module(s) racine importe(s) par fabsuite_ssh_gui.py mais absent(s) "
            "de $requiredFiles / $optionalFiles de run_fabsuite_ssh.ps1 : "
            + ", ".join(oublies),
        )

    def test_fabsuite_health_est_un_fichier_obligatoire(self):
        # Le GUI ne demarre pas sans lui : il ne doit pas etre optionnel.
        self.assertIn("fabsuite_health.py", self.obligatoires)
        self.assertNotIn("fabsuite_health.py", self.optionnels)

    def test_les_fichiers_obligatoires_existent_dans_le_depot(self):
        absents = [rel for rel in self.obligatoires if not (ROOT / rel).is_file()]
        self.assertEqual(absents, [], "Fichier(s) obligatoire(s) inexistant(s) : " + ", ".join(absents))

    def test_schema_de_cache_incremente(self):
        import fabsuite_modes
        import fabsuite_ssh_gui

        schema = re.search(r"\$cacheSchemaVersion\s*=\s*(\d+)", self.script)
        self.assertIsNotNone(schema, "$cacheSchemaVersion introuvable")
        self.assertEqual(int(schema.group(1)), 71)
        self.assertEqual(fabsuite_modes.CACHE_SCHEMA_LANCEUR, 71)
        self.assertEqual(fabsuite_ssh_gui.CACHE_SCHEMA_LANCEUR, 71)

    def test_chaque_fichier_installateur_est_dans_le_cache(self):
        # Le mode simple envoie ces fichiers au serveur : un fichier absent du
        # cache Windows (requis ou optionnel) fait echouer l'etape « Envoyer
        # les fichiers » avec « Fichier local manquant ».
        fichiers = fichiers_installateur(self.source_gui)
        self.assertIn("suite_entretien.py", fichiers)
        cache = self.obligatoires + self.optionnels
        oublies = [nom for nom in fichiers if nom not in cache]
        self.assertEqual(
            oublies,
            [],
            "Fichier(s) de _installer_local_files() absent(s) de "
            "$requiredFiles / $optionalFiles de run_fabsuite_ssh.ps1 : "
            + ", ".join(oublies),
        )

    def test_suite_entretien_est_un_fichier_obligatoire(self):
        # envoye au serveur avec le helper : il doit etre dans le cache.
        self.assertIn("suite_entretien.py", self.obligatoires)
        self.assertNotIn("suite_entretien.py", self.optionnels)

    def test_suite_admin_est_un_fichier_obligatoire(self):
        # Le GUI l'envoie au serveur avant reset-suite-admin : sans lui dans
        # le cache, la mise a jour du module distant ne peut pas partir.
        self.assertIn("suite_admin.py", self.obligatoires)
        self.assertNotIn("suite_admin.py", self.optionnels)

    def test_suite_backup_est_un_fichier_obligatoire(self):
        # Le GUI l'envoie au serveur avec le helper : il doit etre dans le cache.
        self.assertIn("suite_backup.py", self.obligatoires)
        self.assertNotIn("suite_backup.py", self.optionnels)

    def test_plus_de_cache_persistant_dans_le_lanceur(self):
        self.assertNotIn("cache-manifest.json", self.script)
        self.assertNotIn("$missingFiles", self.script)
        self.assertNotIn("Le GUI necessite", self.script)
        self.assertNotIn("absent(s) du cache", self.script)
        self.assertIn('$legacyCacheRoot = Join-Path $appRoot "ssh-gui"', self.script)
        self.assertIn('$fallbackRoot = Join-Path $appRoot "secours-hors-ligne"', self.script)
        self.assertIn("$fallbackManifest = Join-Path $fallbackRoot \"secours.json\"", self.script)
        self.assertIn('"FabSuite-lancement-"', self.script)
        self.assertIn("$tempToClean = $runRoot", self.script)
        self.assertIn("Remove-Item -Recurse -Force -Path $tempToClean", self.script)
        self.assertIn("if ($RefreshOnly)", self.script)
        self.assertIn("$launchSource = \"telecharge\"", self.script)
        self.assertIn("$launchSource = \"offline\"", self.script)
        self.assertNotIn("FABSUITE_LAUNCH_LOCAL_IGNORED", self.script)
        self.assertIn("Move-Item -Path $staging -Destination $Root", self.script)
        self.assertIn("Get-SecoursState -Root $fallbackRoot -Manifest $fallbackManifest -CanalAttendu $launchChannel -Files $allFiles", self.script)

    def test_script_telecharge_tous_les_fichiers_a_chaque_lancement(self):
        debut = self.script.index("$remote = Get-RemoteInterface -Base $rawBase")
        fin = self.script.index("Interface v$onlineVersion telechargee et verifiee", debut)
        bloc = self.script[debut:fin]
        self.assertIn("foreach ($rel in $requiredFiles)", bloc)
        self.assertIn("foreach ($rel in $optionalFiles)", bloc)
        self.assertIn("Invoke-Download -Url $url -OutFile $out", bloc)
        self.assertIn("Get-InterfaceVersion $indexPath", bloc)
        self.assertIn("Update-SecoursLocal", bloc)


@unittest.skipUnless(shutil.which("pwsh"), "pwsh absent : parse PowerShell ignore")
class PowerShellParseTest(unittest.TestCase):
    def test_script_se_parse_sans_erreur(self):
        with tempfile.TemporaryDirectory() as tmp:
            verificateur = Path(tmp) / "parse.ps1"
            verificateur.write_text(
                "$erreurs = $null\n"
                "[System.Management.Automation.Language.Parser]::ParseFile("
                "'" + str(SCRIPT) + "', [ref]$null, [ref]$erreurs) | Out-Null\n"
                "if ($erreurs.Count -gt 0) {\n"
                "    $erreurs | ForEach-Object { Write-Output $_.Message }\n"
                "    exit 1\n"
                "}\n",
                encoding="utf-8",
            )
            resultat = subprocess.run(
                [shutil.which("pwsh"), "-NoProfile", "-File", str(verificateur)],
                capture_output=True,
                text=True,
                timeout=120,
            )
        self.assertEqual(
            resultat.returncode, 0, resultat.stdout + resultat.stderr
        )


if __name__ == "__main__":
    unittest.main()
