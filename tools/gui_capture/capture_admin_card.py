#!/usr/bin/env python3
"""Captures de la carte « Compte de secours » du centre de contrôle.

Trois images à 1440 px : mode simple (compte unifié), mode avancé (même carte,
vue Connexion) et alerte « comptes différents selon les apps ». Le backend est
simulé : aucun serveur SSH n'est joint ici.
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

DOSSIER = ROOT / "docs" / "captures" / "compte-secours"
SIMPLE = DOSSIER / "apres-simple-1440.png"
AVANCE = DOSSIER / "apres-avance-1440.png"
DIFFERENTS = DOSSIER / "apres-differents-1440.png"

APPS = (
    "fabhome",
    "fabtrack",
    "pretgo",
    "fabboard",
    "fabinventory",
)

ETAT_UNIFIE = {
    "connected": True,
    "sso": False,
    "channel": "stable",
    "channel_label": "stable",
    "unified": True,
    "different": False,
    "username": "secours.fablab",
    "apps": [
        {
            "app": app,
            "exists": True,
            "username": "secours.fablab",
            "error": "",
        }
        for app in APPS
    ],
    "accounts_ok": True,
    "accounts_error": "",
}

ETAT_DIFFERENT = {
    "connected": True,
    "sso": False,
    "channel": "beta",
    "channel_label": "bêta",
    "unified": False,
    "different": True,
    "username": "",
    "apps": [
        {"app": "fabhome", "exists": True, "username": "admin", "error": ""},
        {"app": "fabtrack", "exists": True, "username": "secours", "error": ""},
        {"app": "pretgo", "exists": False, "username": "", "error": ""},
        {"app": "fabboard", "exists": True, "username": "admin", "error": ""},
        {
            "app": "fabinventory",
            "exists": True,
            "username": "admin",
            "error": "",
        },
    ],
    "accounts_ok": True,
    "accounts_error": "",
}


def _contexte(navigateur, etat):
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
        "window.__eelSuiteAdminState = %s; "
        "window.__eelSuiteAdminReset = {};"
        % (
            json.dumps(capture.ETAT_SERVEUR_CONNU),
            json.dumps(capture.PLAN_A_JOUR, ensure_ascii=False),
            json.dumps(capture.rapport_sain(), ensure_ascii=False),
            json.dumps(etat, ensure_ascii=False),
        )
    )
    return contexte


def _page(contexte, port):
    page = contexte.new_page()
    page.goto(f"http://127.0.0.1:{port}/index.html")
    page.wait_for_function("() => document.fonts.status === 'loaded'")
    page.add_style_tag(content=capture.FREEZE_CSS)
    page.wait_for_selector("#firstRun.d-none", state="attached")
    capture.injecter(
        page, capture.JOURNAL_SAIN, capture.rapport_sain(), capture.VERSIONS_STABLE
    )
    page.wait_for_timeout(200)
    return page


def main() -> int:
    from playwright.sync_api import sync_playwright

    DOSSIER.mkdir(parents=True, exist_ok=True)
    port = capture._free_port()
    serveur = capture.servir(port)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()

    with sync_playwright() as p:
        navigateur = p.chromium.launch()

        contexte = _contexte(navigateur, ETAT_UNIFIE)
        page = _page(contexte, port)
        page.evaluate(
            "() => window.setInterfaceMode && window.setInterfaceMode(false, false)"
        )
        page.wait_for_timeout(250)
        page.locator("#simpleShell [data-suite-admin]").scroll_into_view_if_needed()
        page.wait_for_timeout(150)
        page.screenshot(path=str(SIMPLE))
        print("ecrit", SIMPLE)

        page.evaluate(
            "() => window.setInterfaceMode && window.setInterfaceMode(true, false)"
        )
        page.wait_for_timeout(250)
        page.evaluate("() => window.showView && window.showView('connexion')")
        page.wait_for_timeout(250)
        page.locator("#appShell [data-suite-admin]").scroll_into_view_if_needed()
        page.wait_for_timeout(150)
        page.screenshot(path=str(AVANCE))
        print("ecrit", AVANCE)
        contexte.close()

        contexte = _contexte(navigateur, ETAT_DIFFERENT)
        page = _page(contexte, port)
        page.evaluate(
            "() => window.setInterfaceMode && window.setInterfaceMode(false, false)"
        )
        page.wait_for_timeout(250)
        page.locator("#simpleShell [data-suite-admin]").scroll_into_view_if_needed()
        page.wait_for_timeout(150)
        page.screenshot(path=str(DIFFERENTS))
        print("ecrit", DIFFERENTS)
        contexte.close()

        navigateur.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
