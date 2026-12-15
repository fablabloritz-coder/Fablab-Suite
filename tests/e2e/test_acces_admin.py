"""Politique d'accès admin : page de réglages et fenêtre de confirmation.

Parcourt l'interface réelle de FabTrack : ouverture de la page « Accès admin »
depuis les Paramètres, vérification des onglets et des sections, bascule d'une
case puis retour au défaut, et demande ponctuelle du mot de passe sur une
action protégée. Les captures sont enregistrées dans
``docs/captures/acces-admin``.
"""

import unittest
from pathlib import Path

from playwright.sync_api import sync_playwright

from apps import SPECS
from support import ROOT, SmokeRun

CAPTURES = ROOT / "docs" / "captures" / "acces-admin"
NEW_PASSWORD = "E2e-acces-admin-2026!"


class AccesAdminTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._playwright = sync_playwright().start()
        cls.browser = cls._playwright.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls._playwright.stop()

    def test_reglages_et_demande_de_mot_de_passe_fabtrack(self):
        with SmokeRun(SPECS["fabtrack"], self.browser) as run:
            page = run.page
            run.anonymous()
            run.protected_action()
            run.login_and_change_password(NEW_PASSWORD)
            # Le parcours de connexion pose le jeton CSRF sur tout le contexte ;
            # on le retire pour vérifier que la page réelle lit bien son propre
            # jeton (meta csrf-token) sans en-tête injecté par le banc.
            run.context.set_extra_http_headers({})

            with run.step("reglages-acces-admin"):
                page.goto(run.base + "/parametres", wait_until="load")
                run.dismiss_updates()
                lien = page.locator(
                    'a[href*="/acces-admin"]', has_text="Accès admin"
                )
                self.assertEqual(lien.count(), 1, "lien Accès admin absent des Paramètres")
                lien.click()
                page.wait_for_url("**/acces-admin**")
                page.wait_for_selector("[data-fs-acces-page]")

                onglets = page.locator("[data-fs-acces-onglet]")
                self.assertEqual(onglets.count(), 6)
                noms = onglets.evaluate_all(
                    "els => els.map(el => el.dataset.fsAccesOnglet)"
                )
                self.assertEqual(
                    noms,
                    [
                        "fabtrack",
                        "pretgo",
                        "fabinventory",
                        "fabboard",
                        "fabhome",
                        "suite",
                    ],
                )
                for titre in (
                    "Tous les jours — libre",
                    "Proposé (coché)",
                    "Toujours protégé",
                ):
                    self.assertGreaterEqual(page.get_by_text(titre).count(), 1)
                self.assertTrue(
                    page.locator(
                        '[data-fs-acces-panneau="fabtrack"] '
                        "[data-fs-acces-reset]"
                    ).is_visible()
                )
                verrouillee = page.locator(
                    '.fs-acces-action[data-fs-acces-action="fabtrack.reset"] '
                    "input[data-fs-acces-case]"
                )
                self.assertTrue(verrouillee.is_disabled())
                self.assertEqual(
                    page.locator(
                        '.fs-acces-action[data-fs-acces-action="fabtrack.reset"] '
                        ".fs-acces-cadenas"
                    ).count(),
                    1,
                )
                self.assertNotIn("fonds d'applis", page.content().lower())

                CAPTURES.mkdir(parents=True, exist_ok=True)
                page.screenshot(
                    path=str(CAPTURES / "1-reglages-acces-admin.png"),
                    full_page=True,
                )

                # Bascule d'une case proposée vers « libre », puis retour.
                action_id = "fabtrack.import.csv"
                case = page.locator(
                    f'.fs-acces-action[data-fs-acces-action="{action_id}"] '
                    "input[data-fs-acces-case]"
                )
                self.assertTrue(case.is_checked())
                case.click()
                page.wait_for_function(
                    """id => Boolean(document.querySelector(
                        `.fs-acces-liste[data-fs-acces-liste="free"] ` +
                        `.fs-acces-action[data-fs-acces-action="${id}"]`
                    ))""",
                    arg=action_id,
                )
                case = page.locator(
                    f'.fs-acces-action[data-fs-acces-action="{action_id}"] '
                    "input[data-fs-acces-case]"
                )
                self.assertFalse(case.is_checked())
                case.click()
                page.wait_for_function(
                    """id => Boolean(document.querySelector(
                        `.fs-acces-liste[data-fs-acces-liste="checked"] ` +
                        `.fs-acces-action[data-fs-acces-action="${id}"]`
                    ))""",
                    arg=action_id,
                )
                page.wait_for_function(
                    """() => Boolean(document.querySelector(
                        '[data-fs-acces-panneau="fabtrack"] '
                        + '[data-fs-acces-statut]')
                        ?.textContent?.includes('enregistré'))"""
                )

                # Un autre onglet affiche ses propres sections.
                page.locator(
                    '[data-fs-acces-onglet="suite"]'
                ).click()
                self.assertTrue(
                    page.locator(
                        '.fs-acces-action[data-fs-acces-action="suite.all_data"]'
                    ).is_visible()
                )
                self.assertTrue(
                    page.locator(
                        '[data-fs-acces-panneau="suite"] '
                        '.fs-acces-action[data-fs-acces-action="suite.all_data"] '
                        "input[data-fs-acces-case]"
                    ).is_disabled()
                )
                page.locator('[data-fs-acces-onglet="fabtrack"]').click()

            with run.step("demande-mot-de-passe-fabtrack"):
                # Action cochée : l'écriture est refusée puis la fenêtre
                # commune demande le mot de passe sans quitter la page.
                page.evaluate(
                    """() => {
                        window.__accesResultat = null;
                        fetch('/api/preparateurs', {
                            method: 'POST',
                            credentials: 'same-origin',
                            headers: {
                                'Content-Type': 'application/json',
                                'Accept': 'application/json'
                            },
                            body: JSON.stringify({nom: 'E2E Acces Admin'})
                        })
                        .then(async (reponse) => {
                            let corps = null;
                            try { corps = await reponse.json(); }
                            catch (e) { corps = null; }
                            window.__accesResultat = {
                                status: reponse.status, corps
                            };
                        })
                        .catch((erreur) => {
                            window.__accesResultat = {
                                status: 0, erreur: String(erreur)
                            };
                        });
                    }"""
                )
                dialogue = page.locator("dialog.fs-acces-demande[open]")
                dialogue.wait_for(state="visible")
                self.assertIn(
                    "Gérer les classes, référents, préparateurs",
                    dialogue.locator("[data-fs-acces-libelle]").inner_text(),
                )
                self.assertIn(
                    "La session du poste reste ouverte",
                    dialogue.inner_text(),
                )
                self.assertIn(
                    "action demandée", dialogue.inner_text().lower()
                )
                page.screenshot(
                    path=str(CAPTURES / "2-demande-mot-de-passe-fabtrack.png"),
                    full_page=False,
                )

                # Mauvais mot de passe : erreur claire, la fenêtre reste ouverte.
                dialogue.locator("input[type=password]").fill("mauvais")
                dialogue.locator("[data-fs-acces-confirmer]").click()
                erreur = dialogue.locator(".fs-acces-demande-erreur")
                erreur.wait_for(state="visible")
                self.assertIn("incorrect", erreur.inner_text().lower())
                self.assertEqual(
                    page.evaluate("() => window.__accesResultat"), None
                )

                # Bon mot de passe : l'action est rejouée avec le jeton court.
                dialogue.locator("input[type=password]").fill(NEW_PASSWORD)
                dialogue.locator("[data-fs-acces-confirmer]").click()
                page.wait_for_function(
                    "() => window.__accesResultat !== null"
                )
                resultat = page.evaluate("() => window.__accesResultat")
                self.assertEqual(resultat["status"], 200, resultat)
                self.assertTrue(resultat["corps"].get("success"), resultat)
                self.assertEqual(
                    page.locator("dialog.fs-acces-demande[open]").count(), 0
                )

                # La session du poste reste ouverte et l'admin garde l'accès.
                reponse = page.goto(run.base + "/acces-admin", wait_until="load")
                self.assertEqual(reponse.status, 200)
                self.assertIn(
                    "Accès admin", page.locator("h1").inner_text()
                )

            with run.step("formulaire-natif-stock"):
                # Le formulaire HTML natif d'ajout d'article passe par fetch :
                # la fenêtre s'ouvre, la saisie reste sur la page et l'article
                # est créé après confirmation.
                page.goto(run.base + "/stock/articles", wait_until="load")
                run.dismiss_updates()
                page.locator(
                    'button[data-bs-target="#addArticleModal"]'
                ).click()
                page.wait_for_selector("#addArticleModal.show")
                nom_article = "E2E Article Acces Admin"
                page.fill(
                    '#addArticleModal input[name="nom"]', nom_article
                )
                page.locator(
                    '#addArticleModal button[type="submit"]'
                ).click()
                dialogue = page.locator("dialog.fs-acces-demande[open]")
                dialogue.wait_for(state="visible")
                self.assertIn(
                    "Gérer les articles, fournisseurs",
                    dialogue.locator("[data-fs-acces-libelle]").inner_text(),
                )
                dialogue.locator("input[type=password]").fill(NEW_PASSWORD)
                dialogue.locator("[data-fs-acces-confirmer]").click()
                page.wait_for_url("**/stock/articles**")
                page.wait_for_function(
                    "nom => document.body.innerText.includes(nom)",
                    arg=nom_article,
                )

            run.assert_no_page_errors()
