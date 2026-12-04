"""Test DOM du panneau « Mises à jour disponibles »."""

import json
import shutil
import subprocess
import unittest
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1]
APP = APP_DIR / "static" / "js" / "app.js"
DRIVER = APP_DIR / "tests" / "js" / "launchpad_release_dom_check.js"
NODE = shutil.which("node")


@unittest.skipUnless(NODE, "node introuvable : test DOM ignoré")
class LaunchpadReleaseDomTest(unittest.TestCase):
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

    def test_panel_render_hiding_text_injection_and_link(self):
        visible = self.payload["visible"]
        self.assertFalse(visible["hidden"])
        self.assertEqual(visible["rows"], 1)
        self.assertEqual(visible["name"], "Fabtrack")
        self.assertEqual(visible["version"], "v2.15.0")
        self.assertEqual(visible["excerpt"], "<b>Alerte</b> & suite")
        self.assertEqual(visible["excerptHTML"], "")
        self.assertFalse(visible["linkHidden"])
        self.assertIn("/releases/tag/fabtrack-v2.15.0", visible["linkHref"])

        hidden = self.payload["hidden"]
        self.assertTrue(hidden["hidden"])
        self.assertEqual(hidden["rows"], 0)

        no_url = self.payload["noUrl"]
        self.assertFalse(no_url["hidden"])
        self.assertEqual(no_url["rows"], 1)
        self.assertTrue(no_url["linkHidden"])
        self.assertEqual(no_url["linkHref"], "")

        fabhome = self.payload["selfUpdate"]
        self.assertFalse(fabhome["hidden"])
        self.assertEqual(fabhome["rows"], 1)
        self.assertEqual(fabhome["name"], "FabHome")
        self.assertEqual(fabhome["version"], "v1.16.0")
        self.assertIn("/releases/tag/fabhome-v1.16.0", fabhome["linkHref"])

    def test_app_tile_refreshes_status_version_and_summary(self):
        apps = self.payload["apps"]
        self.assertEqual(apps["className"], "launchpad-app launchpad-status-success")
        self.assertEqual(apps["label"], "En ligne")
        self.assertEqual(apps["version"], "v2.1.4")
        self.assertEqual(apps["summary"], "1/1 en ligne")
        self.assertTrue(apps["updated"].startswith("Mis à jour à "))
        self.assertFalse(apps["stale"])


if __name__ == "__main__":
    unittest.main()
