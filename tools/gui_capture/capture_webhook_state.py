#!/usr/bin/env python3
"""Captures de l'etat « webhook enregistre » dans les deux modes.

Le scenario reproduit l'ordre qui faisait perdre l'affichage : la connexion
SSH arrive alors que la page n'a pas encore lu l'etat Python (`currentMode`
vaut encore « local »). Le webhook, lui, est bien sur le serveur.

Usage : capture_webhook_state.py avant|apres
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

NOTIFY_STATUS_DISCORD = {
    "backup_dir": "/home/fablab/backup-fabsuite",
    "webhook": True,
    "email": False,
    "format": "discord",
    "webhook_kind": "discord",
    "mention": "none",
    "prefix": "[Atelier]",
    "suffix": "",
    "test_at": "",
    "test_ok": False,
    "test_code": "",
    "test_detail": "",
    "backup": {"state": "", "present": False, "symlink": False, "alert_at": ""},
    "verify": {"state": "", "present": False, "symlink": False, "alert_at": ""},
}


def main() -> int:
    prefixe = sys.argv[1] if len(sys.argv) > 1 else "apres"
    if prefixe not in ("avant", "apres"):
        print("usage : capture_webhook_state.py avant|apres")
        return 2

    from playwright.sync_api import sync_playwright

    port = capture._free_port()
    serveur = capture.servir(port)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{port}/index.html"

    with sync_playwright() as p:
        navigateur = p.chromium.launch()
        for largeur, hauteur in ((1440, 1000), (390, 900)):
            for mode, vue in (("simple", "false"), ("avance", "true")):
                contexte = navigateur.new_context(
                    viewport={"width": largeur, "height": hauteur},
                    device_scale_factor=1,
                    locale="fr-FR",
                )
                contexte.add_init_script(
                    "window.__eelState = %s; window.__eelConnexion = {}; "
                    "window.__eelPlan = %s; window.__eelRaccourci = {\"available\": false}; "
                    "window.__eelRepair = %s; window.__eelBackupSettings = %s; "
                    "window.__eelNotifyStatus = %s; window.__eelNotifyPreview = {}; "
                    "window.__eelNotifyTest = {}; window.__eelSave = {}; "
                    "window.__eelPostes = {\"ok\": true, \"postes\": []}; "
                    "window.__eelSuiteAdminState = {\"connected\": true, \"sso\": false}; "
                    "window.__eelSuiteAdminReset = {};"
                    % (
                        json.dumps(capture.ETAT_SERVEUR_CONNU),
                        json.dumps(capture.PLAN_A_JOUR, ensure_ascii=False),
                        json.dumps(capture.rapport_sain(), ensure_ascii=False),
                        json.dumps(capture.BACKUP_SETTINGS_DISCORD, ensure_ascii=False),
                        json.dumps(NOTIFY_STATUS_DISCORD, ensure_ascii=False),
                    )
                )
                page = contexte.new_page()
                page.goto(url)
                page.wait_for_function("() => document.fonts.status === 'loaded'")
                page.add_style_tag(content=capture.FREEZE_CSS)
                page.wait_for_selector("#firstRun.d-none", state="attached")
                page.evaluate(
                    "() => window.setInterfaceMode && window.setInterfaceMode(%s, false)"
                    % vue
                )
                capture.injecter(
                    page,
                    capture.JOURNAL_SAIN,
                    capture.rapport_sain(),
                    capture.VERSIONS_STABLE,
                )
                # La section est encore telle que la page l'a rendue : aucune
                # alerte affichee, aucun champ rempli. Puis la connexion SSH
                # arrive, avec le webhook deja enregistre sur le serveur.
                page.evaluate(
                    "() => {"
                    "  document.getElementById('simpleNotifyEnabled').checked = false;"
                    "  document.getElementById('simpleNotifyDiscord').checked = false;"
                    "  document.getElementById('simpleNotifyEmailChoice').checked = false;"
                    "  document.getElementById('simpleNotifyNone').checked = true;"
                    "  document.getElementById('simpleNotifyWebhook').value = '';"
                    "  document.getElementById('simpleNotifyWebhook').placeholder = 'https://discord.com/api/webhooks/...';"
                    "  document.getElementById('simpleNotifyPrefix').value = '';"
                    "  document.getElementById('simpleNotifyTestResult').textContent = '';"
                    "  document.getElementById('simpleRepair').classList.add('d-none');"
                    "  currentMode = 'local';"
                    "}"
                )
                page.evaluate(
                    "() => window.set_connection_status && window.set_connection_status('Connecté', true)"
                )
                page.evaluate(
                    "() => window.applyBackendState && window.applyBackendState({ run_mode: 'ssh' })"
                )
                page.wait_for_timeout(400)

                # Le bandeau de verification n'est pas le sujet de la capture
                # et reste en attente de sa lecture suivante : on le masque.
                page.evaluate(
                    "() => document.getElementById('simpleRepair')"
                    ".classList.add('d-none')"
                )
                if mode == "simple":
                    page.evaluate(
                        "() => document.getElementById('simpleBackupAlerts')"
                        ".scrollIntoView({ block: 'center' })"
                    )
                else:
                    page.evaluate(
                        "() => window.openHealthConfig && window.openHealthConfig('notify')"
                    )
                    page.wait_for_selector("#healthConfigModal.show")
                    page.wait_for_timeout(400)
                page.wait_for_timeout(200)

                nom = DOSSIER / f"{prefixe}-webhook-connecte-{mode}-{largeur}.png"
                page.screenshot(path=str(nom))
                print("ecrit", nom)
                contexte.close()
        navigateur.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
