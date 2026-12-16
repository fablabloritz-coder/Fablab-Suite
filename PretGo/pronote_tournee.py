"""Acces Pronote minimal pour la page Tournee du jour.

Ce module porte uniquement les lectures necessaires a ``tournee_lib`` :
connexion vie scolaire, listes de classe et emplois du temps. Il ne remplace
pas ``tools/pronote/whereis.py`` et ne modifie aucune donnee Pronote.

Configuration : base PretGo (Reglages -> Connexion Pronote) en priorite,
puls variables d'environnement en repli :
    PRONOTE_URL, PRONOTE_USERNAME, PRONOTE_PASSWORD
    PRONOTE_SPACE, PRONOTE_ACCOUNT_PIN / PRONOTE_DEVICE_NAME (optionnel)
Le mot de passe n'est jamais journalise ni renvoye par ce module.
"""

from __future__ import annotations

import datetime as dt
import logging
import traceback
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Optional

from pronote_config import (
    CONFIGURE_HINT,
    PRONOTE_DISABLED_MESSAGE,
    PronoteConfig as _Config,
    load_effective_config,
    pronote_enabled,
    validate_config,
)
from tournee_lib import PronoteGateway, load_personnel

logger = logging.getLogger(__name__)

ROSTER_TAB = 105
TIMETABLE_TABS_IN_ORDER = (60, 16, 171)
SEARCH_WINDOW_DAYS = 14
SEARCH_WINDOW_WEEKS = 3
DEFAULT_SEATS_PER_HOUR = 2.0
UNAVAILABLE_MESSAGE = f"Pronote injoignable, tournée indisponible. {CONFIGURE_HINT}"
NOT_CONFIGURED_MESSAGE = f"Pronote n'est pas configuré. {CONFIGURE_HINT}"
AUTH_REFUSED_MESSAGE = (
    "Identifiants Pronote refusés. Vérifiez l'identifiant, le mot de passe "
    "et l'espace du compte."
)
MFA_MESSAGE = (
    "Double authentification Pronote requise : renseignez le PIN et le nom "
    "d'appareil, ou validez la double authentification sur le compte."
)
UNREACHABLE_MESSAGE = (
    "Serveur Pronote injoignable. Vérifiez l'URL, le réseau et la "
    "disponibilité du serveur."
)
SERVER_ERROR_MESSAGE = (
    "Pronote n'a pas pu établir la connexion. Vérifiez l'URL, l'espace du "
    "compte et l'état du serveur."
)


class PronoteUnavailable(Exception):
    """Pronote est absent, mal configure ou n'a pas repondu."""


class PronoteNotConfigured(PronoteUnavailable):
    """Aucune source complete (base ni environnement) n'est disponible."""

    code = "pronote_non_configure"


class PronoteAuthError(PronoteUnavailable):
    """Pronote a refuse les identifiants."""

    code = "identifiants_refuses"


class PronoteMFAError(PronoteUnavailable):
    """Le compte exige une double authentification (PIN/appareil)."""

    code = "double_auth_requise"


class RosterReadError(RuntimeError):
    """La reponse ListeRessources n'est pas exploitable en mode strict."""

    def __init__(self, message: str, *, champ: str = "") -> None:
        super().__init__(message)
        self.champ = champ


@dataclass(frozen=True)
class StudentRef:
    name: str
    student_id: str
    class_name: str = ""
    class_id: str = ""
    source: str = ""
    date_naissance: str = ""
    nom: str = ""
    prenom: str = ""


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


def _clean(value: Any, limit: int = 300) -> str:
    text = " ".join(str(value).replace("\r", " ").replace("\n", " ").split())
    return text if len(text) <= limit else text[:limit] + "..."


def _normalize_name(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value or "")
    without_accents = "".join(
        char for char in decomposed if not unicodedata.combining(char)
    )
    return " ".join(without_accents.casefold().split())


def _value(value: Any, default: Any = None) -> Any:
    if isinstance(value, dict):
        if "V" in value:
            return value.get("V")
        if "L" in value:
            return value.get("L")
    return default if value is None else value


def _label(value: Any, default: str = "") -> str:
    raw = _value(value, default)
    if isinstance(raw, dict):
        raw = _value(raw, default)
    return str(raw) if raw not in (None, "") else default


def _data_of(response: Any) -> dict[str, Any]:
    if not isinstance(response, dict):
        return {}
    data_sec = response.get("dataSec")
    if not isinstance(data_sec, dict):
        return {}
    data = data_sec.get("data")
    return data if isinstance(data, dict) else {}


def _pronote_date(day: dt.date) -> str:
    return f"{day.day}/{day.month}/{day.year} 0:0:0"


def _parse_pronote_datetime(value: Any) -> Optional[dt.datetime]:
    text = _value(value)
    if not isinstance(text, str):
        return None
    for fmt in ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y"):
        try:
            return dt.datetime.strptime(text.strip(), fmt)
        except ValueError:
            continue
    return None


def _elements(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        if "V" in value:
            return _elements(value.get("V"))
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
                return _elements(value.get(key))
    return []


def _flag(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "vrai", "oui", "yes")
    return False


def _class_label(class_obj: Any) -> str:
    try:
        return _label(getattr(class_obj, "name", None), "(classe inconnue)")
    except Exception:  # noqa: BLE001
        return "(classe inconnue)"


def _class_identifier(class_obj: Any) -> str:
    try:
        return str(getattr(class_obj, "id", "") or "")
    except Exception:  # noqa: BLE001
        return ""


def _period_payload(period: Any) -> dict[str, Any]:
    period_id = getattr(period, "id", None) if period is not None else None
    return {"N": str(period_id), "G": 1} if period_id else {}


def _period_bounds(period: Any) -> tuple[Optional[dt.date], Optional[dt.date]]:
    try:
        start = getattr(period, "start", None)
        end = getattr(period, "end", None)
        return (
            start.date() if isinstance(start, dt.datetime) else start,
            end.date() if isinstance(end, dt.datetime) else end,
        )
    except Exception:  # noqa: BLE001
        return None, None


def _pick_period(client: Any, day: dt.date) -> Any:
    periods = list(getattr(client, "periods", []) or [])
    if not periods:
        return None
    for period in periods:
        start, end = _period_bounds(period)
        if start and end and start <= day <= end:
            return period
    before = [
        period
        for period in periods
        if (_period_bounds(period)[0] or dt.date.min) <= day
    ]
    if before:
        before.sort(key=lambda item: _period_bounds(item)[0] or dt.date.min)
        return before[-1]
    return periods[0]


def _seats_per_hour(client: Any) -> float:
    try:
        general = client.func_options["dataSec"]["data"]["General"]
        value = _value(general.get("PlacesParHeure"), None)
        if value is not None and float(value) > 0:
            return float(value)
    except Exception:  # noqa: BLE001
        pass
    return DEFAULT_SEATS_PER_HOUR


def _read_class_kinds(client: Any) -> dict[str, int]:
    kinds: dict[str, int] = {}
    try:
        raw = client.parametres_utilisateur["dataSec"]["data"]["listeClasses"]
        items = _elements(raw)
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


def _response_data(response: Any) -> dict[str, Any]:
    data = _data_of(response)
    if data:
        return data
    return response if isinstance(response, dict) else {}


def _item_class_labels(item: dict[str, Any]) -> list[tuple[str, str, int]]:
    labels: list[tuple[str, str, int]] = []
    for key in ("classes", "listeClasses", "classeDEleve", "classe"):
        if key not in item:
            continue
        for entry in _elements(item.get(key)):
            if isinstance(entry, dict):
                label = _label(entry.get("L") or entry.get("label"), "")
                identifier = str(entry.get("N") or entry.get("id") or "")
                try:
                    kind = int(entry.get("G", 0))
                except (TypeError, ValueError):
                    kind = 0
                if label:
                    labels.append((label, identifier, kind))
            elif isinstance(entry, str) and entry.strip():
                labels.append((entry.strip(), "", 0))
    seen: set[tuple[str, str]] = set()
    unique: list[tuple[str, str, int]] = []
    for label, identifier, kind in labels:
        key = (_normalize_name(label), identifier)
        if key not in seen:
            seen.add(key)
            unique.append((label, identifier, kind))
    return unique


def _dedupe_records(records: list[StudentRef]) -> list[StudentRef]:
    seen: set[tuple[str, str, str]] = set()
    unique: list[StudentRef] = []
    for record in records:
        key = (
            record.student_id,
            _normalize_name(record.class_name),
            _normalize_name(record.name),
        )
        if key not in seen:
            seen.add(key)
            unique.append(record)
    return unique


def _date_naissance_item(item: dict[str, Any]) -> str:
    """Date de naissance ISO si `neLe` est exploitable, sinon chaine vide."""
    parsed = _parse_pronote_datetime(_value(item.get("neLe")))
    return parsed.date().isoformat() if parsed else ""


def _records_from_items(
    items: list[Any],
    *,
    fallback_class: str = "",
    fallback_class_id: str = "",
    source: str = "",
    strict: bool = False,
) -> list[StudentRef]:
    records: list[StudentRef] = []
    for item in items:
        if not isinstance(item, dict):
            if strict:
                raise RosterReadError(
                    "élément de listeRessources non exploitable",
                    champ="listeRessources",
                )
            continue
        kind = item.get("G")
        if kind is not None and str(kind) != "4":
            if strict:
                raise RosterReadError(
                    f"élément de roster de type G={kind} au lieu d'un élève",
                    champ="G",
                )
            continue
        student_id = item.get("N") or item.get("id")
        name = _label(item.get("L") or item.get("label") or item.get("name"), "")
        if not name:
            # Certaines instances omettent `L` : reconstruire depuis les
            # champs nominatifs sans rendre l'eleve invisible.
            nom = _label(item.get("nom"), "")
            prenom = _label(item.get("prenoms"), "")
            name = " ".join(part for part in (nom, prenom) if part).strip()
        if not student_id or not name:
            if strict:
                champ = "N" if not student_id else "L"
                raise RosterReadError(
                    "élève sans identifiant exploitable"
                    if champ == "N"
                    else "élève sans nom exploitable",
                    champ=champ,
                )
            continue
        labels = _item_class_labels(item)
        primary = next((label for label, _, kind in labels if kind == 1), "")
        if not primary:
            primary = next((label for label, _, _ in labels if label), "")
        primary_id = next(
            (identifier for label, identifier, _ in labels if label == primary),
            "",
        )
        records.append(
            StudentRef(
                name=name,
                student_id=str(student_id),
                class_name=primary or fallback_class,
                class_id=primary_id or fallback_class_id,
                source=source,
                date_naissance=_date_naissance_item(item),
                nom=_label(item.get("nom"), ""),
                prenom=_label(item.get("prenoms"), ""),
            )
        )
    return _dedupe_records(records)


def fetch_roster(
    client: Any, class_obj: Any, period: Any, *, kind: int = 1, strict: bool = False
) -> list[StudentRef]:
    class_id = _class_identifier(class_obj)
    if not class_id:
        if strict:
            raise RosterReadError("classe sans identifiant Pronote", champ="N")
        return []
    payload: dict[str, Any] = {"classe": {"N": class_id, "G": kind}}
    period_data = _period_payload(period)
    if period_data:
        payload["periode"] = period_data
    response = client.post("ListeRessources", ROSTER_TAB, payload)
    data = _response_data(response)
    items: list[Any] = []
    liste_presente = False
    for key in ("listeRessources", "ListeRessources"):
        if key not in data:
            continue
        liste_presente = True
        raw = data.get(key)
        items = _elements(raw)
        if items:
            break
        valeur = _value(raw)
        if strict and not (isinstance(valeur, list) and not valeur):
            raise RosterReadError(
                "listeRessources présente mais illisible", champ="listeRessources"
            )
    if strict and not liste_presente:
        raise RosterReadError(
            "réponse Pronote sans listeRessources", champ="listeRessources"
        )
    return _records_from_items(
        items,
        fallback_class=_class_label(class_obj),
        fallback_class_id=class_id,
        source=f"classe {_class_label(class_obj)}",
        strict=strict,
    )


def _week_ranges(day: dt.date) -> list[tuple[dt.date, dt.date]]:
    monday = day - dt.timedelta(days=day.weekday())
    end_day = day + dt.timedelta(days=SEARCH_WINDOW_DAYS)
    ranges: list[tuple[dt.date, dt.date]] = []
    for offset in range(SEARCH_WINDOW_WEEKS):
        start = monday + dt.timedelta(days=7 * offset)
        if start >= end_day:
            break
        ranges.append((start, start + dt.timedelta(days=6)))
    return ranges


def _week_number(client: Any, day: dt.date) -> Optional[int]:
    try:
        return int(client.get_week(day))
    except Exception:  # noqa: BLE001
        return None


def _build_timetable_payload(
    resource: dict[str, Any],
    *,
    tab: int,
    start: dt.date,
    end: dt.date,
    week: Optional[int] = None,
) -> dict[str, Any]:
    date_debut = {"_T": 7, "V": _pronote_date(start)}
    date_fin = {"_T": 7, "V": _pronote_date(end)}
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
    payload["Ressource"] = resource
    if week is None:
        payload["DateDebut"] = date_debut
        payload["DateFin"] = date_fin
    return payload


def _find_course_node(value: Any, depth: int = 0) -> Optional[tuple[str, Any]]:
    if depth > 3 or not isinstance(value, dict):
        return None
    for key in ("ListeCours", "listeCours"):
        if key in value:
            return key, value.get(key)
    for key, child in value.items():
        if "cours" in str(key).lower() and isinstance(child, (list, dict)):
            return str(key), child
    for child in value.values():
        if isinstance(child, dict):
            found = _find_course_node(child, depth + 1)
            if found is not None:
                return found
    return None


def _place_to_time(end_times: list[Any], place: int) -> Optional[dt.time]:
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
        label = _label(item.get("L") or item.get("label"), "")
        for fmt in ("%Hh%M", "%H:%M", "%H:%M:%S"):
            try:
                return dt.datetime.strptime(label, fmt).time()
            except ValueError:
                continue
    return None


def _lesson_from_raw(
    raw: dict[str, Any], seats: float, end_times: Optional[list[Any]] = None
) -> Optional[Lesson]:
    start = _parse_pronote_datetime(raw.get("DateDuCours"))
    if start is None:
        return None

    end = _parse_pronote_datetime(raw.get("DateDuCoursFin"))
    if end is None and end_times:
        try:
            place = int(raw.get("place"))
            duration = int(raw.get("duree"))
            end_place = (place % (len(end_times) - 1)) + duration - 1
            end_time = _place_to_time(end_times, end_place)
            if end_time is not None and end_time > start.time():
                end = start.replace(hour=end_time.hour, minute=end_time.minute)
        except (TypeError, ValueError):
            end = None
    if end is None:
        duration = raw.get("duree")
        try:
            if duration is not None and seats > 0:
                end = start + dt.timedelta(minutes=float(duration) / seats * 60)
        except (TypeError, ValueError):
            end = None

    subject = ""
    teachers: list[str] = []
    rooms: list[str] = []
    groups: list[str] = []
    for content in _elements(raw.get("ListeContenus")):
        if not isinstance(content, dict):
            continue
        label = _label(content.get("L") or content.get("label"), "")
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

    if _flag(raw.get("estRetenue")):
        subject = "Retenue"
    elif _flag(raw.get("estSortiePedagogique")):
        subject = "Sortie pedagogique"
    subject = subject or "Cours"

    return Lesson(
        start=start,
        end=end,
        subject=subject,
        teacher=", ".join(filter(None, teachers)),
        room=", ".join(filter(None, rooms)),
        group=", ".join(filter(None, groups)),
        canceled=_flag(raw.get("estAnnule")),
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


def _fetch_timetable(
    client: Any, student: StudentRef, day: dt.date, *, resource_kind: int = 4
) -> TimetableResult:
    """Emploi du temps d'un eleve (G=4) ou d'un professeur (G=3).

    Le compte vie scolaire peut refuser l'emploi du temps d'un adulte ; la
    passerelle le signale alors par un statut, jamais par une salle inventee.
    """
    resource = {"N": str(student.student_id), "G": resource_kind}
    seats = _seats_per_hour(client)
    try:
        general = client.func_options["dataSec"]["data"]["General"]
        end_times = _elements(general.get("ListeHeuresFin"))
    except Exception:  # noqa: BLE001
        end_times = []

    attempts: list[TimetableAttempt] = []
    for tab in TIMETABLE_TABS_IN_ORDER:
        for form in ("dates", "semaine"):
            collected: list[Lesson] = []
            for start, end in _week_ranges(day):
                number = _week_number(client, start) if form == "semaine" else None
                if form == "semaine" and number is None:
                    continue
                payload = _build_timetable_payload(
                    resource, tab=tab, start=start, end=end, week=number
                )
                try:
                    response = client.post("PageEmploiDuTemps", tab, payload)
                except Exception:
                    attempts.append(
                        TimetableAttempt(tab, form, "refused", detail="exception")
                    )
                    continue

                data = _response_data(response)
                if not data and isinstance(response, list):
                    data = {"ListeCours": response}
                course_node = _find_course_node(data)
                if course_node is None:
                    attempts.append(TimetableAttempt(tab, form, "no_liste"))
                    continue
                raw_value = course_node[1]
                raw_lessons = [
                    item for item in _elements(raw_value) if isinstance(item, dict)
                ]
                if not raw_lessons and isinstance(raw_value, dict):
                    if "DateDuCours" in raw_value:
                        raw_lessons = [raw_value]
                raw_lessons.sort(
                    key=lambda item: _parse_pronote_datetime(
                        item.get("DateDuCours")
                    )
                    or dt.datetime.min
                )
                if not raw_lessons:
                    attempts.append(TimetableAttempt(tab, form, "empty"))
                    continue

                lessons = [
                    lesson
                    for raw in raw_lessons
                    if (lesson := _lesson_from_raw(raw, seats, end_times)) is not None
                ]
                if not lessons:
                    attempts.append(
                        TimetableAttempt(
                            tab, form, "parse_error", count=len(raw_lessons)
                        )
                    )
                    continue
                lessons.sort(key=lambda item: item.start)
                in_window = [
                    lesson
                    for lesson in lessons
                    if day <= lesson.start.date() < day + dt.timedelta(days=SEARCH_WINDOW_DAYS)
                ]
                if not in_window:
                    attempts.append(
                        TimetableAttempt(
                            tab, form, "outside_window", count=len(lessons)
                        )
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
                return TimetableResult(
                    status="ok",
                    tab=tab,
                    lessons=sorted(unique.values(), key=lambda item: item.start),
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
    return TimetableResult(status=status, tab=None, attempts=attempts)


def _valeur_compat_student(champ: str, json_dict: dict[str, Any]) -> Any:
    """Valeur de remplacement minimale pour un champ `Student` absent."""
    if champ in {"entree", "neLe"}:
        # Date technique : elle sera remise a None apres l'initialisation pour
        # ne jamais inventer une date de naissance ou d'entree.
        return {"V": "01/01/1970"}
    if champ == "listeProjets":
        return {"V": []}
    if champ in {"nom", "prenoms"}:
        morceaux = str(json_dict.get("L") or "").split()
        if len(morceaux) == 1:
            return morceaux[0] if champ == "nom" else ""
        if morceaux and morceaux[0].isupper() and not morceaux[-1].isupper():
            return morceaux[0] if champ == "nom" else " ".join(morceaux[1:])
        return morceaux[-1] if champ == "nom" else " ".join(morceaux[:-1])
    if champ == "sexe":
        return ""
    return ""


def _install_pronotepy_compat() -> None:
    """Complete les champs optionnels omis par certaines instances Pronote.

    `StudentClass` exige `estResponsable`, et `Student` exige notamment
    `sexe`, `entree`, `neLe` et `listeProjets`. Une seule classe peut ainsi
    faire echouer toute une lecture. Le correctif ajoute uniquement les champs
    absents, journalise le chemin exact (`ParsingError.path`) et n'ecrit rien
    cote Pronote.
    """
    try:
        from pronotepy.dataClasses import (  # type: ignore[import-not-found]
            Student,
            StudentClass,
        )
        from pronotepy.exceptions import ParsingError  # type: ignore[import-not-found]
    except Exception:  # noqa: BLE001
        return

    if not getattr(StudentClass.__init__, "_pretgo_compat", False):
        original_class_init = StudentClass.__init__

        def compatible_class_init(
            self: Any, client: Any, json_dict: dict[str, Any]
        ) -> None:
            if isinstance(json_dict, dict) and "estResponsable" not in json_dict:
                json_dict = dict(json_dict)
                json_dict["estResponsable"] = False
            original_class_init(self, client, json_dict)

        compatible_class_init._pretgo_compat = True  # type: ignore[attr-defined]
        StudentClass.__init__ = compatible_class_init

    if getattr(Student.__init__, "_pretgo_compat", False):
        return
    original_student_init = Student.__init__

    def compatible_student_init(
        self: Any, client: Any, json_dict: dict[str, Any]
    ) -> None:
        if not isinstance(json_dict, dict):
            original_student_init(self, client, json_dict)
            return
        courant = dict(json_dict)
        remplis: set[str] = set()
        for _ in range(8):
            try:
                original_student_init(self, client, courant)
                if "neLe" in remplis:
                    self.date_of_birth = None
                if "entree" in remplis:
                    self.enrollment_date = None
                return
            except ParsingError as exc:
                chemin = tuple(getattr(exc, "path", ()) or ())
                if not chemin:
                    raise
                champ = chemin[0]
                if champ in remplis:
                    raise
                logger.warning(
                    "Compat pronotepy : champ Student absent %s (chemin=%s, "
                    "erreur=%r)\n%s",
                    champ,
                    chemin,
                    exc,
                    traceback.format_exc(),
                )
                courant[champ] = _valeur_compat_student(champ, courant)
                remplis.add(champ)
        original_student_init(self, client, courant)

    compatible_student_init._pretgo_compat = True  # type: ignore[attr-defined]
    Student.__init__ = compatible_student_init


def _load_config() -> _Config:
    """Base PretGo d'abord, variables d'environnement en repli."""
    config = load_effective_config()
    if config is None:
        raise PronoteNotConfigured(NOT_CONFIGURED_MESSAGE)
    return config


def _classify_connection_error(exc: Exception) -> PronoteUnavailable:
    """Traduit une erreur pronotepy en message fixe, sans donnee sensible."""
    name = type(exc).__name__
    text = str(exc).casefold()
    if name == "MFAError" or any(
        marker in text
        for marker in ("pin is required", "invalid pin", "device identifier")
    ):
        return PronoteMFAError(MFA_MESSAGE)
    if name in {"ENTLoginError", "CryptoError"} or any(
        marker in text
        for marker in (
            "identifiant",
            "password",
            "mot de passe",
            "credential",
            "authentification",
        )
    ):
        return PronoteAuthError(AUTH_REFUSED_MESSAGE)
    if name in {
        "ConnectionError",
        "ConnectTimeout",
        "ReadTimeout",
        "Timeout",
        "SSLError",
        "ProxyError",
    } or any(marker in text for marker in ("unable to connect", "timeout")):
        return PronoteUnavailable(UNREACHABLE_MESSAGE)
    return PronoteUnavailable(SERVER_ERROR_MESSAGE)


def build_client(
    config: Optional[_Config] = None, *, detailed: bool = False
) -> Any:
    """Ouvre une session Pronote vie scolaire, sans aucune ecriture.

    La tournee et les menus partagent cette meme connexion : PretGo reste le
    seul proprietaire des identifiants et de la session Pronote.
    ``detailed`` est reserve au bouton de test des reglages : il expose un
    message fixe et categorise, jamais l'exception brute de pronotepy.
    """
    if not pronote_enabled():
        raise PronoteUnavailable(PRONOTE_DISABLED_MESSAGE)
    config = config or _load_config()
    validate_config(config)
    try:
        import pronotepy  # type: ignore[import-not-found]
    except ImportError as exc:
        raise PronoteUnavailable(SERVER_ERROR_MESSAGE) from exc

    _install_pronotepy_compat()
    kwargs: dict[str, Any] = {}
    if config.account_pin:
        kwargs["account_pin"] = config.account_pin
    if config.device_name:
        kwargs["device_name"] = config.device_name

    try:
        client = pronotepy.VieScolaireClient(
            pronote_url=config.url,
            username=config.username,
            password=config.password,
            **kwargs,
        )
    except Exception as exc:  # noqa: BLE001
        if detailed:
            raise _classify_connection_error(exc) from exc
        raise PronoteUnavailable(UNAVAILABLE_MESSAGE) from exc

    if not getattr(client, "logged_in", False):
        if detailed:
            raise PronoteAuthError(AUTH_REFUSED_MESSAGE)
        raise PronoteUnavailable(UNAVAILABLE_MESSAGE)
    return client


def build_gateway(day: dt.date) -> PronoteGateway:
    """Cree une passerelle vie scolaire pour une journee, sans ecriture."""
    client = build_client()
    try:
        classes = list(getattr(client, "classes", []) or [])
    except Exception as exc:  # noqa: BLE001
        raise PronoteUnavailable(UNAVAILABLE_MESSAGE) from exc
    if not classes:
        raise PronoteUnavailable(UNAVAILABLE_MESSAGE)

    period = _pick_period(client, day)
    return PronoteGateway(
        classes=classes,
        class_kinds=_read_class_kinds(client),
        roster=lambda class_obj, kind: fetch_roster(
            client, class_obj, period, kind=kind
        ),
        timetable=lambda hit, target_day: _fetch_timetable(
            client, hit, target_day
        ),
        summarize=summarize_lessons,
        personnel=lambda: load_personnel(client),
        person_timetable=lambda person, target_day: _fetch_timetable(
            client,
            StudentRef(
                name=person.name,
                student_id=person.identifier,
                source="personnel",
            ),
            target_day,
            resource_kind=3,
        ),
    )


# --- Salles de l'etablissement (lecture seule) -----------------------------
# Pronote expose la liste des salles configurees dans les ressources de
# l'etablissement. Aucun endpoint n'est garanti selon les versions : on lit
# d'abord les parametres deja charges, puis, si besoin, une page de ressources.
# Aucune ecriture, aucune salle inventee : en cas d'echec on rend une liste
# vide avec un message francais, et l'ecran garde le catalogue deja vu.

ROOM_LIST_HINT = "salle"
ROOM_PAGE_FUNCTIONS = ("PageSalles", "PageRessources", "ListeRessources")
ROOM_EMPTY_MESSAGE = (
    "La liste complète des salles n'a pas pu être lue depuis Pronote. "
    "Les salles déjà vues dans les emplois du temps restent disponibles."
)


@dataclass
class RoomListResult:
    rooms: list[str] = field(default_factory=list)
    status: str = "unavailable"
    message: str = ROOM_EMPTY_MESSAGE


def _fold_label(value: Any) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    return "".join(char for char in text if not unicodedata.combining(char)).lower()


def _room_entry_name(entry: Any) -> str:
    if isinstance(entry, str):
        return " ".join(entry.split())
    if not isinstance(entry, dict):
        return ""
    for key in ("L", "nom", "libelle", "name"):
        value = entry.get(key)
        if isinstance(value, str) and value.strip():
            return " ".join(value.split())
    nested = entry.get("V")
    if isinstance(nested, dict):
        return _room_entry_name(nested)
    identifier = entry.get("N")
    if isinstance(identifier, str) and identifier.strip():
        return " ".join(identifier.split())
    return ""


def _collect_room_names(container: Any, out: set[str], depth: int = 0) -> None:
    if depth > 6:
        return
    for entry in _elements(container):
        name = _room_entry_name(entry)
        if name:
            out.add(name)
            continue
        if isinstance(entry, dict):
            for value in entry.values():
                if isinstance(value, (list, dict)):
                    _collect_room_names(value, out, depth + 1)


def _walk_room_lists(
    node: Any, out: set[str], hinted: bool = False, depth: int = 0
) -> None:
    if depth > 7:
        return
    if isinstance(node, list):
        if hinted:
            _collect_room_names(node, out)
        return
    if not isinstance(node, dict):
        return
    for key, value in node.items():
        is_room_key = ROOM_LIST_HINT in _fold_label(key)
        if (hinted or is_room_key) and isinstance(value, (list, dict)):
            _collect_room_names(value, out)
        if is_room_key and isinstance(value, dict):
            _walk_room_lists(value, out, True, depth + 2)
        elif isinstance(value, (list, dict)):
            _walk_room_lists(value, out, hinted, depth + 1)


def read_pronote_rooms(client: Any) -> RoomListResult:
    """Liste des salles configurees dans Pronote, en lecture stricte."""
    names: set[str] = set()
    params: Any = None
    try:
        params = getattr(client, "parametres_utilisateur", None)
    except Exception:  # noqa: BLE001
        params = None
    if params is not None:
        _walk_room_lists(params, names)
    if names:
        return RoomListResult(rooms=sorted(names), status="ok", message="")

    onglets = []
    if isinstance(params, dict):
        onglets = _elements(params.get("listeOnglets"))
    for onglet in onglets:
        if not isinstance(onglet, dict):
            continue
        if ROOM_LIST_HINT not in _fold_label(onglet.get("L")):
            continue
        number = onglet.get("N") if onglet.get("N") is not None else onglet.get("G")
        for function in ROOM_PAGE_FUNCTIONS:
            for payload in ({}, {"genreRessource": {"G": 17}}):
                try:
                    response = client.post(function, number, payload)
                except Exception:  # noqa: BLE001
                    continue
                data = _response_data(response)
                _walk_room_lists(data, names, True)
                if names:
                    return RoomListResult(rooms=sorted(names), status="ok", message="")

    return RoomListResult(status="empty", message=ROOM_EMPTY_MESSAGE)


def get_pronote_rooms() -> RoomListResult:
    """Ouvre une session en lecture seule et rend la liste des salles."""
    try:
        client = build_client()
    except PronoteUnavailable as exc:
        return RoomListResult(status="unavailable", message=str(exc))
    except Exception:  # noqa: BLE001
        return RoomListResult(status="unavailable", message=ROOM_EMPTY_MESSAGE)
    try:
        return read_pronote_rooms(client)
    except Exception:  # noqa: BLE001
        return RoomListResult(status="unavailable", message=ROOM_EMPTY_MESSAGE)
