"""Test DOM du bouton « Vérifier » du launchpad."""

import json
import shutil
import subprocess
import unittest
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1]
APP = APP_DIR / "static" / "js" / "app.js"
DRIVER = APP_DIR / "tests" / "js" / "launchpad_check_button_dom_check.js"
NODE = shutil.which("node")


@unittest.skipUnless(NODE, "node introuvable : test DOM ignoré")
class LaunchpadCheckButtonDomTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for path in (APP, DRIVER):
            if not path.is_file():
                raise AssertionError(f"fichier introuvable : {path}")
        process = subprocess.run(
            [NODE, str(DRIVER), str(APP)],
            cwd=str(APP_DIR),
            capture_output=True,
            text=True, encoding="utf-8",
            timeout=30,
        )
        if process.returncode != 0:
            raise AssertionError(
                "le pilote DOM a échoué (code %s) :\n%s"
                % (process.returncode, process.stderr)
            )
        cls.payload = json.loads(process.stdout)

    def test_automatic_check_leaves_the_button_clickable(self):
        load = self.payload["load"]
        # Pas de relecture des manifestes au chargement : c'est la partie lente.
        self.assertEqual(
            load["calls"],
            ["GET /api/suite/updates", "GET /api/suite/apps"],
        )
        self.assertEqual(load["disabledAtCall"], [False, False])
        self.assertFalse(load["disabledAfter"])
        self.assertFalse(load["spinningAfter"])

    def test_click_occupies_the_button_only_during_the_check(self):
        click = self.payload["click"]
        self.assertEqual(click["calls"][0], "POST /api/suite/apps/refresh")
        self.assertTrue(all(click["disabledAtCall"]))
        self.assertFalse(click["disabledAfter"])
        self.assertFalse(click["spinningAfter"])

    def test_real_launchpad_blocks_share_the_update_function(self):
        scope = self.payload["scope"]
        # Les deux blocs sont executes ensemble, sans injection : une portee
        # stricte trop etroite ferait echouer l'affichage des versions.
        self.assertEqual(scope["state"], "Suite à jour")

    def test_failed_render_still_releases_the_button(self):
        error = self.payload["renderError"]
        self.assertFalse(error["disabledAfter"])
        self.assertFalse(error["spinningAfter"])
        self.assertEqual(error["state"], "Vérification impossible")
        # Le verrou de vérification est libéré : un nouveau clic relance les appels.
        self.assertTrue(error["reran"])


if __name__ == "__main__":
    unittest.main()
