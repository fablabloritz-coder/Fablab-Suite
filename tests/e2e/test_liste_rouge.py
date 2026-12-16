"""Scénario navigateur dédié à la liste rouge PretGo.

Le test de fumée PretGo couvre le prêt nominal. Celui-ci vérifie le parcours
de la page `/admin/liste-rouge` dans un vrai navigateur : accès réservé à
l'admin, ajout par autocomplétion, remplacement du motif sans doublon, alerte
au prêt et confirmation par mot de passe administrateur, trace sur la fiche du
prêt, retrait, puis disparition de l'alerte.

Les refus serveur (motif obligatoire, mauvais mot de passe, limitation des
tentatives, API sans motif) restent couverts par
`PretGo/tests/test_liste_rouge.py`. Ce scénario se limite au câblage navigateur
et à l'intégration entre la page d'administration et la page de prêt.
"""

import unittest

from playwright.sync_api import sync_playwright

from apps import SPECS
from support import SmokeRun

NEW_PASSWORD = "E2e-liste-rouge-2026!"
MOTIF = "Matériel non restitué — scénario e2e"
MOTIF_REMPLACE = "Dégradation constatée — motif remplacé"
MARQUEUR_PRET = "E2E Prêt liste rouge"


class ListeRougeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._playwright = sync_playwright().start()
        cls.browser = cls._playwright.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls._playwright.stop()

    def test_pretgo_liste_rouge(self):
        self.dialogs: list[str] = []
        with SmokeRun(SPECS["pretgo"], self.browser) as run:
            # Un dialogue natif non traité bloquerait les appels Playwright.
            run.page.on("dialog", self._accepter_dialogue)
            self._acces_refuse(run)
            run.login_and_change_password(NEW_PASSWORD)
            run.liberer_actions_proposees()
            self._ajout(run)
            self._remplacement(run)
            self._pret_avec_confirmation(run)
            self._retrait(run)
            self._pret_sans_confirmation(run)
            run.assert_no_page_errors()

    def _accepter_dialogue(self, dialog) -> None:
        self.dialogs.append(dialog.message)
        dialog.accept()

    def _acces_refuse(self, run: SmokeRun) -> None:
        """La page reste réservée à l'administration."""
        with run.step("liste-rouge-acces-refuse"):
            response = run.context.request.get(
                run.base + "/admin/liste-rouge", max_redirects=0
            )
            location = response.headers.get("location", "")
            assert response.status in (302, 303) and "/admin/login" in location, (
                "la liste rouge est accessible sans session : "
                f"HTTP {response.status} Location={location!r}"
            )

    def _ouvrir_liste(self, run: SmokeRun):
        page = run.page
        response = page.goto(
            run.base + "/admin/liste-rouge", wait_until="domcontentloaded"
        )
        assert response is not None and response.ok, (
            f"/admin/liste-rouge : HTTP {response.status if response else '?'}"
        )
        run.dismiss_updates()
        return page

    def _lignes_liste(self, page):
        """Lignes du tableau de la carte « Personnes signalées »."""
        return page.locator(
            ".card", has_text="Personnes signalées"
        ).locator("tbody tr")

    def _choisir_personne(self, page, champ: str, resultats: str) -> None:
        """Saisit « E2E » et sélectionne la personne préparée par server.py."""
        page.fill(champ, "E2E")
        page.wait_for_selector(f"{resultats} .autocomplete-item")
        item = page.locator(f"{resultats} .autocomplete-item").first
        assert "E2E Prêt" in item.inner_text(), (
            "l'autocomplétion ne propose pas la personne attendue : "
            f"{item.inner_text()!r}"
        )
        item.click()

    def _ajout(self, run: SmokeRun) -> None:
        """Ajoute un signalement depuis la page d'administration."""
        with run.step("liste-rouge-ajout"):
            page = self._ouvrir_liste(run)
            self._choisir_personne(page, "#lr-search", "#lr-results")
            assert page.input_value("#lr-personne-id").isdigit(), (
                "la sélection n'a pas renseigné la personne"
            )
            assert page.locator("#lr-submit").is_enabled(), (
                "le bouton d'enregistrement reste désactivé après sélection"
            )

            page.fill("#lr-raison", MOTIF)
            with page.expect_navigation(wait_until="domcontentloaded"):
                page.click("#lr-submit")
            run.dismiss_updates()

            assert page.locator(
                ".alert-success", has_text="ajouté(e) à la liste rouge"
            ).count() == 1, "le message de confirmation de l'ajout est absent"
            lignes = self._lignes_liste(page)
            assert lignes.count() == 1, (
                f"la liste rouge contient {lignes.count()} ligne(s) au lieu d'une"
            )
            contenu = lignes.first.inner_text()
            assert "E2E Prêt" in contenu and MOTIF in contenu, (
                f"la ligne ajoutée est incorrecte : {contenu!r}"
            )

    def _remplacement(self, run: SmokeRun) -> None:
        """Réajouter la même personne remplace son motif, sans doublon."""
        with run.step("liste-rouge-remplacement"):
            page = run.page
            self._choisir_personne(page, "#lr-search", "#lr-results")
            assert "Déjà signalé" in page.locator("#lr-selected").inner_text(), (
                "l'avertissement de remplacement du motif est absent"
            )

            page.fill("#lr-raison", MOTIF_REMPLACE)
            with page.expect_navigation(wait_until="domcontentloaded"):
                page.click("#lr-submit")
            run.dismiss_updates()

            assert page.locator(
                ".alert-success", has_text="motif mis à jour"
            ).count() == 1, "le message de mise à jour du motif est absent"
            lignes = self._lignes_liste(page)
            assert lignes.count() == 1, (
                f"le remplacement a créé un doublon : {lignes.count()} ligne(s)"
            )
            contenu = lignes.first.inner_text()
            assert MOTIF_REMPLACE in contenu and MOTIF not in contenu, (
                f"l'ancien motif n'a pas été remplacé : {contenu!r}"
            )

    def _ouvrir_pret(self, run: SmokeRun):
        page = run.page
        response = page.goto(
            run.base + "/nouveau-pret", wait_until="domcontentloaded"
        )
        assert response is not None and response.ok, (
            f"/nouveau-pret : HTTP {response.status if response else '?'}"
        )
        page.wait_for_load_state("load")
        run.dismiss_updates()
        page.wait_for_selector(
            '#formNouveauPret input[name="_csrf_token"]', state="attached"
        )
        self._choisir_personne(page, "#personne-search", "#autocomplete-results")
        return page

    def _valider_pret(self, run: SmokeRun, dialog: str | None = None) -> None:
        """Ouvre la modale d'engagement et la soumet.

        ``dialog`` est le fragment attendu dans l'alerte navigateur affichée
        avant l'envoi du formulaire (mot de passe vide).
        """
        page = run.page
        page.click("#btn-valider-pret")
        page.wait_for_selector("#modalEngagement.show")
        avant = len(self.dialogs)
        page.click("#btn-confirmer-pret")
        if dialog is not None:
            assert len(self.dialogs) == avant + 1, (
                "l'alerte navigateur de confirmation ne s'est pas affichée"
            )
            assert dialog.lower() in self.dialogs[-1].lower(), (
                f"alerte navigateur inattendue : {self.dialogs[-1]!r}"
            )

    def _pret_avec_confirmation(self, run: SmokeRun) -> None:
        """Un prêt sur liste rouge exige le mot de passe administrateur."""
        with run.step("pret-liste-rouge"):
            page = self._ouvrir_pret(run)
            assert page.locator("#liste-rouge-alerte").is_visible(), (
                "l'alerte liste rouge ne s'affiche pas pour la personne signalée"
            )
            assert page.locator("#admin_password").is_enabled(), (
                "le champ du mot de passe administrateur reste désactivé"
            )
            assert page.eval_on_selector(
                "#admin_password", "el => el.required"
            ), "le champ du mot de passe n'est pas requis"

            page.locator('input[name="free_text_items[]"]').first.fill(
                MARQUEUR_PRET
            )

            # Mot de passe vide : le navigateur bloque avant toute requête.
            self._valider_pret(run, "mot de passe administrateur")
            assert page.url.endswith("/nouveau-pret"), (
                f"le prêt a été soumis malgré l'alerte : {page.url}"
            )
            page.locator(
                "#modalEngagement [data-bs-dismiss='modal']"
            ).click()
            page.wait_for_selector("#modalEngagement", state="hidden")

            # Le bon mot de passe enregistre le prêt et sa trace.
            page.fill("#admin_password", NEW_PASSWORD)
            self._valider_pret(run)
            page.wait_for_url(run.base + "/")

            ligne = page.locator("tr", has_text=MARQUEUR_PRET)
            assert ligne.count() == 1, (
                "le prêt confirmé n'apparaît pas à l'accueil"
            )
            with page.expect_navigation(wait_until="domcontentloaded"):
                ligne.click()
            assert page.locator(
                ".badge.bg-danger",
                has_text="Prêt confirmé par mot de passe administrateur",
            ).count() == 1, (
                "la fiche du prêt ne conserve pas la trace de la confirmation"
            )

    def _retrait(self, run: SmokeRun) -> None:
        """Le retrait manuel vide la liste."""
        with run.step("liste-rouge-retrait"):
            page = self._ouvrir_liste(run)
            assert self._lignes_liste(page).count() == 1
            with page.expect_navigation(wait_until="domcontentloaded"):
                page.locator(
                    'form[action*="/admin/liste-rouge/retirer/"] '
                    'button[type="submit"]'
                ).click()
            run.dismiss_updates()

            assert page.locator(
                ".alert-success", has_text="retiré(e) de la liste rouge"
            ).count() == 1, "le message de retrait est absent"
            assert page.get_by_text(
                "Aucune personne sur liste rouge."
            ).count() == 1, "l'état vide ne revient pas après le retrait"

    def _pret_sans_confirmation(self, run: SmokeRun) -> None:
        """Après retrait, l'alerte disparaît et le champ redevient inactif."""
        with run.step("pret-apres-retrait"):
            page = self._ouvrir_pret(run)
            assert page.locator("#liste-rouge-alerte").is_hidden(), (
                "l'alerte liste rouge reste affichée après le retrait"
            )
            assert page.locator("#admin_password").is_disabled(), (
                "le champ du mot de passe reste actif après le retrait"
            )
