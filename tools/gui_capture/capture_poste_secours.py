#!/usr/bin/env python3
"""Captures Playwright : page de secours locale des postes kiosque.

Produit, avec des donnees 100 % locales et synthetiques :
- avant : ce que montre le navigateur kiosque quand le serveur ne repond pas
  (page d'erreur du navigateur) ;
- apres : la page de secours locale FabBoard (violet), PretGo (bleu) et
  FabTrack (vert) en 1920 x 1080 ;
- retour automatique : la page de secours revient seule dans l'application
  des que le serveur repond, sans touche a presser.

Prerequis : `pip install playwright` puis `playwright install chromium`.

    python capture_poste_secours.py
"""

from __future__ import annotations

import argparse
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "captures" / "2026-12-29-poste-secours"
sys.path.insert(0, str(ROOT))

from scripts import poste_secours as ps  # noqa: E402


def _port_libre() -> int:
    connecteur = socket.socket()
    connecteur.bind(("127.0.0.1", 0))
    port = connecteur.getsockname()[1]
    connecteur.close()
    return port


class _AppSimulee(BaseHTTPRequestHandler):
    def log_message(self, format, *args):  # noqa: A002
        return

    def do_GET(self):  # noqa: N802
        if self.path.startswith("/api/fabsuite/health"):
            corps = b'{"status": "ok"}'
            type_mime = "application/json"
        else:
            corps = (
                "<!doctype html><html lang=\"fr\"><meta charset=\"utf-8\">"
                "<title>Application (simulation)</title>"
                "<body style=\"margin:0;min-height:100vh;display:flex;align-items:center;"
                "justify-content:center;background:#191d24;color:#f2f3f5;"
                "font-family:Segoe UI,system-ui,sans-serif;text-align:center\">"
                "<div><p style=\"font-size:28px;opacity:.75;margin:0 0 12px\">Simulation</p>"
                "<h1 style=\"font-size:64px;margin:0 0 16px\">L'application s'affiche ici</h1>"
                "<p style=\"font-size:28px;opacity:.75;margin:0\">"
                "Retour automatique depuis la page de secours locale</p></div>"
                "</body></html>"
            ).encode("utf-8")
            type_mime = "text/html; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", type_mime)
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)


def _demarrer_app(port: int) -> ThreadingHTTPServer:
    serveur = ThreadingHTTPServer(("127.0.0.1", port), _AppSimulee)
    fil = threading.Thread(target=serveur.serve_forever, daemon=True)
    fil.start()
    return serveur


def _demarrer_secours(app: str, url_app: str):
    etat = ps.EtatLocal(app, 5)
    serveur = ps.creer_serveur(app, url_app, 0, etat, 5)
    fil = threading.Thread(target=serveur.serve_forever, daemon=True)
    fil.start()
    return serveur, etat, fil


def _arreter(serveur, fil=None) -> None:
    serveur.shutdown()
    serveur.server_close()
    if fil is not None:
        fil.join(timeout=2)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(OUT))
    args = parser.parse_args()
    sortie = Path(args.out)
    sortie.mkdir(parents=True, exist_ok=True)

    from playwright.sync_api import sync_playwright

    resultats = []
    port_app_fabboard = _port_libre()
    url_app_fabboard = f"http://127.0.0.1:{port_app_fabboard}/"

    with sync_playwright() as p:
        navigateur = p.chromium.launch()
        contexte = navigateur.new_context(viewport={"width": 1920, "height": 1080}, locale="fr-FR")
        page = contexte.new_page()

        # 1. Avant : le serveur ne repond pas, le navigateur affiche sa page d'erreur.
        port_ferme = _port_libre()
        try:
            page.goto(f"http://127.0.0.1:{port_ferme}/", wait_until="domcontentloaded", timeout=5000)
        except Exception:
            pass
        page.wait_for_timeout(900)
        page.screenshot(path=str(sortie / "avant-navigateur-injoignable.png"))
        resultats.append(("avant-navigateur-injoignable.png", page.url))

        # 2. Apres : la page de secours locale de chaque application.
        for app in ("fabboard", "pretgo", "fabtrack"):
            port_app = _port_libre()
            serveur, etat, fil = _demarrer_secours(app, f"http://127.0.0.1:{port_app}/")
            try:
                etat.maj(False, 3)
                page.goto(f"http://127.0.0.1:{serveur.port}/", wait_until="load", timeout=5000)
                page.wait_for_selector("h1", timeout=5000)
                page.wait_for_function(
                    "document.getElementById('compteur').textContent.indexOf('Essai n° 3') !== -1",
                    timeout=5000,
                )
                page.wait_for_timeout(200)
                nom = f"apres-{app}.png"
                page.screenshot(path=str(sortie / nom))
                resultats.append((nom, page.locator("h1").inner_text()))
            finally:
                _arreter(serveur, fil)

        # 3. Retour automatique : hors ligne, puis le serveur repond -> l'application revient seule.
        serveur, etat, fil = _demarrer_secours("fabboard", url_app_fabboard)
        app_simulee = None
        try:
            etat.maj(False, 2)
            page.goto(f"http://127.0.0.1:{serveur.port}/", wait_until="load", timeout=5000)
            page.wait_for_selector("h1", timeout=5000)
            assert page.url.startswith(f"http://127.0.0.1:{serveur.port}/"), page.url

            app_simulee = _demarrer_app(port_app_fabboard)
            etat.maj(True, 3)
            page.wait_for_url(url_app_fabboard, timeout=8000)
            page.wait_for_selector("h1", timeout=5000)
            titre = page.locator("h1").inner_text()
            assert "application" in titre.lower(), titre
            page.screenshot(path=str(sortie / "retour-automatique-fabboard.png"))
            resultats.append(("retour-automatique-fabboard.png", page.url))
        finally:
            if app_simulee is not None:
                _arreter(app_simulee)
            _arreter(serveur, fil)

        contexte.close()
        navigateur.close()

    for nom_fichier, detail in resultats:
        print(f"[capture] {nom_fichier} : {detail}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
