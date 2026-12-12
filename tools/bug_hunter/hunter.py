#!/usr/bin/env python3
"""Chasseur de bugs FabLab Suite.

Une seule commande :

    python3 tools/bug_hunter/hunter.py

L'outil démarre chaque application sur une copie locale avec une base de test
inventée, rejoue des gestes du lycée puis un singe, et écrit un rapport
Markdown. Il ne corrige rien.
"""

from __future__ import annotations

import argparse
import random
import re
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))

from core import Hunter, LimiteAtteinte, SPECS  # noqa: E402
import chaos  # noqa: E402
import scenarios  # noqa: E402
from report import ecrire_rapport  # noqa: E402

ORDRE_APPS = ["pretgo", "fabtrack", "fabinventory", "fabhome", "fabboard"]

SCENARIOS_PRETGO = [
    scenarios.pret_rendu_a_lheure,
    scenarios.brouillon,
    scenarios.retards,
    scenarios.coherence_alertes,
    scenarios.prolongation,
    scenarios.retour_partiel,
    scenarios.liste_rouge,
    scenarios.import_pronote,
    scenarios.administration,
    scenarios.statistiques,
    scenarios.tri_accueil,
    scenarios.retour_masse,
    scenarios.mise_en_page,
]

SCENARIOS_PAR_APP = {
    "fabhome": [scenarios.raccourci_fabhome],
    "fabinventory": [
        scenarios.master_fabinventory,
        scenarios.cycle_master_fabinventory,
    ],
    "fabtrack": [scenarios.consommations_fabtrack],
    "fabboard": [scenarios.slides_fabboard],
}

LARGEURS_DEFAUT = (1366, 1920, 1024)


def _scenarios_app(app: str) -> list:
    """Les scénarios d'une application : balayage commun puis gestes propres."""
    if app == "pretgo":
        return SCENARIOS_PRETGO
    return [scenarios.balayage] + SCENARIOS_PAR_APP.get(app, [])


def _liste(valeur: str) -> list[str]:
    return [element.strip() for element in valeur.split(",") if element.strip()]


TITRE_RAPPORT = re.compile(r"^### B\d+ — (.+)$", re.MULTILINE)


def _titres(chemin: Path) -> list[str]:
    return [titre.strip() for titre in TITRE_RAPPORT.findall(
        Path(chemin).read_text(encoding="utf-8"))]


def comparer(chemin: str, h: Hunter) -> dict:
    """Classe les bugs : corrigés (absents), toujours là, nouveaux."""
    anciens = _titres(Path(chemin))
    actuels = [bug.titre for bug in h.findings]
    return {
        "reference": Path(chemin).name,
        "corriges": [titre for titre in anciens if titre not in actuels],
        "restent": [titre for titre in anciens if titre in actuels],
        "nouveaux": [titre for titre in actuels if titre not in anciens],
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Chasseur de bugs FabLab Suite (copie locale, base neuve)."
    )
    parser.add_argument(
        "--apps", default=",".join(ORDRE_APPS),
        help="Applications à parcourir, séparées par des virgules "
             f"(défaut : {','.join(ORDRE_APPS)}).",
    )
    parser.add_argument(
        "--modes", default="utilisateur,singe,chaos",
        help="Modes : utilisateur, singe, chaos (défaut : les trois).",
    )
    parser.add_argument(
        "--chaos", default=",".join(chaos.PANNES),
        help="Pannes du mode chaos, séparées par des virgules "
             f"(défaut : {','.join(chaos.PANNES)}).",
    )
    parser.add_argument(
        "--max-bugs", type=int, default=20,
        help="Plafond de bugs avant l'arrêt (défaut : 20).",
    )
    parser.add_argument(
        "--graine", type=int, default=20261211,
        help="Graine du singe, pour un passage reproductible.",
    )
    parser.add_argument(
        "--largeurs", default="1366,1920,1024",
        help="Largeurs d'écran testées pour chaque application, séparées "
             "par des virgules (défaut : 1366,1920,1024).",
    )
    parser.add_argument(
        "--comparer", default=None,
        help="Rapport Markdown d'un passage précédent, pour lister ce qui "
             "reste, ce qui est corrigé et ce qui est nouveau.",
    )
    parser.add_argument(
        "--out", default=None,
        help="Fichier Markdown du rapport (défaut : "
             "tools/bug_hunter/rapport-AAAA-MM-JJ.md).",
    )
    parser.add_argument(
        "--captures", default=None,
        help="Dossier des captures d'écran (défaut : "
             "tools/bug_hunter/captures/AAAA-MM-JJ, un dossier par passage).",
    )
    args = parser.parse_args()

    apps = [app for app in _liste(args.apps) if app in SPECS]
    inconnues = [app for app in _liste(args.apps) if app not in SPECS]
    if inconnues:
        parser.error(f"application(s) inconnue(s) : {', '.join(inconnues)}")
    modes = _liste(args.modes)
    modes_inconnus = [
        mode for mode in modes
        if mode not in ("utilisateur", "singe", "chaos")
    ]
    if modes_inconnus:
        parser.error(
            f"mode(s) inconnu(s) : {', '.join(modes_inconnus)}")
    pannes = [nom for nom in _liste(args.chaos) if nom in chaos.FONCTIONS]
    pannes_inconnues = [
        nom for nom in _liste(args.chaos) if nom not in chaos.FONCTIONS
    ]
    if pannes_inconnues:
        parser.error(
            f"panne(s) inconnue(s) : {', '.join(pannes_inconnues)}")
    if not apps:
        parser.error("aucune application à parcourir")
    largeurs = [int(v) for v in _liste(args.largeurs)] or list(LARGEURS_DEFAUT)

    date_du_jour = datetime.now().strftime("%Y-%m-%d")
    sortie = Path(args.out) if args.out else (
        HERE / f"rapport-{date_du_jour}.md")

    captures = Path(args.captures) if args.captures else (
        HERE / "captures" / date_du_jour)
    if captures.is_dir():
        # Les captures d'un passage précédent ne doivent pas rester dans le
        # dossier : le rapport ne pointe que sur les bugs de ce passage. On ne
        # touche qu'aux fichiers nommés par l'outil (NN-titre.png).
        for ancienne in captures.glob("[0-9][0-9]-*.png"):
            ancienne.unlink()

    h = Hunter(max_bugs=args.max_bugs, captures=captures, graine=args.graine)
    h.passage.apps = apps
    h.passage.modes = modes
    h.passage.debut = h.horodatage()

    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as playwright:
            h.ouvrir_navigateur(playwright)
            try:
                for app in apps:
                    for largeur in largeurs:
                        if largeur not in h.passage.viewports:
                            h.passage.viewports.append(largeur)
                        h.demarrer(app, {"width": largeur, "height": 900})
                        try:
                            if "utilisateur" in modes:
                                for scenario in _scenarios_app(app):
                                    h.passage.scenarios.append(
                                        f"{app}@{largeur}:{scenario.__name__}")
                                    try:
                                        scenario(h)
                                    except LimiteAtteinte:
                                        raise
                                    except Exception as erreur:
                                        h.note_limite(
                                            f"Scénario {scenario.__name__} "
                                            f"({app}@{largeur}) interrompu : "
                                            f"{erreur}")
                            if "singe" in modes:
                                h.passage.scenarios.append(
                                    f"{app}@{largeur}:singe")
                                graine = (args.graine + largeur
                                          if app == "pretgo" else args.graine)
                                try:
                                    scenarios.singe(h, random.Random(graine))
                                except LimiteAtteinte:
                                    raise
                                except Exception as erreur:
                                    h.note_limite(
                                        f"Singe {app} interrompu : {erreur}")
                            if "chaos" in modes and pannes:
                                h.passage.scenarios.append(
                                    f"{app}@{largeur}:chaos")
                                try:
                                    chaos.passage(
                                        h,
                                        random.Random(
                                            args.graine + largeur
                                            + sum(map(ord, app))),
                                        pannes,
                                    )
                                except LimiteAtteinte:
                                    raise
                                except Exception as erreur:
                                    h.note_limite(
                                        f"Chaos {app} interrompu : {erreur}")
                        finally:
                            h.fermer_app()
            finally:
                h.fermer_navigateur()
    except LimiteAtteinte:
        h.note_limite(
            f"Passage arrêté au plafond de {args.max_bugs} bugs : "
            "d'autres scénarios n'ont pas tourné.")
    except Exception as erreur:  # pragma: no cover - garde-fou de passage
        h.note_limite(f"Passage interrompu par une erreur de l'outil : {erreur}")
        raise
    finally:
        h.fermer_app()
        h.passage.fin = h.horodatage()
        if args.comparer:
            h.passage.comparaison = comparer(args.comparer, h)
        h.passage.commande = (
            "python3 tools/bug_hunter/hunter.py "
            f"--apps {','.join(h.passage.apps)} "
            f"--modes {','.join(h.passage.modes)} "
            f"--graine {h.passage.graine} "
            f"--largeurs {','.join(str(v) for v in h.passage.viewports)}"
        )
        chemin = ecrire_rapport(h, sortie)
        print(f"[chasseur] {len(h.findings)} bug(s) — rapport : {chemin}")
        for bug in h.findings:
            print(f"  [{bug.gravite}] {bug.app} — {bug.titre}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
