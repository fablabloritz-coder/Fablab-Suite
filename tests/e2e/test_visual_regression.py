"""Réglages d'illustration et régression visuelle du launchpad FabHome.

Le parcours passe par l'administration réelle : bascule en launchpad, réglage
des trois curseurs (vignettage, flou, voile) avec aperçu live, enregistrement,
puis vérification après rechargement et réouverture des réglages. Il capture
ensuite le launchpad en desktop sombre, desktop clair et mobile, et compare
chaque image à sa référence dans ``tests/e2e/snapshots/fabhome-launchpad``.
"""

import unittest

from playwright.sync_api import sync_playwright

from apps import SPECS
from support import SmokeRun
import visual

NEW_PASSWORD = "E2e-visual-2026!"
BLUR = "5"
TINT = "22"
VIGNETTE = "55"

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

    def _open_settings(self, run):
        """Ouvre les réglages depuis le mode édition, seul endroit qui les offre."""
        page = run.page
        page.goto(run.base + "/tableau-de-bord?edit=1", wait_until="load")
        run.dismiss_updates()
        page.click('[data-action="open-settings"]')
        page.wait_for_selector("#settingsModal.show")
        # Laisser la transition d'ouverture se terminer : Bootstrap ignore un
        # hide() envoyé pendant l'animation.
        page.wait_for_timeout(500)
        return page.locator("#settingsModal")

    def _save_settings(self, page, wait_for: str) -> None:
        with page.expect_navigation(wait_until="load", timeout=20000):
            page.click('#settingsForm button[type="submit"]')
        page.wait_for_function(wait_for)

    def _show_home(self, run) -> None:
        """Page d'accueil seule : ni palette d'édition, ni bouton d'édition."""
        run.page.goto(run.base + "/tableau-de-bord", wait_until="load")
        run.dismiss_updates()

    def _slider(self, page, name: str, value: str) -> None:
        """Déplace un curseur comme un utilisateur : événement `input`."""
        page.eval_on_selector(
            f"[data-launchpad-{name}]",
            "(el, next) => { el.value = next; "
            "el.dispatchEvent(new Event('input', {bubbles: true})); }",
            value,
        )

    def test_launchpad_settings_and_visual_regression(self):
        with SmokeRun(SPECS["fabhome_visual"], self.browser) as run:
            page = run.page
            run.anonymous()
            run.protected_action()
            run.login_and_change_password(NEW_PASSWORD)

            with run.step("bascule-launchpad"):
                self._open_settings(run)
                page.select_option(
                    '#settingsForm select[name="home_mode"]', "launchpad"
                )
                page.select_option(
                    '#settingsForm select[name="theme"]', "dark"
                )
                self._save_settings(
                    page, "() => Boolean(document.querySelector('.launchpad'))"
                )
                run.dismiss_updates()
                assert page.locator(".launchpad-app").count() == len(APP_KEYS), (
                    "le launchpad ne rend pas les quatre applications de test"
                )
                keys = page.locator(".launchpad-app").evaluate_all(
                    "tiles => tiles.map(t => t.dataset.suiteAppKey)"
                )
                assert keys == APP_KEYS, f"ordre des tuiles inattendu : {keys}"

            with run.step("reglages-visuels-admin"):
                self._open_settings(run)
                outputs = {}
                for name, value, unit in (
                    ("vignette", VIGNETTE, " %"),
                    ("blur", BLUR, " px"),
                    ("tint", TINT, " %"),
                ):
                    self._slider(page, name, value)
                    outputs[name] = page.locator(
                        f"[data-launchpad-{name}-value]"
                    ).inner_text().strip()
                    assert outputs[name] == value + unit, (
                        f"l'aperçu du curseur {name} affiche {outputs[name]!r}"
                    )

                # Aperçu live : les variables du launchpad suivent les curseurs
                # avant même l'enregistrement.
                live = page.eval_on_selector(
                    ".launchpad",
                    "el => [el.style.getPropertyValue("
                    "'--launchpad-app-blur'), el.style.getPropertyValue("
                    "'--launchpad-app-tint'), el.style.getPropertyValue("
                    "'--launchpad-app-vignette')]",
                )
                assert live == [
                    f"{BLUR}px",
                    str(int(TINT) / 100),
                    str(int(VIGNETTE) / 100),
                ], f"aperçu live incorrect : {live}"

                self._save_settings(
                    page, "() => Boolean(document.querySelector('.launchpad'))"
                )
                run.dismiss_updates()
                applied = page.eval_on_selector(
                    ".launchpad",
                    "el => [el.style.getPropertyValue("
                    "'--launchpad-app-blur'), el.style.getPropertyValue("
                    "'--launchpad-app-tint'), el.style.getPropertyValue("
                    "'--launchpad-app-vignette')]",
                )
                assert applied == [
                    f"{BLUR}px",
                    str(int(TINT) / 100),
                    str(int(VIGNETTE) / 100),
                ], f"réglages non appliqués après enregistrement : {applied}"
                blur_filter = page.eval_on_selector(
                    ".launchpad-app-media-image",
                    "el => getComputedStyle(el).filter",
                )
                assert f"blur({BLUR}px)" in blur_filter, (
                    f"le flou calculé ne suit pas le réglage : {blur_filter!r}"
                )

            with run.step("persistance-apres-rechargement"):
                page.reload(wait_until="load")
                run.dismiss_updates()
                modal = self._open_settings(run)
                values = {
                    name: modal.locator(f'[data-launchpad-{name}]').input_value()
                    for name in ("vignette", "blur", "tint")
                }
                assert values == {
                    "vignette": VIGNETTE,
                    "blur": BLUR,
                    "tint": TINT,
                }, f"les curseurs n'ont pas été relus depuis la base : {values}"
                modal.locator(".btn-close").first.click()
                page.wait_for_selector("#settingsModal", state="hidden")
                assert page.locator(".launchpad").count() == 1, (
                    "le launchpad a disparu après rechargement"
                )
                run.dismiss_updates()

            with run.step("captures-de-reference"):
                self._show_home(run)
                visual.assert_snapshot(
                    page, "fabhome-launchpad-sombre-desktop"
                )

                self._open_settings(run)
                page.select_option(
                    '#settingsForm select[name="theme"]', "light"
                )
                self._save_settings(
                    page,
                    "() => document.documentElement.dataset.fhTheme"
                    " === 'light'",
                )
                self._show_home(run)
                assert page.locator(".launchpad-app").count() == len(APP_KEYS)
                visual.assert_snapshot(page, "fabhome-launchpad-clair-desktop")

                self._open_settings(run)
                page.select_option(
                    '#settingsForm select[name="theme"]', "dark"
                )
                self._save_settings(
                    page,
                    "() => document.documentElement.dataset.fhTheme"
                    " === 'dark'",
                )
                self._show_home(run)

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
