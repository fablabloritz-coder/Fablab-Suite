#!/usr/bin/env python3
"""Captures Playwright avant/apres : reinitialisation du mot de passe des outils.

Sert le vrai dossier `web/` avec un faux `/eel.js`, injecte les outils de la
fiche avec des identifiants d'exemple, puis capture :
- avant : etat du commit 39a4eb0, seul GlitchTip a un bouton de reinitialisation ;
- apres : bouton de reinitialisation pour GlitchTip, Dozzle, Beszel et Healthchecks ;
- apres bouton desactive : un outil sans methode montre la raison a l'ecran ;
- apres confirmation : la modale de confirmation s'affiche avant le changement ;
- apres mot de passe : le nouveau mot de passe d'exemple est affiche une fois.

Aucun identifiant reel n'est utilise ici.

Prerequis : `pip install playwright` puis `playwright install chromium`.

    python capture_reset_mots_de_passe_outils.py
"""

from __future__ import annotations

import argparse
import copy
import io
import subprocess
import sys
import tarfile
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "captures" / "2026-12-27-reset-mots-de-passe-outils"
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import capture_gui as base  # noqa: E402
import capture_refonte_gui as mock  # noqa: E402
import capture_refonte_reelle as reel  # noqa: E402

AVANT_COMMIT = "39a4eb0"
MOT_DE_PASSE_EXEMPLE = "NOUVEAU-EXEMPLE-MOT-DE-PASSE-NON-REEL"
RAISON_INDISPO = (
    "Changement du mot de passe indisponible : méthode absente pour cet outil."
)
IDENTIFIANTS = {
    "glitchtip": "admin@fabsuite.local",
    "dozzle": "dozzle_efae43",
    "beszel": "admin@servlefchr.local",
    "healthchecks": "s.lefrancois54@gmail.com",
}


def _outils_avant() -> dict:
    reponse = copy.deepcopy(mock.etats_backend()["outils"])
    for outil in reponse["tools"]:
        oid = outil["id"]
        if oid == "diun":
            outil.pop("has_credentials", None)
            outil.pop("identifiant", None)
            outil.pop("reset_password_reason", None)
            outil["can_reset_password"] = False
            continue
        outil["has_credentials"] = True
        outil["identifiant"] = IDENTIFIANTS[oid]
        outil["can_reset_password"] = oid == "glitchtip"
        outil.pop("reset_password_reason", None)
    return reponse


def _outils_apres() -> dict:
    reponse = _outils_avant()
    for outil in reponse["tools"]:
        if outil["id"] == "diun":
            continue
        outil["can_reset_password"] = True
        outil.pop("reset_password_reason", None)
    return reponse


def _outils_indisponible() -> dict:
    reponse = _outils_apres()
    for outil in reponse["tools"]:
        if outil["id"] == "dozzle":
            outil["can_reset_password"] = False
            outil["reset_password_reason"] = RAISON_INDISPO
    return reponse


def _extraire_web_avant(destination: Path) -> Path:
    archive = subprocess.run(
        ["git", "-C", str(ROOT), "archive", AVANT_COMMIT, "web"],
        check=True,
        capture_output=True,
    ).stdout
    racine = destination.resolve()
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        for membre in tar.getmembers():
            relatif = Path(membre.name)
            cible = (destination / relatif).resolve()
            if (
                relatif.is_absolute()
                or ".." in relatif.parts
                or not relatif.parts
                or relatif.parts[0] != "web"
                or (cible != racine and racine not in cible.parents)
                or not (membre.isfile() or membre.isdir())
            ):
                raise RuntimeError(f"membre d'archive refuse : {membre.name}")
            if membre.isdir():
                cible.mkdir(parents=True, exist_ok=True)
                continue
            cible.parent.mkdir(parents=True, exist_ok=True)
            source = tar.extractfile(membre)
            if source is None:
                raise RuntimeError(f"fichier d'archive illisible : {membre.name}")
            cible.write_bytes(source.read())
    web = destination / "web"
    if not (web / "index.html").is_file():
        raise RuntimeError(f"web avant introuvable dans {web}")
    return web


def _preparer_page(page, data: dict) -> None:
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


def _ouvrir_capture(
    p,
    web_dir: Path,
    out_dir: Path,
    nom_fichier: str,
    data: dict,
    erreurs: list[str],
    preparer,
):
    port = base._free_port()
    serveur = mock.servir(web_dir, port)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{port}/index.html"
    navigateur = p.chromium.launch()
    try:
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
        _preparer_page(page, data)
        preparer(page, out_dir / nom_fichier)
    finally:
        navigateur.close()
        serveur.shutdown()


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
    data = mock.etats_backend()
    erreurs: list[str] = []

    with tempfile.TemporaryDirectory(prefix="fablab-web-avant-") as tmp:
        try:
            web_avant = _extraire_web_avant(Path(tmp))
        except Exception as exc:
            print(f"extraction du web avant impossible : {exc}", file=sys.stderr)
            return 2

        def avant(page, cible: Path) -> None:
            page.evaluate(
                "(reponse) => { window.__eelOutils = reponse; return refreshOutils(); }",
                _outils_avant(),
            )
            page.wait_for_timeout(150)
            libelles = page.locator(".outils-row button").all_inner_texts()
            resets = [t for t in libelles if t.startswith("Réinitialiser le mot de passe")]
            if resets != ["Réinitialiser le mot de passe GlitchTip"]:
                erreurs.append("avant : boutons de reinitialisation inattendus " + repr(resets))
            page.locator("#outilsCard").screenshot(path=str(cible))
            print(f"ecrit {cible}")

        with sync_playwright() as p:
            _ouvrir_capture(
                p,
                web_avant,
                out,
                "avant-reset-glitchtip-seul.png",
                data,
                erreurs,
                avant,
            )

        def apres(page, cible: Path) -> None:
            page.evaluate(
                "(reponse) => { window.__eelOutils = reponse; return refreshOutils(); }",
                _outils_apres(),
            )
            page.wait_for_timeout(150)
            for oid, label in (
                ("glitchtip", "GlitchTip"),
                ("dozzle", "Dozzle"),
                ("beszel", "Beszel"),
                ("healthchecks", "Healthchecks"),
            ):
                ligne = page.locator(f'.outils-row[data-outil="{oid}"]')
                noms = ligne.locator("button").all_inner_texts()
                if f"Réinitialiser le mot de passe {label}" not in noms:
                    erreurs.append(f"apres : bouton reset absent pour {label}: {noms!r}")
                if "Identifiants" not in noms:
                    erreurs.append(f"apres : bouton Identifiants absent pour {label}")
            ligne_diun = page.locator('.outils-row[data-outil="diun"]')
            if any(
                "Réinitialiser" in t for t in ligne_diun.locator("button").all_inner_texts()
            ):
                erreurs.append("apres : bouton reset present pour Diun")
            page.locator("#outilsCard").screenshot(path=str(cible))
            print(f"ecrit {cible}")

        with sync_playwright() as p:
            _ouvrir_capture(
                p,
                web_dir,
                out,
                "apres-reset-quatre-outils.png",
                data,
                erreurs,
                apres,
            )

        def indispo(page, cible: Path) -> None:
            page.evaluate(
                "(reponse) => { window.__eelOutils = reponse; return refreshOutils(); }",
                _outils_indisponible(),
            )
            page.wait_for_timeout(150)
            ligne = page.locator('.outils-row[data-outil="dozzle"]')
            bouton = ligne.get_by_role(
                "button", name="Réinitialiser le mot de passe Dozzle"
            )
            if not bouton.is_disabled():
                erreurs.append("bouton reset Dozzle actif alors que la methode est absente")
            raison = ligne.locator(".outils-reset-raison")
            if raison.count() != 1 or RAISON_INDISPO not in raison.inner_text():
                erreurs.append("raison du bouton desactive absente a l'ecran")
            page.locator("#outilsCard").screenshot(path=str(cible))
            print(f"ecrit {cible}")

        with sync_playwright() as p:
            _ouvrir_capture(
                p,
                web_dir,
                out,
                "apres-reset-bouton-desactive-raison.png",
                data,
                erreurs,
                indispo,
            )

        def reinitialiser(page, cible_confirmation: Path) -> None:
            reponses = _outils_apres()
            page.evaluate(
                "(reponse) => { window.__eelOutils = reponse; return refreshOutils(); }",
                reponses,
            )
            page.evaluate(
                "(cred) => { window.__eelOutilsCredentials = cred; }",
                {
                    "ok": True,
                    "outil": "glitchtip",
                    "label": "GlitchTip",
                    "url": "http://192.168.1.65:5800",
                    "identifiant": IDENTIFIANTS["glitchtip"],
                    "mot_de_passe": MOT_DE_PASSE_EXEMPLE,
                    "cree_le": "2026-12-27T15:00:00+00:00",
                    "note": "Compte admin dédié FabLab Suite.",
                },
            )
            page.wait_for_timeout(150)
            ligne = page.locator('.outils-row[data-outil="glitchtip"]')
            ligne.get_by_role(
                "button", name="Réinitialiser le mot de passe GlitchTip"
            ).click()
            page.wait_for_selector("#confirmModal.show")
            titre = page.locator("#confirmTitle").inner_text()
            corps = page.locator("#confirmBody").inner_text()
            if "Réinitialiser le mot de passe GlitchTip" not in titre:
                erreurs.append("confirmation : titre inattendu " + repr(titre))
            if "Il s'affiche une seule fois" not in corps:
                erreurs.append("confirmation : mention d'affichage unique absente")
            if "jamais écrit dans le journal" not in corps:
                erreurs.append("confirmation : mention du journal absente")
            page.wait_for_timeout(200)
            page.screenshot(path=str(cible_confirmation))
            print(f"ecrit {cible_confirmation}")
            page.locator("#confirmOk").click()
            page.wait_for_selector(".outils-reset-secret")
            page.wait_for_timeout(250)
            bloc = page.locator(".outils-reset-secret")
            titre_bloc = bloc.locator(".outils-cred-title").inner_text()
            if "Nouveau mot de passe de GlitchTip" not in titre_bloc:
                erreurs.append("bloc nouveau mot de passe : titre inattendu " + repr(titre_bloc))
            champ = bloc.locator(".outils-reset-password")
            if champ.input_value() != MOT_DE_PASSE_EXEMPLE:
                erreurs.append("bloc nouveau mot de passe : mot de passe d'exemple absent")
            statut = page.locator("#outilsStatus").inner_text()
            if MOT_DE_PASSE_EXEMPLE in statut:
                erreurs.append("le mot de passe apparait dans le statut")
            cible_mdp = cible_confirmation.with_name(
                "apres-reset-nouveau-mot-de-passe.png"
            )
            page.locator("#outilsCard").screenshot(path=str(cible_mdp))
            print(f"ecrit {cible_mdp}")
            bloc.get_by_role("button", name="Fermer").click()
            page.wait_for_timeout(150)
            if page.locator(".outils-reset-secret").count() != 0:
                erreurs.append("bloc nouveau mot de passe non retire apres Fermer")

        with sync_playwright() as p:
            _ouvrir_capture(
                p,
                web_dir,
                out,
                "apres-reset-confirmation.png",
                data,
                erreurs,
                reinitialiser,
            )

    if erreurs:
        print("verification reset mots de passe outils : ECHEC")
        for erreur in erreurs:
            print("  - " + erreur)
        return 1
    print("verification reset mots de passe outils : OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
