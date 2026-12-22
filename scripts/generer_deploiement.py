#!/usr/bin/env python3
"""Genere les scripts shell et les fichiers Compose depuis leurs modeles.

La source des valeurs est ``fabsuite_deploiement.py`` (qui derive de
``fabsuite_modes.py``). Les modeles de ``scripts/modeles/`` contiennent la
structure et des jetons ``@@NOM@@`` ; les fichiers generes sont versionnes et
restent autonomes sur le serveur, sans Python du depot.

Modes :
    python3 scripts/generer_deploiement.py            # apercu, aucune ecriture
    python3 scripts/generer_deploiement.py --check    # apercu ; code 1 si ecart
    python3 scripts/generer_deploiement.py --apply    # regenere les fichiers

Codes de sortie : 0 si tout est aligne ou applique (ou en apercu simple),
1 en cas d'ecart avec --check ou d'erreur.
"""

from __future__ import annotations

import argparse
import difflib
import re
import stat
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import fabsuite_deploiement as deploiement  # noqa: E402

MODELES_DIR = Path("scripts/modeles")

# Fichiers versionnes regeneres : (chemin dans le depot, modele sous scripts/modeles).
CIBLES = deploiement.cibles_generation()

_JETON_RE = re.compile(r"@@([A-Z][A-Z0-9_]*)@@")


class GenerationError(RuntimeError):
    """Erreur bloquante de lecture, de jeton ou d'ecriture."""


@dataclass(frozen=True)
class CiblePlan:
    chemin: str
    modele: str
    attendu: str
    actuel: str
    existe: bool
    crlf: bool

    @property
    def aligne(self) -> bool:
        return self.existe and self.actuel == self.attendu


@dataclass(frozen=True)
class PlanGeneration:
    root: Path
    cibles: tuple[CiblePlan, ...]

    @property
    def ecarts(self) -> tuple[CiblePlan, ...]:
        return tuple(cible for cible in self.cibles if not cible.aligne)


def _normaliser_newlines(texte: str) -> str:
    return texte.replace("\r\n", "\n").replace("\r", "\n")


def _lire_texte(path: Path) -> str:
    try:
        return _normaliser_newlines(path.read_bytes().decode("utf-8"))
    except (OSError, UnicodeDecodeError) as exc:
        raise GenerationError(f"Lecture impossible de {path} : {exc}") from exc


def rendre_modele(texte: str, jetons: dict[str, str]) -> str:
    """Remplace les jetons ``@@NOM@@`` par leur valeur ; refuse un inconnu."""

    def remplacer(match: re.Match[str]) -> str:
        nom = match.group(1)
        if nom not in jetons:
            raise GenerationError(f"Jeton inconnu dans un modele : @@{nom}@@")
        return jetons[nom]

    return _JETON_RE.sub(remplacer, _normaliser_newlines(texte))


def plan_generation(
    root: Path | str = ROOT,
    cibles: tuple[tuple[str, str], ...] = CIBLES,
) -> PlanGeneration:
    """Construit le plan fichier par fichier, sans rien modifier."""
    root_path = Path(root).resolve()
    jetons = deploiement.jetons()
    plans: list[CiblePlan] = []
    for chemin, modele in cibles:
        modele_path = root_path / MODELES_DIR / modele
        cible_path = root_path / chemin
        attendu = rendre_modele(_lire_texte(modele_path), jetons)
        existe = cible_path.is_file()
        if existe:
            try:
                brut = cible_path.read_bytes()
            except OSError as exc:
                raise GenerationError(
                    f"Lecture impossible de {cible_path} : {exc}"
                ) from exc
            try:
                actuel = _normaliser_newlines(brut.decode("utf-8"))
            except UnicodeDecodeError as exc:
                raise GenerationError(
                    f"Fichier cible non UTF-8 : {cible_path} : {exc}"
                ) from exc
            crlf = b"\r\n" in brut
        else:
            actuel = ""
            crlf = False
        plans.append(
            CiblePlan(
                chemin=chemin,
                modele=modele,
                attendu=attendu,
                actuel=actuel,
                existe=existe,
                crlf=crlf,
            )
        )
    return PlanGeneration(root=root_path, cibles=tuple(plans))


def _ecrire_cible(cible: CiblePlan, root: Path) -> None:
    path = root / cible.chemin
    # Les scripts shell restent en LF ; les fichiers Compose gardent le style
    # de fin de ligne deja present dans le dossier de travail.
    style_crlf = cible.crlf and path.suffix != ".sh"
    texte = cible.attendu.replace("\n", "\r\n") if style_crlf else cible.attendu
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        mode_script = None
        if path.suffix == ".sh":
            mode_script = (
                stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o755
            )
        path.write_bytes(texte.encode("utf-8"))
        if mode_script is not None:
            path.chmod(mode_script)
    except OSError as exc:
        raise GenerationError(f"Ecriture impossible de {path} : {exc}") from exc


def appliquer_plan(plan: PlanGeneration) -> None:
    """Regenere uniquement les fichiers en ecart."""
    for cible in plan.ecarts:
        _ecrire_cible(cible, plan.root)


def _diff(cible: CiblePlan) -> str:
    avant = cible.actuel.splitlines() if cible.existe else []
    apres = cible.attendu.splitlines()
    lignes = difflib.unified_diff(
        avant,
        apres,
        fromfile=f"{cible.chemin} (versionne)",
        tofile=f"{cible.chemin} (genere)",
        lineterm="",
    )
    return "\n".join(lignes)


def format_plan(
    plan: PlanGeneration, apply: bool = False, avec_diff: bool = True
) -> str:
    """Texte lisible du plan, fichier par fichier."""
    lignes = [
        f"Source des valeurs : fabsuite_deploiement.py "
        f"({len(deploiement.jetons())} jetons)",
        f"Modeles : {MODELES_DIR.as_posix()}",
    ]
    for cible in plan.cibles:
        if cible.aligne:
            lignes.append(f"[OK] {cible.chemin}")
            continue
        if not cible.existe:
            etat = "sera cree" if apply else "a creer"
        elif apply:
            etat = "regenere"
        else:
            etat = "a regenerer"
        lignes.append(f"[{'ECRIT' if apply else 'ECART'}] {cible.chemin} : {etat}")
        if avec_diff and not apply:
            diff = _diff(cible)
            if diff:
                lignes.append(diff)
    if plan.ecarts:
        lignes.append(
            f"{len(plan.ecarts)} fichier(s) en ecart sur {len(plan.cibles)}."
        )
    else:
        lignes.append(f"Tous les fichiers sont alignes ({len(plan.cibles)}).")
    return "\n".join(lignes)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Genere les scripts shell et fichiers Compose depuis "
            "fabsuite_deploiement.py et scripts/modeles/."
        )
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--check",
        "--dry-run",
        dest="check",
        action="store_true",
        help="affiche le plan et echoue (code 1) si un fichier diverge",
    )
    mode.add_argument(
        "--apply",
        action="store_true",
        help="regenere les fichiers en ecart",
    )
    parser.add_argument(
        "--root",
        default=str(ROOT),
        help=(
            "racine des modeles et fichiers verifies (defaut : parent du dossier "
            "scripts) ; la source des valeurs reste celle du depot du script"
        ),
    )
    args = parser.parse_args(argv)
    try:
        plan = plan_generation(args.root)
    except GenerationError as exc:
        print(f"[ERREUR] {exc}", file=sys.stderr)
        return 1
    if args.apply:
        try:
            appliquer_plan(plan)
        except GenerationError as exc:
            print(f"[ERREUR] {exc}", file=sys.stderr)
            return 1
    print(format_plan(plan, apply=bool(args.apply)))
    if args.check and plan.ecarts:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
