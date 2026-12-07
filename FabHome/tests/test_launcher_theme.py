"""Thème du lanceur : auto par défaut, choix explicite conservé, bascule.

Le rendu serveur et les réglages sont testés via Flask ; les fonctions de
bascule (classes, aria-pressed, icône) via un pilote DOM Node exécuté sur le
vrai ``launcher.js``.
"""

import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

APP_DIR = Path(__file__).resolve().parents[1]
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

NODE = shutil.which("node")
JS_DIR = APP_DIR / "tests" / "js"
LAUNCHER = APP_DIR / "static" / "js" / "launcher.js"


def _driver():
    process = subprocess.run(
        [NODE, str(JS_DIR / "launcher_theme_toggle_check.js"), str(LAUNCHER)],
        cwd=str(APP_DIR), capture_output=True, text=True,
        encoding="utf-8", timeout=30,
    )
    if process.returncode != 0:
        raise AssertionError(process.stderr)
    return json.loads(process.stdout)


class LauncherThemeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="fabhome-theme-")
        cls._old_db = os.environ.get("FABHOME_DB")
        cls._old_data = os.environ.get("FABHOME_DATA")
        os.environ["FABHOME_DB"] = os.path.join(cls._tmpdir, "fabhome.db")
        os.environ["FABHOME_DATA"] = cls._tmpdir

        import models as fabhome_models

        fabhome_models.DB_PATH = os.environ["FABHOME_DB"]
        fabhome_models.init_db()
        cls.models = fabhome_models

        import app as app_module

        app_module.app.config["TESTING"] = True
        cls.app = app_module.app
        cls.anonymous = app_module.app.test_client()
        cls.admin = app_module.app.test_client()
        with cls.admin.session_transaction() as session:
            session["admin_logged_in"] = True
            session["admin_username"] = "admin"
            session["admin_role"] = "admin"

    @classmethod
    def tearDownClass(cls):
        for key, value in (("FABHOME_DB", cls._old_db),
                           ("FABHOME_DATA", cls._old_data)):
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def tearDown(self):
        # Les autres suites du fichier partent du thème auto.
        self.models.update_setting("theme", "auto", 1)

    def _home(self, client=None):
        with patch("routes.launcher.get_pretgo_client") as factory:
            from fabsuite_core.pretgo_client import PretGoClient
            factory.return_value = PretGoClient("", "")
            response = (client or self.anonymous).get("/")
        self.assertEqual(response.status_code, 200)
        return html.unescape(response.get_data(as_text=True))

    def _put_theme(self, theme, client=None):
        return (client or self.anonymous).put(
            "/api/theme", json={"theme": theme})

    def test_theme_auto_par_defaut(self):
        self.assertEqual(self.models.get_settings(1).get("theme"), "auto")
        body = self._home()
        self.assertIn('data-lz-theme-pref="auto"', body)
        self.assertIn("prefers-color-scheme: dark", body)
        self.assertIn("data-lz-theme-toggle", body)
        self.assertIn("lz-theme-toggle", body)

    def test_choix_explicite_conserve_apres_rechargement(self):
        self.assertEqual(self._put_theme("light").status_code, 200)
        body = self._home()
        self.assertIn('data-lz-theme-pref="light"', body)
        self.assertIn("lz-theme-light", body)
        self.assertIn('data-bs-theme="light"', body)
        self.assertIn('aria-pressed="false"', body)
        self.assertIn("Passer en thème sombre", body)

        self.assertEqual(self._put_theme("dark").status_code, 200)
        body = self._home()
        self.assertIn('data-lz-theme-pref="dark"', body)
        self.assertIn("lz-theme-dark", body)
        self.assertIn('aria-pressed="true"', body)
        self.assertIn("Passer en thème clair", body)

    def test_admin_voit_aussi_la_bascule(self):
        body = self._home(client=self.admin)
        self.assertIn("data-lz-theme-toggle", body)
        self.assertIn('aria-pressed=', body)

    def test_utilisateur_non_admin_peut_enregistrer_son_theme(self):
        self.assertEqual(self._put_theme("dark").status_code, 200)
        self.assertEqual(self.models.get_settings(1).get("theme"), "dark")
        self.assertEqual(self._put_theme("light").status_code, 200)
        self.assertEqual(self.models.get_settings(1).get("theme"), "light")
        self.assertEqual(self._put_theme("nord").status_code, 400)
        self.assertEqual(self.models.get_settings(1).get("theme"), "light")

    def test_tableau_de_bord_garde_la_meme_source_de_verite(self):
        # Le réglage de thème vit dans le modal du tableau de bord, pas dans
        # /outils (qui ne règle que les cartes). Même clé, même valeur.
        self.assertEqual(self._put_theme("light").status_code, 200)
        response = self.admin.get("/tableau-de-bord")
        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        self.assertIn('value="auto"', body)
        self.assertIn("Auto (système)", body)
        self.assertRegex(
            body, r'value="light"\s+selected|value="light"[^>]*selected')

    def test_bascule_protegee_par_csrf(self):
        body = self._home()
        token = re.search(
            r'<meta name="csrf-token" content="([^"]+)"', body).group(1)
        previous = self.app.config.get("TESTING")
        self.app.config["TESTING"] = False
        try:
            refused = self.anonymous.put(
                "/api/theme", json={"theme": "dark"})
            self.assertEqual(refused.status_code, 403)
            accepted = self.anonymous.put(
                "/api/theme", json={"theme": "dark"},
                headers={"X-CSRF-Token": token})
            self.assertEqual(accepted.status_code, 200)
            self.assertEqual(self.models.get_settings(1).get("theme"), "dark")
        finally:
            self.app.config["TESTING"] = previous

    def test_outils_et_raccourcis_resolvent_auto(self):
        for path in ("/outils", "/raccourcis"):
            response = self.admin.get(path)
            self.assertEqual(response.status_code, 200, path)
            body = response.get_data(as_text=True)
            self.assertIn('data-lz-theme-pref="auto"', body, path)
            self.assertIn("prefers-color-scheme: dark", body, path)

    def test_migration_ancien_sombre_vers_auto_une_seule_fois(self):
        # Simule une base d'avant la bascule : thème sombre par défaut, pas
        # encore de marqueur de migration.
        self.models.update_setting("theme", "dark", 1)
        conn = self.models.get_db()
        conn.execute("DELETE FROM settings WHERE key='theme_auto_migrated'")
        conn.commit()
        conn.close()

        self.models.init_db()
        self.assertEqual(self.models.get_settings(1).get("theme"), "auto")

        # Un choix explicite fait après la migration n'est plus écrasé.
        self.models.update_setting("theme", "dark", 1)
        self.models.init_db()
        self.assertEqual(self.models.get_settings(1).get("theme"), "dark")

    @unittest.skipUnless(NODE, "node introuvable : pilote DOM ignoré")
    def test_bascule_aller_retour_et_aria_pressed(self):
        payload = _driver()
        dark = payload["dark"]
        self.assertEqual(dark["htmlTheme"], "dark")
        self.assertEqual(dark["bodyClasses"], ["lz-theme-dark"])
        self.assertEqual(dark["pressed"], "true")
        self.assertEqual(dark["label"], "Passer en thème clair")
        self.assertIn("bi-sun", dark["icon"])

        light = payload["light"]
        self.assertEqual(light["htmlTheme"], "light")
        self.assertEqual(light["bodyClasses"], ["lz-theme-light"])
        self.assertEqual(light["pressed"], "false")
        self.assertEqual(light["label"], "Passer en thème sombre")
        self.assertIn("bi-moon-stars", light["icon"])

        self.assertEqual(payload["roundTrip"]["htmlTheme"], "light")


if __name__ == "__main__":
    unittest.main()
