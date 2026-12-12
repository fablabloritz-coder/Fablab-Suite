#!/usr/bin/env python3
"""Tournee du jour des eleves qui n'ont pas rendu un pret.

La logique (lecture PretGo, rapprochement Pronote, structuration) vit dans
``PretGo/tournee_lib.py``. Ce fichier ne garde que la connexion Pronote, les
options de ligne de commande et l'affichage texte. La base PretGo est lue en
SQLite ``ro`` et Pronote n'est jamais modifie.

Exemples :
    python tools/pronote/tournee.py
    python tools/pronote/tournee.py --json
    python tools/pronote/tournee.py --file tools/pronote/exemple_retards.csv
    python tools/pronote/tournee.py --db PretGo/data/gestion_prets.db --limit 15
    python tools/pronote/tournee.py --tri salle
    python tools/pronote/tournee.py --tri etablissement --layout etablissement.json
    python tools/pronote/tournee.py --backup "C:\\...\\sauvegarde.pretgo"

Documentation : tools/pronote/README.md
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any, Optional

try:
    from . import probe, whereis
except ImportError:  # execution directe : python tools/pronote/tournee.py
    import probe  # type: ignore[no-redef]
    import whereis  # type: ignore[no-redef]

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from PretGo import tournee_lib  # noqa: E402

EXIT_OK = 0
EXIT_UNEXPECTED = 1
EXIT_CONFIG = 2
EXIT_AUTH = 3
EXIT_LOOKUP = 4
EXIT_NETWORK = 5

DEFAULT_LIMIT = tournee_lib.DEFAULT_LIMIT


def _date_label(day: dt.date) -> str:
    return f"{whereis.FRENCH_WEEKDAYS[day.weekday()]} {day:%d/%m/%Y}"


def _heure(value: str) -> dt.time:
    try:
        return dt.time.fromisoformat(value).replace(second=0, microsecond=0)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            "heure attendue au format HH:MM"
        ) from exc


def _student_label(student: Any) -> str:
    return f"{student.name} ({student.classe or 'classe inconnue'})"


def _materiel_label(student: Any) -> str:
    return " + ".join(student.materiel) if student.materiel else "(non précisé)"


def _time_label(lesson: Any) -> str:
    end = lesson.end.strftime("%H:%M") if lesson.end else "fin inconnue"
    return f"{lesson.start:%H:%M}-{end}"


def _entry_text(entry: Any, *, with_slot: bool = False) -> str:
    """Ligne detaillee, utilisee seulement avec --verbose."""
    student = entry.student
    if entry.status == "personnel":
        category = tournee_lib._person_category_text(
            entry.matched_label, entry.matched_function
        )
        line = f"  - {student.name} ({category})"
    else:
        line = f"  - {_student_label(student)}"
    if with_slot and entry.lesson is not None:
        line += f" | {_time_label(entry.lesson)}"
    if entry.lesson is not None:
        line += (
            f" | {entry.lesson.subject or 'matière inconnue'}"
            f" | {entry.lesson.teacher or 'professeur inconnu'}"
        )
    if entry.matched_name:
        line += f" | Pronote : {entry.matched_name}"
    line += f" | Matériel : {_materiel_label(student)}"
    return line


def _compact_entry_text(
    entry: Any, *, room: str = "", show_message: bool = False
) -> str:
    """Une seule ligne lisible dans un couloir : heure, salle, nom, materiel."""
    parts: list[str] = []
    if entry.lesson is not None:
        parts.append(_time_label(entry.lesson))
    if room:
        parts.append(f"Salle : {room}")
    if entry.status == "personnel":
        parts.append(f"{entry.student.name} ({entry.matched_label or 'Personnel'})")
    else:
        parts.append(_student_label(entry.student))
    parts.append(f"Matériel : {_materiel_label(entry.student)}")
    if show_message and entry.message:
        parts.append(entry.message)
    return " | ".join(parts)


def format_report(report: Any, *, verbose: bool = False) -> str:
    """Rend un ``tournee_lib.Report`` en texte court ou detaille."""
    count_label = (
        "enregistrement" if report.selected_students == 1 else "enregistrements"
    )
    tournee_count = sum(len(stop.entries) for stop in report.stops)
    header = (
        f"Tournée du {_date_label(report.day)}"
        f" — {report.selected_students} {count_label} en retard"
    )
    lines = [header, f"Instant : {report.at:%H:%M}", "=" * len(header), ""]
    if report.selected_students < report.total_students:
        lines.append(
            f"Sélection : {report.selected_students} élèves sur "
            f"{report.total_students} retards, les plus anciens d'abord."
        )
        lines.append("")

    if report.stops:
        lines.append(f"Tournée ({tournee_count}) :")
    else:
        lines.append("Aucun élève placé dans un cours aujourd'hui.")
        lines.append("")

    if verbose:
        for stop in report.stops:
            end = stop.end.strftime("%H:%M") if stop.end else "fin inconnue"
            lines.append(f"{stop.start:%H:%M}-{end}  Salle : {stop.room}")
            for entry in stop.entries:
                lines.append(_entry_text(entry))
            lines.append("")
    else:
        for stop in report.stops:
            for entry in stop.entries:
                lines.append(_compact_entry_text(entry, room=stop.room))
        if report.stops:
            lines.append("")

    if report.off_pause:
        lines.append(f"Hors tournée — pause ({len(report.off_pause)}) :")
        for entry in report.off_pause:
            if verbose:
                lines.append(_entry_text(entry, with_slot=True))
            else:
                lines.append(_compact_entry_text(entry))
        lines.append("")

    if report.off_eps:
        lines.append(f"Hors tournée — EPS ({len(report.off_eps)}) :")
        for entry in report.off_eps:
            if verbose:
                lines.append(_entry_text(entry, with_slot=True))
            else:
                lines.append(_compact_entry_text(entry))
        lines.append("")

    if report.personnel:
        lines.append(f"Personnel ({len(report.personnel)}) :")
        for entry in report.personnel:
            if verbose:
                lines.append(_entry_text(entry))
            else:
                lines.append(_compact_entry_text(entry))
        lines.append("")

    if report.no_course:
        lines.append(f"Sans cours aujourd'hui ({len(report.no_course)}) :")
        for entry in report.no_course:
            if verbose:
                line = _entry_text(entry)
                if entry.message:
                    line += f" ({entry.message})"
                lines.append(line)
            else:
                lines.append(_compact_entry_text(entry))
        lines.append("")

    if report.unresolved:
        lines.append(f"À vérifier ({len(report.unresolved)}) :")
        for entry in report.unresolved:
            if verbose:
                line = _entry_text(entry)
                line += f" | {entry.message}"
                lines.append(line)
                for candidate in entry.candidates:
                    lines.append(f"      candidat : {candidate}")
                for suggestion in entry.suggestions:
                    lines.append(f"      suggestion : {suggestion}")
            else:
                lines.append(_compact_entry_text(entry, show_message=True))
        lines.append("")

    lines.append(f"Requêtes Pronote : {report.pronote_requests}")
    return "\n".join(lines).rstrip() + "\n"


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Produit la tournée du jour des élèves en retard de PretGo, avec "
            "leur cours et leur salle depuis Pronote (lecture seule)."
        )
    )
    source = parser.add_mutually_exclusive_group()
    source.add_argument(
        "--file",
        dest="csv_file",
        default=None,
        metavar="FICHIER",
        help=(
            "Repli CSV : colonnes nom, prénom, classe, matériel, date de prêt. "
            "Aucune base PretGo n'est lue."
        ),
    )
    source.add_argument(
        "--backup",
        "--pretgo",
        dest="backup_file",
        default=None,
        metavar="SAUVEGARDE",
        help=(
            "Sauvegarde .pretgo téléchargée depuis PretGo. Seul "
            "gestion_prets.db est extrait, dans un dossier temporaire "
            "supprimé ensuite."
        ),
    )
    source.add_argument(
        "--db",
        default=None,
        metavar="CHEMIN",
        help=(
            "Base SQLite PretGo (defaut : PRETGO_DB_PATH, PRETGO_DATA_PATH ou "
            "PretGo/data/gestion_prets.db)."
        ),
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=DEFAULT_LIMIT,
        metavar="N",
        help=(
            "Nombre maximal d'élèves traités (défaut : tous, plafond de "
            f"sécurité {DEFAULT_LIMIT} ; 0 = tous, sans plafond)."
        ),
    )
    parser.add_argument(
        "--tri",
        choices=tournee_lib.SORT_MODES,
        default=tournee_lib.DEFAULT_SORT_MODE,
        help=(
            "Ordre de visite : heure_salle (créneau puis salle, défaut), "
            "salle (salle puis créneau), urgence (retard le plus long dans "
            "chaque arrêt) ou etablissement (fichier de disposition)."
        ),
    )
    parser.add_argument(
        "--layout",
        dest="layout_file",
        default=None,
        metavar="FICHIER",
        help=(
            "Fichier JSON de repli de la disposition (défaut : "
            f"{tournee_lib.LAYOUT_ENV_VAR} ou "
            f"PretGo/data/{tournee_lib.LAYOUT_FILENAME}). "
            "Utilisé avec --tri etablissement : la base PretGo reste lue "
            "en priorité, puis ce fichier."
        ),
    )
    parser.add_argument(
        "--date",
        default=None,
        metavar="AAAA-MM-JJ",
        help="Date de la tournée (défaut : aujourd'hui).",
    )
    parser.add_argument(
        "--at",
        default=None,
        metavar="HH:MM",
        help="Heure de référence (défaut : maintenant).",
    )
    parser.add_argument(
        "--duree",
        type=int,
        choices=tournee_lib.TOURNEE_MINUTES_CHOICES,
        default=tournee_lib.DEFAULT_TOURNEE_MINUTES,
        metavar="MINUTES",
        help=(
            "Durée de la tournée : 30, 45 ou 60 minutes (défaut 45). "
            "Elle signale les changements de salle et les cours qui se "
            "terminent pendant le parcours, sans créer d'arrêt."
        ),
    )
    parser.add_argument(
        "--debut",
        type=_heure,
        default=None,
        metavar="HH:MM",
        help="Début d'une plage explicite (planning, avec --fin).",
    )
    parser.add_argument(
        "--fin",
        type=_heure,
        default=None,
        metavar="HH:MM",
        help="Fin d'une plage explicite (planning, avec --debut).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Sortie JSON pour FabBoard.",
    )
    parser.add_argument(
        "--env-file",
        default=str(probe.DEFAULT_ENV_FILE),
        help="Fichier .env Pronote (défaut : tools/pronote/.env).",
    )
    parser.add_argument("--url", default=None, help="URL Pronote directe.")
    parser.add_argument(
        "--mode",
        choices=("auto", "password", "qrcode", "token"),
        default="auto",
        help="Mode de connexion Pronote.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help=(
            "Sortie texte détaillée (matière, professeur, fonction complète, "
            "nom Pronote) et erreurs de classes/EDT."
        ),
    )
    args = parser.parse_args(argv)
    if args.limit < 0:
        parser.error("--limit doit etre positif ou nul.")
    if bool(args.debut) != bool(args.fin):
        parser.error("--debut et --fin vont ensemble.")
    if args.debut is not None and args.debut >= args.fin:
        parser.error("--debut doit etre avant --fin.")
    return args


def _reference_datetime(args: argparse.Namespace) -> dt.datetime:
    if args.date:
        try:
            day = dt.date.fromisoformat(args.date)
        except ValueError as exc:
            raise probe.ConfigError("--date doit etre au format AAAA-MM-JJ.") from exc
    else:
        day = dt.date.today()
    if args.at:
        try:
            hour, minute = (int(part) for part in args.at.split(":", 1))
            at = dt.time(hour, minute)
        except (TypeError, ValueError) as exc:
            raise probe.ConfigError("--at doit etre au format HH:MM.") from exc
    elif day == dt.date.today():
        at = dt.datetime.now().time().replace(second=0, microsecond=0)
    else:
        at = dt.time(12, 0)
    return dt.datetime.combine(day, at)


def _pronote_config(args: argparse.Namespace, reference: dt.datetime) -> probe.Config:
    config_args = argparse.Namespace(
        env_file=args.env_file,
        url=args.url,
        mode=args.mode,
        at=reference.strftime("%H:%M"),
        date=reference.date().isoformat(),
    )
    return whereis.build_config(config_args)


def _source_from_args(args: argparse.Namespace) -> tuple[Path, str]:
    if args.csv_file:
        return Path(args.csv_file).expanduser(), "csv"
    if args.backup_file:
        return Path(args.backup_file).expanduser(), "backup"
    if args.db:
        return Path(args.db).expanduser(), "db"
    return tournee_lib.default_db_path(), "db"


def _gateway(ctx: Any, *, verbose: bool) -> tournee_lib.PronoteGateway:
    """Branche la bibliotheque sur whereis, sans la faire dependre de lui."""
    return tournee_lib.PronoteGateway(
        classes=list(ctx.classes),
        class_kinds=dict(ctx.class_kinds),
        roster=lambda class_obj, kind: whereis.fetch_roster(
            ctx.client,
            class_obj,
            ctx.period,
            kind=kind,
            verbose=verbose,
        ),
        timetable=lambda hit, day: whereis.fetch_timetable(
            ctx.client,
            hit,
            day,
            window_days=1,
            verbose=verbose,
        ),
        summarize=whereis.summarize_lessons,
        personnel=lambda: tournee_lib.load_personnel(ctx.client),
    )


def main(argv: Optional[list[str]] = None) -> int:
    _configure_console()
    args = parse_args(argv)
    try:
        reference = _reference_datetime(args)
        source, source_kind = _source_from_args(args)
        students, source_label = tournee_lib.load_students(
            source, source_kind=source_kind, reference=reference
        )
        total = len(students)
        if not students:
            # Meme sortie vide que la version d'origine, pour ne rien casser
            # aux appelants qui consomment deja le JSON.
            if args.as_json:
                print(
                    json.dumps(
                        {
                            "date": reference.date().isoformat(),
                            "at": reference.strftime("%H:%M"),
                            "count": 0,
                            "total": 0,
                            "truncated": False,
                            "stops": [],
                            "no_course": [],
                            "unresolved": [],
                            "pronote_requests": 0,
                        },
                        ensure_ascii=False,
                        indent=2,
                    )
                )
            else:
                print(
                    f"Tournée du {_date_label(reference.date())} — "
                    "0 élèves à retrouver"
                )
                print(f"Instant : {reference:%H:%M}")
            info(f"Source : {source_label} ; aucun prêt en retard.")
            return EXIT_OK

        selected, total = tournee_lib.select_students(students, args.limit)
        tri = args.tri
        layout = None
        layout_db = (
            source if source_kind == "db" else tournee_lib.default_db_path()
        )
        if tri == tournee_lib.SORT_ETABLISSEMENT:
            layout, warning = tournee_lib.read_layout(
                args.layout_file, db_path=layout_db
            )
            if layout is None:
                tri = tournee_lib.DEFAULT_SORT_MODE
                info(
                    warning
                    or (
                        "Aucune disposition enregistrée "
                        f"({tournee_lib.layout_path(args.layout_file)}) : "
                        "tri par défaut (créneau puis salle)."
                    )
                )
            else:
                info(
                    "Disposition : "
                    f"{layout.etablissement or 'nom non renseigné'} "
                    f"({len(layout.zones)} zone(s), "
                    f"{len(layout.rules)} motif(s), "
                    f"source : {layout.origin})."
                )
        elif args.layout_file:
            info("--layout ignoré sans --tri etablissement.")
        if tri != tournee_lib.DEFAULT_SORT_MODE:
            info(f"Tri : {tournee_lib.SORT_LABELS[tri]}.")
        cfg = _pronote_config(args, reference)
        pronotepy, client = whereis.connect(cfg)
        ctx = whereis.build_context(client, pronotepy, cfg)
        info(
            f"Connecté : {len(ctx.classes)} classe(s) accessible(s), "
            f"période {getattr(ctx.period, 'name', 'inconnue')}."
        )
        report = tournee_lib.build_report(
            selected,
            _gateway(ctx, verbose=args.verbose),
            cfg.day,
            cfg.at_time or reference.time().replace(second=0, microsecond=0),
            total_students=total,
            sort_mode=tri,
            layout=layout,
            day_start=args.debut,
            day_end=args.fin,
            tournee_minutes=args.duree,
        )
        if args.as_json:
            print(
                json.dumps(
                    tournee_lib.report_to_dict(report),
                    ensure_ascii=False,
                    indent=2,
                )
            )
        else:
            print(format_report(report, verbose=args.verbose))
        return EXIT_OK
    except probe.ConfigError as exc:
        print(f"[ECHEC] Configuration incomplète : {exc}", file=sys.stderr)
        return EXIT_CONFIG
    except whereis.LoginFailed as exc:
        print(f"[ECHEC] {exc}", file=sys.stderr)
        return exc.code
    except tournee_lib.DataError as exc:
        print(f"[ECHEC] {exc}", file=sys.stderr)
        return EXIT_CONFIG
    except whereis.LookupError as exc:
        print(f"[ECHEC] {exc}", file=sys.stderr)
        return EXIT_LOOKUP
    except Exception as exc:  # noqa: BLE001
        if args.verbose:
            import traceback

            traceback.print_exc()
        print(f"[ECHEC] Erreur inattendue : {type(exc).__name__}", file=sys.stderr)
        return EXIT_UNEXPECTED


def info(message: str) -> None:
    print(message, file=sys.stderr)


def _configure_console() -> None:
    """Affiche les accents francais correctement dans Git Bash/Windows."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass


if __name__ == "__main__":
    raise SystemExit(main())
