"""Test fonctionnel du rafraîchissement d'Espace & maintenance (DOM JS simulé)."""

import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "web" / "js" / "app.js"
DRIVER = ROOT / "tests" / "js" / "maintenance_refresh_check.js"
NODE = shutil.which("node")


@unittest.skipUnless(NODE, "node introuvable : test JS ignoré")
class MaintenanceRefreshJsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for chemin in (APP, DRIVER):
            if not chemin.is_file():
                raise AssertionError(f"fichier introuvable : {chemin}")
        proc = subprocess.run(
            [NODE, str(DRIVER), str(APP)],
            cwd=str(ROOT),
            capture_output=True,
            text=True, encoding="utf-8",
            timeout=30,
        )
        if proc.returncode != 0:
            raise AssertionError(
                "le pilote JS a echoue (code %s) :\n%s"
                % (proc.returncode, proc.stderr)
            )
        cls.mesures = json.loads(proc.stdout)

    def scenario(self, nom):
        self.assertIn(nom, self.mesures["scenarios"])
        return self.mesures["scenarios"][nom]

    def assertRafraichissementRobuste(self, mesures):
        """Statut partiel rendu, logs en echec, bouton et blocs preserves."""
        self.assertEqual(mesures["appels"], 2)

        avant = mesures["avantLogs"]
        self.assertIsNotNone(avant)
        self.assertTrue(avant["disabled"])
        self.assertEqual(avant["disk"], "60 %")
        self.assertEqual(avant["backup"], "0 snapshot(s)")
        self.assertIn("Aucun conteneur arrêté.", avant["stopped"])

        textes = mesures["texte"]
        self.assertEqual(textes["disk"], "60 %")
        self.assertEqual(textes["backup"], "0 snapshot(s)")
        self.assertEqual(textes["snapshot"], "Aucun snapshot valide.")
        self.assertIn("Aucun conteneur arrêté.", mesures["html"]["stoppedRows"])

        self.assertTrue(mesures["pendant"]["disabled"])
        self.assertEqual(mesures["pendant"]["textContent"], "Lecture...")
        self.assertFalse(mesures["apres"]["disabled"])
        self.assertEqual(mesures["apres"]["textContent"], "Rafraîchir")

    def test_erreur_logs_affiche_les_erreurs_et_conserve_les_blocs(self):
        mesures = self.scenario("erreur")
        self.assertRafraichissementRobuste(mesures)

        textes = mesures["texte"]
        self.assertEqual(textes["docker"], "Indisponible")
        self.assertIn("Docker indisponible", textes["dockerDetail"])
        self.assertIn("Docker indisponible", mesures["html"]["dockerRows"])
        self.assertEqual(textes["journal"], "Indisponible")
        self.assertIn("Journal inaccessible", textes["journalDetail"])
        self.assertIn("Logs indisponibles", textes["logs"])

    def test_exception_inattendue_protege_le_catch_de_refresh(self):
        mesures = self.scenario("exception")
        self.assertRafraichissementRobuste(mesures)

        # L'exception est levee apres le try local de loadMaintenanceLogs :
        # seule la protection interne de refreshMaintenance conserve les blocs.
        self.assertIn("Logs indisponibles", mesures["texte"]["logs"])
        self.assertIn("maintenance_logs boom", mesures["texte"]["logs"])


if __name__ == "__main__":
    unittest.main()
