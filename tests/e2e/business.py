"""Parcours métier des applications, après le scénario d'authentification.

Chaque fonction part d'une base temporaire vierge préparée par ``server.py`` :
FabHome bascule l'accueil et vérifie le rafraîchissement des statuts, Fabtrack
y crée un préparateur et un type d'activité, PretGo une personne. FabBoard
utilise ses gabarits par défaut.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from support import SmokeRun


def _marker(prefix: str) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    return f"{prefix} {stamp}"


def _text(locator) -> str:
    """Texte DOM brut, sans transformation CSS (`text-transform`)."""
    return (locator.text_content() or "").strip()


def fabhome(run: "SmokeRun") -> None:
    """Basculer l'accueil et vérifier le rafraîchissement des statuts."""
    with run.step("launchpad"):
        page = run.page
        page.goto(run.base + "/?edit=1", wait_until="load")
        run.dismiss_updates()

        page.click('[data-action="open-settings"]')
        page.wait_for_selector("#settingsModal.show")
        page.select_option(
            '#settingsForm select[name="home_mode"]', "launchpad"
        )
        page.click('#settingsForm button[type="submit"]')
        page.wait_for_function(
            "() => Boolean(document.querySelector('.launchpad'))"
        )
        run.dismiss_updates()
        tile = page.locator(".launchpad-app")
        assert tile.count() == 1, "la tuile FabSuite n'a pas été rendue"
        app_id = int(tile.get_attribute("data-suite-app-id"))
        assert _text(tile.locator(".launchpad-app-status-label")) == (
            "En ligne"
        ), "le statut initial de la tuile est incorrect"

        # Succès : le statut de la tuile et le résumé changent, l'heure est
        # mémorisée pour l'échec suivant.
        page.route(
            "**/api/suite/apps",
            lambda route: route.fulfill(
                status=200,
                content_type="application/json",
                body=json.dumps(
                    [{"id": app_id, "enabled": 1, "status": "unreachable"}]
                ),
            ),
        )
        page.click("[data-launchpad-refresh]")
        page.wait_for_function(
            r"""id => document.querySelector(
                `.launchpad-app[data-suite-app-id="${id}"] `
                + '.launchpad-app-status-label'
            )?.textContent.trim() === 'Hors ligne'""",
            arg=app_id,
        )
        page.wait_for_function(
            "() => !document.querySelector("
            "'[data-launchpad-refresh]').disabled"
        )
        updated = _text(page.locator("[data-launchpad-updated]"))
        prefix = "Mis à jour à "
        assert updated.startswith(prefix), (
            f"heure de rafraîchissement absente : {updated!r}"
        )
        success_time = updated[len(prefix):]
        assert _text(page.locator(".launchpad-summary")) == (
            "0/1 en ligne"
        ), "le résumé n'a pas suivi le statut rafraîchi"

        # Échec réseau : le statut et le résumé restent ceux du dernier succès,
        # et l'heure affichée reste celle du succès.
        page.unroute("**/api/suite/apps")
        page.route(
            "**/api/suite/apps",
            lambda route: route.abort(),
        )
        page.click("[data-launchpad-refresh]")
        page.wait_for_function(
            "time => (document.querySelector("
            "'[data-launchpad-updated]')?.textContent || "
            "'').includes('dernière mise à jour à ' + time)",
            arg=success_time,
        )
        page.wait_for_function(
            "() => !document.querySelector("
            "'[data-launchpad-refresh]').disabled"
        )
        assert page.locator("[data-launchpad-updated]").evaluate(
            "el => el.classList.contains('is-stale')"
        ), "l'état d'erreur n'est pas signalé"
        assert _text(tile.locator(".launchpad-app-status-label")) == (
            "Hors ligne"
        ), "le dernier statut connu a été perdu"
        assert _text(page.locator(".launchpad-summary")) == (
            "0/1 en ligne"
        ), "le dernier résumé connu a été perdu"
        page.unroute("**/api/suite/apps")

        run.dismiss_updates()
        page.click('[data-action="open-settings"]')
        page.wait_for_selector("#settingsModal.show")
        page.select_option(
            '#settingsForm select[name="home_mode"]', "grid"
        )
        page.click('#settingsForm button[type="submit"]')
        page.wait_for_function(
            "() => !document.querySelector('.launchpad')"
        )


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
    "fabhome": fabhome,
    "fabtrack": fabtrack,
    "pretgo": pretgo,
    "fabboard": fabboard,
}
