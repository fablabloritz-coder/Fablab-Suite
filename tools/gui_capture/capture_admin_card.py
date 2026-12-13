#!/usr/bin/env python3
"""Captures de la carte « Compte admin » du centre de contrôle.

Deux images : mode simple après le reset (mot de passe affiché une fois) et
mode avancé (la même carte, avant tout clic). Le backend est simulé : aucun
serveur SSH n'est joint ici.
"""

from __future__ import annotations

import json
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools" / "gui_capture"))

import capture_gui as capture  # noqa: E402

DOSSIER = ROOT / "docs" / "captures" / "gui-mode-simple"
SIMPLE = DOSSIER / "apres-compte-admin-simple-1440.png"
AVANCE = DOSSIER / "apres-compte-admin-avance-1440.png"

RESET = {
    "ok": True,
    "password": "VWFuCOrn7kurO6dOPjhWjOoP",
    "apps": [
        {"app": "fabhome", "version": 2},
        {"app": "fabtrack", "version": 2},
        {"app": "pretgo", "version": 2},
        {"app": "fabboard", "version": 2},
        {"app": "fabinventory", "version": 2},
    ],
    "errors": [],
    "error": "",
}


def main() -> int:
    from playwright.sync_api import sync_playwright

    port = capture._free_port()
    serveur = capture.servir(port)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{port}/index.html"

    with sync_playwright() as p:
        navigateur = p.chromium.launch()
        contexte = navigateur.new_context(
            viewport={"width": 1440, "height": 1000},
            device_scale_factor=1,
            locale="fr-FR",
        )
        contexte.add_init_script(
            "window.__eelState = %s; window.__eelConnexion = {}; "
            "window.__eelPlan = %s; window.__eelRaccourci = {\"available\": false}; "
            "window.__eelRepair = %s; window.__eelBackupSettings = {}; "
            "window.__eelNotifyPreview = {}; window.__eelNotifyTest = {}; "
            "window.__eelSave = {}; window.__eelPostes = {\"ok\": true, \"postes\": []}; "
            "window.__eelSuiteAdminState = {\"connected\": true, \"sso\": false}; "
            "window.__eelSuiteAdminReset = %s;"
            % (
                json.dumps(capture.ETAT_SERVEUR_CONNU),
                json.dumps(capture.PLAN_A_JOUR, ensure_ascii=False),
                json.dumps(capture.rapport_sain(), ensure_ascii=False),
                json.dumps(RESET, ensure_ascii=False),
            )
        )
        page = contexte.new_page()
        page.goto(url)
        page.wait_for_function("() => document.fonts.status === 'loaded'")
        page.add_style_tag(content=capture.FREEZE_CSS)
        page.wait_for_selector("#firstRun.d-none", state="attached")
        page.evaluate(
            "() => window.setInterfaceMode && window.setInterfaceMode(false, false)"
        )
        capture.injecter(
            page, capture.JOURNAL_SAIN, capture.rapport_sain(), capture.VERSIONS_STABLE
        )
        page.wait_for_timeout(200)

        # Mode simple : un clic sur la carte, puis le mot de passe affiché.
        page.click("#simpleShell [data-suite-admin] [data-suite-admin-reset]")
        page.wait_for_selector(
            "#simpleShell [data-suite-admin-value]", state="visible"
        )
        page.wait_for_timeout(200)
        page.screenshot(path=str(SIMPLE))
        print("ecrit", SIMPLE)

        # Mode avancé : la même carte, sans mot de passe (avant tout clic).
        page.evaluate(
            "() => window.setInterfaceMode && window.setInterfaceMode(true, false)"
        )
        page.wait_for_timeout(250)
        page.locator("#appShell [data-suite-admin]").scroll_into_view_if_needed()
        page.wait_for_timeout(150)
        page.screenshot(path=str(AVANCE))
        print("ecrit", AVANCE)

        contexte.close()
        navigateur.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
