#!/usr/bin/env python3
"""Captures avant/après de l'écran de chargement du lanceur.

Le dossier `web/` réel est servi en local avec un faux `/eel.js` qui laisse
certains appels en attente : la capture montre l'écran pendant chaque étape,
sans aucune connexion SSH, aucun serveur du lycée et aucune donnée réelle.

- « avant » : `web/` tel qu'il était sur `main` avant ce chantier (commit
  791d8e07) — simple ligne d'état, pas d'écran de chargement dédié.
- « après » : `web/` courant — écran de chargement avec une ligne par étape,
  coche ✅ sur les étapes passées, anneau discret sur celle en cours,
  avertissement ⚠️ si la version ne peut pas être vérifiée, puis écran
  identique pour « Se reconnecter » et pour « Ouvrir » une application.
"""

from __future__ import annotations

import http.server
import json
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools" / "gui_capture"))

import capture_gui as base  # noqa: E402

DOSSIER = ROOT / "docs" / "captures" / "2026-12-29-chargement-lanceur"
COMMIT_AVANT = "791d8e07"

EEL_STUB = """
window.eel = new Proxy({}, {
  get(_cible, nom) {
    if (nom === "then") return undefined;
    if (nom === "expose") return () => {};
    return (...args) => () => {
      if (nom === "get_state") return Promise.resolve(window.__eelState || {});
      if (nom === "simple_plan") return Promise.resolve(window.__eelPlan || {});
      if (nom === "desktop_shortcut_status") return Promise.resolve({ available: false });
      if (nom === "suite_admin_state") {
        return Promise.resolve({ connected: true, sso: false, apps: [] });
      }
      const libelles = {
        connexion_au_demarrage: "demarrage",
        launcher_channel_status: "version",
        health_report: "sante",
        simple_open_url: "url",
      };
      const cle = libelles[nom];
      if (cle) {
        const reponses = window.__eelReponses || {};
        if (Object.prototype.hasOwnProperty.call(reponses, cle)) {
          return Promise.resolve(reponses[cle]);
        }
        const pendantes = window.__eelPendantes || {};
        if (pendantes[cle]) {
          return new Promise((resoudre, rejeter) => {
            window["__resoudre_" + cle] = resoudre;
            window["__rejeter_" + cle] = rejeter;
          });
        }
      }
      return Promise.resolve({});
    };
  },
});
"""

VERSION_OK = {
    "ok": True,
    "expected_channel": "stable",
    "channel_label": "stable",
    "shortcut": {"available": False, "exists": False, "needs_repair": False},
    "helper": {"checked": True, "needs_repair": False},
    "needs_repair": False,
    "problems": [],
}
CONNEXION_OK = {
    "ok": True,
    "raison": "connecte",
    "host": "192.168.1.50",
    "user": "fablab",
    "port": "22",
    "message": "Connecté à fablab@192.168.1.50.",
}
CONNEXION_KO = {
    "ok": False,
    "raison": "injoignable",
    "host": "192.168.1.50",
    "user": "fablab",
}
TOUTES_PENDANTES = {"demarrage": True, "version": True, "sante": True}


def web_avant() -> Path:
    dossier = Path(tempfile.mkdtemp(prefix="fabsuite-web-avant-"))
    archive = subprocess.run(
        ["git", "-C", str(ROOT), "archive", COMMIT_AVANT, "web"],
        capture_output=True,
        check=True,
    ).stdout
    subprocess.run(["tar", "-x", "-C", str(dossier)], input=archive, check=True)
    return dossier / "web"


def servir(dossier: Path, port: int) -> http.server.ThreadingHTTPServer:
    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(dossier), **kwargs)

        def do_GET(self):
            if urlparse(self.path).path == "/eel.js":
                body = EEL_STUB.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/javascript; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            super().do_GET()

        def log_message(self, *args):
            pass

    return http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)


def page_pour(
    navigateur,
    url: str,
    *,
    pendantes: dict | None = None,
    reponses: dict | None = None,
    largeur: int = 1440,
    hauteur: int = 1000,
    mouvement_reduit: bool = False,
):
    options = {
        "viewport": {"width": largeur, "height": hauteur},
        "device_scale_factor": 1,
        "locale": "fr-FR",
    }
    if mouvement_reduit:
        options["reduced_motion"] = "reduce"
    contexte = navigateur.new_context(**options)
    contexte.add_init_script(
        "window.__eelState = %s; window.__eelPlan = %s; "
        "window.__eelPendantes = %s; window.__eelReponses = %s;"
        % (
            json.dumps(base.ETAT_SERVEUR_CONNU, ensure_ascii=False),
            json.dumps(base.PLAN_A_JOUR, ensure_ascii=False),
            json.dumps(pendantes or {}),
            json.dumps(reponses or {}, ensure_ascii=False),
        )
    )
    page = contexte.new_page()
    page.goto(url)
    page.wait_for_function("() => document.fonts.status === 'loaded'")
    page.add_style_tag(content=base.FREEZE_CSS)
    page.wait_for_selector("#firstRun.d-none", state="attached")
    return contexte, page


def capturer(page, fichier: str) -> None:
    cible = DOSSIER / fichier
    cible.parent.mkdir(parents=True, exist_ok=True)
    page.wait_for_timeout(180)
    page.screenshot(path=str(cible))
    print(f"écrit {cible.relative_to(ROOT)}")


def resoudre(page, cle: str, valeur) -> None:
    page.evaluate("([cle, valeur]) => window['__resoudre_' + cle](valeur)", [cle, valeur])


def avant(navigateur, url: str) -> None:
    contexte, page = page_pour(navigateur, url, pendantes=TOUTES_PENDANTES)
    capturer(page, "avant-demarrage-connexion-1440.png")
    resoudre(page, "demarrage", CONNEXION_KO)
    page.wait_for_selector("#simpleConnRetry:not(.d-none)")
    page.evaluate(
        "() => document.getElementById('simpleStatus')"
        ".scrollIntoView({ block: 'center' })"
    )
    capturer(page, "avant-reconnecter-1440.png")
    contexte.close()


def apres(navigateur, url: str) -> None:
    # 1. Démarrage : la connexion est en cours, les autres étapes attendent.
    contexte, page = page_pour(navigateur, url, pendantes=TOUTES_PENDANTES)
    page.wait_for_selector("#chargementLanceur:not(.d-none)")
    capturer(page, "apres-demarrage-connexion-1440.png")

    # 2. Connexion réussie : elle porte ✅, la version est en cours.
    page.evaluate(
        "() => window.set_connection_status('Connecte: fablab@192.168.1.50:22', true)"
    )
    resoudre(page, "demarrage", CONNEXION_OK)
    page.wait_for_function(
        "() => document.querySelector('#chargementLanceur .chargement-etape[data-etape=\"version\"]')"
        ".dataset.etat === 'en-cours'"
    )
    capturer(page, "apres-demarrage-version-1440.png")

    # 3. Version vérifiée : ✅, les vérifications de la suite tournent.
    resoudre(page, "version", VERSION_OK)
    page.wait_for_function(
        "() => document.querySelector('#chargementLanceur .chargement-etape[data-etape=\"suite\"]')"
        ".dataset.etat === 'en-cours'"
    )
    capturer(page, "apres-demarrage-suite-1440.png")

    # 4. Suite vérifiée : toutes les coches, l'écran se referme.
    resoudre(page, "sante", base.rapport_sain())
    page.wait_for_selector("#chargementLanceur.d-none", state="attached")
    capturer(page, "apres-demarrage-termine-1440.png")
    contexte.close()

    # 5. Vérification de version lente (backend muet) : au bout du délai, ⚠️
    # et le lanceur continue sur les vérifications de la suite.
    contexte, page = page_pour(navigateur, url, pendantes=TOUTES_PENDANTES)
    page.wait_for_selector("#chargementLanceur:not(.d-none)")
    page.evaluate(
        "() => window.set_connection_status('Connecte: fablab@192.168.1.50:22', true)"
    )
    resoudre(page, "demarrage", CONNEXION_OK)
    page.wait_for_function(
        "() => document.querySelector('#chargementLanceur .chargement-etape[data-etape=\"version\"]')"
        ".dataset.etat === 'attention'",
        timeout=8000,
    )
    capturer(page, "apres-version-non-verifiee-1440.png")
    contexte.close()

    # 6. « Se reconnecter » : serveur injoignable, puis même écran de
    # chargement avec les mêmes étapes au clic.
    contexte, page = page_pour(navigateur, url, pendantes=TOUTES_PENDANTES)
    page.wait_for_selector("#chargementLanceur:not(.d-none)")
    resoudre(page, "demarrage", CONNEXION_KO)
    page.wait_for_selector("#simpleConnRetry:not(.d-none)")
    page.evaluate(
        "() => document.getElementById('simpleStatus')"
        ".scrollIntoView({ block: 'center' })"
    )
    capturer(page, "apres-reconnecter-avant-clic-1440.png")
    page.evaluate(
        "() => { window.__eelPendantes = %s; }"
        % json.dumps(TOUTES_PENDANTES)
    )
    page.click("#simpleConnRetry")
    page.wait_for_selector("#chargementLanceur:not(.d-none)")
    page.wait_for_function(
        "() => document.getElementById('chargementTitre').textContent === 'Reconnexion au serveur'"
    )
    capturer(page, "apres-reconnexion-1440.png")
    contexte.close()

    # 7. « Ouvrir » une application : mêmes étapes, la dernière ligne nomme
    # l'application et l'écran prend sa couleur et son symbole.
    for index, nom, fichier in (
        (0, "FabHome", "apres-ouverture-fabhome-1440.png"),
        (1, "Fabtrack", "apres-ouverture-fabtrack-1440.png"),
    ):
        contexte, page = page_pour(
            navigateur,
            url,
            pendantes={"demarrage": True},
            reponses={
                "version": VERSION_OK,
                "sante": base.rapport_sain(),
            },
        )
        page.evaluate(
            "() => window.set_connection_status('Connecte: fablab@192.168.1.50:22', true)"
        )
        resoudre(page, "demarrage", CONNEXION_OK)
        page.wait_for_selector("#chargementLanceur.d-none", state="attached")
        page.wait_for_selector(".simple-address-open", state="attached")
        page.wait_for_timeout(300)
        page.evaluate("() => { window.__eelPendantes = { url: true }; }")
        page.locator(".simple-address-open").nth(index).click()
        page.wait_for_selector("#chargementLanceur:not(.d-none)")
        page.wait_for_function(
            "(nom) => document.getElementById('chargementTitre').textContent === "
            "'Ouverture de l\\'application' && "
            "document.getElementById('chargementEtapes').textContent.indexOf(nom) >= 0",
            arg=nom,
        )
        capturer(page, fichier)
        contexte.close()

    # 8. Téléphone 390 px et mouvement réduit.
    contexte, page = page_pour(
        navigateur, url, pendantes=TOUTES_PENDANTES, largeur=390, hauteur=900
    )
    page.wait_for_selector("#chargementLanceur:not(.d-none)")
    capturer(page, "apres-demarrage-connexion-390.png")
    contexte.close()

    contexte, page = page_pour(
        navigateur, url, pendantes=TOUTES_PENDANTES, mouvement_reduit=True
    )
    page.wait_for_selector("#chargementLanceur:not(.d-none)")
    capturer(page, "apres-mouvement-reduit-1440.png")
    contexte.close()


def main() -> int:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("playwright est requis : pip install playwright", file=sys.stderr)
        return 2
    DOSSIER.mkdir(parents=True, exist_ok=True)
    port_avant = base._free_port()
    port_apres = base._free_port()
    serveur_avant = servir(web_avant(), port_avant)
    serveur_apres = servir(ROOT / "web", port_apres)
    threading.Thread(target=serveur_avant.serve_forever, daemon=True).start()
    threading.Thread(target=serveur_apres.serve_forever, daemon=True).start()
    with sync_playwright() as p:
        navigateur = p.chromium.launch()
        avant(navigateur, f"http://127.0.0.1:{port_avant}/index.html")
        apres(navigateur, f"http://127.0.0.1:{port_apres}/index.html")
        navigateur.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
