#!/usr/bin/env python3
"""Captures Playwright de la carte Outils de l'onglet Entretien.

Sert le vrai dossier `web/` avec un faux `/eel.js`, injecte un etat normal,
un outil arrete et un outil non joignable (etat inconnu), puis capture la
carte `#outilsCard` dans chacun des trois cas.

Prerequis : `pip install playwright` puis `playwright install chromium`.

    python capture_carte_outils.py
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "captures" / "carte-outils"
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import capture_gui as base  # noqa: E402
import capture_refonte_gui as mock  # noqa: E402
import capture_refonte_reelle as reel  # noqa: E402


def _outils_normal():
    return copy.deepcopy(mock.etats_backend()["outils"])


def _outils_arrete():
    reponse = _outils_normal()
    for outil in reponse["tools"]:
        if outil["id"] == "dozzle":
            outil.update(
                {
                    "state": "stopped",
                    "state_label": "arrêté",
                    "detail": "conteneur dozzle arrêté (Exited (0))",
                }
            )
    return reponse


def _outils_inconnu():
    reponse = _outils_normal()
    for outil in reponse["tools"]:
        if outil["id"] == "glitchtip":
            outil.update(
                {
                    "state": "unknown",
                    "state_label": "état inconnu",
                    "detail": (
                        "État inconnu : conteneurs en marche mais sonde "
                        "injoignable (URLError)."
                    ),
                }
            )
    return reponse


def _texte(element) -> str:
    return element.inner_text()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(OUT))
    parser.add_argument("--web-dir", default=str(ROOT / "web"))
    args = parser.parse_args()
    out = Path(args.out).resolve()
    web_dir = Path(args.web_dir).resolve()
    if not (web_dir / "index.html").is_file():
        print(f"index.html introuvable dans {web_dir}", file=sys.stderr)
        return 2
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("playwright est requis : pip install playwright", file=sys.stderr)
        return 2
    out.mkdir(parents=True, exist_ok=True)
    port = base._free_port()
    serveur = mock.servir(web_dir, port)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{port}/index.html"
    data = mock.etats_backend()
    erreurs: list[str] = []

    with sync_playwright() as p:
        navigateur = p.chromium.launch()
        contexte = navigateur.new_context(
            viewport=mock.VIEWPORT, device_scale_factor=1, locale="fr-FR"
        )
        contexte.add_init_script(reel.init_script(data, mock.PLAN_BETA))
        page = contexte.new_page()
        page.on("pageerror", lambda e: erreurs.append(f"pageerror : {e}"))
        page.on(
            "console",
            lambda m: erreurs.append(f"console {m.type} : {m.text}")
            if m.type == "error"
            else None,
        )
        page.goto(url)
        page.wait_for_function("() => document.fonts.status === 'loaded'")
        page.add_style_tag(content=mock.FREEZE_CSS)
        page.wait_for_selector("#firstRun.d-none", state="attached")
        page.evaluate("() => window.setInterfaceMode && window.setInterfaceMode(true, false)")
        mock.preparer_page(page, data, mock.PLAN_BETA)
        page.wait_for_function(
            "() => document.getElementById('simpleSetupNote').textContent.length > 0"
        )
        page.evaluate("() => showView && showView('entretien')")
        page.wait_for_timeout(200)

        scenarios = [
            ("normal", _outils_normal(), "outils-normal.png", None),
            ("arrete", _outils_arrete(), "outils-arrete.png", "dozzle"),
            ("inconnu", _outils_inconnu(), "outils-inconnu.png", "glitchtip"),
        ]
        resultats: dict[str, dict] = {}
        for nom, reponse, fichier, outil_cible in scenarios:
            page.evaluate(
                "(reponse) => { window.__eelOutils = reponse; return refreshOutils(); }",
                reponse,
            )
            page.wait_for_timeout(150)
            carte = page.locator("#outilsCard")
            texte = _texte(carte)
            lignes = {}
            for outil in reponse["tools"]:
                ligne = page.locator(f'.outils-row[data-outil="{outil["id"]}"]')
                lignes[outil["id"]] = {
                    "texte": _texte(ligne),
                    "classe": ligne.get_attribute("class") or "",
                    "pastille": ligne.locator(".outils-dot").inner_text(),
                }
            resultats[nom] = {
                "texte": texte,
                "badge": page.locator("#outilsBadge").inner_text(),
                "lignes": lignes,
            }
            cible = out / fichier
            carte.screenshot(path=str(cible))
            print(f"ecrit {cible}")

        # Verifications de contenu.
        normal = resultats["normal"]
        if "GlitchTip" not in normal["texte"] or "Dozzle" not in normal["texte"]:
            erreurs.append("noms d'outils absents de la capture normale")
        if "Healthchecks" not in normal["texte"]:
            erreurs.append("Healthchecks absent de la capture normale")
        if "Scrutiny" in normal["texte"]:
            erreurs.append("un outil absent de la fiche apparait dans la carte")
        for identifiant in ("glitchtip", "dozzle", "beszel", "diun", "healthchecks"):
            if identifiant not in normal["lignes"]:
                erreurs.append(f"outil {identifiant} absent de la carte")
            elif normal["lignes"][identifiant]["pastille"] != "\U0001F7E2":
                erreurs.append(f"pastille normale inattendue pour {identifiant}")
        arrete = resultats["arrete"]
        if arrete["badge"] != "ATTENTION":
            erreurs.append("badge arrete inattendu : " + repr(arrete["badge"]))
        if arrete["lignes"].get("dozzle", {}).get("pastille") != "\U0001F534":
            erreurs.append("pastille rouge absente pour l'outil arrete")
        if "arrêté" not in arrete["lignes"].get("dozzle", {}).get("texte", ""):
            erreurs.append("libelle arrete absent")
        inconnu = resultats["inconnu"]
        if inconnu["badge"] != "ÉTAT INCONNU":
            erreurs.append("badge inconnu inattendu : " + repr(inconnu["badge"]))
        ligne_inconnue = inconnu["lignes"].get("glitchtip", {})
        if ligne_inconnue.get("pastille") != "\U0001F7E1":
            erreurs.append("pastille jaune absente pour l'outil non joignable")
        if "état inconnu" not in ligne_inconnue.get("texte", ""):
            erreurs.append("libelle etat inconnu absent")
        if "arrêté" in ligne_inconnue.get("texte", ""):
            erreurs.append("outil non joignable annonce comme arrete")

        page.evaluate(
            """() => {
                window.__eelOutils = {
                    ok: false, unknown: true, tools: [],
                    error: "État inconnu : la fiche d'état de l'installation est absente ou illisible.",
                    action: "Clique sur « Rafraîchir » pour régénérer la fiche d'état."
                };
                return refreshOutils();
            }"""
        )
        page.wait_for_timeout(150)
        fiche = page.locator("#outilsCard")
        texte_fiche = _texte(fiche)
        if "État inconnu" not in texte_fiche or "régénérer la fiche" not in texte_fiche:
            erreurs.append("etat inconnu de la fiche sans proposition de regenerer")
        cible = out / "outils-fiche-inconnue.png"
        fiche.screenshot(path=str(cible))
        print(f"ecrit {cible}")
        navigateur.close()
    serveur.shutdown()

    if erreurs:
        print("verification carte Outils : ECHEC")
        for erreur in erreurs:
            print("  - " + erreur)
        return 1
    print("verification carte Outils : OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
