#!/usr/bin/env python3
"""Captures avant/apres des quatre corrections de la GUI 2.44.

Trois ecrans changent : la liste des problemes (suite stable reconnue), les
alertes de sauvegarde (case non decochee par une lecture en echec) et la
connexion en mode simple (adresse et cle visibles, sans le mode avance).
« avant » sert le code de la version 2.43 (HEAD) ; « apres » sert le dossier
de travail. Aucune connexion SSH n'est utilisee.

Usage : capture_beta_fixes.py avant|apres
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

# Serveur deja garde, mais aucune session ouverte et mode local retenu : le
# cas ou Steven devait passer par le mode avance pour se connecter.
ETAT_SIMPLE = {
    "host": "192.168.1.65",
    "user": "fablab",
    "target": "fablab@192.168.1.65",
    "port": "22",
    "auth": "key",
    "key_path": "C:\\Users\\svc\\.ssh\\fabsuite_ed25519",
    "run_mode": "local",
    "remote_dir": "~/fablab-suite-beta",
}
DEMARRAGE_MOT_DE_PASSE = {
    "ok": False,
    "raison": "mot-de-passe-requis",
    "host": "192.168.1.65",
    "user": "fablab",
}

# La suite stable tourne sur ses ports, vue depuis le dossier beta.
_REPAIR_SUITE = {
    "ok": True,
    "state": "info",
    "problems": [
        {
            "id": "port-suite-running",
            "severity": "info",
            "title": (
                "FabLab Suite est déjà en marche sur les ports "
                "3001, 5555, 5580 et 5590."
            ),
            "cause": (
                "Une installation FabLab Suite tourne déjà sur ce serveur, "
                "dans le dossier /home/fablab/fablab-suite."
            ),
            "consequence": (
                "Rien n'est à réparer : les applications ont déjà leur place."
            ),
            "action": (
                "Pour passer à la dernière version, ouvre « Mettre à jour la "
                "suite » ci-dessous. Rien n'est arrêté."
            ),
            "auto": False,
            "repair": "update-suite",
            "confirm": "",
            "command": "run_fabsuite_ssh.ps1 -Update",
            "details": [
                "FabHome : port 3001.",
                "Fabtrack : port 5555.",
                "FabBoard : port 5580.",
                "FabInventory : port 5590.",
                "Dossier de l'installation : /home/fablab/fablab-suite.",
            ],
        }
    ],
    "main": None,
    "others": [],
    "repaired": [],
    "journal": [],
    "counts": {"total": 1, "blocked": 0, "attention": 0},
}
REPAIR_SUITE = dict(_REPAIR_SUITE)
REPAIR_SUITE["main"] = REPAIR_SUITE["problems"][0]

ALERTES_LECTURE_RATEE = {
    "ok": True,
    "notify": {"error": "Connexion perdue"},
    "backup_timer": {},
    "verify_timer": {},
}


def _web_avant() -> Path:
    """Copie de `web/` telle qu'elle etait dans la version 2.43."""
    dossier = Path(tempfile.mkdtemp(prefix="fabsuite-web-avant-"))
    archive = subprocess.run(
        ["git", "-C", str(ROOT), "archive", "HEAD", "web"],
        capture_output=True,
        check=True,
    ).stdout
    subprocess.run(["tar", "-x", "-C", str(dossier)], input=archive, check=True)
    return dossier / "web"


def _init_script(backup_settings) -> str:
    valeurs = {
        "state": ETAT_SIMPLE,
        "demarrage": DEMARRAGE_MOT_DE_PASSE,
        "plan": capture.PLAN_A_JOUR,
        "repair": capture.REPAIR_SAIN,
        "backup": backup_settings,
        "health": capture.rapport_sain(),
    }
    return (
        "window.__eelState = %s; window.__eelDemarrage = %s; "
        "window.__eelConnexion = {}; window.__eelPlan = %s; "
        "window.__eelRaccourci = {\"available\": false}; "
        "window.__eelRepair = %s; window.__eelBackupSettings = %s; "
        "window.__eelNotifyStatus = {}; window.__eelNotifyPreview = {}; "
        "window.__eelNotifyTest = {}; window.__eelSave = {}; "
        "window.__eelPostes = {\"ok\": true, \"postes\": []}; "
        "window.__eelSuiteAdminState = {\"connected\": true, \"sso\": false}; "
        "window.__eelSuiteAdminReset = {}; window.__eelHealth = %s;"
        % (
            json.dumps(valeurs["state"], ensure_ascii=False),
            json.dumps(valeurs["demarrage"], ensure_ascii=False),
            json.dumps(valeurs["plan"], ensure_ascii=False),
            json.dumps(valeurs["repair"], ensure_ascii=False),
            json.dumps(valeurs["backup"], ensure_ascii=False),
            json.dumps(valeurs["health"], ensure_ascii=False),
        )
    )


def main() -> int:
    prefixe = sys.argv[1] if len(sys.argv) > 1 else "apres"
    if prefixe not in ("avant", "apres"):
        print("usage : capture_beta_fixes.py avant|apres")
        return 2
    avant = prefixe == "avant"
    capture.WEB = _web_avant() if avant else ROOT / "web"
    repair = capture.REPAIR_PORT_ANCIENNE if avant else REPAIR_SUITE
    backup = capture.BACKUP_SETTINGS_DISCORD

    from playwright.sync_api import sync_playwright

    port = capture._free_port()
    serveur = capture.servir(port)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{port}/index.html"

    with sync_playwright() as p:
        navigateur = p.chromium.launch()

        def nouvelle_page(largeur, hauteur):
            contexte = navigateur.new_context(
                viewport={"width": largeur, "height": hauteur},
                device_scale_factor=1,
                locale="fr-FR",
            )
            contexte.add_init_script(_init_script(backup))
            page = contexte.new_page()
            page.goto(url)
            page.wait_for_function("() => document.fonts.status === 'loaded'")
            page.add_style_tag(content=capture.FREEZE_CSS)
            page.wait_for_selector("#firstRun.d-none", state="attached")
            page.evaluate(
                "() => window.setInterfaceMode && window.setInterfaceMode(false, false)"
            )
            return contexte, page

        # 1. Connexion en mode simple : adresse, cle du poste, un bouton.
        for largeur, hauteur in ((1440, 1000), (390, 900)):
            contexte, page = nouvelle_page(largeur, hauteur)
            page.wait_for_timeout(900)
            cible = "#simpleStatus" if avant else "#simpleConnection"
            page.evaluate(
                "(selecteur) => document.querySelector(selecteur)"
                ".scrollIntoView({ block: 'center' })",
                cible,
            )
            page.wait_for_timeout(200)
            nom = DOSSIER / f"{prefixe}-connexion-mode-simple-{largeur}.png"
            page.screenshot(path=str(nom))
            print("ecrit", nom)
            contexte.close()

        # 2. Liste des problemes : ancienne installation (avant) contre suite
        # en marche, avec son dossier (apres).
        contexte, page = nouvelle_page(1440, 1000)
        page.evaluate(
            "(rapport) => window.renderSimpleRepair(rapport)",
            repair,
        )
        page.wait_for_timeout(700)
        page.evaluate(
            "() => document.getElementById('simpleRepair')"
            ".scrollIntoView({ block: 'center' })"
        )
        page.wait_for_timeout(200)
        nom = DOSSIER / f"{prefixe}-problemes-suite-en-marche-1440.png"
        page.screenshot(path=str(nom))
        print("ecrit", nom)
        contexte.close()

        # 3. Alertes : le webhook est sur le serveur, la lecture echoue
        # ensuite. « avant » decoche la case ; « apres » la garde cochee.
        contexte, page = nouvelle_page(1440, 1000)
        page.evaluate(
            "() => window.set_connection_status('Connecté', true)"
        )
        page.wait_for_function(
            "() => document.getElementById('simpleNotifyEnabled').checked"
        )
        page.evaluate(
            "(echec) => { window.__eelBackupSettings = echec; "
            "return window.refreshSimpleBackupAlerts(); }",
            ALERTES_LECTURE_RATEE,
        )
        page.wait_for_timeout(600)
        page.evaluate(
            "() => document.getElementById('simpleBackupAlerts')"
            ".scrollIntoView({ block: 'center' })"
        )
        page.wait_for_timeout(200)
        nom = DOSSIER / f"{prefixe}-alertes-lecture-ratee-1440.png"
        page.screenshot(path=str(nom))
        print("ecrit", nom)
        contexte.close()

        navigateur.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
