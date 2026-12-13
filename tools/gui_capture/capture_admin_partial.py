#!/usr/bin/env python3
"""Captures avant/apres d'un échec partiel de la carte « Compte admin ».

« avant » sert le code de la version 2.45 (HEAD) : la carte montre une phrase
unique et le mot de passe, sans dire quelle app a réussi ou échoué. « apres »
sert le dossier de travail : chaque app est nommée, l'audit non écrit est
visible, et le mot de passe reste affiché. Aucun serveur SSH n'est joint.

Usage : capture_admin_partial.py avant|apres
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

RESET_PARTIEL = {
    "ok": False,
    "password": "VWFuCOrn7kurO6dOPjhWjOoP",
    "apps": [
        {"app": "fabhome", "version": 2, "ok": True},
        {"app": "fabtrack", "version": 2, "ok": True},
    ],
    "errors": [
        {
            "app": "fabboard",
            "error": (
                "dossier de données non accessible en écriture (droits root) : "
                "/srv/fabsuite/FabBoard/docker-data/data. Propriétaire : "
                "root:root (uid 0, gid 0). Action : Un administrateur doit "
                "lancer : sudo chown -R fablab:fablab "
                "/srv/fabsuite/FabBoard/docker-data/data. Sans sudo, avec "
                "Docker : docker run --rm -v "
                "/srv/fabsuite/FabBoard/docker-data/data:"
                "/srv/fabsuite/FabBoard/docker-data/data alpine chown -R "
                "1000:1000 /srv/fabsuite/FabBoard/docker-data/data."
            ),
        }
    ],
    "warnings": [
        {
            "app": "fabhome",
            "error": (
                "audit non écrit : fichier d'audit non accessible en écriture "
                "(droits root) : /srv/fabsuite/FabHome/data/audit.log. "
                "Propriétaire : root:root (uid 0, gid 0)."
            ),
        }
    ],
    "error": (
        "fabboard : dossier de données non accessible en écriture (droits root) : "
        "/srv/fabsuite/FabBoard/docker-data/data."
    ),
}


def _web_avant() -> Path:
    """Copie de `web/` telle qu'elle etait dans la version 2.45."""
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
            json.dumps(RESET_PARTIEL, ensure_ascii=False),
        )
    )


def main() -> int:
    prefixe = sys.argv[1] if len(sys.argv) > 1 else "apres"
    if prefixe not in ("avant", "apres"):
        print("usage : capture_admin_partial.py avant|apres")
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
            page.evaluate(
                "() => window.set_connection_status && "
                "window.set_connection_status('Connecté à fablab@192.168.1.65.', true)"
            )
            page.wait_for_timeout(500)
            page.click("#simpleShell [data-suite-admin] [data-suite-admin-reset]")
            page.wait_for_selector(
                "#simpleShell [data-suite-admin-value]", state="visible"
            )
            page.wait_for_timeout(250)
            nom = DOSSIER / f"{prefixe}-compte-admin-echec-partiel-{largeur}.png"
            page.screenshot(path=str(nom))
            print("ecrit", nom)
            contexte.close()
        navigateur.close()
    serveur.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
