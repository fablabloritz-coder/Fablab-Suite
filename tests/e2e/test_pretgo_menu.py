"""Scénario de non-régression : le menu admin du header passe au-dessus du contenu.

Le menu « Admin » est un `.dropdown-menu` de Bootstrap, avec `z-index: 1000`.
Ce `z-index` n'a d'effet que dans le contexte d'empilement le plus proche : la
barre d'onglets `.fs-onglets` de `fabsuite-anim.css` en crée un avec
`isolation: isolate` (nécessaire au fond glissant de l'onglet actif). Les cartes
Bootstrap sont `position: relative` sans `z-index` : peintes après l'en-tête dans
l'ordre du document, elles recouvraient la fin du menu sur `/etiquettes`,
l'accueil et `/personnes`. L'en-tête a reçu son propre contexte d'empilement
(`PretGo/static/css/style.css`), qui le place au-dessus du contenu.

Le test ouvre le menu admin sur deux pages et vérifie, pour chaque entrée, que le
point central de son rectangle appartient bien au menu et non à un élément de la
page. Il clique ensuite la dernière entrée et vérifie l'arrivée sur sa page :
c'est la preuve que le bas du menu reçoit réellement le clic.

La vue fait 1600 px de large : le menu complet est affiché, entièrement dans la
fenêtre, et les cartes de la page recouvrent la zone du menu — la condition exacte
du défaut.
"""

import unittest
from dataclasses import replace

from playwright.sync_api import sync_playwright

from apps import SPECS
from support import SmokeRun

NEW_PASSWORD = "E2e-menu-header-2026!"
VIEWPORT = {"width": 1600, "height": 900}
PAGES = ("/etiquettes", "/")

# Pour chaque entrée du menu : son libellé, le point testé et l'élément qui
# reçoit le clic à cet endroit. `dans_menu` vaut vrai quand cet élément est le
# menu lui-même ou l'un de ses enfants.
PROBE = """
() => {
  const menu = document.querySelector('.pg-entete .dropdown-menu');
  if (!menu) return { erreur: 'menu admin absent' };
  const entrees = [];
  for (const item of menu.querySelectorAll('.dropdown-item')) {
    const r = item.getBoundingClientRect();
    const x = r.left + r.width / 2;
    const y = r.top + r.height / 2;
    const cible = document.elementFromPoint(x, y);
    entrees.push({
      libelle: item.textContent.trim(),
      x: Math.round(x),
      y: Math.round(y),
      dans_menu: Boolean(cible && cible.closest('.dropdown-menu')),
      recu: cible ? (cible.className || cible.tagName).toString().slice(0, 80) : null,
      derniere: item === menu.querySelector('.dropdown-item:last-of-type'),
    });
  }
  return { entrees, est_ouvert: menu.classList.contains('show') };
}
"""


class PretGoMenuHeaderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._playwright = sync_playwright().start()
        cls.browser = cls._playwright.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls._playwright.stop()

    def test_pretgo_menu_admin_au_dessus_du_contenu(self):
        spec = replace(SPECS["pretgo"], viewport=VIEWPORT)
        with SmokeRun(spec, self.browser) as run:
            run.login_and_change_password(NEW_PASSWORD)
            for path in PAGES:
                self._menu_au_dessus(run, path)
            self._derniere_entree_cliquable(run)
            run.assert_no_page_errors()

    def _ouvrir_menu(self, run: SmokeRun, path: str) -> None:
        page = run.page
        page.goto(run.base + path, wait_until="domcontentloaded")
        # Laisser l'animation de page (160 ms) se terminer : un `transform`
        # encore actif sur <main> fausserait faute de cause la mesure.
        page.wait_for_timeout(600)
        run.dismiss_updates()
        page.locator(
            '.pg-entete a.dropdown-toggle:has-text("Admin")'
        ).first.click()
        page.wait_for_selector(".pg-entete .dropdown-menu.show")
        page.wait_for_timeout(300)

    def _menu_au_dessus(self, run: SmokeRun, path: str) -> None:
        with run.step(f"menu-admin-au-dessus-{path.strip('/') or 'accueil'}"):
            self._ouvrir_menu(run, path)
            mesure = run.page.evaluate(PROBE)
            self.assertNotIn("erreur", mesure, f"{path} : {mesure.get('erreur')}")
            self.assertTrue(
                mesure["est_ouvert"], f"{path} : le menu admin ne s'ouvre pas"
            )
            self.assertTrue(mesure["entrees"], f"{path} : menu admin vide")
            recouverts = [
                f"{entree['libelle']} (point {entree['x']},{entree['y']} reçu "
                f"par {entree['recu']})"
                for entree in mesure["entrees"]
                if not entree["dans_menu"]
            ]
            self.assertEqual(
                recouverts,
                [],
                f"{path} : entrées du menu admin recouvertes par le contenu : "
                + ", ".join(recouverts),
            )
            run.page.keyboard.press("Escape")

    def _derniere_entree_cliquable(self, run: SmokeRun) -> None:
        """La dernière entrée reçoit le clic et ouvre sa page."""
        with run.step("menu-admin-derniere-entree-cliquee"):
            page = run.page
            self._ouvrir_menu(run, "/etiquettes")
            derniere = page.locator(
                ".pg-entete .dropdown-menu.show .dropdown-item"
            ).last
            libelle = derniere.inner_text().strip()
            derniere.click()
            page.wait_for_load_state("domcontentloaded")
            self.assertIn(
                "/admin/rentree",
                page.url,
                f"la dernière entrée « {libelle} » n'a pas ouvert sa page "
                f"(URL {page.url})",
            )
