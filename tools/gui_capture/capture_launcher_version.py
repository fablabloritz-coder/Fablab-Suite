#!/usr/bin/env python3
"""Capture avant/apres de la version d'interface utilisee par le lanceur.

« avant » sert le code de la version 2.44 (HEAD) : la fenetre affiche
« Canal non lu » et ne dit pas quelle copie est executee. « apres » sert le
dossier de travail : le canal du lanceur, la version 2.45 et la copie locale
2.37 ignoree sont visibles. Aucune connexion SSH n'est utilisee.

Usage : capture_launcher_version.py avant|apres
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools" / "gui_capture"))

import capture_gui as capture  # noqa: E402

DOSSIER = ROOT / "docs" / "captures" / "gui-mode-simple"

# Serveur deja garde : le premier ecran reste ferme, le mode simple s'affiche.
ETAT = {
    "host": "192.168.1.65",
    "user": "fablab",
    "target": "fablab@192.168.1.65",
    "port": "22",
    "auth": "key",
    "key_path": "C:\\Users\\svc\\.ssh\\fabsuite_ed25519",
    "run_mode": "ssh",
    "remote_dir": "~/fablab-suite-beta",
    "launch_channel": "beta",
    "launch_source": "cache",
    "launch_version": "2.45",
    "launch_local_ignored": "2.37",
}


def _web_avant() -> Path:
    """Copie de `web/` telle qu'elle etait dans la version 2.44."""
    dossier = Path(tempfile.mkdtemp(prefix="fabsuite-web-avant-"))
    archive = subprocess.run(
        ["git", "-C", str(ROOT), "archive", "HEAD", "web"],
        capture_output=True,
        check=True,
    ).stdout
    subprocess.run(["tar", "-x", "-C", str(dossier)], input=archive, check=True)
    return dossier / "web"


def _init_script() -> str:
    return (
        "window.__eelState = %s; window.__eelDemarrage = {}; "
        "window.__eelConnexion = {}; window.__eelPlan = %s; "
        "window.__eelRaccourci = {\"available\": false}; "
        "window.__eelRepair = %s; window.__eelBackupSettings = {}; "
        "window.__eelNotifyStatus = {}; window.__eelNotifyPreview = {}; "
        "window.__eelNotifyTest = {}; window.__eelSave = {}; "
        "window.__eelPostes = {\"ok\": true, \"postes\": []}; "
        "window.__eelSuiteAdminState = {\"connected\": true, \"sso\": false}; "
        "window.__eelSuiteAdminReset = {}; window.__eelHealth = %s;"
        % (
            json.dumps(ETAT, ensure_ascii=False),
            json.dumps(capture.PLAN_A_JOUR, ensure_ascii=False),
            json.dumps(capture.REPAIR_SAIN, ensure_ascii=False),
            json.dumps(capture.rapport_sain(), ensure_ascii=False),
        )
    )


def main() -> int:
    prefixe = sys.argv[1] if len(sys.argv) > 1 else "apres"
    if prefixe not in ("avant", "apres"):
        print("usage : capture_launcher_version.py avant|apres")
        return 2
    capture.WEB = _web_avant() if prefixe == "avant" else ROOT / "web"

    from playwright.sync_api import sync_playwright

    port = capture._free_port()
    serveur = capture.servir(port)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{port}/index.html"

    with sync_playwright() as p:
        navigateur = p.chromium.launch()
        for largeur, hauteur in ((1440, 1000), (390, 900)):
            contexte = navigateur.new_context(
                viewport={"width": largeur, "height": hauteur},
                device_scale_factor=1,
                locale="fr-FR",
            )
            contexte.add_init_script(_init_script())
            page = contexte.new_page()
            page.goto(url)
            page.wait_for_function("() => document.fonts.status === 'loaded'")
            page.add_style_tag(content=capture.FREEZE_CSS)
            page.wait_for_selector("#firstRun.d-none", state="attached")
            page.evaluate(
                "() => window.setInterfaceMode && window.setInterfaceMode(false, false)"
            )
            page.wait_for_timeout(700)
            nom = DOSSIER / f"{prefixe}-version-utilisee-lanceur-{largeur}.png"
            page.screenshot(path=str(nom))
            print("ecrit", nom)
            contexte.close()
        navigateur.close()
    serveur.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
