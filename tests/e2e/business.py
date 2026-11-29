"""Parcours métier des applications, après le scénario d'authentification.

Chaque fonction part d'une base temporaire vierge préparée par ``server.py`` :
Fabtrack y crée un préparateur et un type d'activité, PretGo une personne.
FabBoard utilise ses gabarits par défaut.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from support import SmokeRun


def _marker(prefix: str) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    return f"{prefix} {stamp}"


def fabtrack(run: "SmokeRun") -> None:
    """Saisir une consommation depuis le formulaire principal."""
    marker = _marker("E2E Fabtrack")
    with run.step("saisie-fabtrack"):
        page = run.page
        page.goto(run.base + "/", wait_until="domcontentloaded")
        page.wait_for_load_state("load")
        run.dismiss_updates()

        page.wait_for_selector(
            '#currentUser option:not([value=""])', state="attached"
        )
        page.select_option("#currentUser", label="E2E Préparateur")
        page.wait_for_selector("[data-action-id] .activity-type-btn")
        page.locator(
            "[data-action-id] .activity-type-btn", has_text="E2E Type"
        ).first.click()
        page.wait_for_function(
            "() => document.querySelector("
            "'[data-action-id] .f-type-activite'"
            ")?.value !== ''"
        )

        page.fill("#projet_nom", marker)
        page.fill(
            "#date_saisie",
            datetime.now().strftime("%Y-%m-%dT%H:%M"),
        )
        # Le garde-fou de seuil/doublon peut demander une confirmation.
        page.once("dialog", lambda dialog: dialog.accept())
        page.click("#submitBtn")
        page.wait_for_function(
            "text => (document.querySelector('#recentTable')"
            "?.innerText || '').includes(text)",
            arg=marker,
        )


def pretgo(run: "SmokeRun") -> None:
    """Créer un prêt en sélectionnant une personne et un objet en texte libre."""
    marker = _marker("E2E Prêt")
    with run.step("creation-pret"):
        page = run.page
        page.goto(run.base + "/nouveau-pret", wait_until="domcontentloaded")
        page.wait_for_load_state("load")
        run.dismiss_updates()
        # scanner.js injecte le jeton CSRF dans le formulaire au chargement.
        page.wait_for_selector(
            '#formNouveauPret input[name="_csrf_token"]', state="attached"
        )

        page.fill("#personne-search", "E2E")
        page.wait_for_selector("#autocomplete-results .autocomplete-item")
        page.locator("#autocomplete-results .autocomplete-item").first.click()
        assert page.input_value("#personne_id"), (
            "la sélection de la personne n'a pas rempli personne_id"
        )

        page.locator('input[name="free_text_items[]"]').first.fill(marker)
        page.click("#btn-valider-pret")
        page.wait_for_selector("#modalEngagement.show")
        page.click("#btn-confirmer-pret")
        page.wait_for_function("() => window.location.pathname === '/'")
        page.wait_for_function(
            "text => document.body.innerText.includes(text)", arg=marker
        )


def fabboard(run: "SmokeRun") -> None:
    """Ajouter une slide sur le second écran depuis l'écran de configuration."""
    marker = _marker("E2E Slide")
    with run.step("ajout-slide"):
        page = run.page
        page.goto(run.base + "/slides", wait_until="domcontentloaded")
        page.wait_for_load_state("load")
        run.dismiss_updates()
        page.wait_for_function(
            "() => typeof currentLayouts !== 'undefined' "
            "&& currentLayouts.length > 0"
        )

        page.click("#btnAddSlide")
        page.wait_for_selector("#slideModal.show")
        page.fill("#slideName", marker)
        page.select_option("#slideEcran", "2")
        page.wait_for_selector("#layoutSelector .layout-option")
        page.locator("#layoutSelector .layout-option").first.click()
        page.click("#btnSaveSlide")
        page.wait_for_function(
            "() => !document.getElementById('slideModal')"
            ".classList.contains('show')"
        )
        page.wait_for_function(
            "text => (document.querySelector('#slidesList')"
            "?.innerText || '').includes(text)",
            arg=marker,
        )

        response = run.context.request.get(run.base + "/api/slides")
        assert response.ok, f"/api/slides : HTTP {response.status}"
        slides = response.json()["data"]
        assert any(
            slide["nom"] == marker and slide["ecran"] == 2 for slide in slides
        ), f"la slide {marker!r} n'a pas été créée sur l'écran 2"


BUSINESS_FLOWS = {
    "fabtrack": fabtrack,
    "pretgo": pretgo,
    "fabboard": fabboard,
}
