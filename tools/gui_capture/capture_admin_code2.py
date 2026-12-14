#!/usr/bin/env python3
"""Captures avant/apres d'un code 2 sans texte dans la carte « Compte admin ».

« avant » sert le code de la version 2.46 (HEAD) : la carte montre seulement
« La commande a échoué (code 2). ». « apres » sert le dossier de travail : la
cause probable, la commande, le code et les dernières lignes du serveur sont
visibles, avec le bouton « Copier la sortie complète ». Aucun serveur SSH
n'est joint : la réponse vient du vrai parseur.

Usage : capture_admin_code2.py avant|apres
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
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
# Commit beta de la 2.46 : « avant » doit rester le meme apres le commit du
# lot, sinon la capture montrerait la nouvelle interface.
COMMIT_AVANT = "10c6a67"

# Sortie reelle d'un suite_admin.py plus ancien : argparse sort en 2, sans
# ligne ERREUR. C'est le cas de Steven apres la mise a jour du helper.
SORTIE_ARGUMENT_INCONNU = "\n".join(
    [
        "[suite-admin] usage: suite_admin.py [-h] {auth} ...",
        "[suite-admin] suite_admin.py: error: unrecognized arguments: "
        "--data-dirs fabhome=/srv/fabsuite/FabHome/data,"
        "fabtrack=/srv/fabsuite/Fabtrack/docker-data/data",
        "[suite-admin] Réinitialisation incomplète : certaines applications "
        "ont échoué.",
    ]
)
COMMANDE = (
    "cd /opt/fabsuite && chmod +x ./fabsuite-ubuntu.sh && "
    "NON_INTERACTIVE=1 SUDO_PASSWORD='Secret-Sudo' "
    "GIT_REPO_URL='https://github.com/fablabloritz-coder/Fablab-Suite.git' "
    "./fabsuite-ubuntu.sh reset-suite-admin --confirm --generate"
)


def _reponse_apres() -> dict:
    reponse = fabsuite_ssh_gui.FabSuiteBackend._parse_suite_admin_output(
        SORTIE_ARGUMENT_INCONNU, 2, COMMANDE
    )
    reponse["helper_version"] = "2026-12-13-admin-compte-v36"
    reponse["preflight"] = (
        "Le centre de contrôle a mis à jour suite_admin.py du serveur "
        "(/home/fablab/fablab-suite/suite_admin.py) avant l'appel."
    )
    return reponse


RESET_AVANT = {"ok": False, "error": "La commande a échoué (code 2)."}
RESET_APRES = _reponse_apres()


def _web_avant() -> Path:
    """Copie de `web/` telle qu'elle etait dans la version 2.46."""
    dossier = Path(tempfile.mkdtemp(prefix="fabsuite-web-avant-"))
    archive = subprocess.run(
        ["git", "-C", str(ROOT), "archive", COMMIT_AVANT, "web"],
        capture_output=True,
        check=True,
    ).stdout
    subprocess.run(["tar", "-x", "-C", str(dossier)], input=archive, check=True)
    return dossier / "web"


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
    prefixe = sys.argv[1] if len(sys.argv) > 1 else "apres"
    if prefixe not in ("avant", "apres"):
        print("usage : capture_admin_code2.py avant|apres")
        return 2
    capture.WEB = _web_avant() if prefixe == "avant" else ROOT / "web"
    reponse = RESET_AVANT if prefixe == "avant" else RESET_APRES

    from playwright.sync_api import sync_playwright

    port = capture._free_port()
    serveur = capture.servir(port)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{port}/index.html"

    with sync_playwright() as p:
        navigateur = p.chromium.launch()
        # 390 garde la largeur d'un telephone, avec assez de hauteur pour
        # montrer toute la carte sans la couper.
        for largeur, hauteur in ((1440, 1000), (390, 1600)):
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
            if prefixe == "apres":
                page.click(
                    "#simpleShell [data-suite-admin] "
                    "[data-suite-admin-output-toggle]"
                )
                page.wait_for_selector(
                    "#simpleShell [data-suite-admin-output-value]",
                    state="visible",
                )
            page.wait_for_timeout(250)
            nom = DOSSIER / f"{prefixe}-compte-admin-code2-{largeur}.png"
            carte.screenshot(path=str(nom))
            print("ecrit", nom)
            contexte.close()
        navigateur.close()
    serveur.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
