#!/usr/bin/env python3
"""Retrouve un eleve et son cours depuis un compte Pronote vie scolaire.

L'outil est en lecture seule. Il reutilise la connexion de probe.py
(.env, PIN/appareil, correctif estResponsable) et ne modifie aucune donnee.

Exemples :
    python tools/pronote/whereis.py --student "DUPONT Marie"
    python tools/pronote/whereis.py --class 501 --student "DUPONT Marie"
    python tools/pronote/whereis.py --file eleves.txt --json
    python tools/pronote/whereis.py --student "DUPONT Marie" --menu

Documentation : tools/pronote/README.md
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import difflib
import json
import sys
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

try:
    from . import probe
except ImportError:  # execution directe : python tools/pronote/whereis.py
    import probe


EXIT_OK = 0
EXIT_UNEXPECTED = 1
EXIT_CONFIG = 2
EXIT_AUTH = 3
EXIT_LOOKUP = 4
EXIT_NETWORK = 5

SCHOOL_LIFE_TIMETABLE_TAB = 171
STUDENT_TIMETABLE_TAB = 16
DIRECTION_TIMETABLE_TAB = 60
ROSTER_TAB = 105
MENUS_TAB = 10
TIMETABLE_TABS_IN_ORDER = (
    DIRECTION_TIMETABLE_TAB,
    STUDENT_TIMETABLE_TAB,
    SCHOOL_LIFE_TIMETABLE_TAB,
)
CONTENT_KINDS = {
    2: "groupe",
    3: "professeur",
    16: "matiere",
    17: "salle",
}
SEARCH_WINDOW_DAYS = 14
SEARCH_WINDOW_WEEKS = 3
DEFAULT_SEATS_PER_HOUR = 2.0
FRENCH_WEEKDAYS = (
    "lundi",
    "mardi",
    "mercredi",
    "jeudi",
    "vendredi",
    "samedi",
    "dimanche",
)
DISH_LABELS = {
    0: "Entree",
    1: "Plat",
    2: "Accompagnement",
    3: "Boisson",
    4: "Dessert",
    5: "Fromage",
}


class LookupError(Exception):
    """Erreur de recherche qui doit etre affichee sans trace Python."""


class LoginFailed(LookupError):
    """Connexion refusee, avec le code de sortie de probe.report_login_error."""

    def __init__(self, message: str, code: int) -> None:
        super().__init__(message)
        self.code = code


def info(message: str = "") -> None:
    """Progression et diagnostics : toujours sur stderr.

    La sortie standard reste reservee au resultat, pour que --json puisse
    etre redirige vers un fichier sans etre pollue.
    """
    print(message, file=sys.stderr)


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Retrouve un eleve, sa classe et son cours en cours ou son prochain "
            "cours, depuis un compte Pronote vie scolaire (lecture seule)."
        ),
    )
    parser.add_argument(
        "--student",
        action="append",
        default=[],
        metavar="NOM Prenom",
        help="Eleve a chercher. Option repetable.",
    )
    parser.add_argument(
        "--class",
        dest="class_name",
        default=None,
        metavar="CLASSE",
        help="Classe pour limiter la recherche (exemple : 501).",
    )
    parser.add_argument(
        "--at",
        default=None,
        metavar="HH:MM",
        help="Heure a laquelle chercher le cours (defaut : maintenant).",
    )
    parser.add_argument(
        "--date",
        default=None,
        metavar="AAAA-MM-JJ",
        help="Date de reference (defaut : aujourd'hui).",
    )
    parser.add_argument(
        "--file",
        dest="student_file",
        default=None,
        metavar="FICHIER",
        help=(
            "Fichier texte d'eleves, un par ligne. Une classe peut etre "
            "indiquee apres un tube : 'NOM Prenom | 501'."
        ),
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Sortie JSON compacte pour une integration (Fabtrack).",
    )
    parser.add_argument(
        "--menu",
        action="store_true",
        help="Ajoute le menu de la cantine du jour, si le compte y a acces.",
    )
    parser.add_argument(
        "--env-file",
        default=str(probe.DEFAULT_ENV_FILE),
        help="Fichier .env a charger (defaut : tools/pronote/.env).",
    )
    parser.add_argument(
        "--url",
        default=None,
        help="URL Pronote directe, prioritaire sur PRONOTE_URL.",
    )
    parser.add_argument(
        "--mode",
        choices=("auto", "password", "qrcode", "token"),
        default="auto",
        help="Mode de connexion (defaut : auto selon les variables presentes).",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Afficher les traces Python et les erreurs de classes.",
    )
    parser.add_argument(
        "--debug",
        "--raw",
        action="store_true",
        dest="debug",
        help=(
            "Afficher la structure des reponses EDT (cles, taille, premier "
            "cours) sans identifiant Pronote. Ecrit sur stderr."
        ),
    )
    return parser.parse_args(argv)


def build_config(args: argparse.Namespace) -> probe.Config:
    env_path = Path(args.env_file).expanduser()
    if env_path.is_file():
        probe.load_env_file(env_path)
        info(f"Fichier de configuration : {env_path}")
    elif str(env_path) != str(probe.DEFAULT_ENV_FILE):
        raise probe.ConfigError(f"Fichier .env introuvable : {env_path}")
    else:
        info(f"Fichier .env absent ({env_path}) ; variables d'environnement seules.")

    # whereis.py ne pilote que l'espace vie scolaire.
    namespace = argparse.Namespace(
        mode=args.mode,
        space="viescolaire",
        url=args.url,
        student=None,
        class_name=None,
        at=args.at,
        date=args.date,
        save_credentials=None,
    )
    return probe.resolve_config(namespace)


@dataclass(frozen=True)
class Query:
    name: str
    class_name: Optional[str] = None


@dataclass(frozen=True)
class StudentRef:
    name: str
    student_id: str
    class_name: str = ""
    class_id: str = ""
    source: str = ""


@dataclass
class Lesson:
    start: dt.datetime
    end: Optional[dt.datetime]
    subject: str
    teacher: str
    room: str
    group: str
    canceled: bool


@dataclass
class TimetableAttempt:
    tab: int
    form: str
    status: str
    count: int = 0
    detail: str = ""


@dataclass
class TimetableResult:
    status: str
    tab: Optional[int]
    lessons: list[Lesson] = field(default_factory=list)
    attempts: list[TimetableAttempt] = field(default_factory=list)
    detail: str = ""


@dataclass
class QueryResult:
    query: str
    student: Optional[str] = None
    class_name: Optional[str] = None
    status: str = "error"
    current: list[Lesson] = field(default_factory=list)
    next: Optional[Lesson] = None
    canceled: list[Lesson] = field(default_factory=list)
    suggestions: list[StudentRef] = field(default_factory=list)
    candidates: list[StudentRef] = field(default_factory=list)
    class_suggestions: list[str] = field(default_factory=list)
    message: str = ""
    network_error: bool = False
    edt_status: str = ""
    edt_tab: Optional[int] = None
    edt_detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "query": self.query,
            "student": self.student,
            "class": self.class_name,
            "status": self.status,
            "current": [lesson_to_dict(item) for item in self.current],
            "next": lesson_to_dict(self.next) if self.next else None,
            "canceled": [lesson_to_dict(item) for item in self.canceled],
        }
        if self.message:
            payload["message"] = self.message
        if self.suggestions:
            payload["suggestions"] = [
                {"student": item.name, "class": item.class_name}
                for item in self.suggestions[:10]
            ]
        if self.candidates:
            payload["candidates"] = [
                {"student": item.name, "class": item.class_name}
                for item in self.candidates[:20]
            ]
        if self.class_suggestions:
            payload["class_suggestions"] = self.class_suggestions[:10]
        if self.edt_status:
            payload["edt"] = {
                "status": self.edt_status,
                "tab": self.edt_tab,
            }
            if self.edt_detail:
                payload["edt"]["detail"] = self.edt_detail
        return payload


@dataclass
class Context:
    client: Any
    pronotepy: Any
    cfg: probe.Config
    classes: list[Any]
    period: Any
    seats_per_hour: float
    roster_cache: dict[str, list[StudentRef]] = field(default_factory=dict)
    class_kinds: dict[str, int] = field(default_factory=dict)
    global_records: Optional[list[StudentRef]] = None
    full_index: bool = False


def load_queries(args: argparse.Namespace) -> list[Query]:
    queries: list[Query] = [
        Query(name=value.strip(), class_name=args.class_name)
        for value in args.student
        if value and value.strip()
    ]

    if args.student_file:
        path = Path(args.student_file).expanduser()
        if not path.is_file():
            raise probe.ConfigError(f"Fichier d'eleves introuvable : {path}")
        try:
            lines = path.read_text(encoding="utf-8-sig").splitlines()
        except OSError as exc:
            raise probe.ConfigError(f"Fichier d'eleves illisible : {exc}") from exc

        for raw_line in lines:
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            name = line
            line_class: Optional[str] = args.class_name
            for separator in ("|", "\t", ";"):
                if separator in line:
                    left, right = line.split(separator, 1)
                    name = left.strip()
                    line_class = right.strip() or args.class_name
                    break
            if name:
                queries.append(Query(name=name, class_name=line_class))

    if not queries and not args.class_name:
        raise probe.ConfigError(
            "Indique --student \"NOM Prenom\", --class 501, ou --file eleves.txt."
        )

    # Supprime les doublons exacts en conservant l'ordre.
    unique: list[Query] = []
    seen: set[tuple[str, str]] = set()
    for query in queries:
        key = (
            probe._normalize_name(query.name),
            probe._normalize_name(query.class_name or ""),
        )
        if key not in seen:
            seen.add(key)
            unique.append(query)
    return unique


def connect(cfg: probe.Config) -> tuple[Any, Any]:
    # import_pronotepy() et certains messages de pronotepy utilisent print() :
    # on les envoie sur stderr pour ne pas casser --json.
    with contextlib.redirect_stdout(sys.stderr):
        pronotepy = probe.import_pronotepy()
    if pronotepy is None:
        raise probe.ConfigError(
            "pronotepy n'est pas installe. Installe tools/pronote/requirements.txt."
        )

    try:
        with contextlib.redirect_stdout(sys.stderr):
            client = probe.login(cfg, pronotepy)
    except Exception as exc:  # noqa: BLE001
        with contextlib.redirect_stdout(sys.stderr):
            code = probe.report_login_error(exc, cfg)
        raise LoginFailed(f"Connexion impossible (code {code}).", code) from exc

    if not getattr(client, "logged_in", False) or not hasattr(client, "info"):
        raise LookupError("Connexion non validee par le serveur Pronote.")
    if not isinstance(client, pronotepy.VieScolaireClient):
        raise LookupError(
            "Ce compte n'est pas un compte vie scolaire. "
            "Utilise un compte vie scolaire dans tools/pronote/.env."
        )
    return pronotepy, client


def class_label(class_obj: Any) -> str:
    try:
        return probe._label(getattr(class_obj, "name", None), "(classe inconnue)")
    except Exception:  # noqa: BLE001
        return "(classe inconnue)"


def class_identifier(class_obj: Any) -> str:
    try:
        return str(getattr(class_obj, "id", "") or "")
    except Exception:  # noqa: BLE001
        return ""


def read_class_kinds(client: Any) -> dict[str, int]:
    """Recupere G=1 (classe) ou G=2 (groupe) depuis la reponse de connexion."""
    kinds: dict[str, int] = {}
    try:
        raw = client.parametres_utilisateur["dataSec"]["data"]["listeClasses"]
        items = elements(raw)
    except Exception:  # noqa: BLE001
        return kinds
    for item in items:
        if not isinstance(item, dict):
            continue
        identifier = str(item.get("N") or "").strip()
        if not identifier:
            continue
        try:
            kind = int(item.get("G") or 1)
        except (TypeError, ValueError):
            kind = 1
        kinds[identifier] = kind
    return kinds


def period_bounds(period: Any) -> tuple[Optional[dt.date], Optional[dt.date]]:
    try:
        start = getattr(period, "start", None)
        end = getattr(period, "end", None)
        return (
            start.date() if isinstance(start, dt.datetime) else start,
            end.date() if isinstance(end, dt.datetime) else end,
        )
    except Exception:  # noqa: BLE001
        return None, None


def pick_period(client: Any, day: dt.date) -> Any:
    periods = list(getattr(client, "periods", []) or [])
    if not periods:
        return None
    for period in periods:
        start, end = period_bounds(period)
        if start and end and start <= day <= end:
            return period
    # Hors periode : on prend la periode la plus recente commencee, sinon la
    # premiere. Cela evite d'interroger le trimestre 1 en plein trimestre 2.
    before = [
        period
        for period in periods
        if (period_bounds(period)[0] or dt.date.min) <= day
    ]
    if before:
        before.sort(key=lambda item: period_bounds(item)[0] or dt.date.min)
        return before[-1]
    return periods[0]


def period_payload(period: Any) -> dict[str, Any]:
    period_id = getattr(period, "id", None) if period is not None else None
    return {"N": str(period_id), "G": 1} if period_id else {}


def seats_per_hour(client: Any) -> float:
    try:
        general = client.func_options["dataSec"]["data"]["General"]
        value = probe._value(general.get("PlacesParHeure"), None)
        if value is not None and float(value) > 0:
            return float(value)
    except Exception:  # noqa: BLE001
        pass
    return DEFAULT_SEATS_PER_HOUR


def elements(value: Any) -> list[Any]:
    """Extrait une liste d'elements Pronote, meme si elle est encapsulee."""
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        if "V" in value:
            return elements(value.get("V"))
        if any(key in value for key in ("N", "L", "G", "id", "label", "name")):
            return [value]
        for key in (
            "liste",
            "listeRessources",
            "ListeRessources",
            "listePublics",
            "listeRessourcesPourCommunication",
            "ListeCours",
            "ListeJours",
            "ListeRepas",
            "ListePlats",
            "ListeAliments",
            "classes",
            "listeClasses",
        ):
            if key in value:
                return elements(value.get(key))
    return []


def flag(value: Any) -> bool:
    """Lit un booleen Pronote qui peut arriver en bool, nombre ou texte."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "vrai", "oui", "yes")
    return False


def response_data(response: Any) -> dict[str, Any]:
    data = probe._data_of(response)
    if data:
        return data
    if isinstance(response, dict):
        return response
    return {}


def item_class_labels(item: dict[str, Any]) -> list[tuple[str, str, int]]:
    """Retourne les classes d'un element, avec leur identifiant et leur genre."""
    labels: list[tuple[str, str, int]] = []
    for key in ("classes", "listeClasses", "classeDEleve", "classe"):
        if key not in item:
            continue
        for entry in elements(item.get(key)):
            if isinstance(entry, dict):
                label = probe._label(entry.get("L") or entry.get("label"), "")
                identifier = str(entry.get("N") or entry.get("id") or "")
                try:
                    kind = int(entry.get("G", 0))
                except (TypeError, ValueError):
                    kind = 0
                if label:
                    labels.append((label, identifier, kind))
            elif isinstance(entry, str) and entry.strip():
                labels.append((entry.strip(), "", 0))
    # Dedoublonne en conservant l'ordre.
    seen: set[tuple[str, str]] = set()
    unique: list[tuple[str, str, int]] = []
    for label, identifier, kind in labels:
        key = (probe._normalize_name(label), identifier)
        if key not in seen:
            seen.add(key)
            unique.append((label, identifier, kind))
    return unique


def records_from_items(
    items: list[Any],
    *,
    fallback_class: str = "",
    fallback_class_id: str = "",
    source: str = "",
) -> list[StudentRef]:
    records: list[StudentRef] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        kind = item.get("G")
        if kind is not None and str(kind) != "4":
            continue
        student_id = item.get("N") or item.get("id")
        name = probe._label(item.get("L") or item.get("label") or item.get("name"), "")
        if not student_id or not name:
            continue
        labels = item_class_labels(item)
        # Une classe (G=1) est plus utile qu'un groupe (G=2) pour l'affichage.
        primary = next((label for label, _, kind in labels if kind == 1), "")
        if not primary:
            primary = next((label for label, _, _ in labels if label), "")
        primary_id = next(
            (identifier for label, identifier, _kind in labels if label == primary),
            "",
        )
        records.append(
            StudentRef(
                name=name,
                student_id=str(student_id),
                class_name=primary or fallback_class,
                class_id=primary_id or fallback_class_id,
                source=source,
            )
        )
    return dedupe_records(records)


def dedupe_records(records: list[StudentRef]) -> list[StudentRef]:
    seen: set[tuple[str, str, str]] = set()
    unique: list[StudentRef] = []
    for record in records:
        key = (
            record.student_id,
            probe._normalize_name(record.class_name),
            probe._normalize_name(record.name),
        )
        if key not in seen:
            seen.add(key)
            unique.append(record)
    return unique


def fetch_roster(
    client: Any,
    class_obj: Any,
    period: Any,
    *,
    kind: int = 1,
    verbose: bool = False,
) -> list[StudentRef]:
    class_id = class_identifier(class_obj)
    if not class_id:
        return []
    payload: dict[str, Any] = {"classe": {"N": class_id, "G": kind}}
    period_data = period_payload(period)
    if period_data:
        payload["periode"] = period_data

    try:
        response = client.post("ListeRessources", ROSTER_TAB, payload)
    except Exception as exc:  # noqa: BLE001
        if verbose:
            info(
                f"  [!] Liste de {class_label(class_obj)} illisible : "
                f"{type(exc).__name__} : {probe._clean(str(exc), 160)}"
            )
        raise

    data = response_data(response)
    items: list[Any] = []
    for key in ("listeRessources", "ListeRessources"):
        items = elements(data.get(key))
        if items:
            break
    return records_from_items(
        items,
        fallback_class=class_label(class_obj),
        fallback_class_id=class_id,
        source=f"classe {class_label(class_obj)}",
    )


def find_class(
    classes: list[Any], query: str
) -> tuple[Optional[Any], list[Any]]:
    normalized = probe._normalize_name(query)
    if not normalized:
        return None, []

    labeled = [(class_obj, class_label(class_obj)) for class_obj in classes]
    exact = [
        class_obj
        for class_obj, label in labeled
        if probe._normalize_name(label) == normalized
    ]
    if len(exact) == 1:
        return exact[0], exact
    if len(exact) > 1:
        return None, exact

    partial = [
        class_obj
        for class_obj, label in labeled
        if normalized in probe._normalize_name(label)
    ]
    if len(partial) == 1:
        return partial[0], partial
    if partial:
        return None, partial

    by_label = {probe._normalize_name(label): class_obj for class_obj, label in labeled}
    close = difflib.get_close_matches(normalized, list(by_label), n=8, cutoff=0.5)
    candidates = [by_label[item] for item in close]
    return None, candidates


def name_exact(query: str, name: str) -> bool:
    left = set(probe._normalize_name(query).split())
    right = set(probe._normalize_name(name).split())
    return bool(left) and left == right


def select_student(
    records: list[StudentRef], query: str
) -> tuple[Optional[StudentRef], list[StudentRef]]:
    matched = [
        record for record in records if probe._name_matches(query, record.name)
    ]
    exact = [record for record in matched if name_exact(query, record.name)]
    selected = exact or matched
    selected = dedupe_records(selected)
    if len(selected) == 1:
        return selected[0], selected
    return None, selected


def student_suggestions(
    records: list[StudentRef], query: str, limit: int = 8
) -> list[StudentRef]:
    normalized_query = probe._normalize_name(query)
    if not normalized_query:
        return []
    query_tokens = set(normalized_query.split())
    scored: list[tuple[float, str, StudentRef]] = []
    for record in records:
        normalized_name = probe._normalize_name(record.name)
        if not normalized_name:
            continue
        ratio = difflib.SequenceMatcher(
            None, normalized_query, normalized_name
        ).ratio()
        overlap = len(query_tokens & set(normalized_name.split())) / max(
            1, len(query_tokens)
        )
        if ratio < 0.45 and overlap == 0:
            continue
        scored.append((-(ratio + overlap), normalized_name, record))
    scored.sort(key=lambda item: (item[0], item[1]))
    return dedupe_records([item[2] for item in scored[:limit]])


def class_suggestions(classes: list[Any], query: str, limit: int = 8) -> list[str]:
    normalized = probe._normalize_name(query)
    labels = [class_label(class_obj) for class_obj in classes]
    close = difflib.get_close_matches(normalized, labels, n=limit, cutoff=0.5)
    if close:
        return close
    return [
        label
        for label in labels
        if normalized and normalized in probe._normalize_name(label)
    ][:limit]


def fetch_global_students(
    client: Any, period: Any, *, verbose: bool = False
) -> tuple[list[StudentRef], Optional[str]]:
    """Essaie les endpoints globaux, sans supposer qu'ils sont ouverts.

    Le seul endpoint documente pour un compte vie scolaire est la liste par
    classe (ListeRessources, onglet 105). Les endpoints globaux ci-dessous sont
    des lectures utilises par d'autres espaces Pronote ; s'ils sont refuses,
    whereis.py retombe proprement sur le parcours des classes.
    """
    resource = getattr(getattr(client, "info", None), "raw_resource", None)
    attempts: list[tuple[str, int, dict[str, Any]]] = []

    # Meilleur cas : la liste des publics contient aussi les classes.
    attempts.append(
        (
            "ListePublics",
            131,
            {
                "genres": {"_T": 26, "V": "[4]"},
                "pourMessagerie": True,
                "sansFiltreSurEleve": False,
                "avecFonctionPersonnel": True,
            },
        )
    )

    # Le filtre est utile pour un compte élève/parent, mais la vie scolaire
    # peut refuser un filtre trop large : on tente aussi sans filtre.
    attempts.append(
        (
            "ListeRessourcesPourCommunication",
            131,
            {"onglet": {"N": 0, "G": 4}},
        )
    )
    if isinstance(resource, dict) and resource.get("N"):
        attempts.append(
            (
                "ListeRessourcesPourCommunication",
                131,
                {
                    "onglet": {"N": 0, "G": 4},
                    "filtreElement": {
                        "N": resource.get("N"),
                        "G": resource.get("G"),
                        "L": resource.get("L"),
                    },
                },
            )
        )

    period_data = period_payload(period)
    list_payload: dict[str, Any] = {}
    if period_data:
        list_payload["periode"] = period_data
    attempts.append(("ListeRessources", ROSTER_TAB, list_payload))
    attempts.append(("PageTrombinoscope", ROSTER_TAB, {}))

    keys = (
        "listePublics",
        "listeRessourcesPourCommunication",
        "listeRessources",
        "ListeRessources",
    )
    for function_name, tab, payload in attempts:
        try:
            response = client.post(function_name, tab, payload)
        except Exception as exc:  # noqa: BLE001
            if verbose:
                info(
                    f"  [i] {function_name} indisponible : "
                    f"{type(exc).__name__} : {probe._clean(str(exc), 160)}"
                )
            continue

        data = response_data(response)
        items: list[Any] = []
        for key in keys:
            items = elements(data.get(key))
            if items:
                break
        records = records_from_items(items, source=function_name)
        if records:
            return records, function_name
    return [], None


def scan_all_classes(
    client: Any,
    classes: list[Any],
    period: Any,
    *,
    kinds: Optional[dict[str, int]] = None,
    verbose: bool = False,
) -> list[StudentRef]:
    total = len(classes)
    info(
        f"Recherche dans {total} classe(s) accessible(s). "
        "Utilise --class pour limiter si besoin."
    )
    records: list[StudentRef] = []
    for index, class_obj in enumerate(classes, start=1):
        try:
            kind = int((kinds or {}).get(class_identifier(class_obj), 1))
            records.extend(
                fetch_roster(
                    client, class_obj, period, kind=kind, verbose=verbose
                )
            )
        except Exception as exc:  # noqa: BLE001
            if probe._is_network_error(exc):
                raise
            # Une classe sans droit ne doit pas arreter toute la recherche.
            pass
        if index % 25 == 0 or index == total:
            info(f"  ... {index}/{total} classes lues")
    return dedupe_records(records)


def merge_records(*groups: list[StudentRef]) -> list[StudentRef]:
    """Fusionne des listes globales et locales en gardant la classe connue."""
    merged: dict[str, StudentRef] = {}
    for group in groups:
        for record in group:
            key = record.student_id or f"{record.name}|{record.class_name}"
            current = merged.get(key)
            if current is None or (not current.class_name and record.class_name):
                merged[key] = record
    return list(merged.values())


def load_global_index(ctx: Context, *, verbose: bool = False) -> list[StudentRef]:
    if ctx.global_records is not None:
        return ctx.global_records

    records, source = fetch_global_students(
        ctx.client, ctx.period, verbose=verbose
    )
    if records:
        info(
            f"Liste globale : {len(records)} eleve(s) via "
            f"{source or 'un endpoint global'}."
        )
        # Une liste globale sans classe n'aide pas a repondre : on complete
        # par les listes de classes, qui sont la seule source garantie.
        missing_class = sum(1 for record in records if not record.class_name)
        if missing_class > len(records) // 2:
            info("Liste globale sans classes ; lecture des classes...")
            local = scan_all_classes(
                ctx.client,
                ctx.classes,
                ctx.period,
                kinds=ctx.class_kinds,
                verbose=verbose,
            )
            records = merge_records(records, local)
            ctx.full_index = True
    else:
        records = scan_all_classes(
            ctx.client,
            ctx.classes,
            ctx.period,
            kinds=ctx.class_kinds,
            verbose=verbose,
        )
        ctx.full_index = True

    ctx.global_records = dedupe_records(records)
    return ctx.global_records


def debug_shape(value: Any) -> str:
    """Resume une structure sans afficher les valeurs identifiantes."""
    if isinstance(value, dict):
        keys = list(value.keys())
        shown = ", ".join(str(key) for key in keys[:12])
        suffix = "..." if len(keys) > 12 else ""
        return f"dict({len(keys)} cles: {shown}{suffix})"
    if isinstance(value, list):
        return f"liste({len(value)})"
    if value is None:
        return "null"
    return type(value).__name__


def find_course_node(value: Any, depth: int = 0) -> Optional[tuple[str, Any]]:
    """Cherche ListeCours meme dans un sous-objet, sans exposer les valeurs."""
    if depth > 3 or not isinstance(value, dict):
        return None
    for key in ("ListeCours", "listeCours"):
        if key in value:
            return key, value.get(key)
    # Certaines versions nomment le noeud autrement (listeCoursEDT, ...).
    for key, child in value.items():
        if "cours" in str(key).lower() and isinstance(child, (list, dict)):
            return str(key), child
    for child in value.values():
        if isinstance(child, dict):
            found = find_course_node(child, depth + 1)
            if found is not None:
                return found
    return None


def debug_first_lesson(raw: dict[str, Any]) -> str:
    """Montre les champs utiles du premier cours, jamais les noms ni les ids."""
    keys = ", ".join(str(key) for key in list(raw.keys())[:16])
    contents = elements(raw.get("ListeContenus"))
    kinds: list[str] = []
    for content in contents:
        if not isinstance(content, dict):
            continue
        try:
            kind = int(content.get("G", -1))
        except (TypeError, ValueError):
            kind = -1
        kinds.append(f"{kind}({CONTENT_KINDS.get(kind, 'inconnu')})")
    return (
        f"cles=[{keys}] DateDuCours={probe._value(raw.get('DateDuCours'))!r} "
        f"duree={raw.get('duree')!r} place={raw.get('place')!r} "
        f"contenus={len(contents)} G={kinds}"
    )


def week_ranges(
    day: dt.date, window_days: int = SEARCH_WINDOW_DAYS
) -> list[tuple[dt.date, dt.date]]:
    """Semaines completes lundi-dimanche necessaires a la fenetre."""
    monday = day - dt.timedelta(days=day.weekday())
    end_day = day + dt.timedelta(days=max(1, window_days))
    ranges: list[tuple[dt.date, dt.date]] = []
    for offset in range(SEARCH_WINDOW_WEEKS):
        start = monday + dt.timedelta(days=7 * offset)
        if start >= end_day:
            break
        ranges.append((start, start + dt.timedelta(days=6)))
    return ranges


def week_number(client: Any, day: dt.date) -> Optional[int]:
    try:
        return int(client.get_week(day))
    except Exception:  # noqa: BLE001
        return None


def build_timetable_payload(
    resource: dict[str, Any],
    *,
    tab: int,
    start: dt.date,
    end: dt.date,
    week: Optional[int] = None,
    aliases: bool = False,
    with_edt: bool = False,
) -> dict[str, Any]:
    """Construit une variante de payload EDT, sans identifiant dans les logs."""
    date_debut = {"_T": 7, "V": probe._pronote_date(start)}
    date_fin = {"_T": 7, "V": probe._pronote_date(end)}
    payload: dict[str, Any] = {
        "ressource": resource,
        "avecAbsencesEleve": False,
        "avecAbsencesRessource": True,
        "avecConseilDeClasse": True,
        "avecCoursSortiePeda": True,
        "avecDisponibilites": True,
        "avecInfosPrefsGrille": True,
        "avecRessourcesLibrePiedHoraire": False,
        "avecRetenuesEleve": True,
        "estEDTPermanence": False,
    }
    if week is None:
        payload["dateDebut"] = date_debut
        payload["dateFin"] = date_fin
    else:
        payload["numeroSemaine"] = week
        payload["NumeroSemaine"] = week
    if aliases:
        payload["Ressource"] = resource
        if week is None:
            payload["DateDebut"] = date_debut
            payload["DateFin"] = date_fin
    if with_edt:
        payload["edt"] = {"G": tab, "L": "Emploi du temps"}
    return payload


def timetable_attempt_summary(attempts: list[TimetableAttempt]) -> str:
    labels = {
        "empty": "reponse vide",
        "refused": "refuse",
        "no_liste": "sans ListeCours",
        "parse_error": "cours illisibles",
        "outside_window": "cours hors fenetre",
    }
    parts: list[str] = []
    seen: set[tuple[int, str]] = set()
    for attempt in attempts:
        key = (attempt.tab, attempt.status)
        if key in seen:
            continue
        seen.add(key)
        label = labels.get(attempt.status, attempt.status)
        count = f" ({attempt.count})" if attempt.count else ""
        parts.append(f"onglet {attempt.tab}: {label}{count}")
    return " ; ".join(parts)


def fetch_timetable(
    client: Any,
    student: StudentRef,
    day: dt.date,
    *,
    window_days: int = SEARCH_WINDOW_DAYS,
    verbose: bool = False,
    debug: bool = False,
) -> TimetableResult:
    resource = {"N": str(student.student_id), "G": 4}
    end_day = day + dt.timedelta(days=max(1, window_days))
    seats = seats_per_hour(client)
    try:
        general = client.func_options["dataSec"]["data"]["General"]
        end_times = elements(general.get("ListeHeuresFin"))
    except Exception:  # noqa: BLE001
        end_times = []

    if debug:
        sid = str(student.student_id or "")
        cid = str(student.class_id or "")
        same = "oui" if sid and cid and sid == cid else ("non" if sid and cid else "inconnu")
        info(
            "  [debug] ressource demandee : eleve "
            f"{student.name} ({student.class_name or 'classe inconnue'}) ; type=4 ; "
            f"id eleve={'present' if sid else 'ABSENT'} ({len(sid)} car.) ; "
            f"id classe={'present' if cid else 'absent'} ({len(cid)} car.) ; "
            f"identiques={same} ; source={student.source or 'inconnue'}"
        )
        if sid and cid and sid == cid:
            info(
                "  [debug] ALERTE : l'identifiant eleve est identique a "
                "l'identifiant de classe."
            )
        if not sid:
            info("  [debug] ALERTE : aucun identifiant eleve a envoyer.")
        info(
            f"  [debug] grille : places/heure={seats:g} ; "
            f"ListeHeuresFin={len(end_times)}"
        )

    attempts: list[TimetableAttempt] = []
    # L'onglet 60 est le seul qui repond sur notre serveur ; les autres sont
    # conserves en repli pour les etablissements qui les exposent.
    for tab in TIMETABLE_TABS_IN_ORDER:
        for form in ("dates", "semaine"):
            collected: list[Lesson] = []
            for start, end in week_ranges(day, window_days):
                number = week_number(client, start) if form == "semaine" else None
                if form == "semaine" and number is None:
                    continue
                payload = build_timetable_payload(
                    resource,
                    tab=tab,
                    start=start,
                    end=end,
                    week=number,
                    aliases=True,
                )
                if debug:
                    window = (
                        f"semaine={number}" if number is not None else f"{start}..{end}"
                    )
                    info(
                        f"  [debug] EDT onglet {tab}, {form}, {window} : requete"
                    )
                    info(f"  [debug]   payload={debug_shape(payload)}")
                try:
                    response = client.post("PageEmploiDuTemps", tab, payload)
                except Exception as exc:  # noqa: BLE001
                    if probe._is_network_error(exc):
                        raise
                    attempts.append(
                        TimetableAttempt(
                            tab, form, "refused", detail=type(exc).__name__
                        )
                    )
                    if debug:
                        info(
                            f"  [debug]   refus : {type(exc).__name__} "
                            f"(onglet {tab}, {form})"
                        )
                    if verbose:
                        info(
                            f"  [i] EDT onglet {tab} refuse : "
                            f"{type(exc).__name__} : {probe._clean(str(exc), 160)}"
                        )
                    continue

                data = response_data(response)
                if not data and isinstance(response, list):
                    data = {"ListeCours": response}
                course_node = find_course_node(data)
                course_key = course_node[0] if course_node else None
                if debug:
                    info(
                        f"  [debug]   reponse={debug_shape(response)} ; "
                        f"data={debug_shape(data)}"
                    )
                if course_key is None:
                    attempts.append(
                        TimetableAttempt(tab, form, "no_liste", detail="cle absente")
                    )
                    if debug:
                        info("  [debug]   aucun noeud ListeCours")
                    continue

                raw_value = course_node[1] if course_node else None
                raw_lessons = [
                    item for item in elements(raw_value) if isinstance(item, dict)
                ]
                # Certaines reponses encapsulent un cours unique dans un objet.
                if not raw_lessons and isinstance(raw_value, dict):
                    if "DateDuCours" in raw_value:
                        raw_lessons = [raw_value]
                # Pronote ne trie pas ListeCours : on trie sur la date reelle
                # avant tout diagnostic ou filtrage.
                raw_lessons.sort(
                    key=lambda item: probe._parse_pronote_datetime(
                        item.get("DateDuCours")
                    )
                    or dt.datetime.min
                )
                if debug:
                    info(
                        f"  [debug]   {course_key}={debug_shape(raw_value)} "
                        f"cours={len(raw_lessons)}"
                    )
                    if raw_lessons:
                        info(
                            f"  [debug]   premier cours : "
                            f"{debug_first_lesson(raw_lessons[0])}"
                        )

                if not raw_lessons:
                    attempts.append(TimetableAttempt(tab, form, "empty"))
                    continue

                # duree est un nombre de creneaux (1 / PlacesParHeure heure),
                # pas des minutes. lesson_from_raw utilise ListeHeuresFin.
                lessons = [
                    lesson
                    for raw in raw_lessons
                    if (lesson := lesson_from_raw(raw, seats, end_times)) is not None
                ]
                if not lessons:
                    attempts.append(
                        TimetableAttempt(
                            tab, form, "parse_error", count=len(raw_lessons)
                        )
                    )
                    continue

                lessons.sort(key=lambda item: item.start)
                if debug:
                    first = lessons[0]
                    finish = f"{first.end:%H:%M}" if first.end else "?"
                    info(
                        "  [debug]   fin calculee : "
                        f"{first.start:%H:%M}-{finish} "
                        f"(place={raw_lessons[0].get('place')!r}, "
                        f"duree={raw_lessons[0].get('duree')!r})"
                    )

                in_window = [
                    lesson
                    for lesson in lessons
                    if day <= lesson.start.date() < end_day
                ]
                if not in_window:
                    attempts.append(
                        TimetableAttempt(
                            tab, form, "outside_window", count=len(lessons)
                        )
                    )
                    if debug:
                        info(
                            "  [debug]   cours lus mais hors fenetre : "
                            f"plus tot={lessons[0].start.date()} {lessons[0].start:%H:%M}, "
                            f"plus tard={lessons[-1].start.date()} {lessons[-1].start:%H:%M}, "
                            f"fenetre={day}..{end_day}"
                        )
                    continue
                collected.extend(in_window)

            if collected:
                unique: dict[tuple[Any, ...], Lesson] = {}
                for lesson in collected:
                    key = (
                        lesson.start,
                        lesson.end,
                        lesson.subject,
                        lesson.teacher,
                        lesson.room,
                        lesson.group,
                    )
                    unique[key] = lesson
                lessons = sorted(unique.values(), key=lambda item: item.start)
                if debug:
                    info(
                        f"  [debug]   OK : {len(lessons)} cours dans la fenetre "
                        f"avec l'onglet {tab}, {form}"
                    )
                return TimetableResult(
                    status="ok",
                    tab=tab,
                    lessons=lessons,
                    attempts=attempts,
                )

    statuses = {attempt.status for attempt in attempts}
    if "outside_window" in statuses:
        status = "outside_window"
    elif "empty" in statuses:
        status = "empty"
    elif "parse_error" in statuses:
        status = "parse_error"
    elif "no_liste" in statuses:
        status = "no_liste"
    else:
        status = "refused"
    tab = next(
        (attempt.tab for attempt in attempts if attempt.status == status),
        None,
    )
    detail = timetable_attempt_summary(attempts)
    if debug:
        info(f"  [debug] bilan EDT : {status} ; {detail}")
    return TimetableResult(
        status=status,
        tab=tab,
        attempts=attempts,
        detail=detail,
    )


def place_to_time(end_times: list[Any], place: int) -> Optional[dt.time]:
    """Convertit une place Pronote en heure de fin, comme pronotepy."""
    if not end_times or len(end_times) < 2:
        return None
    if place > len(end_times):
        place = place % (len(end_times) - 1)
    for item in end_times:
        if not isinstance(item, dict):
            continue
        try:
            item_place = int(item.get("G", -1))
        except (TypeError, ValueError):
            continue
        if item_place != place:
            continue
        label = probe._label(item.get("L") or item.get("label"), "")
        for fmt in ("%Hh%M", "%H:%M", "%H:%M:%S"):
            try:
                return dt.datetime.strptime(label, fmt).time()
            except ValueError:
                continue
    return None


def lesson_from_raw(
    raw: dict[str, Any],
    seats: float,
    end_times: Optional[list[Any]] = None,
) -> Optional[Lesson]:
    start = probe._parse_pronote_datetime(raw.get("DateDuCours"))
    if start is None:
        return None

    end = probe._parse_pronote_datetime(raw.get("DateDuCoursFin"))
    if end is None and end_times:
        # Meme calcul que pronotepy : place de fin dans ListeHeuresFin.
        # "place" est un creneau global dans la semaine, pas une salle ; la
        # salle est le contenu ListeContenus de type 17.
        try:
            place = int(raw.get("place"))
            duration = int(raw.get("duree"))
            end_place = (place % (len(end_times) - 1)) + duration - 1
            end_time = place_to_time(end_times, end_place)
            if end_time is not None and end_time > start.time():
                end = start.replace(hour=end_time.hour, minute=end_time.minute)
        except (TypeError, ValueError):
            end = None
    if end is None:
        duration = raw.get("duree")
        try:
            # duree est un nombre de creneaux : 6 avec 2 creneaux/heure = 3 h.
            if duration is not None and seats > 0:
                end = start + dt.timedelta(minutes=float(duration) / seats * 60)
        except (TypeError, ValueError):
            end = None

    subject = ""
    teachers: list[str] = []
    rooms: list[str] = []
    groups: list[str] = []
    for content in elements(raw.get("ListeContenus")):
        if not isinstance(content, dict):
            continue
        label = probe._label(content.get("L") or content.get("label"), "")
        try:
            kind = int(content.get("G", -1))
        except (TypeError, ValueError):
            kind = -1
        if kind == 16:
            subject = label
        elif kind == 3:
            teachers.append(label)
        elif kind == 17:
            rooms.append(label)
        elif kind == 2:
            groups.append(label)

    if flag(raw.get("estRetenue")):
        subject = "Retenue"
    elif flag(raw.get("estSortiePedagogique")):
        subject = "Sortie pedagogique"
    subject = subject or "Cours"

    return Lesson(
        start=start,
        end=end,
        subject=subject,
        teacher=", ".join(filter(None, teachers)),
        room=", ".join(filter(None, rooms)),
        group=", ".join(filter(None, groups)),
        canceled=flag(raw.get("estAnnule")),
    )


def summarize_lessons(
    lessons: list[Lesson], at_dt: dt.datetime
) -> tuple[list[Lesson], Optional[Lesson], list[Lesson]]:
    lessons = sorted(lessons, key=lambda item: item.start)
    current = [
        lesson
        for lesson in lessons
        if not lesson.canceled
        and lesson.end is not None
        and lesson.start <= at_dt < lesson.end
    ]
    canceled = [
        lesson
        for lesson in lessons
        if lesson.canceled
        and lesson.end is not None
        and lesson.start <= at_dt < lesson.end
    ]
    future = sorted(
        [
            lesson
            for lesson in lessons
            if not lesson.canceled and lesson.start >= at_dt
        ],
        key=lambda item: item.start,
    )
    return current, (future[0] if future else None), canceled


def lesson_to_dict(lesson: Lesson) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "date": lesson.start.date().isoformat(),
        "start": lesson.start.strftime("%H:%M"),
        "end": lesson.end.strftime("%H:%M") if lesson.end else None,
        "subject": lesson.subject,
        "room": lesson.room,
        "teacher": lesson.teacher,
        "canceled": lesson.canceled,
    }
    if lesson.group:
        payload["group"] = lesson.group
    return payload


def format_lesson(lesson: Lesson, *, with_date: bool = False) -> str:
    start = lesson.start.strftime("%H:%M")
    end = lesson.end.strftime("%H:%M") if lesson.end else "fin inconnue"
    prefix = ""
    if with_date:
        prefix = f"{FRENCH_WEEKDAYS[lesson.start.weekday()]} {lesson.start:%d/%m} "
    teacher = lesson.teacher or "professeur inconnu"
    room = lesson.room or "salle inconnue"
    group = f" | {lesson.group}" if lesson.group else ""
    return f"{prefix}{start}-{end} | {lesson.subject} | {teacher} | {room}{group}"


def result_for_hit(
    query: Query,
    hit: StudentRef,
    client: Any,
    day: dt.date,
    at_time: dt.time,
    *,
    verbose: bool = False,
    debug: bool = False,
) -> QueryResult:
    result = QueryResult(
        query=query.name,
        student=hit.name,
        class_name=hit.class_name or "classe inconnue",
        status="error",
    )
    try:
        timetable = fetch_timetable(
            client, hit, day, verbose=verbose, debug=debug
        )
    except Exception as exc:  # noqa: BLE001
        if verbose:
            info(
                f"  [!] EDT de {hit.name} illisible : "
                f"{type(exc).__name__} : {probe._clean(str(exc), 200)}"
            )
        result.message = f"Emploi du temps illisible ({type(exc).__name__})."
        result.network_error = probe._is_network_error(exc)
        return result

    result.edt_status = timetable.status
    result.edt_tab = timetable.tab
    result.edt_detail = timetable.detail

    if timetable.status == "empty":
        result.status = "no_lesson"
        result.message = f"Aucun cours prevu dans les {SEARCH_WINDOW_DAYS} prochains jours."
        return result
    if timetable.status == "outside_window":
        result.status = "error"
        result.message = "Aucun cours exploitable dans la fenetre demandee."
        return result
    if timetable.status != "ok":
        result.status = "error"
        reasons = {
            "refused": "acces refuse",
            "no_liste": "structure inattendue",
            "parse_error": "cours illisibles",
        }
        result.message = (
            "Emploi du temps indisponible "
            f"({reasons.get(timetable.status, 'aucune reponse exploitable')})."
        )
        return result

    at_dt = dt.datetime.combine(day, at_time)
    current, next_lesson, canceled = summarize_lessons(timetable.lessons, at_dt)
    result.current = current
    result.next = next_lesson
    result.canceled = canceled

    if current:
        result.status = "in_class"
        result.message = "En cours."
    elif next_lesson:
        result.status = "free"
        result.message = "Pas en cours ; un prochain cours est prevu."
    else:
        result.status = "no_lesson"
        result.message = (
            f"Pas de cours dans les {SEARCH_WINDOW_DAYS} prochains jours."
        )
    return result


def result_for_class_query(
    query: Query,
    ctx: Context,
    day: dt.date,
    at_time: dt.time,
    *,
    verbose: bool = False,
    debug: bool = False,
) -> QueryResult:
    assert query.class_name is not None
    class_obj, candidates = find_class(ctx.classes, query.class_name)
    if class_obj is None:
        return QueryResult(
            query=query.name,
            status="class_not_found",
            class_suggestions=[class_label(item) for item in candidates],
            message=f"Classe {query.class_name!r} introuvable ou ambigue.",
        )

    cache_key = class_identifier(class_obj) or class_label(class_obj)
    roster = ctx.roster_cache.get(cache_key)
    if roster is None:
        try:
            roster = fetch_roster(
                ctx.client,
                class_obj,
                ctx.period,
                kind=int(ctx.class_kinds.get(class_identifier(class_obj), 1)),
                verbose=verbose,
            )
        except Exception as exc:  # noqa: BLE001
            return QueryResult(
                query=query.name,
                class_name=class_label(class_obj),
                status="error",
                message=(
                    f"Liste de la classe illisible ({type(exc).__name__})."
                ),
                network_error=probe._is_network_error(exc),
            )
        ctx.roster_cache[cache_key] = roster

    hit, matches = select_student(roster, query.name)
    if hit is not None:
        return result_for_hit(
            query,
            hit,
            ctx.client,
            day,
            at_time,
            verbose=verbose,
            debug=debug,
        )
    if matches:
        return QueryResult(
            query=query.name,
            class_name=class_label(class_obj),
            status="ambiguous",
            candidates=matches,
            message="Plusieurs eleves correspondent dans cette classe.",
        )
    return QueryResult(
        query=query.name,
        class_name=class_label(class_obj),
        status="not_found",
        suggestions=student_suggestions(roster, query.name),
        message="Aucun eleve de cette classe ne correspond.",
    )


def result_for_global_query(
    query: Query,
    ctx: Context,
    day: dt.date,
    at_time: dt.time,
    *,
    verbose: bool = False,
    debug: bool = False,
) -> QueryResult:
    try:
        records = load_global_index(ctx, verbose=verbose)
    except Exception as exc:  # noqa: BLE001
        return QueryResult(
            query=query.name,
            status="error",
            message=(
                f"Recherche globale impossible ({type(exc).__name__})."
            ),
            network_error=probe._is_network_error(exc),
        )
    hit, matches = select_student(records, query.name)

    # Une liste globale peut etre partielle (droits de communication). Si le
    # nom n'y est pas, on complete une fois par les listes de classes.
    if hit is None and not ctx.full_index:
        info(
            "Eleve non trouve dans la liste globale ; verification dans les classes..."
        )
        try:
            local = scan_all_classes(
                ctx.client,
                ctx.classes,
                ctx.period,
                kinds=ctx.class_kinds,
                verbose=verbose,
            )
        except Exception as exc:  # noqa: BLE001
            return QueryResult(
                query=query.name,
                status="error",
                message=(
                    f"Recherche dans les classes impossible "
                    f"({type(exc).__name__})."
                ),
                network_error=probe._is_network_error(exc),
            )
        records = merge_records(records, local)
        ctx.global_records = dedupe_records(records)
        ctx.full_index = True
        hit, matches = select_student(records, query.name)

    if hit is not None:
        return result_for_hit(
            query,
            hit,
            ctx.client,
            day,
            at_time,
            verbose=verbose,
            debug=debug,
        )
    if matches:
        return QueryResult(
            query=query.name,
            status="ambiguous",
            candidates=matches,
            message="Plusieurs eleves correspondent ; precise le nom ou la classe.",
        )
    return QueryResult(
        query=query.name,
        status="not_found",
        suggestions=student_suggestions(records, query.name),
        message="Aucun eleve trouve.",
    )


def effective_at_time(cfg: probe.Config) -> dt.time:
    if cfg.at_time is not None:
        return cfg.at_time
    if cfg.day == dt.date.today():
        return dt.datetime.now().time().replace(second=0, microsecond=0)
    return dt.time(12, 0)


def fetch_menu(client: Any, day: dt.date) -> tuple[Optional[dict[str, Any]], Optional[str]]:
    payload = {"date": {"_T": 7, "V": probe._pronote_date(day)}}
    try:
        response = client.post("PageMenus", MENUS_TAB, payload)
    except Exception as exc:  # noqa: BLE001
        return None, f"{type(exc).__name__} : {probe._clean(str(exc), 160)}"

    # Un refus de droits Pronote n'est pas une exception : le serveur renvoie
    # dataSec.Signature.Erreur avec un MessageErreur. Sans ce controle, l'appel
    # retombait sur "aucun menu retourne" et masquait la cause reelle.
    signature = (
        response.get("dataSec", {}).get("Signature")
        if isinstance(response, dict)
        else None
    )
    if isinstance(signature, dict) and signature.get("Erreur"):
        message = signature.get("MessageErreur") or "refus Pronote sans message"
        return None, f"refus Pronote : {probe._clean(str(message), 200)}"

    data = response_data(response)
    days_value = data.get("ListeJours") or data.get("listeJours")
    days = [item for item in elements(days_value) if isinstance(item, dict)]
    meals: list[dict[str, Any]] = []
    for day_data in days:
        menu_day = probe._parse_pronote_date(day_data.get("Date")) or day
        if menu_day != day:
            continue
        meals_value = day_data.get("ListeRepas") or day_data.get("listeRepas")
        for meal in elements(meals_value):
            if not isinstance(meal, dict):
                continue
            try:
                meal_kind = int(meal.get("G", 0))
            except (TypeError, ValueError):
                meal_kind = 0
            dishes: list[dict[str, Any]] = []
            dishes_value = meal.get("ListePlats") or meal.get("listePlats")
            for dish in elements(dishes_value):
                if not isinstance(dish, dict):
                    continue
                try:
                    dish_kind = int(dish.get("G", -1))
                except (TypeError, ValueError):
                    dish_kind = -1
                foods_value = dish.get("ListeAliments") or dish.get("listeAliments")
                foods = [
                    probe._label(food.get("L") or food.get("label"), "")
                    for food in elements(foods_value)
                    if isinstance(food, dict)
                ]
                foods = [food for food in foods if food]
                if foods:
                    dishes.append(
                        {
                            "kind": DISH_LABELS.get(dish_kind, "Autre"),
                            "items": foods,
                        }
                    )
            if dishes:
                meals.append(
                    {
                        "meal": "Dejeuner" if meal_kind == 0 else "Diner",
                        "dishes": dishes,
                    }
                )

    if not meals:
        return None, "aucun menu retourne"
    return {"date": day.isoformat(), "meals": meals}, None


def print_menu(menu: Optional[dict[str, Any]], error: Optional[str]) -> None:
    if not menu:
        print("\nCantine : aucun menu accessible pour cette date.")
        if error:
            info(f"  Detail cantine : {error}")
        return
    print(f"\nCantine du {menu['date']} :")
    for meal in menu.get("meals", []):
        print(f"  {meal['meal']} :")
        for dish in meal.get("dishes", []):
            print(f"    {dish['kind']} : " + ", ".join(dish["items"]))


def print_result(result: QueryResult, day: dt.date) -> None:
    if result.student:
        print(f"\n{result.student} - {result.class_name}")
    else:
        print(f"\n{result.query} :")

    if result.status == "in_class":
        print("  En cours :")
        for lesson in result.current:
            print(f"    - {format_lesson(lesson)}")
    elif result.status == "free":
        print("  Pas en cours.")
        if result.next:
            with_date = result.next.start.date() != day
            print(f"  Prochain cours : {format_lesson(result.next, with_date=with_date)}")
    elif result.status == "no_lesson":
        print("  Pas en cours.")
        print(f"  {result.message or f'Aucun cours prevu dans les {SEARCH_WINDOW_DAYS} prochains jours.'}")
    elif result.status == "ambiguous":
        print(f"  {result.message}")
        for candidate in result.candidates[:20]:
            print(f"    - {candidate.name} ({candidate.class_name or 'classe inconnue'})")
        print("  Precise le nom ou ajoute --class.")
    elif result.status == "not_found":
        print(f"  {result.message}")
        if result.suggestions:
            print("  Suggestions :")
            for candidate in result.suggestions[:10]:
                print(
                    f"    - {candidate.name} "
                    f"({candidate.class_name or 'classe inconnue'})"
                )
    elif result.status == "class_not_found":
        print(f"  {result.message}")
        if result.class_suggestions:
            print("  Classes proches : " + ", ".join(result.class_suggestions))
    else:
        print(f"  {result.message or 'Erreur inconnue.'}")

    if result.canceled:
        print("  Cours annule a cet instant :")
        for lesson in result.canceled:
            print(f"    - {format_lesson(lesson)}")


def build_context(client: Any, pronotepy: Any, cfg: probe.Config) -> Context:
    try:
        classes = list(getattr(client, "classes", []) or [])
    except Exception as exc:  # noqa: BLE001
        raise LookupError(
            f"Liste des classes illisible ({type(exc).__name__})."
        ) from exc
    if not classes:
        raise LookupError(
            "Aucune classe accessible. Le compte vie scolaire n'a peut-etre "
            "pas les droits de consultation des eleves."
        )
    return Context(
        client=client,
        pronotepy=pronotepy,
        cfg=cfg,
        classes=classes,
        period=pick_period(client, cfg.day),
        seats_per_hour=seats_per_hour(client),
        class_kinds=read_class_kinds(client),
    )


def run_class_listing(
    args: argparse.Namespace, cfg: probe.Config, ctx: Context
) -> int:
    assert args.class_name is not None
    class_obj, candidates = find_class(ctx.classes, args.class_name)
    if class_obj is None:
        message = f"Classe {args.class_name!r} introuvable ou ambigue."
        if args.as_json:
            print(
                json.dumps(
                    {
                        "class": args.class_name,
                        "status": "class_not_found",
                        "class_suggestions": [
                            class_label(item) for item in candidates
                        ],
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
        else:
            print(f"[ECHEC] {message}")
            if candidates:
                print("Classes proches : " + ", ".join(
                    class_label(item) for item in candidates
                ))
        return EXIT_LOOKUP

    try:
        roster = fetch_roster(
            ctx.client,
            class_obj,
            ctx.period,
            kind=int(ctx.class_kinds.get(class_identifier(class_obj), 1)),
            verbose=args.verbose,
        )
    except Exception as exc:  # noqa: BLE001
        if args.as_json:
            print(
                json.dumps(
                    {
                        "class": class_label(class_obj),
                        "status": "error",
                        "message": f"Liste illisible ({type(exc).__name__}).",
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
        else:
            print(
                f"[ECHEC] Liste de la classe {class_label(class_obj)} illisible "
                f"({type(exc).__name__})."
            )
        return EXIT_NETWORK if probe._is_network_error(exc) else EXIT_LOOKUP

    menu = None
    menu_error = None
    if args.menu:
        menu, menu_error = fetch_menu(ctx.client, cfg.day)

    if args.as_json:
        payload: dict[str, Any] = {
            "mode": "class",
            "class": class_label(class_obj),
            "students": [record.name for record in roster],
        }
        if args.menu:
            payload["menu"] = menu
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"\nClasse {class_label(class_obj)} - {len(roster)} eleve(s)")
        for record in roster:
            print(f"  - {record.name}")
        if args.menu:
            print_menu(menu, menu_error)
    return EXIT_OK


def run_queries(
    args: argparse.Namespace, cfg: probe.Config, ctx: Context
) -> int:
    queries = load_queries(args)
    at_time = effective_at_time(cfg)
    results: list[QueryResult] = []

    for query in queries:
        if query.class_name:
            result = result_for_class_query(
                query,
                ctx,
                cfg.day,
                at_time,
                verbose=args.verbose,
                debug=args.debug,
            )
        else:
            result = result_for_global_query(
                query,
                ctx,
                cfg.day,
                at_time,
                verbose=args.verbose,
                debug=args.debug,
            )
        results.append(result)

    menu = None
    menu_error = None
    if args.menu:
        menu, menu_error = fetch_menu(ctx.client, cfg.day)

    if args.as_json:
        instant = dt.datetime.combine(cfg.day, at_time)
        payload: dict[str, Any] = {
            "instant": instant.isoformat(timespec="minutes"),
            "results": [result.to_dict() for result in results],
        }
        if args.menu:
            payload["menu"] = menu
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        instant = dt.datetime.combine(cfg.day, at_time)
        print(
            f"\nInstant : {FRENCH_WEEKDAYS[instant.weekday()]} "
            f"{instant:%d/%m/%Y %H:%M}"
        )
        for result in results:
            print_result(result, cfg.day)
        if args.menu:
            print_menu(menu, menu_error)

    if any(result.network_error for result in results):
        return EXIT_NETWORK
    invalid = {"not_found", "ambiguous", "class_not_found", "error"}
    return EXIT_LOOKUP if any(result.status in invalid for result in results) else EXIT_OK


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)

    try:
        cfg = build_config(args)
    except probe.ConfigError as exc:
        print(f"[ECHEC] Configuration incomplete : {exc}", file=sys.stderr)
        return EXIT_CONFIG
    except probe.UnsupportedSpaceError as exc:
        print(f"[ECHEC] Espace Pronote non gere : {exc}", file=sys.stderr)
        return EXIT_CONFIG

    has_student = any(value.strip() for value in args.student)
    if not has_student and not args.student_file and not args.class_name:
        print(
            "[ECHEC] Indique --student \"NOM Prenom\", --class 501, "
            "ou --file eleves.txt.",
            file=sys.stderr,
        )
        return EXIT_CONFIG

    try:
        pronotepy, client = connect(cfg)
        ctx = build_context(client, pronotepy, cfg)
        info(
            f"Connecte : {len(ctx.classes)} classe(s) accessible(s), "
            f"periode {getattr(ctx.period, 'name', 'inconnue')}."
        )
        if args.class_name and not has_student and not args.student_file:
            return run_class_listing(args, cfg, ctx)
        return run_queries(args, cfg, ctx)
    except LoginFailed as exc:
        print(f"[ECHEC] {exc}", file=sys.stderr)
        return exc.code
    except probe.ConfigError as exc:
        print(f"[ECHEC] Configuration incomplete : {exc}", file=sys.stderr)
        return EXIT_CONFIG
    except LookupError as exc:
        print(f"[ECHEC] {exc}", file=sys.stderr)
        return EXIT_LOOKUP
    except KeyboardInterrupt:
        print("\n[interrompu]", file=sys.stderr)
        return EXIT_UNEXPECTED
    except Exception as exc:  # noqa: BLE001
        print(f"[ECHEC] Erreur inattendue ({type(exc).__name__}).", file=sys.stderr)
        detail = probe._clean(str(exc), 400)
        if detail:
            print(f"  Detail : {detail}", file=sys.stderr)
        if args.verbose:
            traceback.print_exc()
        return EXIT_UNEXPECTED


if __name__ == "__main__":
    sys.exit(main())
