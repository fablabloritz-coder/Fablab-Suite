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

    def _verifier_reglages(self, run, app_id, action_verrouillee, capture):
        """Ouvre /acces-admin sur l'onglet de l'app et vérifie le verrou."""
        page = run.page
        with run.step(f"reglages-acces-admin-{app_id}"):
            page.goto(run.base + "/acces-admin", wait_until="load")
            page.wait_for_selector("[data-fs-acces-page]")
            page.locator(f'[data-fs-acces-onglet="{app_id}"]').click()
            panneau = page.locator(f'[data-fs-acces-panneau="{app_id}"]')
            self.assertTrue(panneau.is_visible())
            ligne = panneau.locator(
                f'.fs-acces-action[data-fs-acces-action="{action_verrouillee}"]'
            )
            self.assertEqual(ligne.count(), 1)
            self.assertTrue(
                ligne.locator("input[data-fs-acces-case]").is_disabled()
            )
            self.assertEqual(ligne.locator(".fs-acces-cadenas").count(), 1)
            self.assertNotIn("fonds d'applis", page.content().lower())

            # L'API refuse de désactiver une action toujours protégée.
            reponse = page.evaluate(
                """async (actionId) => {
                    const meta = document.querySelector('meta[name="csrf-token"]');
                    const headers = {
                        'Content-Type': 'application/json',
                        'Accept': 'application/json'
                    };
                    if (meta && meta.content) headers['X-CSRF-Token'] = meta.content;
                    const r = await fetch('/acces-admin/api/policy', {
                        method: 'PUT',
                        credentials: 'same-origin',
                        headers,
                        body: JSON.stringify({action_id: actionId, level: 'free'})
                    });
                    let corps = null;
                    try { corps = await r.json(); } catch (e) { corps = null; }
                    return {status: r.status, corps};
                }""",
                action_verrouillee,
            )
            self.assertEqual(reponse["status"], 400, reponse)
            self.assertEqual(reponse["corps"]["code"], "action_locked")

            CAPTURES.mkdir(parents=True, exist_ok=True)
            page.screenshot(
                path=str(CAPTURES / capture),
                full_page=True,
            )

    def _dialogue(self, run, libelle, capture):
        page = run.page
        dialogue = page.locator("dialog.fs-acces-demande[open]")
        dialogue.wait_for(state="visible")
        self.assertIn(
            libelle,
            dialogue.locator("[data-fs-acces-libelle]").inner_text(),
        )
        self.assertIn("La session du poste reste ouverte", dialogue.inner_text())
        page.screenshot(
            path=str(CAPTURES / capture),
            full_page=False,
        )
        return dialogue

    def _confirmer(self, dialogue, password):
        # Mauvais mot de passe : erreur claire, fenêtre ouverte.
        dialogue.locator("input[type=password]").fill("mauvais")
        dialogue.locator("[data-fs-acces-confirmer]").click()
        erreur = dialogue.locator(".fs-acces-demande-erreur")
        erreur.wait_for(state="visible")
        self.assertIn("incorrect", erreur.inner_text().lower())
        # Bon mot de passe : le jeton court rejoue l'action.
        dialogue.locator("input[type=password]").fill(password)
        dialogue.locator("[data-fs-acces-confirmer]").click()
        dialogue.wait_for(state="hidden")

    def test_reglages_et_demande_de_mot_de_passe_pretgo(self):
        with SmokeRun(SPECS["pretgo"], self.browser) as run:
            page = run.page
            run.anonymous()
            run.protected_action()
            run.login_and_change_password(NEW_PASSWORD)
            run.context.set_extra_http_headers({})

            self._verifier_reglages(
                run,
                "pretgo",
                "pretgo.reset",
                "3-reglages-acces-admin-pretgo.png",
            )

            with run.step("demande-mot-de-passe-pretgo"):
                page.goto(run.base + "/categories-personnes", wait_until="load")
                run.dismiss_updates()
                nom = "E2E Catégorie Acces Admin"
                page.fill('input[name="libelle"]', nom)
                page.locator(
                    'form[action*="/categories-personnes"] '
                    'button[type="submit"]'
                ).first.click()
                dialogue = self._dialogue(
                    run,
                    "Catégories de personnes",
                    "4-demande-mot-de-passe-pretgo.png",
                )
                # La saisie reste sur la page sous la fenêtre.
                self.assertEqual(
                    page.input_value('input[name="libelle"]'), nom
                )
                self._confirmer(dialogue, NEW_PASSWORD)
                page.wait_for_function(
                    "nom => document.body.innerText.includes(nom)",
                    arg=nom,
                )
                self.assertEqual(
                    page.locator("dialog.fs-acces-demande[open]").count(), 0
                )
                reponse = page.goto(run.base + "/acces-admin", wait_until="load")
                self.assertEqual(reponse.status, 200)

            run.assert_no_page_errors()

    def test_reglages_et_demande_de_mot_de_passe_fabinventory(self):
        with SmokeRun(SPECS["fabinventory"], self.browser) as run:
            page = run.page
            run.anonymous()
            run.protected_action()
            run.login_and_change_password(NEW_PASSWORD)
            run.context.set_extra_http_headers({})

            self._verifier_reglages(
                run,
                "fabinventory",
                "fabinventory.admin.catalog",
                "5-reglages-acces-admin-fabinventory.png",
            )

            with run.step("demande-mot-de-passe-fabinventory"):
                page.goto(run.base + "/admin/logiciels", wait_until="load")
                run.dismiss_updates()
                page.locator(
                    '[data-bs-toggle="modal"][data-bs-target="#modalAjout"]'
                ).first.click()
                page.wait_for_selector("#modalAjout.show")
                nom = "E2E Logiciel Acces Admin"
                page.fill('#modalAjout input[name="nom"]', nom)
                page.locator(
                    '#modalAjout button[type="submit"]'
                ).click()
                dialogue = self._dialogue(
                    run,
                    "Catalogue des logiciels",
                    "6-demande-mot-de-passe-fabinventory.png",
                )
                self.assertEqual(
                    page.input_value('#modalAjout input[name="nom"]'), nom
                )
                self._confirmer(dialogue, NEW_PASSWORD)
                page.get_by_text(nom, exact=True).first.wait_for(state="visible")
                self.assertEqual(
                    page.locator("dialog.fs-acces-demande[open]").count(), 0
                )
                reponse = page.goto(run.base + "/acces-admin", wait_until="load")
                self.assertEqual(reponse.status, 200)

            with run.step("formulaire-auth-fabinventory"):
                # Un formulaire d'authentification exempté doit rendre son HTML
                # d'erreur (200) comme le navigateur, sans perdre le message.
                page.goto(run.base + "/admin/settings", wait_until="load")
                run.dismiss_updates()
                formulaire = page.locator("form").filter(
                    has=page.locator('input[name="old_password"]')
                ).first
                formulaire.locator('input[name="old_password"]').fill(
                    "mauvais-mot-de-passe"
                )
                formulaire.locator('input[name="new_password"]').fill(
                    "Nouveau-123456"
                )
                formulaire.locator('input[name="confirm_password"]').fill(
                    "Nouveau-123456"
                )
                formulaire.locator('button[type="submit"]').click()
                page.get_by_text(
                    "Mot de passe actuel incorrect."
                ).wait_for(state="visible")

            run.assert_no_page_errors()

    def test_reglages_et_demande_de_mot_de_passe_fabboard(self):
        with SmokeRun(SPECS["fabboard"], self.browser) as run:
            page = run.page
            run.anonymous()
            run.protected_action()
            run.login_and_change_password(NEW_PASSWORD)
            run.context.set_extra_http_headers({})

            self._verifier_reglages(
                run,
                "fabboard",
                "fabboard.slides.delete_all",
                "7-reglages-acces-admin-fabboard.png",
            )

            with run.step("demande-mot-de-passe-fabboard"):
                page.goto(run.base + "/slides", wait_until="load")
                page.wait_for_load_state("load")
                run.dismiss_updates()
                page.wait_for_function(
                    "() => typeof currentLayouts !== 'undefined' "
                    "&& currentLayouts.length > 0"
                )
                page.click("#btnAddSlide")
                page.wait_for_selector("#slideModal.show")
                nom = "E2E Slide Acces Admin"
                page.fill("#slideName", nom)
                page.wait_for_selector("#layoutSelector .layout-option")
                page.locator("#layoutSelector .layout-option").first.click()
                page.click("#btnSaveSlide")
                dialogue = self._dialogue(
                    run,
                    "Créer, modifier, supprimer, réordonner une diapo",
                    "8-demande-mot-de-passe-fabboard.png",
                )
                self.assertEqual(page.input_value("#slideName"), nom)
                self._confirmer(dialogue, NEW_PASSWORD)
                page.wait_for_function(
                    "text => (document.querySelector('#slidesList')"
                    "?.innerText || '').includes(text)",
                    arg=nom,
                )
                self.assertEqual(
                    page.locator("dialog.fs-acces-demande[open]").count(), 0
                )
                reponse = page.goto(run.base + "/acces-admin", wait_until="load")
                self.assertEqual(reponse.status, 200)

            run.assert_no_page_errors()

    def test_reglages_et_demande_de_mot_de_passe_fabhome(self):
        with SmokeRun(SPECS["fabhome"], self.browser) as run:
            page = run.page
            run.anonymous()
            run.protected_action()
            run.login_and_change_password(NEW_PASSWORD)
            run.context.set_extra_http_headers({})

            self._verifier_reglages(
                run,
                "fabhome",
                "fabhome.secure_access",
                "9-reglages-acces-admin-fabhome.png",
            )

            with run.step("demande-mot-de-passe-fabhome"):
                page.goto(run.base + "/raccourcis", wait_until="load")
                run.dismiss_updates()
                nom = "E2E Groupe Acces Admin"
                page.fill("#group-name", nom)
                page.locator(
                    ".lz-group-create button[type=submit]"
                ).click()
                dialogue = self._dialogue(
                    run,
                    "Ajouter, modifier, supprimer ou déplacer un raccourci",
                    "10-demande-mot-de-passe-fabhome.png",
                )
                self.assertEqual(page.input_value("#group-name"), nom)
                self._confirmer(dialogue, NEW_PASSWORD)
                page.wait_for_function(
                    "nom => Array.from("
                    "document.querySelectorAll('.lz-group-name-input')"
                    ").some(i => i.value === nom)",
                    arg=nom,
                )
                self.assertEqual(
                    page.locator("dialog.fs-acces-demande[open]").count(), 0
                )
                reponse = page.goto(run.base + "/acces-admin", wait_until="load")
                self.assertEqual(reponse.status, 200)

            run.assert_no_page_errors()
