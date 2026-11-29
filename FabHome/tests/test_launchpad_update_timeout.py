"""Test du délai de la vérification des versions du launchpad."""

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
            text=True,
            timeout=20,
        )
        if process.returncode != 0:
            raise AssertionError(
                "le pilote DOM a échoué (code %s) :\n%s"
                % (process.returncode, process.stderr)
            )
        cls.payload = json.loads(process.stdout)

    def test_update_check_does_not_wait_for_a_hung_manifest_refresh(self):
        # Le client doit attendre plus que le timeout serveur de 5 s.
        self.assertGreaterEqual(self.payload["elapsedMs"], 5500)
        self.assertLess(self.payload["elapsedMs"], 8000)
        self.assertEqual(
            self.payload["initialLabel"], "Vérification des mises à jour…")
        self.assertTrue(self.payload["pendingDisabled"])
        self.assertEqual(self.payload["state"]["label"], "Suite à jour")
        self.assertFalse(self.payload["buttonDisabled"])


if __name__ == "__main__":
    unittest.main()
