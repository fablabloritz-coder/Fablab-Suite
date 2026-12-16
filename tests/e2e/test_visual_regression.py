"""Thème et régression visuelle du launchpad FabHome.

Le parcours passe par l'administration réelle : bascule en launchpad par l'API
des réglages, puis vérification du thème après rechargement. Il capture ensuite
le launchpad en desktop sombre, desktop clair et mobile, et compare chaque
image à sa référence dans ``tests/e2e/snapshots/fabhome-launchpad``.
"""

import json
import unittest

from playwright.sync_api import sync_playwright

from apps import SPECS
from support import SmokeRun
import visual

NEW_PASSWORD = "E2e-visual-2026!"
BLUR = 5
TINT = 22
VIGNETTE = 55

APP_KEYS = ["fabtrack", "pretgo", "fabboard", "fabinventory"]


class LaunchpadVisualTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._playwright = sync_playwright().start()
        cls.browser = cls._playwright.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls._playwright.stop()

    def _put_settings(self, run, **values) -> None:
        response = run.context.request.put(
            run.base + "/api/settings",
            data=json.dumps(values),
            headers={"Content-Type": "application/json"},
        )
        assert response.status == 200, (
            f"réglages {values} : HTTP {response.status} {response.text()}"
        )

    def _show_home(self, run) -> None:
        """Page d'accueil seule : ni palette d'édition, ni bouton d'édition."""
        run.page.goto(run.base + "/tableau-de-bord", wait_until="load")
        run.dismiss_updates()

    def test_launchpad_settings_and_visual_regression(self):
        with SmokeRun(SPECS["fabhome_visual"], self.browser) as run:
            page = run.page
            run.anonymous()
            run.protected_action()
            run.login_and_change_password(NEW_PASSWORD)
            run.liberer_actions_proposees()

            with run.step("bascule-launchpad"):
                self._put_settings(
                    run,
                    home_mode="launchpad",
                    theme="dark",
                    launchpad_blur=BLUR,
                    launchpad_tint=TINT,
                    launchpad_vignette=VIGNETTE,
                )
                page.goto(
                    run.base + "/tableau-de-bord?edit=1", wait_until="load"
                )
                run.dismiss_updates()
                page.wait_for_function(
                    "() => Boolean(document.querySelector('.launchpad'))"
                )
                assert page.locator(".launchpad-app").count() == len(APP_KEYS), (
                    "le launchpad ne rend pas les quatre applications de test"
                )
                keys = page.locator(".launchpad-app").evaluate_all(
                    "tiles => tiles.map(t => t.dataset.suiteAppKey)"
                )
                assert keys == APP_KEYS, f"ordre des tuiles inattendu : {keys}"

            with run.step("persistance-apres-rechargement"):
                page.reload(wait_until="load")
                run.dismiss_updates()
                theme = page.evaluate(
                    "() => document.documentElement.dataset.fhTheme"
                )
                assert theme == "dark", (
                    f"le thème n'a pas été relu depuis la base : {theme!r}"
                )
                assert page.locator(".launchpad").count() == 1, (
                    "le launchpad a disparu après rechargement"
                )
                applied = page.eval_on_selector(
                    ".launchpad",
                    "el => [el.style.getPropertyValue("
                    "'--launchpad-app-blur'), el.style.getPropertyValue("
                    "'--launchpad-app-tint'), el.style.getPropertyValue("
                    "'--launchpad-app-vignette')]",
                )
                assert applied == [
                    f"{BLUR}px",
                    str(TINT / 100),
                    str(VIGNETTE / 100),
                ], f"réglages visuels non relus depuis la base : {applied}"
                run.dismiss_updates()

            with run.step("captures-de-reference"):
                self._show_home(run)
                visual.assert_snapshot(
                    page, "fabhome-launchpad-sombre-desktop"
                )

                self._put_settings(run, theme="light")
                self._show_home(run)
                assert page.evaluate(
                    "() => document.documentElement.dataset.fhTheme"
                ) == "light", "le passage en thème clair n'a pas été appliqué"
                assert page.locator(".launchpad-app").count() == len(APP_KEYS)
                visual.assert_snapshot(page, "fabhome-launchpad-clair-desktop")

                self._put_settings(run, theme="dark")
                self._show_home(run)
                assert page.evaluate(
                    "() => document.documentElement.dataset.fhTheme"
                ) == "dark", "le retour au thème sombre n'a pas été appliqué"

                page.set_viewport_size({"width": 390, "height": 844})
                page.wait_for_function(
                    "() => window.matchMedia('(max-width: 768px)').matches"
                )
                media_display = page.eval_on_selector(
                    ".launchpad-app-media", "el => getComputedStyle(el).display"
                )
                assert media_display == "none", (
                    f"le bandeau illustré reste visible en mobile : {media_display}"
                )
                height = page.eval_on_selector(
                    ".launchpad-app",
                    "el => Math.round(el.getBoundingClientRect().height)",
                )
                assert height == 64, f"hauteur de carte mobile : {height}px"
                visual.assert_snapshot(page, "fabhome-launchpad-mobile")

            run.assert_no_page_errors()
