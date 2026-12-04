"""Test DOM des cases réservées de la grille (`buildOccupiedMap`)."""

import json
import shutil
import subprocess
import unittest
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1]
APP = APP_DIR / "static" / "js" / "app.js"
DRIVER = APP_DIR / "tests" / "js" / "grid_occupancy_dom_check.js"
NODE = shutil.which("node")


@unittest.skipUnless(NODE, "node introuvable : test DOM ignoré")
class GridOccupancyDomTest(unittest.TestCase):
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

    def test_rendered_cards_reserve_their_cells(self):
        visible = self.payload["visible"]
        self.assertEqual(visible["0,0"], "g_7")
        self.assertEqual(visible["0,1"], "g_7")
        self.assertEqual(visible["0,2"], "w_1")
        self.assertEqual(visible["1,0"], "w_2")
        self.assertEqual(visible["1,1"], "w_2")
        # Un widget non placé (grid_row < 0) ne réserve rien.
        self.assertNotIn("-1,0", visible)

    def test_hidden_widget_does_not_lock_its_cells(self):
        hidden = self.payload["hidden"]
        self.assertEqual(hidden["0,2"], "w_1")
        self.assertNotIn("1,0", hidden)
        self.assertNotIn("1,1", hidden)


if __name__ == "__main__":
    unittest.main()
