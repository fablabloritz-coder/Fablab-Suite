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
            text=True,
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


if __name__ == "__main__":
    unittest.main()
