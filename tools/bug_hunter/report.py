"""Rapport Markdown du chasseur de bugs."""

from __future__ import annotations

import os
from pathlib import Path

from core import ORDRE_GRAVITE, ROOT, Hunter

ORDRE_APPS = {
    "pretgo": 0,
    "fabtrack": 1,
    "fabinventory": 2,
    "fabhome": 3,
    "fabboard": 4,
}

TITRES = {
    "bloquant": "Bloquants",
    "genant": "Gênants",
    "cosmetique": "Cosmétiques",
}

LIMITES_PAR_DEFAUT = [
    "Navigateur : Chromium seulement. Firefox, Safari et un vrai écran "
    "tactile ne sont pas testés.",
    "Aucun email, rappel ou webhook n'est envoyé : le SMTP n'est pas "
    "configuré et les envois sortants ne sont pas déclenchés.",
    "Pronote n'est pas joignable : l'import est testé avec un CSV local, "
    "pas avec la vraie connexion de l'établissement.",
    "Les données sont inventées : une base neuve par application, effacée "
    "à la fin du passage. Aucune base réelle n'est lue.",
]


def _lien(capture: str, dossier: Path) -> str:
    if not capture:
        return "aucune"
    chemin = (ROOT / capture).resolve()
    try:
        relatif = chemin.relative_to(dossier.resolve())
    except ValueError:
        relatif = Path(os.path.relpath(chemin, dossier.resolve()))
    return f"[{chemin.name}]({relatif.as_posix()})"


def ecrire_rapport(h: Hunter, chemin: Path) -> Path:
    chemin = Path(chemin)
    dossier = chemin.parent
    bugs = sorted(
        h.findings,
        key=lambda b: (ORDRE_GRAVITE[b.gravite], ORDRE_APPS.get(b.app, 9),
                       b.titre),
    )
    compte = {gravite: 0 for gravite in ORDRE_GRAVITE}
    for bug in bugs:
        compte[bug.gravite] += 1

    lignes = [
        "# Chasseur de bugs — rapport",
        "",
        f"Passage réel du {h.passage.debut} au {h.passage.fin}.",
        "",
        f"- **Applications** : {', '.join(h.passage.apps)}",
        f"- **Modes** : {', '.join(h.passage.modes)}",
        f"- **Largeurs** : {', '.join(str(v) for v in h.passage.viewports)} px",
        f"- **Graine du singe** : {h.passage.graine}",
        f"- **Plafond** : {h.max_bugs} bugs",
        f"- **Scénarios joués** : {len(h.passage.scenarios)}",
        "",
        "## Synthèse",
        "",
        "| Gravité | Nombre |",
        "|---|---|",
        f"| Bloquant | {compte['bloquant']} |",
        f"| Gênant | {compte['genant']} |",
        f"| Cosmétique | {compte['cosmetique']} |",
        f"| **Total** | **{len(bugs)}** |",
        "",
    ]

    if not bugs:
        lignes += ["Aucun bug trouvé sur ce passage.", ""]

    if h.passage.pannes:
        lignes += ["## Pannes injectées (mode chaos)", ""]
        lignes += [f"- {panne}" for panne in h.passage.pannes]
        lignes += [
            "",
            "Une panne est « propre » quand l'écran explique l'incident, "
            "que la base de test garde ses lignes et que la page repart "
            "sans redémarrer l'application.",
            "",
        ]

    comparaison = h.passage.comparaison or {}
    if comparaison:
        lignes += [
            "## Comparaison avec le passage précédent",
            "",
            f"Référence : {comparaison.get('reference', '?')}.",
            "",
        ]
        for cle, titre in (
            ("corriges", "Corrigés (ou plus reproduits)"),
            ("restent", "Toujours là"),
            ("nouveaux", "Nouveaux"),
        ):
            entrees = comparaison.get(cle) or []
            lignes.append(f"### {titre}")
            lignes.append("")
            if entrees:
                lignes += [f"- {entree}" for entree in entrees]
            else:
                lignes.append("- aucun")
            lignes.append("")
        lignes += [
            "Un bug absent du passage n'est pas forcément corrigé : il peut "
            "simplement ne plus se reproduire.",
            "",
        ]

    numero = 0
    for gravite in ("bloquant", "genant", "cosmetique"):
        selection = [b for b in bugs if b.gravite == gravite]
        if not selection:
            continue
        lignes += [f"## {TITRES[gravite]}", ""]
        for bug in selection:
            numero += 1
            lignes += [
                f"### B{numero} — {bug.titre}",
                "",
                f"- **Application** : {bug.app}",
                f"- **Écran** : {bug.ecran}",
                "- **Étapes** :",
            ]
            # Le premier élément est le nom de l'écran, pas un geste.
            gestes = bug.etapes[1:] or bug.etapes
            for index, geste in enumerate(gestes, start=1):
                lignes.append(f"  {index}. {geste}")
            lignes += [
                f"- **Attendu** : {bug.attendu}",
                f"- **Obtenu** : {bug.obtenu}",
                f"- **Capture** : {_lien(bug.capture, dossier)}",
            ]
            if bug.fichier:
                lignes.append(f"- **Fichier probable** : `{bug.fichier}`")
            if bug.correctif:
                lignes.append(
                    f"- **Correctif noté (non appliqué)** : {bug.correctif}")
            if bug.commande:
                lignes.append(f"- **Commande** : `{bug.commande}`")
            lignes.append("")

    lignes += ["## Ce qui n'a pas pu être testé", ""]
    for limite in LIMITES_PAR_DEFAUT + h.passage.limites:
        lignes.append(f"- {limite}")
    lignes += [
        "",
        "## Comment relancer",
        "",
        "```bash",
        h.passage.commande or "python3 tools/bug_hunter/hunter.py",
        "```",
        "",
        "Voir `tools/bug_hunter/README.md` pour les options et les "
        "prérequis.",
        "",
    ]

    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text("\n".join(lignes), encoding="utf-8")
    return chemin
