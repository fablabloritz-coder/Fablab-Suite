#!/usr/bin/env python3
"""Captures Playwright de la carte Outils de l'onglet Entretien.

Sert le vrai dossier `web/` avec un faux `/eel.js`, injecte six outils avec
leurs descriptions (dont Scrutiny, illustratif pour plus tard), un outil
arrete, un outil non joignable (etat inconnu) et un outil sans description,
puis capture la carte `#outilsCard` dans chacun des cas.

Prerequis : `pip install playwright` puis `playwright install chromium`.

    python capture_carte_outils.py
"""

from __future__ import annotations

import argparse
import copy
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

DESCRIPTIONS = {
    "glitchtip": "Remonte les erreurs des apps pour comprendre ce qui plante.",
    "dozzle": "Affiche les journaux des conteneurs, sans terminal.",
    "beszel": "Montre la mémoire, le processeur et le disque en direct.",
    "diun": "Prévient quand une image a une nouvelle version disponible.",
    "healthchecks": "Surveille les tâches prévues : sauvegardes et reboot.",
    "scrutiny": "Surveille la santé du disque.",
}

SCRUTINY_ILLUSTRATIF = {
    "id": "scrutiny",
    "label": "Scrutiny",
    "state": "running",
    "state_label": "en marche",
    "detail": "",
    "version": "",
    "memory": "",
    "description": DESCRIPTIONS["scrutiny"],
    "can_open": True,
    "can_logs": True,
    "can_restart": True,
    "can_backup": False,
    "can_reset_password": False,
}


def _outils_normal():
    reponse = copy.deepcopy(mock.etats_backend()["outils"])
    # Ligne illustrative : Scrutiny n'est pas installe sur le serveur, mais la
    # capture montre la carte avec les six outils prevus et leurs descriptions.
    reponse["tools"].append(copy.deepcopy(SCRUTINY_ILLUSTRATIF))
    return reponse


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


def _outils_description_vide():
    reponse = _outils_normal()
    for outil in reponse["tools"]:
        if outil["id"] == "beszel":
            outil["description"] = ""
        elif outil["id"] == "diun":
            outil.pop("description", None)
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
            ("normal", _outils_normal(), "outils-normal.png"),
            ("arrete", _outils_arrete(), "outils-arrete.png"),
            ("inconnu", _outils_inconnu(), "outils-inconnu.png"),
            ("description_vide", _outils_description_vide(), "outils-description-vide.png"),
        ]
        resultats: dict[str, dict] = {}
        for nom, reponse, fichier in scenarios:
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
                zone_description = ligne.locator(".outils-description")
                lignes[outil["id"]] = {
                    "texte": _texte(ligne),
                    "classe": ligne.get_attribute("class") or "",
                    "pastille": ligne.locator(".outils-dot").inner_text(),
                    "description": (
                        _texte(zone_description) if zone_description.count() else ""
                    ),
                    "description_count": zone_description.count(),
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
        identifiants = ("glitchtip", "dozzle", "beszel", "diun", "healthchecks", "scrutiny")
        for identifiant in identifiants:
            if identifiant not in normal["lignes"]:
                erreurs.append(f"outil {identifiant} absent de la carte")
                continue
            ligne = normal["lignes"][identifiant]
            if ligne["pastille"] != "\U0001F7E2":
                erreurs.append(f"pastille normale inattendue pour {identifiant}")
            if ligne["description"] != DESCRIPTIONS[identifiant]:
                erreurs.append(
                    f"description inattendue pour {identifiant} : "
                    + repr(ligne["description"])
                )
            if ligne["description_count"] != 1:
                erreurs.append(f"description unique absente pour {identifiant}")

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

        vide = resultats["description_vide"]
        if vide["badge"] != "EN MARCHE":
            erreurs.append("badge inattendu sans description : " + repr(vide["badge"]))
        for identifiant, nom_lisible in (("beszel", "Beszel"), ("diun", "Diun")):
            ligne = vide["lignes"].get(identifiant, {})
            if ligne.get("description_count") != 0 or ligne.get("description") != "":
                erreurs.append(f"description affichee alors qu'elle est vide pour {identifiant}")
            if nom_lisible not in ligne.get("texte", ""):
                erreurs.append(f"ligne illisible sans description pour {identifiant}")
        for identifiant in ("glitchtip", "dozzle", "healthchecks", "scrutiny"):
            if vide["lignes"].get(identifiant, {}).get("description_count") != 1:
                erreurs.append(f"description perdue pour {identifiant} dans le cas vide")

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
