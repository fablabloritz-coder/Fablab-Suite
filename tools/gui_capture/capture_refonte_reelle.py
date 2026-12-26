#!/usr/bin/env python3
"""Captures du vrai GUI refondu (branche beta, interface v2.66).

Aucune couche de maquette : le script sert le dossier `web/` reel, avec un faux
`/eel.js` et le meme jeu de donnees que `capture_refonte_gui.py`. Il capture :

  * le mode simple, serveur beta pret (les trois ✓) et serveur neuf (a preparer) ;
  * les sept vues du mode avance, plus l'onglet Beta d'Installation.

Prerequis : `pip install playwright==1.65.3` puis `playwright install chromium`.

    python3 tools/gui_capture/capture_refonte_reelle.py
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "captures" / "refonte-gui" / "reel"
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import capture_gui as base  # noqa: E402
import capture_refonte_gui as mock  # noqa: E402

VIEWPORT = mock.VIEWPORT


def init_script(data: dict, plan: dict) -> str:
    valeurs = {
        "state": data["state"],
        "plan": plan,
        "health": data["health"],
        "keycloak": data["keycloak"],
        "beta": data["beta"],
        "postes": data["postes"],
        "entretien": data["entretien"],
        "outils": data.get("outils", {"ok": True, "tools": []}),
        "maintenance": data["maintenance"],
        "maintenanceLogs": {
            "text": "fabhome 17:02:11 conteneur demarre\nfabtrack 17:02:18 pret\npretgo 17:02:20 pret"
        },
        "verifyTimer": data["verify_timer"],
        "backupTimer": data["backup_timer"],
        "backupFreshness": data["backup_freshness"],
        "notify": data["notify"],
        "offsite": data["offsite"],
        "offsiteTask": {
            "available": True,
            "installed": True,
            "state": "actif",
            "last": "20/12/2026 12:30",
            "next": "21/12/2026 12:30",
            "result": 0,
        },
        "suiteAdmin": {"connected": True, "sso": True},
        "repair": base.REPAIR_SAIN,
        "backupSettings": base.BACKUP_SETTINGS_AUCUNE,
    }
    noms = {
        "state": "__eelState",
        "plan": "__eelPlan",
        "health": "__eelHealth",
        "keycloak": "__eelKeycloak",
        "beta": "__eelBeta",
        "postes": "__eelPostes",
        "entretien": "__eelEntretien",
        "outils": "__eelOutils",
        "maintenance": "__eelMaintenance",
        "maintenanceLogs": "__eelMaintenanceLogs",
        "verifyTimer": "__eelVerifyTimer",
        "backupTimer": "__eelBackupTimer",
        "backupFreshness": "__eelBackupFreshness",
        "notify": "__eelNotifyStatus",
        "offsite": "__eelOffsite",
        "offsiteTask": "__eelOffsiteTask",
        "suiteAdmin": "__eelSuiteAdmin",
        "repair": "__eelRepair",
        "backupSettings": "__eelBackupSettings",
    }
    return "".join(
        f"window.{noms[cle]} = {json.dumps(valeurs[cle], ensure_ascii=False)}; "
        for cle in noms
    )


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
        print("playwright est requis : pip install playwright==1.65.3", file=sys.stderr)
        return 2

    out.mkdir(parents=True, exist_ok=True)
    port = base._free_port()
    serveur = mock.servir(web_dir, port)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{port}/index.html"
    data = mock.etats_backend()
    erreurs: list[str] = []

    def capturer(page, fichier: str) -> None:
        page.wait_for_timeout(180)
        cible = out / fichier
        page.screenshot(path=str(cible))
        try:
            affiche = cible.relative_to(ROOT)
        except ValueError:
            affiche = cible
        print(f"ecrit {affiche}")

    def cadrer(page, selecteur: str) -> None:
        page.evaluate(
            """(sel) => {
                const el = document.querySelector(sel);
                const shell = document.querySelector('.simple-shell');
                if (!el) return;
                if (shell) {
                    const top = el.getBoundingClientRect().top
                      + shell.scrollTop - shell.getBoundingClientRect().top - 12;
                    shell.scrollTop = Math.max(0, top);
                } else {
                    el.scrollIntoView({ block: 'start' });
                }
            }""",
            selecteur,
        )

    with sync_playwright() as p:
        navigateur = p.chromium.launch()

        def nouvelle_page(plan: dict, mode_simple: bool):
            contexte = navigateur.new_context(
                viewport=VIEWPORT, device_scale_factor=1, locale="fr-FR"
            )
            contexte.add_init_script(init_script(data, plan))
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
            page.evaluate(
                "(simple) => window.setInterfaceMode && window.setInterfaceMode(!simple, false)",
                mode_simple,
            )
            mock.preparer_page(page, data, plan)
            page.wait_for_function(
                "() => document.getElementById('simpleSetupNote').textContent.length > 0"
            )
            page.wait_for_timeout(250)
            return contexte, page

        # ── Mode simple : serveur beta reel, pret ──
        contexte, page = nouvelle_page(mock.PLAN_BETA, True)
        try:
            etat = page.evaluate(
                """() => ({
                    service: document.getElementById('readyServiceState').textContent,
                    apps: document.getElementById('readyAppsState').textContent,
                    compte: document.getElementById('readyAccountState').textContent,
                    icoService: document.getElementById('readyServiceIco').textContent,
                    icoApps: document.getElementById('readyAppsIco').textContent,
                    icoCompte: document.getElementById('readyAccountIco').textContent,
                    bouton: document.getElementById('simpleInstallUpdate').textContent.trim(),
                    ssoCoche: document.getElementById('simpleSsoRadio').checked,
                    ssoDesactive: document.getElementById('simpleSsoRadio').disabled,
                    texte: document.getElementById('simpleShell').innerText,
                })"""
            )
            for cle in ("service", "apps", "compte"):
                if etat[cle] in ("à installer", "à relier", "à créer", ""):
                    erreurs.append(f"recapitulatif pret : {cle} = {etat[cle]!r}")
            for cle in ("icoService", "icoApps", "icoCompte"):
                if etat[cle] != "\u2713":
                    erreurs.append(f"recapitulatif pret : {cle} = {etat[cle]!r}")
            if "Tout est prêt" not in etat["bouton"]:
                erreurs.append("bouton pret inattendu : " + repr(etat["bouton"]))
            if not etat["ssoCoche"] or etat["ssoDesactive"]:
                erreurs.append("choix « un compte pour tout le monde » non actif")
            for mot in ("realm", "issuer", "client secret", "sso", "oidc", "keycloak"):
                motif = (
                    r"(?i)(?<![a-z])sso(?![a-z])"
                    if mot == "sso"
                    else r"(?i)" + re.escape(mot)
                )
                if re.search(motif, etat["texte"]):
                    erreurs.append("jargon dans le mode simple pret : " + mot)
            cadrer(page, "#simpleSetup")
            capturer(page, "simple-pret.png")
        finally:
            contexte.close()

        # ── Mode simple : serveur neuf, tout est a preparer ──
        contexte, page = nouvelle_page(mock.PLAN_FRAIS, True)
        try:
            etat = page.evaluate(
                """() => ({
                    service: document.getElementById('readyServiceState').textContent,
                    apps: document.getElementById('readyAppsState').textContent,
                    compte: document.getElementById('readyAccountState').textContent,
                    bouton: document.getElementById('simpleInstallUpdate').textContent.trim(),
                    texte: document.getElementById('simpleShell').innerText,
                })"""
            )
            for cle in ("service", "apps", "compte"):
                if etat[cle] not in ("à installer", "à relier", "à créer"):
                    erreurs.append(f"recapitulatif a preparer : {cle} = {etat[cle]!r}")
            if "Installer et préparer la connexion" not in etat["bouton"]:
                erreurs.append("bouton a preparer inattendu : " + repr(etat["bouton"]))
            for mot in ("realm", "issuer", "client secret", "sso", "oidc", "keycloak"):
                motif = (
                    r"(?i)(?<![a-z])sso(?![a-z])"
                    if mot == "sso"
                    else r"(?i)" + re.escape(mot)
                )
                if re.search(motif, etat["texte"]):
                    erreurs.append("jargon dans le mode simple a preparer : " + mot)
            cadrer(page, "#simpleSetup")
            capturer(page, "simple-a-preparer.png")
        finally:
            contexte.close()

        # ── Mode avance : les sept vues ──
        def vue(vue_nom: str, fichier: str, apres=None) -> None:
            contexte, page = nouvelle_page(mock.PLAN_BETA, False)
            try:
                page.click(f'#mainNav [data-view="{vue_nom}"]')
                page.wait_for_timeout(350)
                if apres:
                    apres(page)
                    page.wait_for_timeout(300)
                page.evaluate(
                    """() => {
                        const c = document.querySelector('.view-container');
                        if (c) c.scrollTop = 0;
                    }"""
                )
                capturer(page, fichier)
            finally:
                contexte.close()

        def onglet_beta(page) -> None:
            page.click("#betaTab")

        # Sante : verifie aussi le renvoi vers une vue dediee.
        contexte, page = nouvelle_page(mock.PLAN_BETA, False)
        try:
            page.click('#mainNav [data-view="sante"]')
            page.wait_for_timeout(350)
            liens = page.evaluate(
                """() => Array.from(document.querySelectorAll('#view-sante [data-view-target]'))
                    .map(b => [b.dataset.viewTarget, b.textContent.trim()])"""
            )
            cibles = {cible for cible, _ in liens}
            for attendu in ("sauvegardes", "installation", "alertes", "connexion"):
                if attendu not in cibles:
                    erreurs.append("lien Sante absent vers " + attendu)
            doublons_vue = page.evaluate(
                """() => {
                    const vus = [];
                    document.querySelectorAll('#view-sante .health-row, #view-sante .health-check').forEach(ligne => {
                        const cibles = Array.from(ligne.querySelectorAll('[data-view-target]'))
                            .map(b => b.dataset.viewTarget);
                        if (new Set(cibles).size !== cibles.length) vus.push(cibles);
                    });
                    return vus;
                }"""
            )
            if doublons_vue:
                erreurs.append("liens Sante dupliques dans une ligne : " + repr(doublons_vue))
            avant = page.evaluate("() => document.querySelector('.view.active')?.id || ''")
            if liens:
                page.evaluate(
                    "() => document.querySelector('#view-sante [data-view-target]').click()"
                )
                page.wait_for_timeout(250)
                apres = page.evaluate(
                    "() => document.querySelector('.view.active')?.id || ''"
                )
                if apres == avant:
                    erreurs.append("clic sur un lien Sante sans changement de vue")
            page.click('#mainNav [data-view="sante"]')
            page.wait_for_timeout(350)
            capturer(page, "avance-01-sante.png")
        finally:
            contexte.close()

        vue("installation", "avance-02-installation.png")
        vue("installation", "avance-03-installation-beta.png", onglet_beta)
        vue("connexion", "avance-04-connexion.png")
        vue("sauvegardes", "avance-05-sauvegardes.png")
        vue("alertes", "avance-06-alertes.png")
        vue("entretien", "avance-07-entretien.png")
        vue("journal", "avance-08-journal.png")

        # Verification structurelle dans le vrai DOM.
        contexte, page = nouvelle_page(mock.PLAN_BETA, False)
        try:
            structure = page.evaluate(
                """() => ({
                    nav: Array.from(document.querySelectorAll('#mainNav [data-view]'))
                        .map(b => b.dataset.view),
                    betaActions: document.querySelectorAll('[data-action="action_install_beta"]').length,
                    clearAlertes: document.querySelectorAll('#view-alertes [data-action="action_clear_markers"]').length,
                    clearAilleurs: document.querySelectorAll('[data-action="action_clear_markers"]').length,
                    domaine: document.querySelectorAll('[data-health-action="configure-domaine"]').length,
                    domaineInstallation: document.querySelectorAll('#view-installation [data-health-action="configure-domaine"]').length,
                    kcBackup: !!document.querySelector('#view-sauvegardes #keycloakBackup'),
                    kcRestore: !!document.querySelector('#view-sauvegardes #keycloakRestore'),
                    kcConnexion: !!document.querySelector('#view-connexion #keycloakCard'),
                    postesConnexion: !!document.querySelector('#view-connexion #posteCard'),
                    entretien: ['outilsCard', 'entretienCard', 'maintenanceCard', 'cleanupCard', 'dirsCard']
                        .every(id => !!document.querySelector('#view-entretien #' + id)),
                    journalCard: !!document.getElementById('healthJournalCard'),
                    ids: Array.from(document.querySelectorAll('[id]')).map(e => e.id),
                })"""
            )
            if structure["nav"] != [
                "sante",
                "installation",
                "connexion",
                "sauvegardes",
                "alertes",
                "entretien",
                "journal",
            ]:
                erreurs.append("menu inattendu : " + repr(structure["nav"]))
            if structure["betaActions"] != 1:
                erreurs.append("boutons beta : " + str(structure["betaActions"]))
            if structure["clearAlertes"] != 1 or structure["clearAilleurs"] != 1:
                erreurs.append(
                    "acquitter alertes mal place : "
                    + repr((structure["clearAlertes"], structure["clearAilleurs"]))
                )
            if structure["domaine"] != 1 or structure["domaineInstallation"] != 1:
                erreurs.append("bouton Domaine public mal place")
            if not (
                structure["kcBackup"]
                and structure["kcRestore"]
                and structure["kcConnexion"]
                and structure["postesConnexion"]
                and structure["entretien"]
            ):
                erreurs.append("carte mal rangee : " + repr(structure))
            if structure["journalCard"]:
                erreurs.append("journal de sante encore present")
            doublons = sorted(
                {i for i in structure["ids"] if structure["ids"].count(i) > 1}
            )
            if doublons:
                erreurs.append("identifiants dupliques : " + ", ".join(doublons))
        finally:
            contexte.close()

        navigateur.close()
    serveur.shutdown()

    if erreurs:
        print("verification GUI reel : ECHEC")
        for erreur in erreurs:
            print("  - " + erreur)
        return 1
    print("verification GUI reel : OK · 7 vues, mode simple 3 ✓/3 ○, liens Sante")
    return 0


if __name__ == "__main__":
    sys.exit(main())
