"""Tests : le cache du lanceur PowerShell contient tous les modules racine du GUI.

`run_fabsuite_ssh.ps1` telecharge `fabsuite_ssh_gui.py` et ses modules dans
`%LOCALAPPDATA%\\FabSuite\\ssh-gui`, puis lance ce fichier avec `python`. Un module
racine importe par le GUI mais absent de `$requiredFiles` / `$optionalFiles`
fait donc echouer le lanceur sur `ModuleNotFoundError` avant l'ouverture de la
fenetre : c'est exactement ce qui s'est produit avec `fabsuite_health.py`.

Ces tests lisent les listes telles qu'elles sont ecrites dans le script (pas une
copie) et les comparent aux imports de premier niveau de `fabsuite_ssh_gui.py`.
Ils ne remplacent pas le test PowerShell reel : voir
`docs/SESSION_LOG.md` pour les executions manuelles avec `pwsh`.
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


def besoin_de_rafraichir(manifeste, base, attendu, schema):
    """Reproduit la comparaison du manifeste de cache du script."""
    return (
        manifeste.get("raw_base") != base
        or manifeste.get("file_count") != attendu
        or int(manifeste.get("schema_version", 0)) != schema
    )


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

    def test_chaque_module_racine_est_dans_le_cache(self):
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
        self.assertEqual(int(schema.group(1)), 65)
        self.assertEqual(fabsuite_modes.CACHE_SCHEMA_LANCEUR, 65)
        self.assertEqual(fabsuite_ssh_gui.CACHE_SCHEMA_LANCEUR, 65)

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

    def test_ancien_manifeste_force_le_rafraichissement(self):
        attendu = len(self.obligatoires) + len(self.optionnels)
        self.assertIn(
            "$expectedCount = $requiredFiles.Count + $optionalFiles.Count", self.script
        )
        self.assertIn("$manifest.file_count -ne $expectedCount", self.script)
        self.assertIn(
            "file_count = ($requiredFiles.Count + $optionalFiles.Count)", self.script
        )
        base = "https://raw.githubusercontent.com/fablabloritz-coder/Fablab-Suite/main"
        # Cache installe en schema 3 : il ne contient pas suite_backup.py,
        # donc son compte de fichiers est inferieur d'au moins un.
        self.assertTrue(
            besoin_de_rafraichir(
                {"schema_version": 3, "raw_base": base, "file_count": attendu - 1},
                base,
                attendu,
                9,
            )
        )
        # Un cache 6 complet doit aussi etre rafraichi : le module de nettoyage
        # et l'onglet Nettoyage ne sont pas dans l'ancien cache.
        self.assertTrue(
            besoin_de_rafraichir(
                {"schema_version": 6, "raw_base": base, "file_count": attendu},
                base,
                attendu,
                9,
            )
        )
        # Un cache 7 ne contient pas la mise a jour automatique du helper
        # distant : le schema a change.
        self.assertTrue(
            besoin_de_rafraichir(
                {"schema_version": 7, "raw_base": base, "file_count": attendu},
                base,
                attendu,
                9,
            )
        )
        # Un cache 8 ne contient pas le helper tolerant `--flag=valeur`.
        self.assertTrue(
            besoin_de_rafraichir(
                {"schema_version": 8, "raw_base": base, "file_count": attendu},
                base,
                attendu,
                9,
            )
        )
        # Meme au bon schema, un compte de fichiers incomplet force encore.
        self.assertTrue(
            besoin_de_rafraichir(
                {"schema_version": 9, "raw_base": base, "file_count": attendu - 1},
                base,
                attendu,
                9,
            )
        )
        self.assertFalse(
            besoin_de_rafraichir(
                {"schema_version": 9, "raw_base": base, "file_count": attendu},
                base,
                attendu,
                9,
            )
        )

    def test_garde_fou_lisible_avant_lancement(self):
        # Un seul garde-fou, etendu : l'ancien controle limite a deploy_core a
        # ete remplace par une verification des fichiers du cache.
        self.assertNotIn("$requiresCore", self.script)
        self.assertIn("$missingFiles", self.script)
        self.assertIn("Le GUI necessite", self.script)
        self.assertIn("absent(s) du cache", self.script)
        self.assertLess(
            self.script.index("$missingFiles"),
            self.script.index('Write-Info "Lancement de fabsuite_ssh_gui.py"'),
            "Le garde-fou doit s'executer avant le lancement du GUI",
        )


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
