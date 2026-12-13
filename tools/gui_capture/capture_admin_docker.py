#!/usr/bin/env python3
"""Captures de la carte « Compte admin » après le passage par Docker (2.48).

Deux cas réels, lus par le vrai parseur :

- succès : le compte SSH ne peut pas écrire, Docker en root a fait le travail ;
- échec : ni écriture hôte ni Docker utilisable, la carte nomme le dossier,
  le propriétaire et l'action faisable.

Usage : capture_admin_docker.py succes|echec
"""

from __future__ import annotations

import json
import sys
import threading
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools" / "gui_capture"))

if "eel" not in sys.modules:
    eel_stub = types.ModuleType("eel")
    eel_stub.expose = lambda fonction: fonction
    sys.modules["eel"] = eel_stub

import capture_gui as capture  # noqa: E402
import fabsuite_ssh_gui  # noqa: E402

DOSSIER = ROOT / "docs" / "captures" / "gui-mode-simple"
COMMANDE = (
    "cd /home/steven/fabsuite-installer && chmod +x ./fabsuite-ubuntu.sh && "
    "NON_INTERACTIVE=1 GIT_REPO_URL='https://github.com/fablabloritz-coder/"
    "Fablab-Suite.git' FABHOME_REGISTER_HOST=192.168.1.65 "
    "./fabsuite-ubuntu.sh reset-suite-admin --confirm --generate"
)
METHODE = (
    "[suite-admin] Méthode : Docker (conteneur root jetable, image "
    "fabhome-test), car le compte SSH ne peut pas écrire dans les dossiers "
    "de données."
)

SORTIE_SUCCES = "\n".join(
    [
        METHODE,
        "[suite-admin] Compte admin partagé des cinq applications",
        "[suite-admin] Les applications peuvent rester démarrées ou arrêtées.",
        "[suite-admin] {",
        '[suite-admin]   "results": [',
        '[suite-admin]     {"app": "fabhome", "session_version": 2, '
        '"password": "genere-Secret_123"},',
        '[suite-admin]     {"app": "fabtrack", "session_version": 2, '
        '"password": "genere-Secret_123"},',
        '[suite-admin]     {"app": "pretgo", "session_version": 2, '
        '"password": "genere-Secret_123"},',
        '[suite-admin]     {"app": "fabboard", "session_version": 2, '
        '"password": "genere-Secret_123"},',
        '[suite-admin]     {"app": "fabinventory", "session_version": 3, '
        '"password": "genere-Secret_123"}',
        "[suite-admin]   ],",
        '[suite-admin]   "errors": []',
        "[suite-admin] }",
    ]
)

SORTIE_ECHEC = "\n".join(
    [
        "[suite-admin] ERREUR: le compte SSH ne peut pas écrire dans les "
        "dossiers de données, et docker est absent.",
        "[suite-admin]   /home/steven/fablab-suite/FabHome/data, propriétaire "
        "root:root (uid 0, gid 0)",
        "[suite-admin]   /home/steven/fablab-suite/Fabtrack/docker-data/data, "
        "propriétaire root:root (uid 0, gid 0)",
        "[suite-admin] ACTION: un administrateur doit lancer « sudo chown -R "
        "steven:steven <dossier> » sur ces dossiers, ou installer docker et "
        "ajouter ton compte au groupe docker. Rien n'a été modifié.",
    ]
)


def _reponse(cas: str) -> dict:
    sortie, code = (
        (SORTIE_SUCCES, 0) if cas == "succes" else (SORTIE_ECHEC, 1)
    )
    reponse = fabsuite_ssh_gui.FabSuiteBackend._parse_suite_admin_output(
        sortie, code, COMMANDE
    )
    reponse["helper_version"] = "2026-12-13-admin-compte-v37"
    return reponse


def _init_script(reponse: dict) -> str:
    return (
        "window.__eelState = %s; window.__eelConnexion = {}; "
        "window.__eelPlan = %s; window.__eelRaccourci = {\"available\": false}; "
        "window.__eelRepair = %s; window.__eelBackupSettings = {}; "
        "window.__eelNotifyPreview = {}; window.__eelNotifyTest = {}; "
        "window.__eelSave = {}; window.__eelPostes = {\"ok\": true, \"postes\": []}; "
        "window.__eelSuiteAdminState = {\"connected\": true, \"sso\": false}; "
        "window.__eelSuiteAdminReset = %s;"
        % (
            json.dumps(capture.ETAT_SERVEUR_CONNU, ensure_ascii=False),
            json.dumps(capture.PLAN_A_JOUR, ensure_ascii=False),
            json.dumps(capture.rapport_sain(), ensure_ascii=False),
            json.dumps(reponse, ensure_ascii=False),
        )
    )


def main() -> int:
    cas = sys.argv[1] if len(sys.argv) > 1 else "succes"
    if cas not in ("succes", "echec"):
        print("usage : capture_admin_docker.py succes|echec")
        return 2
    capture.WEB = ROOT / "web"
    reponse = _reponse(cas)

    from playwright.sync_api import sync_playwright

    port = capture._free_port()
    serveur = capture.servir(port)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{port}/index.html"

    with sync_playwright() as p:
        navigateur = p.chromium.launch()
        for largeur, hauteur in ((1440, 1000), (390, 1700)):
            contexte = navigateur.new_context(
                viewport={"width": largeur, "height": hauteur},
                device_scale_factor=1,
                locale="fr-FR",
            )
            contexte.add_init_script(_init_script(reponse))
            page = contexte.new_page()
            page.goto(url)
            page.wait_for_function("() => document.fonts.status === 'loaded'")
            page.add_style_tag(content=capture.FREEZE_CSS)
            page.wait_for_selector("#firstRun.d-none", state="attached")
            page.evaluate(
                "() => window.setInterfaceMode && window.setInterfaceMode(false, false)"
            )
            page.evaluate(
                "() => window.set_connection_status && "
                "window.set_connection_status('Connecté à fablab@192.168.1.65.', true)"
            )
            page.wait_for_timeout(500)
            carte = page.locator("#simpleShell [data-suite-admin]")
            page.click("#simpleShell [data-suite-admin] [data-suite-admin-reset]")
            page.wait_for_function(
                "() => document.querySelector('#simpleShell "
                "[data-suite-admin-status]').textContent.trim().length > 0"
            )
            if cas == "echec":
                page.click(
                    "#simpleShell [data-suite-admin] "
                    "[data-suite-admin-output-toggle]"
                )
                page.wait_for_selector(
                    "#simpleShell [data-suite-admin-output-value]",
                    state="visible",
                )
            page.wait_for_timeout(250)
            nom = DOSSIER / f"apres-compte-admin-docker-{cas}-{largeur}.png"
            carte.screenshot(path=str(nom))
            print("ecrit", nom)
            contexte.close()
        navigateur.close()
    serveur.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
