"""Installation des postes de comptoir : montage Compose et sauvegarde.

Le registre `comptoir/postes.json` est partagé par Fabtrack et PretGo. Ces
tests vérifient le montage en lecture seule, l'absence de montage dans les
trois autres applications, et la présence de la source dans les deux listes du
script Ubuntu (sauvegarde et contrôle de sécurité des données).
"""

import subprocess
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
COMPOSE = ROOT / "docker-compose.yml"
HELPER = ROOT / "fabsuite-ubuntu.sh"

MONTAGE = "FABSUITE_COMPTOIR_PATH:-./comptoir}:/app/comptoir:ro"
APPS_AVEC_POSTES = ("fabtrack", "pretgo")
APPS_SANS_POSTES = ("fabhome", "fabboard", "fabinventory")
# Dossier source de chaque service qui lit le registre.
DOSSIERS_AVEC_POSTES = {"fabtrack": "Fabtrack", "pretgo": "PretGo"}


class ComposeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.services = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["services"]

    def test_montage_lecture_seule_dans_fabtrack_et_pretgo(self):
        for service in APPS_AVEC_POSTES:
            with self.subTest(service=service):
                volumes = self.services[service].get("volumes") or []
                montages = [v for v in volumes if isinstance(v, str) and "/app/comptoir" in v]
                self.assertEqual(len(montages), 1, f"{service} : montage comptoir attendu")
                self.assertIn(MONTAGE, montages[0])
                self.assertTrue(montages[0].endswith(":ro"), f"{service} : montage non :ro")
                environment = self.services[service].get("environment") or {}
                self.assertEqual(environment.get("FABSUITE_COMPTOIR_DIR"), "/app/comptoir")

    def test_aucun_montage_dans_les_trois_autres_applications(self):
        for service in APPS_SANS_POSTES:
            with self.subTest(service=service):
                volumes = self.services[service].get("volumes") or []
                for volume in volumes:
                    self.assertNotIn("/app/comptoir", str(volume), f"{service} : montage inattendu")
                environment = self.services[service].get("environment") or {}
                self.assertNotIn("FABSUITE_COMPTOIR_DIR", environment)

    def test_image_toujours_en_lecture_seule(self):
        for service in APPS_AVEC_POSTES:
            with self.subTest(service=service):
                self.assertTrue(self.services[service].get("read_only"))
                self.assertIn("/tmp:size=128m", self.services[service].get("tmpfs") or [])


class EntrypointTests(unittest.TestCase):
    """Le registre prive est copie dans chaque conteneur."""

    def test_les_deux_points_d_entree_deposent_une_copie_privee(self):
        for app in APPS_AVEC_POSTES:
            with self.subTest(app=app):
                chemin = ROOT / DOSSIERS_AVEC_POSTES[app] / "entrypoint.sh"
                texte = chemin.read_text(encoding="utf-8")
                self.assertIn('if [ -d /app/comptoir ]', texte)
                self.assertIn('chmod 700 /tmp/comptoir', texte)
                self.assertIn('export FABSUITE_COMPTOIR_DIR=/tmp/comptoir', texte)
                self.assertIn('chmod 600 /tmp/comptoir/.postes.tmp', texte)
                self.assertIn('chown app:app /tmp/comptoir/.postes.tmp', texte)
                self.assertIn('mv -f /tmp/comptoir/.postes.tmp', texte)
                self.assertIn('sleep 1', texte)

    def test_points_d_entree_syntaxiquement_valides(self):
        for app in APPS_AVEC_POSTES:
            with self.subTest(app=app):
                resultat = subprocess.run(
                    ["sh", "-n", str(ROOT / DOSSIERS_AVEC_POSTES[app] / "entrypoint.sh")],
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                self.assertEqual(resultat.returncode, 0, resultat.stderr)


class HelperTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.texte = HELPER.read_text(encoding="utf-8")

    def test_dossier_comptoir_prive(self):
        debut = self.texte.index("ensure_comptoir_dir() {")
        bloc = self.texte[debut:debut + 900]
        self.assertIn('chmod 700 "$dossier"', bloc)
        self.assertNotIn('chmod 755 "$dossier"', bloc)

    def test_source_presente_dans_la_sauvegarde(self):
        self.assertIn(
            '"FabSuite|comptoir|${FABSUITE_COMPTOIR_PATH:-./comptoir}|fabtrack|/app/comptoir"',
            self.texte,
        )

    def test_source_presente_dans_le_controle_des_donnees(self):
        occurrences = self.texte.count(
            '"FabSuite|fabtrack|comptoir|/app/comptoir|FABSUITE_COMPTOIR_PATH|./comptoir"'
        )
        self.assertEqual(occurrences, 2, "liste check-data-safety et auto-fix attendues")

    def test_chemin_relatif_resolu_depuis_install_dir(self):
        # Le registre vit a la racine du monorepo, a cote du compose.
        self.assertIn("resolve_comptoir_source_path()", self.texte)
        debut = self.texte.index("resolve_comptoir_source_path()")
        bloc = self.texte[debut:debut + 900]
        self.assertIn('abs_path="${INSTALL_DIR%/}/${raw_path#./}"', bloc)

    def test_dossier_cree_avant_le_premier_demarrage(self):
        # Docker creerait le dossier en root : le helper le prepare avant.
        self.assertIn("ensure_comptoir_dir()", self.texte)
        self.assertGreaterEqual(self.texte.count("ensure_comptoir_dir ||"), 2)

    def test_script_syntaxiquement_valide(self):
        resultat = subprocess.run(
            ["bash", "-n", str(HELPER)], capture_output=True, text=True, timeout=60
        )
        self.assertEqual(resultat.returncode, 0, resultat.stderr)

    def test_variables_documentees(self):
        for nom in (".env.example", "fabsuite-ubuntu.env.example"):
            with self.subTest(fichier=nom):
                texte = (ROOT / nom).read_text(encoding="utf-8")
                self.assertIn("FABSUITE_COMPTOIR_PATH=./comptoir", texte)


if __name__ == "__main__":
    unittest.main()
