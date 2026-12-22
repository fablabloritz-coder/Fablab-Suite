#!/usr/bin/env python3
"""Synchronise les copies vendored de ``fabsuite_core``.

Référence par défaut : ``FabHome/fabsuite_core/``, la source de vérité
documentée dans ``docs/APPLICATIONS.md``. Les cinq copies sont identiques ;
une application en retard est réalignée sur la référence.

Modes :
    python3 scripts/sync_fabsuite_core.py           # aperçu, aucune écriture
    python3 scripts/sync_fabsuite_core.py --check   # aperçu explicite
    python3 scripts/sync_fabsuite_core.py --apply   # applique les copies sûres

La référence gagne à version égale : une application en retard ou incomplète
est réalignée sur elle. Une divergence inverse (application de VERSION
strictement plus récente ou fichier en plus dans l'application) est toujours
signalée fichier par fichier et jamais écrasée. Codes de sortie : 0 si tout
est aligné ou appliqué sans divergence inverse, 1 en cas d'erreur, 2 si une
divergence inverse reste présente.
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CORE_DIRNAME = "fabsuite_core"
REFERENCE_APP = "FabHome"
TARGET_APPS = ("Fabtrack", "PretGo", "FabBoard", "FabInventory/FabInventory")

_VERSION_RE = re.compile(r"^\s*[vV]?(\d+(?:\.\d+)*)\s*$")


class SyncError(RuntimeError):
    """Erreur bloquante de lecture ou d'écriture."""


@dataclass(frozen=True)
class FileIssue:
    path: str
    status: str
    detail: str


@dataclass(frozen=True)
class AppPlan:
    app: str
    core: Path
    app_version: str
    issues: tuple[FileIssue, ...]

    @property
    def updates(self) -> tuple[FileIssue, ...]:
        return tuple(
            issue for issue in self.issues if issue.status in ("add", "update")
        )

    @property
    def reverse(self) -> bool:
        return any(issue.status.startswith("reverse_") for issue in self.issues)


@dataclass(frozen=True)
class SyncPlan:
    root: Path
    reference: Path
    reference_label: str
    reference_version: str
    apps: tuple[AppPlan, ...]


def _scan_files(core: Path) -> dict[str, Path]:
    """Fichiers de la copie, hors caches Python, comme le test de contrat."""
    if not core.is_dir():
        return {}
    files: dict[str, Path] = {}
    for path in sorted(core.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(core)
        if "__pycache__" in relative.parts or relative.suffix == ".pyc":
            continue
        files[relative.as_posix()] = path
    return files


def _read_version(files: dict[str, Path]) -> str:
    path = files.get("VERSION")
    if path is None:
        return ""
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError as exc:
        raise SyncError(f"Lecture impossible de {path} : {exc}") from exc


def _same_content(rel: str, reference_file: Path, app_file: Path) -> bool:
    try:
        if rel == "VERSION":
            reference_text = reference_file.read_text(
                encoding="utf-8", errors="replace"
            ).strip()
            app_text = app_file.read_text(
                encoding="utf-8", errors="replace"
            ).strip()
            return reference_text == app_text
        return reference_file.read_bytes() == app_file.read_bytes()
    except OSError as exc:
        raise SyncError(f"Lecture impossible de {rel} : {exc}") from exc


def _parse_version(value: str) -> tuple[int, ...] | None:
    match = _VERSION_RE.match(value or "")
    if match is None:
        return None
    return tuple(int(part) for part in match.group(1).split("."))


def _direction(reference_version: str, app_version: str) -> int:
    """-1 : app en retard, 0 : même version (référence prioritaire), 1 : plus récente."""
    if not app_version.strip():
        return -1
    reference_tuple = _parse_version(reference_version)
    app_tuple = _parse_version(app_version)
    if reference_tuple is None or app_tuple is None:
        return 0
    size = max(len(reference_tuple), len(app_tuple))
    reference_tuple += (0,) * (size - len(reference_tuple))
    app_tuple += (0,) * (size - len(app_tuple))
    if app_tuple < reference_tuple:
        return -1
    if app_tuple > reference_tuple:
        return 1
    return 0


def _app_plan(
    root: Path,
    app: str,
    reference_files: dict[str, Path],
    reference_version: str,
) -> AppPlan:
    app_root = root / app
    core = app_root / CORE_DIRNAME
    if not app_root.is_dir():
        raise SyncError(f"Application introuvable : {app_root}")
    app_files = _scan_files(core)
    app_version = _read_version(app_files)
    direction = _direction(reference_version, app_version)
    issues: list[FileIssue] = []

    for rel in sorted(reference_files):
        reference_file = reference_files[rel]
        app_file = app_files.get(rel)
        if app_file is None:
            if direction > 0:
                issues.append(
                    FileIssue(
                        rel,
                        "reverse_missing",
                        "absent de l'app plus récente, non ajouté",
                    )
                )
            else:
                issues.append(FileIssue(rel, "add", "absent dans l'app"))
            continue
        if _same_content(rel, reference_file, app_file):
            continue
        if direction > 0:
            issues.append(
                FileIssue(
                    rel,
                    "reverse_newer",
                    "l'app est plus récente, fichier conservé",
                )
            )
        else:
            if direction < 0:
                detail = (
                    f"app en retard (VERSION {app_version or 'absente'} < "
                    f"{reference_version or 'absente'})"
                )
            else:
                detail = (
                    "écart réaligné sur la référence "
                    f"(VERSION {app_version or 'absente'})"
                )
            issues.append(FileIssue(rel, "update", detail))

    for rel in sorted(app_files.keys() - reference_files.keys()):
        issues.append(
            FileIssue(
                rel,
                "reverse_extra",
                "fichier en plus dans l'app, conservé (non supprimé)",
            )
        )

    return AppPlan(
        app=app,
        core=core,
        app_version=app_version,
        issues=tuple(issues),
    )


def plan_sync(
    root: Path | str = ROOT,
    reference: Path | str | None = None,
    apps: tuple[str, ...] = TARGET_APPS,
) -> SyncPlan:
    """Construit le plan fichier par fichier, sans rien modifier."""
    root_path = Path(root).resolve()
    if reference is None:
        reference_path = root_path / REFERENCE_APP / CORE_DIRNAME
    else:
        reference_path = Path(reference)
        if not reference_path.is_absolute():
            reference_path = root_path / reference_path
    reference_path = reference_path.resolve()
    if not reference_path.is_dir():
        raise SyncError(f"Référence introuvable : {reference_path}")
    reference_files = _scan_files(reference_path)
    if not reference_files:
        raise SyncError(f"Référence vide : {reference_path}")
    reference_version = _read_version(reference_files)
    try:
        reference_label = reference_path.relative_to(root_path).as_posix()
    except ValueError:
        reference_label = reference_path.as_posix()
    plans = tuple(
        _app_plan(root_path, app, reference_files, reference_version)
        for app in apps
    )
    return SyncPlan(
        root=root_path,
        reference=reference_path,
        reference_label=reference_label,
        reference_version=reference_version,
        apps=plans,
    )


def apply_plan(plan: SyncPlan) -> None:
    """Applique uniquement les ajouts et mises à jour sûrs du plan."""
    for app_plan in plan.apps:
        for issue in app_plan.updates:
            source = plan.reference / issue.path
            destination = app_plan.core / issue.path
            try:
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, destination)
            except OSError as exc:
                raise SyncError(
                    f"Copie impossible de {issue.path} vers {app_plan.core} : {exc}"
                ) from exc


def format_plan(plan: SyncPlan, apply: bool = False) -> str:
    """Texte lisible du plan, fichier par fichier."""
    version = plan.reference_version or "absente"
    lines = [
        f"Référence : {plan.reference_label} (VERSION {version})",
    ]
    for app_plan in plan.apps:
        app_version = app_plan.app_version or "absente"
        has_updates = bool(app_plan.updates)
        if not app_plan.issues:
            lines.append(
                f"[OK] {app_plan.app} : copie à jour (VERSION {app_version})"
            )
            continue
        if has_updates and app_plan.reverse:
            label = "[MIS A JOUR + DIVERGENCE INVERSE]" if apply else (
                "[A METTRE A JOUR + DIVERGENCE INVERSE]"
            )
        elif has_updates:
            label = "[MIS A JOUR]" if apply else "[A METTRE A JOUR]"
        else:
            label = "[DIVERGENCE INVERSE]"
        lines.append(f"{label} {app_plan.app} (VERSION {app_version})")
        for issue in app_plan.issues:
            if issue.status == "add":
                action = "copié" if apply else "à copier"
                lines.append(f"  + {issue.path} : {action} ({issue.detail})")
            elif issue.status == "update":
                action = "mis à jour" if apply else "à mettre à jour"
                lines.append(f"  ~ {issue.path} : {action} ({issue.detail})")
            elif issue.status == "reverse_extra":
                lines.append(f"  ! {issue.path} : {issue.detail}")
            else:
                lines.append(
                    f"  ! {issue.path} : divergence inverse ({issue.detail})"
                )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Synchronise les copies vendored de fabsuite_core depuis la référence."
        )
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--check",
        "--dry-run",
        dest="check",
        action="store_true",
        help="affiche le plan sans rien modifier (défaut)",
    )
    mode.add_argument(
        "--apply",
        action="store_true",
        help="applique les ajouts et mises à jour sûrs",
    )
    parser.add_argument(
        "--root",
        default=str(ROOT),
        help="racine du dépôt (défaut : parent du dossier scripts)",
    )
    parser.add_argument(
        "--reference",
        default=None,
        help="copie de référence (défaut : FabHome/fabsuite_core)",
    )
    args = parser.parse_args(argv)
    apply = bool(args.apply)

    try:
        plan = plan_sync(args.root, args.reference)
    except SyncError as exc:
        print(f"[ERREUR] {exc}", file=sys.stderr)
        return 1
    if apply:
        try:
            apply_plan(plan)
        except SyncError as exc:
            print(f"[ERREUR] {exc}", file=sys.stderr)
            return 1
    print(format_plan(plan, apply=apply))
    if any(app_plan.reverse for app_plan in plan.apps):
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
