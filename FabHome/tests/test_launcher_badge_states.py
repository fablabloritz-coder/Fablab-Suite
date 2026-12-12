"""Tests du rendu du badge de mise à jour d'une carte d'outil."""

import json
import shutil
import subprocess
import unittest
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1]
LAUNCHER = APP_DIR / "static" / "js" / "launcher.js"
DRIVER = APP_DIR / "tests" / "js" / "launcher_badge_states_check.js"
NODE = shutil.which("node")


@unittest.skipUnless(NODE, "node introuvable : test DOM ignoré")
class LauncherBadgeStatesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for path in (LAUNCHER, DRIVER):
            if not path.is_file():
                raise AssertionError(f"fichier introuvable : {path}")
        process = subprocess.run(
            [NODE, str(DRIVER), str(LAUNCHER)],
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

    def test_rendu_du_badge_dans_ses_trois_etats(self):
        update = self.payload["update"]
        self.assertFalse(update["hidden"])
        self.assertIn("is-update_available", update["classes"])
        self.assertEqual(update["cardClasses"], ["has-update-available"])
        self.assertEqual(update["text"], "Mise à jour disponible")
        self.assertIn("v2.21.0", update["title"])
        self.assertIn("v2.21.0", update["ariaLabel"])

        up_to_date = self.payload["upToDate"]
        self.assertFalse(up_to_date["hidden"])
        self.assertIn("is-up_to_date", up_to_date["classes"])
        self.assertEqual(up_to_date["cardClasses"], [])
        self.assertEqual(up_to_date["text"], "À jour")
        self.assertEqual(up_to_date["ariaLabel"], "Application à jour")

        offline = self.payload["offline"]
        self.assertTrue(offline["hidden"])
        self.assertEqual(offline["cardClasses"], [])
        self.assertEqual(offline["className"], "launchpad-app-update")
        self.assertEqual(offline["text"], "")
        self.assertEqual(offline["ariaLabel"], "")

        unknown = self.payload["unknown"]
        self.assertTrue(unknown["hidden"])
        self.assertEqual(unknown["text"], "")

    def test_lisere_ambre_en_fenetre_courte(self):
        css = (APP_DIR / "static" / "css" / "launcher.css").read_text(
            encoding="utf-8")
        self.assertIn(".lz-tools .launchpad-app.has-update-available", css)
        self.assertIn("border-color: #FBBF24", css)

    def test_pastille_sans_mouvement_en_boucle(self):
        """Regle 7.2 : aucun mouvement ne boucle."""
        css = (APP_DIR / "static" / "css" / "launcher.css").read_text(
            encoding="utf-8")
        self.assertNotIn("@keyframes lz-update-pulse", css)
        badge = css.split(".launchpad-app-update.is-update_available", 1)[1]
        badge = badge.split("}", 1)[0]
        self.assertNotIn("animation:", badge)


if __name__ == "__main__":
    unittest.main()
