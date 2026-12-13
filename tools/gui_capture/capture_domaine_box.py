#!/usr/bin/env python3
"""Capture du mode simple quand le domaine passe par la box.

Le rapport vient du vrai `build_repair_report` : un domaine qui resout vers
l'adresse publique du serveur, differente de l'adresse locale. Si le code
signalait encore une alerte, l'image la montrerait.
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
from fabsuite_repairs import build_repair_report  # noqa: E402

APPS = ("fabhome", "fabtrack", "pretgo", "fabboard", "fabinventory")
OUT = ROOT / "docs" / "captures" / "gui-mode-simple" / "apres-mode-simple-domaine-box-1440.png"


def observations() -> dict:
    conteneurs = [
        {
            "name": f"fabsuite-{app}-1",
            "app": app,
            "state": "running",
            "status": "running",
            "health": "healthy",
            "restart_policy": "unless-stopped",
            "project": "fabsuite",
            "ports": [],
        }
        for app in APPS
    ]
    return {
        "docker": {
            "current": "unix:///var/run/docker.sock",
            "candidates": [
                {
                    "host": "unix:///var/run/docker.sock",
                    "exists": True,
                    "reachable": True,
                    "suite_count": len(conteneurs),
                    "names": [c["name"] for c in conteneurs],
                }
            ],
            "installed": True,
            "error": "",
        },
        "containers": conteneurs,
        "apps": [{"id": app, "ok": True, "port": 3000} for app in APPS],
        "disk": {"free_bytes": 50 * 1024**3, "total_bytes": 100 * 1024**3},
        "port_conflicts": [],
        "domain": {
            "configured": True,
            "domain": "mawheart.fr",
            "server_ip": "192.168.1.65",
            "resolved": ["31.37.43.104"],
            "resolves_here": False,
            "public_ip": "31.37.43.104",
            "public_ip_known": True,
            "resolves_public": True,
            "reaches_server": True,
            "subdomain": "fabhome.mawheart.fr",
            "subdomain_resolved": ["31.37.43.104"],
            "subdomain_reaches_server": True,
            "router_running": True,
            "router_container": "npm",
            "suite_ok": True,
            "suite_port": 3001,
        },
        "certificate": {
            "configured": True,
            "days_left": 60,
            "expired": False,
            "end_date_label": "11/02/2027",
        },
        "time": {"synchronized": True, "offset_seconds": 0.2},
        "pronote": {"unreachable": False},
        "backup": {
            "snapshots": 4,
            "valid": 4,
            "invalid": 0,
            "quarantined": 0,
            "age_days": 0.1,
            "last": "/home/fablab/backups/suite-2026-12-12-180400",
        },
        "uptime_days": 2,
    }


def main() -> int:
    from playwright.sync_api import sync_playwright

    rapport = build_repair_report(observations())
    print("etat du rapport :", rapport["state"])
    if rapport["problems"]:
        print("problemes :", [p["id"] for p in rapport["problems"]])
    if rapport["state"] != "ok":
        print("le domaine derriere la box ne doit produire aucun probleme")
        return 1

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
