"""Captures avant / après du rafraîchissement automatique des cartes FabHome.

Sert la vraie application FabHome (HTML, CSS, JS, routes Flask) sur une base
temporaire, avec un état serveur simulé et modifiable entre deux captures :

- « avant » : ``static/js/launcher.js`` de ``main`` (commit 2d9497df), sans
  rafraîchissement automatique ;
- « après » : le lanceur courant, qui interroge les routes existantes toutes
  les 60 s (horloge Playwright avancée de 60 s, la page n'est jamais rechargée).

Les valeurs changent côté serveur entre le chargement et le tour automatique :
version et statut des apps, mise à jour résolue, compteur de la cloche.
Aucun accès à GitHub ni aux apps réelles : les réponses externes sont simulées.

Usage :
    pip install playwright && playwright install chromium
    python tools/gui_capture/capture_rafraichissement_fabhome.py
"""

import copy
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP_DIR = ROOT / "FabHome"
OUT_DIR = (ROOT / "docs" / "captures"
           / "2026-12-30-rafraichissement-cartes-fabhome")
BEFORE_COMMIT = "2d9497df"

INTERVAL_MS = 60000
TOOLS = (
    ("pretgo", "PretGo", "1.43.0", "bi-clock", "#75c4ed",
     "Gestion des prêts de matériel pour établissements"),
    ("fabtrack", "FabTrack", "2.34.0", "bi-bookmark", "#8FD9B6",
     "Suivi des consommations machines et matériaux du FabLab"),
    ("fabboard", "FabBoard", "3.45.0", "bi-layout-text-window", "#caade5",
     "Dashboard TV temps réel pour le FabLab"),
    ("fabinventory", "FabInventory", "2.27.3", "bi-pc-display", "#fea087",
     "Gestionnaire d'inventaire de masters informatique"),
)


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def old_launcher_js():
    return subprocess.check_output(
        ["git", "show", f"{BEFORE_COMMIT}:FabHome/static/js/launcher.js"],
        cwd=str(ROOT), text=True, encoding="utf-8")


def make_releases():
    releases = []
    for app_id, name, version, _icon, _color, _desc in TOOLS:
        # FabTrack a une release plus récente que la version installée.
        latest = "2.35.0" if app_id == "fabtrack" else version
        releases.append({
            "tag_name": f"{app_id}-v{latest}",
            "html_url": ("https://github.com/fablabloritz-coder/"
                         f"Fablab-Suite/releases/tag/{app_id}-v{latest}"),
            "body": f"Mise à jour {name} {latest}",
            "draft": False,
            "prerelease": False,
        })
    return releases


def manifest_for(app_id, version=None, status="running"):
    for tool_id, name, tool_version, icon, color, desc in TOOLS:
        if tool_id != app_id:
            continue
        return {
            "app": app_id,
            "name": name,
            "version": version or tool_version,
            "suite_version": "1.58.0",
            "description": desc,
            "icon": icon,
            "color": color,
            "status": status,
            "capabilities": [],
            "widgets": [],
            "notifications": {"endpoint": "/api/fabsuite/notifications"},
        }
    raise KeyError(app_id)


def notifications(two):
    items = [{
        "type": "warning",
        "title": "Tour CNC en réparation",
        "message": "Broche à remplacer",
        "created_at": "2026-12-30T00:05:00+00:00",
    }]
    if two:
        items.append({
            "type": "info",
            "title": "Nouveau prêt de matériel",
            "message": "Perceuse à colonne · retour jeudi",
            "created_at": "2026-12-30T00:06:00+00:00",
        })
    return {"notifications": items}


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tmpdir = Path(tempfile.mkdtemp(prefix="fabhome-capture-refresh-"))
    data_dir = tmpdir / "data"
    data_dir.mkdir(parents=True)
    os.environ["FABHOME_DB"] = str(tmpdir / "fabhome.db")
    os.environ["FABHOME_DATA"] = str(data_dir)
    os.environ["FABSUITE_PRONOTE_ENABLED"] = "0"
    sys.path.insert(0, str(APP_DIR))
    os.chdir(str(APP_DIR))

    import models
    import app as fabhome_app
    from routes import api_suite
    from flask import request
    from werkzeug.serving import make_server

    models.DB_PATH = os.environ["FABHOME_DB"]
    models.init_db()

    for app_id, *_rest in TOOLS:
        models.create_suite_app(
            f"http://127.0.0.1:9/{app_id}", manifest_for(app_id))

    state = {
        "releases": make_releases(),
        "notifications": notifications(False),
        "manifests": {app_id: manifest_for(app_id)
                      for app_id, *_rest in TOOLS},
    }
    api_suite._fetch_github_releases = lambda: copy.deepcopy(state["releases"])
    # Manifestes des apps simulés : le POST existant /api/suite/apps/refresh
    # les lit comme en production et met à jour la base (statut, version).
    api_suite._fetch_manifest = lambda base_url: copy.deepcopy(
        state["manifests"][str(base_url).rstrip("/").rsplit("/", 1)[-1]])

    def fake_widget_data(base_url, endpoint):
        # Seule FabTrack porte les notifications simulées : les autres apps
        # répondent une liste vide, comme dans la suite réelle.
        if "notifications" in endpoint and str(base_url).endswith("/fabtrack"):
            return copy.deepcopy(state["notifications"])
        return {"notifications": []}

    api_suite._fetch_widget_data = fake_widget_data
    api_suite._reset_updates_cache()

    port = free_port()
    server = make_server("127.0.0.1", port, fabhome_app.app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{port}"

    def set_initial():
        apps = {a["app_id"]: a for a in models.get_suite_apps()}
        for app_id, *_rest in TOOLS:
            manifest = manifest_for(app_id)
            state["manifests"][app_id] = manifest
            models.update_suite_app_manifest(apps[app_id]["id"], manifest)
        state["notifications"] = notifications(False)
        api_suite._reset_updates_cache()

    def set_after():
        # Côté serveur simulé : FabTrack est passée en 2.35.0 (plus de mise à
        # jour en attente) et PretGo ne répond plus. Le POST existant
        # /api/suite/apps/refresh, appelé par le tour automatique, lit ces
        # manifestes et met la base à jour, comme en production.
        state["manifests"]["fabtrack"] = manifest_for("fabtrack", "2.35.0")
        state["manifests"]["pretgo"] = manifest_for(
            "pretgo", status="unreachable")
        # Une deuxième notification arrive.
        state["notifications"] = notifications(True)
        api_suite._reset_updates_cache()

    old_js = old_launcher_js()
    mesures = {}

    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()

        def open_page(viewport, before_js=False, fail_routes=None):
            context = browser.new_context(
                viewport=viewport, locale="fr-FR", device_scale_factor=1)
            if before_js:
                context.route(
                    "**/static/js/launcher.js*",
                    lambda route: route.fulfill(
                        status=200,
                        content_type="application/javascript",
                        body=old_js,
                    ),
                )
            page = context.new_page()
            page._api_requests = []
            page._navigations = 0
            page.on("request", lambda req: page._api_requests.append(
                req.method + " " + req.url.replace(base_url, ""))
                if "/api/" in req.url else None)
            page.on("framenavigated", lambda frame: setattr(
                page, "_navigations", page._navigations + 1)
                if frame == page.main_frame else None)
            page.clock.install()
            page.goto(base_url + "/", wait_until="networkidle")
            page.wait_for_timeout(400)
            # Ferme le modal « Nouveautés » de première visite.
            if page.locator("#updatesModal.show").count():
                page.locator("#updatesModal [data-bs-dismiss='modal']").last.click()
                page.wait_for_timeout(400)
            page.evaluate(
                "window.__captureSansRechargement = true;"
                "window.__captureNavigation = performance.getEntriesByType("
                "'navigation').length;"
            )
            return context, page

        def values(page):
            return page.evaluate("""() => {
                const cards = {};
                document.querySelectorAll('[data-tool-card]').forEach((card) => {
                    const key = card.getAttribute('data-tool-app');
                    const label = card.querySelector('.launchpad-app-status-label');
                    const version = card.querySelector('.launchpad-app-version');
                    const badge = card.querySelector('[data-tool-uptodate]');
                    cards[key] = {
                        label: label ? label.textContent : '',
                        version: version ? version.textContent : '',
                        online: card.getAttribute('data-tool-online'),
                        badge: badge && !badge.hidden ? badge.textContent : '',
                        badgeHidden: badge ? badge.hidden : null,
                    };
                });
                const warn = document.querySelector('[data-lz-refresh-warn]');
                const bellCount = document.querySelector('[data-lz-bell-count]');
                const bellPanel = document.querySelector('[data-lz-bell-panel]');
                const header = document.querySelector('[data-lz-update-label]');
                return {
                    cards: cards,
                    header: header ? header.textContent : '',
                    bellCount: bellCount ? bellCount.textContent : '',
                    bellHidden: bellCount ? bellCount.hidden : null,
                    bellPanelHidden: bellPanel ? bellPanel.hidden : null,
                    warnHidden: warn ? warn.hidden : null,
                    warnText: warn ? warn.textContent : '',
                    sansRechargement: window.__captureSansRechargement === true,
                    scrollY: Math.round(window.scrollY),
                    focus: document.activeElement
                        ? (document.activeElement.getAttribute('data-lz-bell-panel') !== null
                            ? 'panneau-notifications'
                            : document.activeElement.tagName)
                        : 'aucun',
                };
            }""")

        def api_calls_since(page, count):
            return page._api_requests[count:]

        def with_page_metrics(page):
            data = values(page)
            data["navigations_page"] = page._navigations
            return data

        # ── Avant : launcher.js de main, aucun tour automatique ──
        set_initial()
        context, page = open_page({"width": 1440, "height": 900}, before_js=True)
        start_calls = len(page._api_requests)
        page.screenshot(path=str(OUT_DIR / "avant-initial-1440.png"))
        avant_initial = with_page_metrics(page)
        set_after()
        page.clock.run_for(INTERVAL_MS)
        page.wait_for_timeout(1000)
        page.screenshot(path=str(OUT_DIR / "avant-apres-60s-1440.png"))
        mesures["avant"] = {
            "initial": avant_initial,
            "apres_60s": with_page_metrics(page),
            "appels_pendant_60s": api_calls_since(page, start_calls),
        }
        context.close()

        # ── Après : le lanceur courant, un tour à 60 s ──
        set_initial()
        context, page = open_page({"width": 1440, "height": 900})
        # Épingles DOM : la carte et la cloche ne doivent pas être reconstruites.
        page.evaluate("""() => {
            window.__carteEpinglee = document.querySelector(
                '[data-tool-card][data-tool-app="fabtrack"]');
            window.__carteEpinglee.__marque = 'avant';
            window.__clocheEpinglee = document.querySelector('[data-lz-bell]');
        }""")
        page.screenshot(path=str(OUT_DIR / "apres-initial-1440.png"))
        start_calls = len(page._api_requests)
        apres_initial = with_page_metrics(page)
        set_after()
        page.clock.run_for(INTERVAL_MS)
        page.wait_for_timeout(1000)
        page.screenshot(path=str(OUT_DIR / "apres-apres-60s-1440.png"))
        apres_apres = with_page_metrics(page)
        epingles = page.evaluate("""() => {
            const carte = document.querySelector(
                '[data-tool-card][data-tool-app="fabtrack"]');
            const cloche = document.querySelector('[data-lz-bell]');
            return {
                memeCarte: carte === window.__carteEpinglee
                    && carte.__marque === 'avant',
                memeCloche: cloche === window.__clocheEpinglee,
            };
        }""")
        mesures["apres"] = {
            "initial": apres_initial,
            "apres_60s": apres_apres,
            "appels_pendant_60s": api_calls_since(page, start_calls),
            "meme_carte_dom": epingles["memeCarte"],
            "meme_cloche_dom": epingles["memeCloche"],
        }

        # ── Échec réseau au tour suivant : valeurs gardées + ⚠️ ──
        fail_handler = lambda route: route.fulfill(
            status=503, content_type="application/json",
            body='{"error": "indisponible"}')
        page.route("**/api/suite/**", fail_handler)
        start_calls = len(page._api_requests)
        page.clock.run_for(INTERVAL_MS)
        page.wait_for_timeout(1000)
        page.screenshot(path=str(OUT_DIR / "apres-echec-reseau-1440.png"))
        mesures["echec"] = {
            "valeurs": with_page_metrics(page),
            "appels_pendant_60s": api_calls_since(page, start_calls),
        }
        page.unroute("**/api/suite/**", fail_handler)
        context.close()

        # ── Panneau ouvert + défilement : un tour ne les perturbe pas ──
        set_initial()
        context, page = open_page({"width": 1440, "height": 620})
        page.evaluate("""() => {
            window.scrollTo(0, 120);
            document.querySelector('[data-lz-bell]').click();
        }""")
        page.wait_for_timeout(500)
        avant_tick = with_page_metrics(page)
        set_after()
        page.clock.run_for(INTERVAL_MS)
        page.wait_for_timeout(1000)
        page.screenshot(path=str(OUT_DIR / "apres-panneau-defilement-1440.png"))
        mesures["panneau_defilement"] = {
            "avant_tour": avant_tick,
            "apres_tour": with_page_metrics(page),
        }
        context.close()

        # ── Téléphone 390 px ──
        set_initial()
        context, page = open_page({"width": 390, "height": 844})
        page.screenshot(path=str(OUT_DIR / "apres-telephone-initial-390.png"))
        tel_initial = with_page_metrics(page)
        set_after()
        page.clock.run_for(INTERVAL_MS)
        page.wait_for_timeout(1000)
        page.screenshot(path=str(OUT_DIR / "apres-telephone-apres-60s-390.png"))
        mesures["telephone"] = {
            "initial": tel_initial,
            "apres_60s": with_page_metrics(page),
        }
        context.close()

        browser.close()

    server.shutdown()
    shutil.rmtree(tmpdir, ignore_errors=True)

    (OUT_DIR / "mesures.json").write_text(
        json.dumps(mesures, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    print(json.dumps(mesures, ensure_ascii=False, indent=2))
    for image in sorted(OUT_DIR.glob("*.png")):
        print("écrit", image.relative_to(ROOT))


if __name__ == "__main__":
    main()
