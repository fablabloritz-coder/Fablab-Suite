#!/usr/bin/env python3
"""Captures Playwright avant/apres : identifiants des outils dans la carte Outils.

Sert le vrai dossier `web/` avec un faux `/eel.js`, injecte les outils de la
fiche avec leurs comptes, puis capture :
- avant : aucun bouton Identifiants ;
- apres : bouton Identifiants a cote d'Ouvrir ;
- apres panneau ouvert : URL, identifiant, mot de passe masque ;
- apres mot de passe affiche : le champ montre le mot de passe d'exemple.

Aucun identifiant reel n'est utilise ici.

Prerequis : `pip install playwright` puis `playwright install chromium`.

    python capture_comptes_outils.py
"""

from __future__ import annotations

import argparse
import copy
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "captures" / "2026-12-27-comptes-outils"
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import capture_gui as base  # noqa: E402
import capture_refonte_gui as mock  # noqa: E402
import capture_refonte_reelle as reel  # noqa: E402

MOT_DE_PASSE_EXEMPLE = "EXEMPLE-MOT-DE-PASSE-NON-REEL"


def _outils_avec_comptes() -> dict:
    reponse = copy.deepcopy(mock.etats_backend()["outils"])
    for outil in reponse["tools"]:
        if outil["id"] == "diun":
            outil.pop("has_credentials", None)
            outil.pop("identifiant", None)
    return reponse


def _outils_sans_comptes() -> dict:
    reponse = _outils_avec_comptes()
    for outil in reponse["tools"]:
        outil.pop("has_credentials", None)
        outil.pop("identifiant", None)
    return reponse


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

        # Avant : aucun bouton Identifiants.
        page.evaluate(
            "(reponse) => { window.__eelOutils = reponse; return refreshOutils(); }",
            _outils_sans_comptes(),
        )
        page.wait_for_timeout(150)
        avant = page.locator("#outilsCard")
        texte_avant = avant.inner_text()
        boutons_avant = page.locator(".outils-row button").all_inner_texts()
        if any(bouton == "Identifiants" for bouton in boutons_avant):
            erreurs.append("bouton Identifiants present avant le changement")
        avant.screenshot(path=str(out / "avant-sans-identifiants.png"))
        print(f"ecrit {out / 'avant-sans-identifiants.png'}")

        # Apres : bouton Identifiants a cote d'Ouvrir.
        page.evaluate(
            "(reponse) => { window.__eelOutils = reponse; return refreshOutils(); }",
            _outils_avec_comptes(),
        )
        page.wait_for_timeout(150)
        apres = page.locator("#outilsCard")
        boutons_apres = page.locator(".outils-row button").all_inner_texts()
        if boutons_apres.count("Identifiants") < 4:
            erreurs.append(
                "bouton Identifiants absent pour un outil avec compte : "
                + repr(boutons_apres)
            )
        ligne_gt = page.locator('.outils-row[data-outil="glitchtip"]')
        libelles_gt = ligne_gt.locator("button").all_inner_texts()
        if "Ouvrir" not in libelles_gt or "Identifiants" not in libelles_gt:
            erreurs.append("Ouvrir et Identifiants absents pour GlitchTip")
        apres.screenshot(path=str(out / "apres-identifiants-bouton.png"))
        print(f"ecrit {out / 'apres-identifiants-bouton.png'}")

        # Panneau ouvert : identifiant et URL visibles, mot de passe masque.
        ligne_gt.get_by_role("button", name="Identifiants", exact=True).click()
        page.wait_for_selector(".outils-credentials .outils-cred-login")
        panneau = ligne_gt.locator(".outils-credentials")
        texte_panneau = panneau.inner_text()
        if "admin@fabsuite.local" not in texte_panneau:
            erreurs.append("identifiant absent du panneau")
        if "http://192.168.1.65:5800" not in texte_panneau:
            erreurs.append("adresse absente du panneau")
        if MOT_DE_PASSE_EXEMPLE in texte_panneau:
            erreurs.append("mot de passe affiche en clair avant clic")
        champ = panneau.locator(".outils-cred-password")
        if not champ.evaluate("(el) => el.classList.contains('d-none')"):
            erreurs.append("champ mot de passe visible avant clic")
        if (champ.input_value() or "") != "":
            erreurs.append("champ mot de passe rempli avant clic")
        apres.screenshot(path=str(out / "apres-identifiants-panneau.png"))
        print(f"ecrit {out / 'apres-identifiants-panneau.png'}")

        # Mot de passe affiche apres clic explicite.
        panneau.get_by_role("button", name="Afficher le mot de passe").click()
        page.wait_for_timeout(120)
        if champ.evaluate("(el) => el.classList.contains('d-none')"):
            erreurs.append("champ mot de passe toujours masque apres clic")
        if champ.input_value() != MOT_DE_PASSE_EXEMPLE:
            erreurs.append("mot de passe d'exemple absent apres affichage")
        apres.screenshot(path=str(out / "apres-identifiants-affiche.png"))
        print(f"ecrit {out / 'apres-identifiants-affiche.png'}")

        # Fermeture : le panneau disparait.
        ligne_gt.get_by_role("button", name="Identifiants", exact=True).click()
        page.wait_for_timeout(120)
        if panneau.count() != 0:
            erreurs.append("panneau des identifiants non retire apres fermeture")

        navigateur.close()
    serveur.shutdown()

    if erreurs:
        print("verification comptes outils : ECHEC")
        for erreur in erreurs:
            print("  - " + erreur)
        return 1
    print("verification comptes outils : OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
