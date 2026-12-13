#!/usr/bin/env python3
"""Captures de la reprise de connexion au lancement du centre de controle.

Le scenario est celui de Steven : le serveur et la cle ont ete gardes, la
fenetre est fermee puis rouverte. « avant » sert le code de la version 2.42
(commit `ff05ac5`) : l'ecran reste sur « Connexion au serveur en attente ».
« apres » sert le code courant : la session se rouvre seule.

Usage : capture_connexion_state.py avant|apres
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
COMMIT_AVANT = "ff05ac5"

# Ce que le poste garde apres une premiere connexion : mot de passe jamais
# ecrit, cle du poste deja posee.
ETAT_RELANCE = {
    "host": "192.168.1.50",
    "user": "fablab",
    "target": "fablab@192.168.1.50",
    "port": "22",
    "auth": "key",
    "key_path": "C:\\Users\\svc\\.ssh\\fabsuite_ed25519",
    "run_mode": "ssh",
    "remote_dir": "~/fabsuite",
}
DEMARRAGE_OK = {
    "ok": True,
    "raison": "connecte",
    "host": "192.168.1.50",
    "user": "fablab",
    "port": "22",
    "message": "Connecté à fablab@192.168.1.50.",
}


def _web_avant() -> Path:
    """Copie de `web/` telle qu'elle etait dans la version precedente."""
    dossier = Path(tempfile.mkdtemp(prefix="fabsuite-web-avant-"))
    archive = subprocess.run(
        ["git", "-C", str(ROOT), "archive", COMMIT_AVANT, "web"],
        capture_output=True,
        check=True,
    ).stdout
    subprocess.run(["tar", "-x", "-C", str(dossier)], input=archive, check=True)
    return dossier / "web"


def main() -> int:
    prefixe = sys.argv[1] if len(sys.argv) > 1 else "apres"
    if prefixe not in ("avant", "apres"):
        print("usage : capture_connexion_state.py avant|apres")
        return 2
    capture.WEB = _web_avant() if prefixe == "avant" else ROOT / "web"

    from playwright.sync_api import sync_playwright

    port = capture._free_port()
    serveur = capture.servir(port)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{port}/index.html"
    prefixe_fichier = (
        "avant-connexion-perdue" if prefixe == "avant" else "apres-connexion-reprise"
    )

    with sync_playwright() as p:
        navigateur = p.chromium.launch()
        for largeur, hauteur in ((1440, 1000), (390, 900)):
            contexte = navigateur.new_context(
                viewport={"width": largeur, "height": hauteur},
                device_scale_factor=1,
                locale="fr-FR",
            )
            contexte.add_init_script(
                "window.__eelState = %s; window.__eelDemarrage = %s; "
                "window.__eelConnexion = {}; window.__eelPlan = %s; "
                "window.__eelRaccourci = {\"available\": false}; "
                "window.__eelRepair = %s; window.__eelBackupSettings = %s; "
                "window.__eelNotifyStatus = {}; window.__eelNotifyPreview = {}; "
                "window.__eelNotifyTest = {}; window.__eelSave = {}; "
                "window.__eelPostes = {\"ok\": true, \"postes\": []}; "
                "window.__eelSuiteAdminState = {\"connected\": true, \"sso\": false}; "
                "window.__eelSuiteAdminReset = {};"
                % (
                    json.dumps(ETAT_RELANCE),
                    json.dumps(DEMARRAGE_OK, ensure_ascii=False),
                    json.dumps(capture.PLAN_A_JOUR, ensure_ascii=False),
                    json.dumps(capture.rapport_sain(), ensure_ascii=False),
                    json.dumps(capture.BACKUP_SETTINGS_DISCORD, ensure_ascii=False),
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
            # Le journal et l'etat de sante sont reels (meme lecture que le
            # GUI). « avant » ne lit pas la sante : sans connexion, l'ecran
            # reste sur « Etat non lu » et demande de se connecter.
            page.evaluate(
                """([lignes, tags, rapport, rendreRapport]) => {
                    for (let i = 0; i < lignes.length; i += 1) {
                        if (typeof window.log_append === "function") {
                            window.log_append(lignes[i], tags[i]);
                        }
                    }
                    if (rendreRapport && typeof window.renderHealthReport === "function") {
                        window.renderHealthReport(rapport);
                    }
                }""",
                [
                    [ligne for ligne, _tag in capture.JOURNAL_SAIN],
                    [tag for _ligne, tag in capture.JOURNAL_SAIN],
                    capture.rapport_sain(),
                    prefixe == "apres",
                ],
            )
            page.wait_for_timeout(900)
            page.evaluate(
                "() => document.getElementById('simpleStatus')"
                ".scrollIntoView({ block: 'center' })"
            )
            page.wait_for_timeout(200)

            nom = DOSSIER / f"{prefixe_fichier}-{largeur}.png"
            page.screenshot(path=str(nom))
            print("ecrit", nom)
            contexte.close()
        navigateur.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
