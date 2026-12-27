"""Parcours métier des applications, après le scénario d'authentification.

Chaque fonction part d'une base temporaire vierge préparée par ``server.py`` :
FabHome bascule l'accueil, vérifie le rafraîchissement des statuts, réinitialise
une disposition Bento réduite puis déplace une carte, un widget autonome et un
groupe non placé de la palette par glisser-déposer, et réordonne les liens
d'une carte,
Fabtrack y crée un préparateur et un type d'activité, PretGo une personne.
PretGo vérifie aussi l'aperçu du thème avant de créer un prêt.
FabBoard utilise ses gabarits par défaut.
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


def _fabhome_group(api, base: str, name: str, icon: str, col_span: int,
                   grid_row: int, grid_col: int, color: str = "") -> int:
    """Crée un groupe placé sur la grille et renvoie son identifiant."""
    payload = {
        "name": name,
        "icon": icon,
        "col_span": col_span,
        "row_span": 1,
        "grid_row": grid_row,
        "grid_col": grid_col,
    }
    if color:
        payload["background_color"] = color
    response = api.post(
        base + "/api/groups",
        data=json.dumps(payload),
        headers={"Content-Type": "application/json"},
    )
    assert response.status == 201, (
        f"création du groupe {name!r} : HTTP {response.status} "
        f"{response.text()}"
    )
    return response.json()["id"]


def _empty_cell(page, row: int, col: int):
    """Case vide unique de la grille en ``(row, col)``."""
    cell = page.locator(
        "#gridBoard .grid-cell-empty"
        f'[data-row="{row}"][data-col="{col}"]'
    )
    assert cell.count() == 1, f"la case ({row}, {col}) n'est pas libre"
    return cell


def _drag_to_cell(page, source, cell) -> None:
    """Glisser ``source`` sur ``cell``, puis attendre le rechargement du drop.

    La séquence souris est manuelle ; ``source`` doit déjà être draggable
    (poignée révélée au survol pour une carte de la grille).
    """
    source_box = source.bounding_box()
    cell_box = cell.bounding_box()
    assert source_box and cell_box, "source ou case vide sans géométrie"
    page.mouse.move(
        source_box["x"] + source_box["width"] / 2,
        source_box["y"] + source_box["height"] / 2,
    )
    page.mouse.down()
    page.mouse.move(
        cell_box["x"] + cell_box["width"] / 2,
        cell_box["y"] + cell_box["height"] / 2,
        steps=12,
    )
    with page.expect_navigation(wait_until="load", timeout=20000):
        page.mouse.up()


def _drag_card(page, card, row: int, col: int) -> None:
    """Glisser la carte ``card`` sur la case libre ``(row, col)``."""
    cell = _empty_cell(page, row, col)
    # Les commandes de la carte, dont la poignée, ne s'affichent qu'au survol.
    card.hover()
    handle = card.locator(".drag-handle")
    handle.wait_for(state="visible")
    _drag_to_cell(page, handle, cell)


def _drag_group(page, group_id: int, row: int, col: int) -> None:
    """Glisser le groupe rendu sur la case libre ``(row, col)``."""
    card = page.locator(
        f'#gridBoard .group-card[data-group-id="{group_id}"]'
    )
    assert card.count() == 1, f"la carte {group_id} n'est pas rendue"
    _drag_card(page, card, row, col)


def _drag_widget(page, widget_id: int, row: int, col: int) -> None:
    """Glisser le widget autonome rendu sur la case libre ``(row, col)``."""
    card = page.locator(
        '#gridBoard .grid-widget-card'
        f'[data-grid-widget-id="{widget_id}"]'
    )
    assert card.count() == 1, f"le widget {widget_id} n'est pas rendu"
    _drag_card(page, card, row, col)


def _drag_link(page, card, link_id: int, target_id: int, where: str) -> None:
    """Glisser un lien de la carte au-dessus ou au-dessous d'un autre lien.

    Le lien est rendu draggable en mode édition ; ``document`` réordonne le
    DOM pendant le survol puis enregistre l'ordre au ``dragend``, sans
    recharger : la réponse de l'API est attendue avant de relire la page.
    ``where`` vaut ``before`` (au-dessus du lien cible) ou ``after``.
    """
    link = card.locator(f'.link-wrap[data-link-id="{link_id}"]')
    target = card.locator(f'.link-wrap[data-link-id="{target_id}"]')
    assert link.count() == 1, f"le lien {link_id} n'est pas rendu"
    assert target.count() == 1, f"le lien cible {target_id} n'est pas rendu"
    # Les commandes du lien ne s'affichent qu'au survol de celui-ci.
    link.hover()
    handle = link.locator('.link-drag-handle')
    handle.wait_for(state="visible")
    handle_box = handle.bounding_box()
    target_box = target.bounding_box()
    assert handle_box and target_box, "poignée ou lien cible sans géométrie"
    target_y = (
        target_box["y"] + 2
        if where == "before"
        else target_box["y"] + target_box["height"] - 2
    )
    page.mouse.move(
        handle_box["x"] + handle_box["width"] / 2,
        handle_box["y"] + handle_box["height"] / 2,
    )
    page.mouse.down()
    page.mouse.move(
        target_box["x"] + target_box["width"] / 2,
        target_y,
        steps=12,
    )
    with page.expect_response(
        lambda response: response.url.endswith("/api/links/reorder"),
        timeout=20000,
    ) as response_info:
        page.mouse.up()
    assert response_info.value.status == 200, (
        "réordonnancement des liens : HTTP "
        f"{response_info.value.status} {response_info.value.text()}"
    )


def fabhome(run: "SmokeRun") -> None:
    """Basculer l'accueil, vérifier les statuts, le Bento et son glisser-déposer."""
    with run.step("launchpad"):
        page = run.page
        response = run.context.request.put(
            run.base + "/api/settings",
            data=json.dumps({"home_mode": "launchpad"}),
            headers={"Content-Type": "application/json"},
        )
        assert response.status == 200, (
            f"bascule launchpad : HTTP {response.status} {response.text()}"
        )
        page.goto(run.base + "/tableau-de-bord?edit=1", wait_until="load")
        run.dismiss_updates()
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
        response = run.context.request.put(
            run.base + "/api/settings",
            data=json.dumps({"home_mode": "grid"}),
            headers={"Content-Type": "application/json"},
        )
        assert response.status == 200, (
            f"retour grille : HTTP {response.status} {response.text()}"
        )
        page.reload(wait_until="load")
        page.wait_for_function(
            "() => !document.querySelector('.launchpad')"
        )

    with run.step("reset-bento"):
        page = run.page
        api = run.context.request
        base = run.base

        groups = [
            ("Atelier E2E", "bi-tools", 2, 0, 0, "#ff8800"),
            ("Impression E2E", "\U0001f5a8\ufe0f", 1, 0, 2, ""),
            ("Laser E2E", "bi-lightning-charge", 1, 0, 3, ""),
            ("Ressources E2E", "bi-collection", 2, 1, 0, ""),
            ("Communauté E2E", "bi-people", 2, 1, 2, ""),
        ]
        ids = [_fabhome_group(api, base, *group) for group in groups]
        first_id = ids[0]

        # Réduire la première carte 6/12 → 3/12, comme le fait l'éditeur.
        # Le PUT n'envoie ni couleur ni taille : elles doivent survivre.
        reduced = {
            "name": "Atelier E2E",
            "icon": "bi-tools",
            "col_span": 1,
            "row_span": 1,
            "grid_row": 0,
            "grid_col": 0,
        }
        response = api.put(
            base + f"/api/groups/{first_id}",
            data=json.dumps(reduced),
            headers={"Content-Type": "application/json"},
        )
        assert response.ok, (
            f"réduction de la carte : HTTP {response.status} {response.text()}"
        )

        page.goto(base + "/tableau-de-bord?edit=1", wait_until="load")
        run.dismiss_updates()

        card_selector = '#gridBoard .group-card[data-group-id="{}"]'
        first = page.locator(card_selector.format(first_id))
        assert first.count() == 1, "la carte réduite n'est pas rendue"
        start_style = first.get_attribute("style") or ""
        assert "grid-column: 1 / span 3" in start_style, (
            f"la carte ne démarre pas réduite en 3/12 : {start_style!r}"
        )
        assert _text(first.locator(".bento-width-badge")) == "3/12", (
            "le badge de largeur ne reflète pas la carte réduite"
        )

        # Le bouton demande confirmation puis recharge la page une fois les
        # cartes replacées ; attendre la navigation évite de tester l'ancien DOM.
        page.once("dialog", lambda dialog: dialog.accept())
        with page.expect_navigation(wait_until="load", timeout=20000):
            page.click('[data-action="reset-bento-layout"]')
        run.dismiss_updates()

        expected = {
            ids[0]: "grid-column: 1 / span 6; grid-row: 1 / span 1;",
            ids[1]: "grid-column: 7 / span 3; grid-row: 1 / span 1;",
            ids[2]: "grid-column: 10 / span 3; grid-row: 1 / span 1;",
            ids[3]: "grid-column: 1 / span 6; grid-row: 2 / span 1;",
            ids[4]: "grid-column: 7 / span 6; grid-row: 2 / span 1;",
        }
        for gid, style in expected.items():
            card = page.locator(card_selector.format(gid))
            assert card.count() == 1, f"la carte {gid} a disparu après le reset"
            actual = card.get_attribute("style") or ""
            assert style in actual, (
                f"carte {gid} : attendu {style!r}, obtenu {actual!r}"
            )

        # Nom, icône (classe Bootstrap ou emoji) et couleur de fond conservés.
        names = {
            ids[0]: "Atelier E2E",
            ids[1]: "Impression E2E",
            ids[2]: "Laser E2E",
            ids[3]: "Ressources E2E",
            ids[4]: "Communauté E2E",
        }
        for gid, name in names.items():
            card = page.locator(card_selector.format(gid))
            assert _text(card.locator(".group-name")) == name, (
                f"le nom de la carte {gid} a changé"
            )
            assert card.locator(".bento-width-badge").inner_text() in (
                "6/12", "3/12"
            ), f"badge de largeur absent sur la carte {gid}"
        assert page.locator(
            card_selector.format(first_id) + " i.bi-tools"
        ).count() == 1, "l'icône Bootstrap de la carte a changé"
        assert _text(page.locator(
            card_selector.format(ids[1]) + " .group-icon-emoji"
        )) == "\U0001f5a8\ufe0f", "l'icône emoji de la carte a changé"
        first_style = page.locator(
            card_selector.format(first_id)
        ).get_attribute("style") or ""
        assert "#ff8800" in first_style, (
            f"la couleur de fond a été perdue : {first_style!r}"
        )

    with run.step("modales-bento"):
        page = run.page
        api = run.context.request
        base = run.base

        # Un widget placé pour ouvrir sa modale ; supprimé en fin d'étape.
        response = api.post(
            base + "/api/grid-widgets",
            data=json.dumps({
                "type": "note",
                "config": {"text": "Modale E2E"},
                "col_span": 2,
                "row_span": 1,
                "grid_row": 2,
                "grid_col": 0,
            }),
            headers={"Content-Type": "application/json"},
        )
        assert response.status == 201, (
            f"création du widget de modale : HTTP {response.status} "
            f"{response.text()}"
        )
        widget_id = response.json()["id"]

        page.goto(base + "/tableau-de-bord?edit=1", wait_until="load")
        run.dismiss_updates()

        expected_widths = [
            "3/12 · Quart",
            "6/12 · Moitié",
            "9/12 · Trois quarts",
            "12/12 · Pleine largeur",
        ]

        def check_bento_modal(modal_id, action, card_selector, span):
            card = page.locator(card_selector)
            assert card.count() == 1, f"carte absente pour la modale {modal_id}"
            # Les commandes de la carte ne s'affichent qu'au survol.
            card.hover()
            card.locator('[data-action="' + action + '"]').click()
            page.wait_for_selector("#" + modal_id + ".show")
            # Laisser la transition d'ouverture se terminer : un hide()
            # pendant l'animation est ignoré par Bootstrap.
            page.wait_for_timeout(500)
            modal = page.locator("#" + modal_id)
            try:
                select = modal.locator('select[name="col_span"]')
                assert select.count() == 1, (
                    f"modale {modal_id} : sélecteur de largeur absent"
                )
                options = select.locator("option")
                labels = [
                    _text(options.nth(i))
                    for i in range(options.count())
                ]
                assert labels == expected_widths, (
                    f"modale {modal_id} : largeurs {labels!r}"
                )
                assert select.input_value() == span, (
                    f"modale {modal_id} : largeur sélectionnée "
                    f"{select.input_value()!r}, attendu {span!r}"
                )
                for field in ("row_span", "icon_size", "text_size"):
                    assert modal.locator(
                        f'[name="{field}"]'
                    ).count() == 0, (
                        f"modale {modal_id} : champ hérité {field!r} présent"
                    )
                body = modal.locator(".modal-body")
                overflow = body.evaluate(
                    "el => el.scrollWidth - el.clientWidth"
                )
                assert overflow <= 1, (
                    f"modale {modal_id} : débordement horizontal de "
                    f"{overflow}px"
                )
            finally:
                modal.locator(".btn-close").first.click()
                page.wait_for_selector("#" + modal_id, state="hidden")
                # Bootstrap finit de retirer le voile et `modal-open` après
                # l'événement hidden : sans cette attente, la grille se replace
                # sous le curseur et le survol suivant est perdu.
                page.wait_for_function(
                    "() => !document.body.classList.contains('modal-open')"
                    " && !document.querySelector('.modal-backdrop')"
                )

        try:
            check_bento_modal(
                "groupModal",
                "edit-group",
                '#gridBoard .group-card[data-group-id="{}"]'.format(
                    ids[0]
                ),
                "2",
            )
            check_bento_modal(
                "gridWidgetModal",
                "edit-grid-widget",
                '#gridBoard .grid-widget-card[data-grid-widget-id="{}"]'
                .format(widget_id),
                "2",
            )
        finally:
            api.delete(base + f"/api/grid-widgets/{widget_id}")

    with run.step("drag-bento"):
        page = run.page
        atelier_id = ids[0]
        selector = '#gridBoard .group-card[data-group-id="{}"]'.format(
            atelier_id
        )

        page.goto(run.base + "/tableau-de-bord?edit=1", wait_until="load")
        run.dismiss_updates()
        start_style = page.locator(selector).get_attribute("style") or ""
        assert "grid-column: 1 / span 6; grid-row: 1 / span 1;" in start_style, (
            f"la carte ne démarre pas en haut à gauche : {start_style!r}"
        )

        # Glisser la carte sur la troisième ligne, encore vide, puis vérifier
        # que le rechargement relit la nouvelle position depuis la base.
        _drag_group(page, atelier_id, 2, 0)
        run.dismiss_updates()
        moved = page.locator(selector)
        assert moved.count() == 1, "la carte déplacée n'est pas rendue"
        moved_style = moved.get_attribute("style") or ""
        assert "grid-column: 1 / span 6; grid-row: 3 / span 1;" in moved_style, (
            f"le déplacement n'a pas été enregistré : {moved_style!r}"
        )
        assert _text(moved.locator(".group-name")) == "Atelier E2E", (
            "le nom de la carte a changé après le déplacement"
        )
        assert _text(moved.locator(".bento-width-badge")) == "6/12", (
            "le badge de largeur a changé après le déplacement"
        )
        assert "#ff8800" in moved_style, (
            f"la couleur de fond a été perdue au déplacement : {moved_style!r}"
        )

        # Remettre la carte à sa place pour laisser la disposition d'origine.
        _drag_group(page, atelier_id, 0, 0)
        run.dismiss_updates()
        restored_style = page.locator(selector).get_attribute("style") or ""
        assert "grid-column: 1 / span 6; grid-row: 1 / span 1;" in restored_style, (
            f"la disposition d'origine n'est pas revenue : {restored_style!r}"
        )

    with run.step("drag-widget"):
        page = run.page
        api = run.context.request
        base = run.base

        # Widget autonome seul sur la troisième ligne, laissée libre par le
        # retour de la carte Atelier : ses autres cases servent de cible.
        response = api.post(
            base + "/api/grid-widgets",
            data=json.dumps({
                "type": "note",
                "config": {"text": "Widget E2E"},
                "col_span": 1,
                "row_span": 1,
                "grid_row": 2,
                "grid_col": 0,
            }),
            headers={"Content-Type": "application/json"},
        )
        assert response.status == 201, (
            f"création du widget : HTTP {response.status} {response.text()}"
        )
        widget_id = response.json()["id"]

        page.goto(base + "/tableau-de-bord?edit=1", wait_until="load")
        run.dismiss_updates()
        selector = (
            '#gridBoard .grid-widget-card'
            f'[data-grid-widget-id="{widget_id}"]'
        )
        start_style = page.locator(selector).get_attribute("style") or ""
        assert "grid-column: 1 / span 3; grid-row: 3 / span 1;" in start_style, (
            f"le widget ne démarre pas en troisième ligne : {start_style!r}"
        )

        # Deux cases plus loin sur la même ligne, puis contrôler que le
        # rechargement relit la position enregistrée.
        _drag_widget(page, widget_id, 2, 2)
        run.dismiss_updates()
        moved = page.locator(selector)
        assert moved.count() == 1, "le widget déplacé n'est pas rendu"
        moved_style = moved.get_attribute("style") or ""
        assert "grid-column: 7 / span 3; grid-row: 3 / span 1;" in moved_style, (
            f"le déplacement du widget n'a pas été enregistré : {moved_style!r}"
        )
        assert _text(moved.locator(".gw-note-content")) == "Widget E2E", (
            "le contenu du widget a changé après le déplacement"
        )
        assert _text(moved.locator(".bento-width-badge")) == "3/12", (
            "le badge de largeur du widget a changé après le déplacement"
        )

        # Remettre le widget à sa place pour laisser la disposition d'origine.
        _drag_widget(page, widget_id, 2, 0)
        run.dismiss_updates()
        restored_style = page.locator(selector).get_attribute("style") or ""
        assert "grid-column: 1 / span 3; grid-row: 3 / span 1;" in restored_style, (
            f"le widget n'est pas revenu à sa place : {restored_style!r}"
        )

    with run.step("drag-palette"):
        page = run.page
        api = run.context.request
        base = run.base

        # Groupe non placé : il n'apparaît que dans la palette latérale.
        palette_id = _fabhome_group(
            api, base, "Palette E2E", "bi-box-seam", 1, -1, 0
        )

        page.goto(base + "/tableau-de-bord?edit=1", wait_until="load")
        run.dismiss_updates()
        block_selector = (
            f'#unplacedList .palette-block[data-group-id="{palette_id}"]'
        )
        block = page.locator(block_selector)
        assert block.count() == 1, (
            "le groupe non placé n'est pas rendu dans la palette"
        )
        assert page.locator("#unplacedSection").is_visible(), (
            "la section « Non placés » est masquée"
        )

        # Le widget E2E occupe (2, 0) après son retour : (2, 1) reste libre.
        # Le drop enregistre la position puis recharge la page.
        _drag_to_cell(page, block, _empty_cell(page, 2, 1))
        run.dismiss_updates()

        card_selector = (
            f'#gridBoard .group-card[data-group-id="{palette_id}"]'
        )
        card = page.locator(card_selector)
        assert card.count() == 1, "le groupe posé n'est pas rendu sur la grille"
        placed_style = card.get_attribute("style") or ""
        assert "grid-column: 4 / span 3; grid-row: 3 / span 1;" in placed_style, (
            f"le groupe n'est pas posé en (2, 1) : {placed_style!r}"
        )
        assert _text(card.locator(".group-name")) == "Palette E2E", (
            "le nom du groupe a changé après la pose"
        )
        assert _text(card.locator(".bento-width-badge")) == "3/12", (
            "le badge de largeur est absent après la pose"
        )
        assert page.locator(block_selector).count() == 0, (
            "le groupe reste aussi dans la palette"
        )

        # Retour à l'état d'origine : le retrait de la grille remet le groupe
        # dans la palette, seule destination possible pour un bloc non placé.
        card.hover()
        unplace = card.locator('[data-action="unplace-group"]')
        unplace.wait_for(state="visible")
        with page.expect_navigation(wait_until="load", timeout=20000):
            unplace.click()
        run.dismiss_updates()

        assert page.locator(card_selector).count() == 0, (
            "le groupe est encore sur la grille après le retrait"
        )
        assert block.count() == 1, (
            "le groupe n'est pas revenu dans la palette"
        )
        assert _text(block.locator("span").last) == "Palette E2E", (
            "le groupe revenu dans la palette a changé de nom"
        )
        assert page.locator("#unplacedSection").is_visible(), (
            "la section « Non placés » est masquée après le retrait"
        )

    with run.step("drag-link"):
        page = run.page
        api = run.context.request
        base = run.base

        names = ["Lien A E2E", "Lien B E2E", "Lien C E2E"]
        link_ids = []
        for index, name in enumerate(names):
            response = api.post(
                base + "/api/links",
                data=json.dumps({
                    "name": name,
                    "url": f"https://example.org/e2e/{index}",
                    "group_id": ids[0],
                }),
                headers={"Content-Type": "application/json"},
            )
            assert response.status == 201, (
                f"création du lien {name!r} : HTTP {response.status} "
                f"{response.text()}"
            )
            link_ids.append(response.json()["id"])

        page.goto(base + "/tableau-de-bord?edit=1", wait_until="load")
        run.dismiss_updates()
        card = page.locator(
            '#gridBoard .group-card[data-group-id="{}"]'.format(ids[0])
        )
        assert card.count() == 1, "la carte des liens n'est pas rendue"

        def _link_order() -> list[int]:
            return card.locator(".link-wrap").evaluate_all(
                "wraps => wraps.map(w => parseInt(w.dataset.linkId, 10))"
            )

        order = _link_order()
        assert order == link_ids, (
            f"l'ordre initial des liens est inattendu : {order}"
        )

        # Premier lien renvoyé en fin de liste, puis contrôle après
        # rechargement : l'ordre est relu depuis la base.
        _drag_link(page, card, link_ids[0], link_ids[2], "after")
        order = _link_order()
        assert order == [link_ids[1], link_ids[2], link_ids[0]], (
            f"le glisser-déposer n'a pas réordonné les liens : {order}"
        )
        page.reload(wait_until="load")
        run.dismiss_updates()
        order = _link_order()
        assert order == [link_ids[1], link_ids[2], link_ids[0]], (
            f"le nouvel ordre n'a pas été enregistré : {order}"
        )
        pairs = card.locator(".link-wrap").evaluate_all(
            "wraps => wraps.map(w => ["
            "parseInt(w.dataset.linkId, 10), "
            "w.querySelector('.link-name').textContent.trim()])"
        )
        assert dict(pairs) == dict(zip(link_ids, names)), (
            f"les liens ont été altérés par le déplacement : {pairs!r}"
        )

        # Remettre le premier lien en tête pour revenir à l'ordre d'origine.
        _drag_link(page, card, link_ids[0], link_ids[1], "before")
        page.reload(wait_until="load")
        run.dismiss_updates()
        order = _link_order()
        assert order == link_ids, (
            f"l'ordre d'origine n'est pas revenu : {order}"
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
    """Vérifier l'aperçu du thème puis créer un prêt."""
    with run.step("apercu-theme"):
        page = run.page
        page.goto(run.base + "/admin/reglages", wait_until="domcontentloaded")
        page.wait_for_selector("#theme-preview", state="visible")
        run.dismiss_updates()
        page.eval_on_selector(
            'input[name="theme_couleur_primaire"]',
            "el => { el.value = '#123456';"
            " el.dispatchEvent(new Event('input', {bubbles: true})); }",
        )
        page.eval_on_selector(
            'input[name="theme_couleur_navbar"]',
            "el => { el.value = '#abcdef';"
            " el.dispatchEvent(new Event('input', {bubbles: true})); }",
        )
        assert page.locator("#color_hex_1").inner_text() == "#123456", (
            "le code hexadécimal de la couleur principale ne suit pas le sélecteur"
        )
        assert page.locator("#color_hex_2").inner_text() == "#abcdef", (
            "le code hexadécimal de la navbar ne suit pas le sélecteur"
        )
        gradient = page.locator("#theme-preview").evaluate(
            "el => getComputedStyle(el).backgroundImage"
        )
        assert "rgb(18, 52, 86)" in gradient and "rgb(171, 205, 239)" in gradient, (
            f"l'aperçu du thème ne suit pas les deux couleurs : {gradient!r}"
        )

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
        # Les notes de version peuvent s'ouvrir apres le premier chargement.
        run.dismiss_updates()
        page.click("#btn-valider-pret")
        page.wait_for_selector("#modalEngagement.show")
        page.click("#btn-confirmer-pret")
        page.wait_for_function("() => window.location.pathname === '/'")
        page.wait_for_function(
            "text => document.body.innerText.includes(text)", arg=marker
        )

    with run.step("retour-pret"):
        page = run.page
        page.goto(run.base + "/retour", wait_until="domcontentloaded")
        page.wait_for_load_state("load")
        run.dismiss_updates()
        carte = page.locator(".pret-card").filter(has_text=marker)
        assert carte.count() == 1, (
            "le prêt créé n'apparaît pas dans les prêts en cours"
        )
        carte.locator("button:has-text('Confirmer le retour')").click()
        bouton = carte.locator("button:has-text('Oui, valider le retour')")
        bouton.wait_for(state="visible")
        bouton.click()
        page.get_by_text("Retour confirmé avec succès").first.wait_for(
            timeout=10000
        )
        assert page.locator(".pret-card").filter(has_text=marker).count() == 0, (
            "le prêt retourné reste dans les prêts en cours"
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


def fabinventory(run: "SmokeRun") -> None:
    """Preparer un master, importer un scan et generer sa preparation.

    Parcours couvert : selection dans le dernier scan, enregistrement de la
    selection sous un nom, puis creation d'une checklist qui reutilise la liste.
    Un import HTML verifie ensuite qu'un alias du catalogue impose sa categorie
    d'inventaire, sans dependre des mots-cles du nom collecte. La checklist des
    importants du master importe est ouverte, puis sa preparation est generee
    et controlee, y compris dans le rapport global du parc.
    """
    with run.step("preparation-master"):
        page = run.page
        page.goto(run.base + "/master/new", wait_until="domcontentloaded")
        page.wait_for_load_state("load")
        run.dismiss_updates()

        assert "Logiciels deja analyses" in page.content(), (
            "le bloc des logiciels analyses est absent"
        )
        page.wait_for_selector(
            'input[name="inventory_software[]"][value="Firefox E2E"]'
        )
        page.check('input[name="inventory_software[]"][value="Firefox E2E"]')
        page.check('input[name="inventory_software[]"][value="Blender E2E"]')

        page.fill("#selectionListName", "E2E Base")
        page.locator(
            '#saveSelectionForm button[type="submit"]'
        ).click(no_wait_after=True)
        page.wait_for_function(
            "() => window.location.pathname === '/master/new'"
        )
        page.wait_for_function(
            "text => document.body.innerText.includes(text)",
            arg="Liste « E2E Base » enregistree",
        )
        assert "E2E Base" in page.content(), (
            "la liste enregistree n'apparait pas dans la page"
        )

        page.fill('input[name="pc_name"]', "MASTER-E2E")
        page.locator(
            'label:has-text("E2E Base") '
            'input[name="preparation_list_ids[]"]'
        ).check()
        page.click('#masterCreateForm button[type="submit"]')
        page.wait_for_function(
            "() => /^\\/master\\/\\d+\\/roadmap$/.test(window.location.pathname)"
        )
        page.wait_for_load_state("domcontentloaded")
        noms = page.locator('input[name="software_name"]').evaluate_all(
            "els => els.map(el => el.value)"
        )
        assert "Firefox E2E" in noms and "Blender E2E" in noms, (
            "la checklist creee ne reprend pas les logiciels de la liste : "
            f"{noms!r}"
        )

    with run.step("catalogue-alias-import"):
        page = run.page
        page.goto(run.base + "/admin/logiciels", wait_until="domcontentloaded")
        page.wait_for_load_state("load")
        run.dismiss_updates()

        # Le catalogue porte la categorie ; l'alias « Firefox E2E » la propage
        # au nom reellement collecte par le script.
        page.click('button[data-bs-target="#modalAjout"]')
        page.wait_for_selector("#modalAjout.show")
        page.fill('#modalAjout input[name="nom"]', "Mozilla Firefox E2E")
        page.select_option(
            '#modalAjout select[name="categorie_inventaire"]', "plugin"
        )
        page.click('#modalAjout button[type="submit"]')
        run.confirmer_acces()
        page.wait_for_load_state("load")
        page.get_by_text("Mozilla Firefox E2E").first.wait_for(state="visible")
        assert page.url.endswith("/admin/logiciels"), (
            f"apres l'ajout, URL inattendue : {page.url}"
        )

        item = page.locator(".accordion-item").filter(
            has_text="Mozilla Firefox E2E"
        )
        assert item.count() == 1, "fiche catalogue introuvable ou ambigue"
        item.locator(".accordion-button").click()
        alias_input = item.locator(
            'form[action$="/aliases/add"] input[name="alias_nom"]'
        )
        alias_input.wait_for(state="visible")
        alias_input.fill("Firefox E2E")
        item.locator(
            'form[action$="/aliases/add"] button[type="submit"]'
        ).click()
        run.confirmer_acces()
        page.wait_for_function(
            "text => document.body.innerText.includes(text)",
            arg="Alias « Firefox E2E » ajouté.",
        )

        scan = {
            "pcName": "PC-E2E-CATALOGUE",
            "date": "02/12/2026 10:00",
            "software": [
                {
                    "n": "Firefox E2E",
                    "v": "129.0",
                    "e": "Mozilla",
                    "src": "Registre",
                    "cat": "main",
                },
                {
                    "n": "Blender E2E",
                    "v": "4.2",
                    "e": "Blender Foundation",
                    "src": "Registre",
                    "cat": "main",
                },
            ],
        }
        scan_path = run.server.data_dir / "inventaire-catalogue.html"
        scan_path.write_text(
            '<html><body><span class="label">OS</span>'
            "<span>Windows 11</span>"
            '<script id="inventoryData" type="application/json">'
            f"{json.dumps(scan)}"
            "</script></body></html>",
            encoding="utf-8",
        )
        page.goto(run.base + "/upload", wait_until="domcontentloaded")
        page.set_input_files("#fileInput", str(scan_path))
        page.click("#directBtn")
        page.wait_for_function("() => window.location.pathname === '/'")
        page.wait_for_load_state("domcontentloaded")
        card = page.locator(".master-card").filter(
            has_text="PC-E2E-CATALOGUE"
        )
        card.first.wait_for(state="visible")
        assert card.count() == 1, "carte du master importe introuvable"
        href = card.locator('a[href^="/master/"]').get_attribute("href")
        master_id = (href or "").rstrip("/").split("/")[-1]
        assert master_id.isdigit(), f"lien de master inattendu : {href!r}"

        response = run.context.request.get(
            run.base + f"/api/software?master_id={master_id}&limit=100"
        )
        assert response.ok, f"/api/software : HTTP {response.status}"
        categories = {
            row["name"]: row["category"]
            for row in response.json()["software"]
        }
        assert categories.get("Firefox E2E") == "plugin", (
            "l'alias du catalogue n'impose pas la categorie plugin : "
            f"{categories!r} (HTTP {response.status}, master {master_id})"
        )
        assert categories.get("Blender E2E") == "main", (
            "un logiciel sans override ne reste pas en categorie principale : "
            f"{categories!r} (HTTP {response.status}, master {master_id})"
        )

    with run.step("checklist-importants"):
        page = run.page
        api = run.context.request
        base = run.base

        # Un seul important : la checklist doit filtrer Blender, et la
        # preparation reprendre la note et la licence du flag.
        response = api.post(
            base + "/api/flag",
            data=json.dumps(
                {
                    "master_id": int(master_id),
                    "name": "Firefox E2E",
                    "important": 1,
                    "note": "Licence E2E",
                    "is_licensed": 1,
                    "license_type": "reseau",
                }
            ),
            headers={"Content-Type": "application/json"},
        )
        assert response.status == 200, (
            f"flag important : HTTP {response.status} {response.text()}"
        )

        page.goto(
            base + f"/master/{master_id}/export/importants/checklist",
            wait_until="domcontentloaded",
        )
        page.wait_for_load_state("load")
        run.dismiss_updates()
        body = page.content()
        assert "Checklist des logiciels importants" in body, (
            "le titre de la checklist des importants est absent"
        )
        assert "Firefox E2E" in body, "Firefox E2E n'apparait pas dans la checklist"
        assert "Blender E2E" not in body, (
            "un logiciel non important apparait dans la checklist"
        )
        assert page.locator('input[type="checkbox"]').count() == 1, (
            "la checklist ne contient pas exactement une case a cocher"
        )

        generate = page.locator(
            'form[action$="/roadmap/from-importants"] button[type="submit"]'
        )
        assert generate.count() == 1, "le bouton de generation est absent"
        with page.expect_navigation(wait_until="domcontentloaded"):
            generate.click()
        page.wait_for_load_state("load")
        run.dismiss_updates()
        assert page.url.endswith("/roadmap"), (
            f"la generation n'a pas ouvert la preparation : {page.url}"
        )
        assert "PC-E2E-CATALOGUE" in page.content(), (
            "la preparation generee ne porte pas le nom du master"
        )
        names = page.locator('input[name="software_name"]').evaluate_all(
            "els => els.map(el => el.value).filter(Boolean)"
        )
        assert names == ["Firefox E2E"], (
            f"la preparation generee ne reprend pas les importants : {names!r}"
        )
        row = page.locator(
            'input[name="software_name"][value="Firefox E2E"]'
        ).locator("xpath=ancestor::tr")
        assert row.count() == 1, "la ligne Firefox E2E est introuvable"
        assert row.locator('input[name="note"]').input_value() == (
            "Licence E2E"
        ), "la note du flag n'a pas ete reprise"
        assert row.locator('select[name="is_licensed"]').input_value() == (
            "1"
        ), "la licence du flag n'a pas ete reprise"
        assert row.locator('select[name="license_type"]').input_value() == (
            "reseau"
        ), "le type de licence du flag n'a pas ete repris"

        # Le rapport global reutilise la meme mise en page et le meme flag.
        page.goto(
            base + "/rapports/export/importants/checklist",
            wait_until="domcontentloaded",
        )
        page.wait_for_load_state("load")
        run.dismiss_updates()
        body = page.content()
        assert "Checklist des logiciels importants du parc" in body, (
            "la checklist globale des importants est absente"
        )
        assert "Firefox E2E" in body, (
            "Firefox E2E n'apparait pas dans la checklist globale"
        )
        assert "PC-E2E-CATALOGUE" in body, (
            "le master de Firefox E2E n'apparait pas dans la checklist globale"
        )
        assert page.locator('input[type="checkbox"]').count() == 1, (
            "la checklist globale ne contient pas exactement une case"
        )

    with run.step("absences-et-usage"):
        page = run.page
        base = run.base

        # Un nouveau scan sans Firefox cree une absence. La decision se prend
        # en groupe dans l'apercu, puis se retrouve dans la file des absences.
        updated_scan = {
            "pcName": "PC-E2E-CATALOGUE",
            "date": "03/12/2026 11:00",
            "software": [
                {
                    "n": "Blender E2E",
                    "v": "4.3",
                    "e": "Blender Foundation",
                    "src": "Registre",
                    "cat": "main",
                },
            ],
        }
        updated_path = run.server.data_dir / "inventaire-absences.html"
        updated_path.write_text(
            '<html><body><span class="label">OS</span>'
            "<span>Windows 11</span>"
            '<script id="inventoryData" type="application/json">'
            f"{json.dumps(updated_scan)}"
            "</script></body></html>",
            encoding="utf-8",
        )

        page.goto(
            base + f"/master/{master_id}/update",
            wait_until="domcontentloaded",
        )
        page.set_input_files('input[name="file"]', str(updated_path))
        page.click('button:has-text("Comparer avant mise a jour")')
        page.wait_for_selector(".bulk-followup-row")
        page.locator(".bulk-followup-row").first.check()
        page.select_option("#bulkFollowupDecision", "to_install")
        page.click("#bulkFollowupApply")
        page.locator('button:has-text("Confirmer la mise a jour")').click()
        page.wait_for_function(
            "() => /^\\/master\\/\\d+$/.test(window.location.pathname)"
        )
        page.wait_for_load_state("domcontentloaded")

        page.goto(
            base + f"/master/{master_id}/absences",
            wait_until="domcontentloaded",
        )
        page.wait_for_load_state("load")
        run.dismiss_updates()
        followup_row = page.locator("tr").filter(has_text="Firefox E2E")
        assert followup_row.count() == 1, "l'absence Firefox E2E est introuvable"
        followup_row.locator('input[name="followup_ids"]').check()
        followup_row.locator('select[name^="status_"]').select_option("pending")
        page.locator('button:has-text("Enregistrer la sélection")').click()
        page.wait_for_load_state("domcontentloaded")
        run.dismiss_updates()
        assert "1 décision(s) enregistrée(s)" in page.content(), (
            "l'enregistrement groupe des absences n'a pas confirme la décision"
        )

        followup_row = page.locator("tr").filter(has_text="Firefox E2E")
        followup_row.locator('input[name="followup_ids"]').check()
        followup_row.locator('select[name^="status_"]').select_option("to_install")
        page.locator('button:has-text("Enregistrer la sélection")').click()
        page.wait_for_load_state("domcontentloaded")
        run.dismiss_updates()

        page.goto(
            base + f"/master/{master_id}/export/importants/checklist"
            "?usage=to_install",
            wait_until="domcontentloaded",
        )
        page.wait_for_load_state("load")
        run.dismiss_updates()
        body = page.content()
        assert "Absences à installer" in body, (
            "la checklist ne reprend pas l'usage des absences à installer"
        )
        assert "Firefox E2E" in body, (
            "l'absence à installer n'apparait pas dans la checklist"
        )
        assert "Blender E2E" not in body, (
            "un logiciel present dans le scan apparait dans les absences"
        )
        assert page.locator("details.keyboard-help").count() == 1, (
            "l'aide clavier de la checklist est absente"
        )
        group = page.locator(".checklist-group-toggle").first
        assert group.count() == 1, "le regroupement par categorie est absent"
        group.click()
        grouped_row = page.locator('tr[data-checklist-group="1"]').first
        assert grouped_row.is_hidden(), (
            "le groupe de categorie ne se replie pas"
        )
        page.click("#checklistToggleGroups")
        assert grouped_row.is_visible(), (
            "le bouton Tout deplier ne restaure pas les lignes"
        )
        boxes = page.locator('input[type="checkbox"]')
        assert boxes.count() == 1, (
            "la checklist des absences ne contient pas exactement une case"
        )
        boxes.first.check()
        page.click("#checklistSave")
        page.wait_for_load_state("domcontentloaded")
        run.dismiss_updates()
        flash = page.locator(".flash-success").last
        assert "enregistrée dans l'historique" in flash.inner_text(), (
            "l'enregistrement de la checklist n'a pas confirmé l'historique"
        )

        boxes = page.locator('input[type="checkbox"]')
        boxes.first.check()
        page.click("#checklistUncheckAll")
        assert not boxes.first.is_checked(), "Tout décocher laisse une case cochée"

        # Raccourci d'enregistrement : Alt+S soumet le formulaire de checklist.
        with page.expect_navigation(wait_until="domcontentloaded"):
            page.keyboard.press("Alt+s")
        page.wait_for_load_state("load")
        run.dismiss_updates()
        assert "enregistrée dans l'historique" in page.content(), (
            "Alt+S n'a pas enregistré la checklist"
        )

        pdf_link = page.locator('a:has-text("Télécharger le PDF")')
        assert "usage=to_install" in (pdf_link.get_attribute("href") or ""), (
            "le lien PDF ne reprend pas l'usage courant"
        )
        csv_link = page.locator('a:has-text("Télécharger le CSV")')
        assert "usage=to_install" in (csv_link.get_attribute("href") or ""), (
            "le lien CSV ne reprend pas l'usage courant"
        )

        page.goto(
            base + f"/master/{master_id}/historique",
            wait_until="domcontentloaded",
        )
        page.wait_for_load_state("load")
        run.dismiss_updates()
        history = page.content()
        assert "Firefox E2E" in history, (
            "l'historique ne reprend pas la checklist enregistrée"
        )
        assert "Absences à installer" in history, (
            "l'historique ne reprend pas l'usage enregistré"
        )
        assert page.locator("#historySearch").count() == 1, (
            "la recherche de l'historique est absente"
        )
        assert page.locator(".table-responsive").first.get_attribute(
            "tabindex"
        ) == "0", "le tableau de l'historique n'est pas accessible au clavier"
        csv_history = page.locator('a[href*="historique.csv"]')
        pdf_history = page.locator('a[href*="historique.pdf"]')
        assert csv_history.count() == 1 and pdf_history.count() == 1, (
            "les exports de l'historique sont absents"
        )

        page.fill("#historySearch", "Firefox")
        page.locator('#historySearch').press("Enter")
        page.wait_for_load_state("load")
        run.dismiss_updates()
        assert "q=Firefox" in page.url, "la recherche n'a pas filtré l'historique"
        assert "Firefox E2E" in page.content(), (
            "le résultat filtré ne reprend pas la checklist"
        )
        assert "q=Firefox" in (
            page.locator('a[href*="historique.csv"]').get_attribute("href") or ""
        ), "le CSV ne reprend pas la recherche"
        assert "q=Firefox" in (
            page.locator('a[href*="historique.pdf"]').get_attribute("href") or ""
        ), "le PDF ne reprend pas la recherche"

        page.goto(
            base + f"/master/{master_id}/historique?q=introuvable",
            wait_until="domcontentloaded",
        )
        page.wait_for_load_state("load")
        run.dismiss_updates()
        assert "Aucun résultat" in page.content(), (
            "l'historique ne signale pas l'absence de résultat"
        )

        # Le dernier usage choisi est memorise cote serveur : revenir a la
        # checklist sans parametre rouvre directement les absences.
        page.goto(
            base + f"/master/{master_id}/export/importants/checklist",
            wait_until="domcontentloaded",
        )
        page.wait_for_function(
            "() => window.location.search.includes('usage=to_install')"
        )


BUSINESS_FLOWS = {
    "fabhome": fabhome,
    "fabtrack": fabtrack,
    "pretgo": pretgo,
    "fabboard": fabboard,
    "fabinventory": fabinventory,
}
