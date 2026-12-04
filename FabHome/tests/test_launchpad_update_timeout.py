"""Test des fins de la vérification des versions du launchpad."""

import json
import shutil
import subprocess
import unittest
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1]
APP = APP_DIR / "static" / "js" / "app.js"
DRIVER = APP_DIR / "tests" / "js" / "launchpad_update_timeout_check.js"
NODE = shutil.which("node")


@unittest.skipUnless(NODE, "node introuvable : test DOM ignoré")
class LaunchpadUpdateTimeoutTest(unittest.TestCase):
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
            timeout=20,
        )
        if process.returncode != 0:
            raise AssertionError(
                "le pilote DOM a échoué (code %s) :\n%s"
                % (process.returncode, process.stderr)
            )
        cls.payload = json.loads(process.stdout)

    def test_update_check_finishes_on_timeout_and_render_error(self):
        timeout = self.payload["timeout"]
        # Le client doit attendre plus que le timeout serveur de 5 s.
        self.assertGreaterEqual(timeout["elapsedMs"], 5500)
        self.assertLess(timeout["elapsedMs"], 8000)
        self.assertEqual(
            timeout["initialLabel"], "Vérification des mises à jour…")
        self.assertTrue(timeout["pendingDisabled"])
        self.assertEqual(timeout["state"]["label"], "Suite à jour")
        self.assertFalse(timeout["buttonDisabled"])

        render_error = self.payload["renderError"]
        self.assertEqual(render_error["state"]["status"], "unknown")
        self.assertEqual(
            render_error["state"]["label"], "Vérification impossible")
        self.assertFalse(render_error["buttonDisabled"])


if __name__ == "__main__":
    unittest.main()
