#!/usr/bin/env python3
"""Capture de l'ecran des ports quand la suite inspectee tourne deja.

Le rapport vient de `capture_gui.REPAIR_PORT_SUITE`, qui suit le rapport du
vrai `build_repair_report` (information `port-suite-running`, mise a jour
proposee, aucun arret). Une seule image : l'ecran des ports.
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

OUT = (
    ROOT
    / "docs"
    / "captures"
    / "gui-mode-simple"
    / "apres-reparation-port-suite-en-marche-1440.png"
)


def main() -> int:
    from playwright.sync_api import sync_playwright

    rapport = capture.REPAIR_PORT_SUITE
    port = capture._free_port()
    serveur = capture.servir(port)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{port}/index.html"

    with sync_playwright() as p:
        navigateur = p.chromium.launch()
        contexte = navigateur.new_context(
            viewport={"width": 1440, "height": 900},
            device_scale_factor=1,
            locale="fr-FR",
        )
        contexte.add_init_script(
            "window.__eelState = %s; window.__eelConnexion = {}; "
            "window.__eelPlan = %s; window.__eelRaccourci = {\"available\": false}; "
            "window.__eelRepair = %s; window.__eelBackupSettings = {}; "
            "window.__eelNotifyPreview = {}; window.__eelNotifyTest = {}; "
            "window.__eelSave = {}; window.__eelPostes = {\"ok\": true, \"postes\": []};"
            % (
                json.dumps(capture.ETAT_SERVEUR_CONNU),
                json.dumps(capture.PLAN_A_JOUR, ensure_ascii=False),
                json.dumps(rapport, ensure_ascii=False),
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
        page.screenshot(path=str(OUT))
        print("ecrit", OUT)
        contexte.close()
        navigateur.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
