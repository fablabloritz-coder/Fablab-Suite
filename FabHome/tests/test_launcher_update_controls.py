"""Tests des contrôles de mise à jour du lanceur FabHome.

Trois garanties, vérifiées sur le code réel (pas sur une copie) :

- le bandeau résume le nombre d'apps concernées et pointe vers la page des
  releases, jamais vers le tag d'une seule app ;
- la clochette affiche un état vide explicite et ne montre un compteur que
  lorsqu'il y a réellement des notifications ;
- le bouton « Vérifier » relit les manifestes puis force la comparaison
  GitHub, même si la relecture d'un manifeste échoue.

Les pilotes DOM sont dans ``tests/js`` ; les assertions Python portent sur le
HTML rendu et sur les JSON produits par ces pilotes.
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


def _run_driver(name):
    process = subprocess.run(
        [NODE, str(JS_DIR / name), str(LAUNCHER)],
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
    return json.loads(process.stdout)


@unittest.skipUnless(NODE, "node introuvable : tests DOM ignorés")
class LauncherBadgeSummaryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.payload = _run_driver("launcher_badge_states_check.js")

    def test_bandeau_resume_letat_des_mises_a_jour(self):
        multiple = self.payload["banner"]["multiple"]
        self.assertFalse(multiple["hidden"])
        self.assertEqual(multiple["label"], "Mise à jour disponible")
        self.assertEqual(multiple["short"], "Mise à jour")
        self.assertIn("is-update_available", multiple["classes"])
        self.assertIsNone(
            re.search(r"\d+\.\d+", multiple["label"]),
            "le bandeau ne doit pas afficher la version d'une seule app",
        )

    def test_bandeau_dune_seule_app_reste_un_resume(self):
        single = self.payload["banner"]["single"]
        self.assertFalse(single["hidden"])
        self.assertEqual(single["label"], "Mise à jour disponible")
        self.assertIn("is-update_available", single["classes"])
        self.assertNotIn("3.17.0", single["label"])

    def test_bandeau_pointe_vers_la_page_des_releases(self):
        for key in ("multiple", "single"):
            href = self.payload["banner"][key]["href"]
            self.assertEqual(
                href,
                "https://github.com/fablabloritz-coder/Fablab-Suite/releases",
            )
            self.assertNotIn("/releases/tag/", href)
            self.assertEqual(self.payload["banner"][key]["target"], "_blank")

    def test_bandeau_affiche_a_jour_sans_mise_a_jour(self):
        none = self.payload["banner"]["none"]
        self.assertFalse(none["hidden"])
        self.assertEqual(none["label"], "À jour")
        self.assertEqual(none["short"], "À jour")
        self.assertIn("is-up_to_date", none["classes"])


@unittest.skipUnless(NODE, "node introuvable : tests DOM ignorés")
class LauncherManualCheckTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.payload = _run_driver("launcher_update_check_dom_check.js")

    def test_verification_relit_les_manifestes_puis_force_github(self):
        calls = self.payload["ok"]["calls"]
        self.assertEqual(
            calls,
            [
                "POST /api/suite/apps/refresh",
                "GET /api/suite/updates?refresh=1",
            ],
        )
        self.assertIn("checkedAt", self.payload["ok"])

    def test_verification_reste_utile_si_un_manifeste_echoue(self):
        self.assertEqual(
            self.payload["failedRefresh"]["calls"],
            [
                "POST /api/suite/apps/refresh",
                "GET /api/suite/updates?refresh=1",
            ],
        )
        self.assertIn("checkedAt", self.payload["failedRefresh"])


@unittest.skipUnless(NODE, "node introuvable : tests DOM ignorés")
class LauncherBellStatesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.payload = _run_driver("launcher_bell_states_check.js")

    def test_etat_vide_explicite_sans_compteur(self):
        empty = self.payload["empty"]
        self.assertFalse(empty["emptyHidden"])
        self.assertTrue(empty["listHidden"])
        self.assertTrue(empty["countHidden"])
        self.assertEqual(empty["countText"], "")
        self.assertEqual(empty["itemCount"], 0)

    def test_compteur_seulement_avec_des_notifications(self):
        filled = self.payload["filled"]
        self.assertFalse(filled["countHidden"])
        self.assertEqual(filled["countText"], "2")
        self.assertEqual(filled["countLabel"], "2 notifications")
        self.assertFalse(filled["listHidden"])
        self.assertTrue(filled["emptyHidden"])
        self.assertEqual(filled["itemCount"], 2)
        self.assertIn("Machine en réparation : Tour CNC", filled["texts"])
        self.assertIn("Fabtrack", filled["texts"])
        self.assertTrue(any(
            "lz-bell-item--warning" in item for item in filled["itemClasses"]))


class LauncherMarkupTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="fabhome-update-controls-")
        cls._old_db = os.environ.get("FABHOME_DB")
        cls._old_data = os.environ.get("FABHOME_DATA")
        os.environ["FABHOME_DB"] = os.path.join(
            cls._tmpdir, "fabhome_update_controls.db")
        os.environ["FABHOME_DATA"] = cls._tmpdir

        import models as fabhome_models

        fabhome_models.DB_PATH = os.environ["FABHOME_DB"]
        fabhome_models.init_db()
        cls.models = fabhome_models

        import app as app_module

        app_module.app.config["TESTING"] = True
        cls.app = app_module.app
        cls.client = app_module.app.test_client()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls._tmpdir, ignore_errors=True)
        for key, value in (("FABHOME_DB", cls._old_db),
                           ("FABHOME_DATA", cls._old_data)):
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def _home(self):
        with patch("routes.launcher.get_pretgo_client") as factory:
            from fabsuite_core.pretgo_client import PretGoClient
            factory.return_value = PretGoClient("", "")
            response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        return html.unescape(response.get_data(as_text=True))

    def test_bandeau_lie_la_page_des_releases_et_pas_un_tag(self):
        body = self._home()
        self.assertIn(
            'href="https://github.com/fablabloritz-coder/Fablab-Suite/'
            'releases"', body)
        badge = re.search(
            r'<a class="lz-update[^"]*".*?</a>', body, re.DOTALL)
        self.assertIsNotNone(badge)
        self.assertNotIn("/releases/tag/", badge.group(0))

    def test_clochette_avec_panneau_et_etat_vide(self):
        body = self._home()
        self.assertRegex(
            body, r'<button[^>]*class="lz-bell"[^>]*data-lz-bell')
        self.assertIn('aria-expanded="false"', body)
        self.assertIn('aria-controls="lz-bell-panel"', body)
        self.assertIn('data-lz-bell-panel', body)
        self.assertIn("Aucune notification", body)
        self.assertIn("C'est normal : aucune app n'a rien à signaler.", body)
        self.assertRegex(
            body, r'data-lz-bell-count[^>]*hidden')

    def test_bouton_verifier_respecte_la_charte(self):
        body = self._home()
        button = re.search(
            r"<button[^>]*data-lz-check-updates[^>]*>", body)
        self.assertIsNotNone(button)
        classes = set(
            re.search(r'class="([^"]*)"', button.group(0)).group(1).split())
        # Le bouton passe dans l'en-tête commun : icône seule, libellé accessible.
        self.assertIn("lz-check", classes)
        self.assertIn(
            'aria-label="Vérifier les mises à jour maintenant"',
            button.group(0))
        # L'état lu par launcher.js reste dans le pied, sans affichage.
        self.assertIn("data-lz-check-when", body)
        self.assertNotIn("data-lz-check-label", body)

    def test_le_poste_de_verification_porte_le_jeton_csrf(self):
        body = self._home()
        token = re.search(
            r'<meta name="csrf-token" content="([^"]+)"', body)
        self.assertIsNotNone(token, "jeton CSRF absent du lanceur")
        script = (APP_DIR / "static" / "js" / "launcher.js").read_text(
            encoding="utf-8")
        self.assertIn("X-CSRF-Token", script)

        # En production, TESTING est faux : un POST sans jeton doit être
        # refusé, sinon le bouton « Vérifier » ne relit jamais les manifestes.
        previous = self.app.config.get("TESTING")
        self.app.config["TESTING"] = False
        try:
            refused = self.client.post("/api/suite/apps/refresh")
            self.assertEqual(refused.status_code, 403)
            self.assertEqual(
                refused.get_json(),
                {"error": "Jeton CSRF manquant ou invalide"})
            accepted = self.client.post(
                "/api/suite/apps/refresh",
                headers={"X-CSRF-Token": token.group(1)})
            self.assertEqual(accepted.status_code, 200)
        finally:
            self.app.config["TESTING"] = previous

    def test_launcher_js_ne_melange_plus_tag_et_version(self):
        script = (APP_DIR / "static" / "js" / "launcher.js").read_text(
            encoding="utf-8")
        self.assertNotIn("release_url", script)
        self.assertIn("'https://github.com/fablabloritz-coder/'", script)
        self.assertNotIn("data-lz-releases-url", script)
        self.assertIn("'/api/suite/apps/refresh'", script)
        self.assertIn("/api/suite/updates?refresh=1", script)
        # Un seul vocabulaire pour le nombre d'apps (bandeau et pied de page).
        self.assertIn("apps à mettre à jour", script)
        self.assertNotIn("mises à jour à faire", script)


if __name__ == "__main__":
    unittest.main()
