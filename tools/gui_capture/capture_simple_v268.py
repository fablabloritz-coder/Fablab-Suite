#!/usr/bin/env python3
"""Captures Playwright synthétiques du mode simple v2.68 (sélecteur de version,
rappel de cible, domaine, confirmation de bascule et résultat).

Aucune connexion SSH, aucune donnée réelle : la page est servie en local avec
un faux `/eel.js` et des plans synthétiques. Sortie :
`docs/captures/simple-v268/`.
"""

from __future__ import annotations

import json
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools" / "gui_capture"))

import capture_gui as cg  # noqa: E402

OUT = ROOT / "docs" / "captures" / "simple-v268"

PLAN_STABLE = {
    "ok": True,
    "installed": True,
    "active": "stable",
    "canal": "stable",
    "canal_label": "la stable",
    "exposition": "domaine",
    "connexion": "local",
    "domaine": "mawheart.fr",
    "update_available": False,
    "remote_error": "",
    "state_mismatch": False,
    "env_error": "",
    "tls": {"available": False, "configured": False, "enabled": False},
    "channels": {
        "stable": {"installed": True, "active": True, "version": "1.45.5", "commit": "aaa1111", "date": "2026-12-01"},
        "beta": {"installed": True, "active": False, "version": "1.55.1", "commit": "bbb2222", "date": "2026-12-20"},
    },
    "addresses": [
        {"nom": "FabHome", "url": "https://fabhome.mawheart.fr", "note": ""},
        {"nom": "Fabtrack", "url": "https://fabtrack.mawheart.fr", "note": ""},
        {"nom": "PretGo", "url": "https://pretgo.mawheart.fr", "note": ""},
        {"nom": "FabBoard", "url": "https://fabboard.mawheart.fr", "note": ""},
        {"nom": "FabInventory", "url": "https://fabinventory.mawheart.fr", "note": ""},
    ],
}

PLAN_BETA = dict(
    PLAN_STABLE,
    canal="beta",
    canal_label="la bêta",
    domaine="beta.mawheart.fr",
    addresses=[
        {"nom": "FabHome", "url": "https://fabhome.beta.mawheart.fr", "note": ""},
        {"nom": "Fabtrack", "url": "https://fabtrack.beta.mawheart.fr", "note": ""},
        {"nom": "PretGo", "url": "https://pretgo.beta.mawheart.fr", "note": ""},
        {"nom": "FabBoard", "url": "https://fabboard.beta.mawheart.fr", "note": ""},
        {"nom": "FabInventory", "url": "https://fabinventory.beta.mawheart.fr", "note": ""},
    ],
)


PLAN_BETA_LOCAL = dict(
    PLAN_BETA,
    exposition="local",
    domaine="",
    active="beta",
    channels={
        "stable": {"installed": True, "active": False, "version": "1.45.5", "commit": "aaa1111", "date": "2026-12-01"},
        "beta": {"installed": True, "active": True, "version": "1.55.1", "commit": "bbb2222", "date": "2026-12-20"},
    },
    addresses=[
        {"nom": "FabHome", "url": "http://192.168.1.50:3101", "note": ""},
        {"nom": "Fabtrack", "url": "http://192.168.1.50:5655", "note": ""},
        {"nom": "PretGo", "url": "http://192.168.1.50:5100", "note": ""},
        {"nom": "FabBoard", "url": "http://192.168.1.50:5680", "note": ""},
        {"nom": "FabInventory", "url": "http://192.168.1.50:5690", "note": ""},
    ],
)


def main() -> int:
    from playwright.sync_api import sync_playwright

    OUT.mkdir(parents=True, exist_ok=True)
    port = cg._free_port()
    serveur = cg.servir(port)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{port}/index.html"
    sain = cg.rapport_sain()

    with sync_playwright() as p:
        navigateur = p.chromium.launch()

        def ouvrir(plan, height=1000):
            contexte = navigateur.new_context(
                viewport={"width": 1440, "height": height},
                device_scale_factor=1,
                locale="fr-FR",
            )
            contexte.add_init_script(
                "window.__eelState = %s; window.__eelPlan = %s;"
                % (
                    json.dumps(cg.ETAT_SERVEUR_CONNU),
                    json.dumps(plan, ensure_ascii=False),
                )
            )
            page = contexte.new_page()
            page.goto(url)
            page.wait_for_function("() => document.fonts.status === 'loaded'")
            page.add_style_tag(content=cg.FREEZE_CSS)
            page.wait_for_selector("#firstRun.d-none", state="attached")
            page.evaluate("() => window.setInterfaceMode && window.setInterfaceMode(false, false)")
            cg.injecter(page, cg.JOURNAL_SAIN, sain, cg.VERSIONS_STABLE)
            page.wait_for_function(
                "() => document.getElementById('simpleTargetReminder').textContent.includes('STABLE')"
            )
            page.wait_for_timeout(150)
            return contexte, page

        def capturer(page, nom):
            cg.capturer(page, nom, OUT)

        # 1. Version stable choisie, rappel de la cible.
        contexte, page = ouvrir(PLAN_STABLE)
        capturer(page, "01-selecteur-version-stable.png")
        contexte.close()

        # 2. Version bêta choisie : rappel BÊTA, domaine prérempli et aperçu.
        contexte, page = ouvrir(PLAN_STABLE)
        page.evaluate("() => { window.__eelPlan = %s; }" % json.dumps(PLAN_BETA, ensure_ascii=False))
        page.click("#simpleCanalBeta")
        page.wait_for_function(
            "() => document.getElementById('simpleTargetReminder').textContent.includes('BÊTA')"
        )
        page.wait_for_function(
            "() => document.getElementById('simpleDomaineApercu').textContent.includes('fabhome.beta.mawheart.fr')"
        )
        capturer(page, "02-beta-rappel-domaine.png")
        # 3. Confirmation de bascule.
        page.click("#simpleSwitchButton")
        page.wait_for_selector("#confirmModal.show")
        capturer(page, "03-confirmation-bascule.png")
        # 4. Résultat après bascule.
        page.click("#confirmCancel")
        page.evaluate(
            """() => window.simple_done({
                ok: true,
                titre: "Version changée",
                message: "La bêta est maintenant la version active. Les données de la stable sont conservées intactes pour le retour.",
                action: ""
            })"""
        )
        page.wait_for_timeout(150)
        page.evaluate("() => document.getElementById('simpleResult').scrollIntoView({block:'center'})")
        page.wait_for_timeout(100)
        capturer(page, "04-resultat-bascule.png")
        contexte.close()

        # 5. Parcours local de la bêta : pas de domaine, adresses http locales.
        contexte, page = ouvrir(PLAN_STABLE, height=1900)
        page.evaluate(
            "() => { window.__eelPlan = %s; }"
            % json.dumps(PLAN_BETA_LOCAL, ensure_ascii=False)
        )
        page.click("#simpleCanalBeta")
        page.wait_for_function(
            "() => document.getElementById('simpleTargetReminder').textContent.includes('BÊTA')"
        )
        page.wait_for_function(
            "() => document.getElementById('simpleExpoLocal').checked === true"
        )
        page.wait_for_function(
            "() => document.getElementById('simpleDomaineBloc').classList.contains('d-none')"
        )
        page.wait_for_function(
            "() => document.getElementById('simpleAddressesList').textContent.includes('http://192.168.1.50:3101')"
        )
        capturer(page, "05-beta-local-sans-domaine.png")
        contexte.close()

        navigateur.close()
    serveur.shutdown()
    print("Captures écrites dans", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
