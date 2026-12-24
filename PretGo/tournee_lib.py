#!/usr/bin/env python3
"""Logique reutilisable de la tournee PretGo/Pronote.

Ce module ne fait aucune impression, ne se connecte pas a Pronote et ne
modifie jamais la base PretGo : il lit les prets en SQLite ``ro`` et utilise
une passerelle Pronote injectee par l'appelant (CLI ou PretGo).

Contrat principal : :func:`run_tournee` renvoie un dict serialisable avec les
stops groupes par creneau/salle, les pauses, l'EPS, le personnel, les lignes a
verifier et les compteurs. :func:`run_report` renvoie la representation interne
``Report`` pour l'affichage texte de la CLI.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import json
import os
import re
import shutil
import sqlite3
import tempfile
import unicodedata
import zipfile
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, Iterator, Optional
from urllib.parse import quote

# Plafond de securite de la tournee. Le cout Pronote est d'une liste + d'un
# emploi du temps par CLASSE (pas par eleve) : 150 eleves representent au pire
# ~300 requetes, assez pour couvrir un gros etablissement sans laisser une base
# anormale lancer des centaines d'appels. ``--limit 0`` demande explicitement
# la liste complete.
SAFETY_LIMIT = 150
DEFAULT_LIMIT = SAFETY_LIMIT

# Ordre de visite de la tournee. ``heure_salle`` est le comportement
# historique (creneau, puis salle, puis nom). ``salle`` fait le tour salle par
# salle. ``urgence`` garde les creneaux mais met le retard le plus long en tete
# de chaque arret. ``etablissement`` lit le fichier de disposition decrit plus
# bas (zones ordonnees, salles rattachees). Aucune disposition d'etablissement
# n'est codee en dur : le fichier est le seul endroit qui la connait.
SORT_HEURE_SALLE = "heure_salle"
SORT_SALLE = "salle"
SORT_URGENCE = "urgence"
SORT_ETABLISSEMENT = "etablissement"
DEFAULT_SORT_MODE = SORT_HEURE_SALLE
SORT_MODES = (SORT_HEURE_SALLE, SORT_SALLE, SORT_URGENCE, SORT_ETABLISSEMENT)
SORT_LABELS = {
    SORT_HEURE_SALLE: "Créneau, puis salle",
    SORT_SALLE: "Salle, puis créneau",
    SORT_URGENCE: "Retard le plus long d'abord",
    SORT_ETABLISSEMENT: "Disposition de mon établissement",
}

# Fichier de disposition commun a tous les etablissements : meme schema JSON.
# Version 3 : chaque salle declare explicitement batiment, etage et numero.
# Les versions 1 et 2 restent lues sans perte, avec un repli sur la lecture
# historique du nom tant qu'aucun batiment n'est declare.
LAYOUT_VERSION = 3
SUPPORTED_LAYOUT_VERSIONS = (1, 2, 3)
LAYOUT_FILENAME = "etablissement.json"
LAYOUT_ENV_VAR = "PRETGO_ETABLISSEMENT_CONFIG"
# Cle unique dans la table ``parametres`` : la base PretGo est deja persistee,
# la disposition survit donc aux rebuilds Docker sans montage supplementaire.
LAYOUT_DB_KEY = "tournee_etablissement_json"
# Catalogue des salles deja lues dans Pronote. Il est distinct de la
# configuration : importer un JSON ne remplace jamais l'historique des salles.
ROOM_CATALOG_DB_KEY = "tournee_salles_connues_json"
ROOM_HISTORY_DAYS = 30
DEFAULT_ZONE_ID = "ZZ"
DEFAULT_ZONE_NAME = "Cas particuliers / ADMIN"
UNKNOWN_ROOM = "inconnue"

# Mode d'ordre a l'interieur d'une zone. Aucune regle n'est devinee : le mode
# est enregistre par zone et peut toujours etre change depuis la page.
ZONE_MODE_SIMPLE = "simple"
ZONE_MODE_ETAGE = "etage"
ZONE_MODE_MANUEL = "manuel"
ZONE_MODES = (ZONE_MODE_SIMPLE, ZONE_MODE_ETAGE, ZONE_MODE_MANUEL)
ZONE_MODE_LABELS = {
    ZONE_MODE_SIMPLE: "Numéro simple",
    ZONE_MODE_ETAGE: "Étage puis numéro",
    ZONE_MODE_MANUEL: "Ordre manuel",
}
PREFIX_ZONE_NAMES = {
    "L": "LOBEAU",
    "V": "VALLIN",
    "G": "GÉOMÈTRES",
}
# Prefills proposes par la migration : jamais appliques sans un clic explicite.
BUILDING_PREFIX_NAMES = {
    "L": "LOBEAU",
    "V": "VALLIN",
    "G": "GÉOMÈTRES",
}
SPECIAL_BUILDING_NAME = "Cas particuliers"
MAX_ROOM_FIELD_LENGTH = 40
# Décision de migration : « applied » ou « ignored ». Tant qu'elle est vide,
# les propositions restent visibles, même après un enregistrement anodin.
MIGRATION_DECISION_KEY = "tournee_migration_v3_decision"
MIGRATION_DECISIONS = ("applied", "ignored")

DEFAULT_HEURE_FIN_JOURNEE = "17:45"
DEFAULT_DUREE_ALERTE = "7"
DEFAULT_UNITE_ALERTE = "jours"
BACKUP_DB_MEMBER = "gestion_prets.db"
BACKUP_TEMP_PREFIX = "pretgo-tournee-"
DEFAULT_DB_CANDIDATES = (
    Path("PretGo") / "data" / "gestion_prets.db",
    Path("PretGo") / "docker-data" / "data" / "gestion_prets.db",
)
CSV_REQUIRED = ("nom", "prenom", "classe", "materiel", "date_pret")

# Libelles de cours qui ne sont pas de vrais cours : l'eleve est a la cantine
# ou en pause, on ne peut pas aller le chercher. Liste volontairement simple a
# completer si l'etablissement utilise d'autres libelles.
PAUSE_LABELS = (
    "pause meridienne",
    "pause",
    "repas",
    "interclasse",
    "cantine",
    "dejeuner",
    "diner",
    "temps libre",
)

# L'EPS se passe aux gymnases, hors du batiment : elle sort de la tournee.
EPS_LABELS = ("ed.physique", "ed physique", "education physique", "e.p.s")

# Plage horaire normale de la tournee : la journee entiere du lycee. Une
# plage personnalisee reste possible, mais c'est une option avancee : sans
# precision, on ne suppose jamais une demi-journee.
DEFAULT_DAY_START = dt.time(8, 0)
DEFAULT_DAY_END = dt.time(18, 0)

# Duree proposee pour une tournee. Elle ne cree aucun arret : elle sert a
# signaler qu'une salle change ou qu'un cours se termine pendant le parcours.
DEFAULT_TOURNEE_MINUTES = 45
TOURNEE_MINUTES_CHOICES = (30, 45, 60)
MODE_INSTANT = "instant"
MODE_WINDOW = "window"

# Cle de reglage (table ``parametres``) : lieu ou chercher la direction et les
# agents, qui n'ont pas de salle dans leur emploi du temps. Vide = « Sans
# salle », jamais une salle inventee.
FALLBACK_SETTING_KEY = "tournee_lieu_repli"
FALLBACK_LABEL = "Lieu de repli"
NO_FALLBACK_LABEL = "Sans salle"
NO_ROOM_LABEL = "Salle inconnue"
NO_KNOWN_PLACE = "Pas de lieu connu pour ce créneau"

# Libelles de salle des professeurs rencontres dans les emplois du temps.
# La comparaison ignore casse et accents ; aucune salle n'est devinee.
STAFF_ROOM_LABELS = (
    "salle des professeurs",
    "salle des profs",
    "salle des enseignants",
    "salle des maitres",
    "salle de reunion des professeurs",
)

# Un lieu qui peut etre hors de l'enceinte n'est jamais propose en deduction :
# Steven ne se deplace pas au-dela du lycee. Le libelle est cherche dans la
# salle indiquee par Pronote, jamais devine.
OUTSIDE_ROOM_LABELS = (
    "gymnase",
    "stade",
    "piscine",
    "exterieur",
    "city stade",
    "plein air",
    "dojo",
    "complexe sportif",
)

PERSONNEL_TAB = 131


class TourneeError(Exception):
    """Erreur lisible qui doit etre affichee sans trace Python."""


class DataError(TourneeError):
    """Fichier CSV, base PretGo ou sauvegarde .pretgo inexploitable."""


class LayoutError(TourneeError):
    """Fichier de disposition invalide ou operation de formulaire refusee."""


@dataclass
class Loan:
    person_key: str
    nom: str
    prenom: str
    classe: str
    materiel: list[str]
    date_pret: str
    overdue_hours: Optional[float] = None


@dataclass
class Student:
    key: str
    nom: str
    prenom: str
    classe: str
    materiel: list[str] = field(default_factory=list)
    dates_pret: list[str] = field(default_factory=list)
    overdue_hours: Optional[float] = None

    @property
    def name(self) -> str:
        return " ".join(part for part in (self.nom, self.prenom) if part).strip()


@dataclass
class Person:
    """Professeur ou personnel Pronote, pour les retards sans classe."""

    name: str
    kind: str = "personnel"  # ancienne categorie large : professeur/personnel
    function: str = ""  # libelle exact de fonction (onglet 131)
    category: str = "personnel"  # categorie normalisee
    label: str = "Personnel"  # categorie lisible
    priority: int = 0  # pour fusionner les doublons de listes
    source: str = ""  # liste d'origine, pour le diagnostic
    identifier: str = ""  # identifiant Pronote (N), pour l'emploi du temps adulte


@dataclass
class ClassState:
    status: str = "ok"
    roster: list[Any] = field(default_factory=list)
    timetable: Optional[Any] = None
    message: str = ""
    suggestions: list[str] = field(default_factory=list)


@dataclass
class RouteEntry:
    student: Student
    status: str
    lesson: Optional[Any] = None
    message: str = ""
    suggestions: list[str] = field(default_factory=list)
    candidates: list[str] = field(default_factory=list)
    matched_name: str = ""
    matched_kind: str = ""
    matched_category: str = ""
    matched_label: str = ""
    matched_function: str = ""
    # Lieu propose sans salle de cours : deduction (pause/EPS), salle des
    # professeurs ou lieu de repli du personnel. Jamais une salle inventee.
    recommended_room: str = ""
    recommendation: str = ""
    deduction: bool = False
    staff_room: bool = False
    # Mode instantane : la salle change (ou le cours se termine) avant la fin
    # de la tournee. Signale, jamais transforme en arret supplementaire.
    room_change: Optional[dict[str, str]] = None
    ends_before_tour: str = ""
    fallback: bool = False
    # Professeur ou personnel verse sous deux identifiants : la ligne garde
    # une trace de la fusion au lieu d'afficher deux arrets contradictoires.
    duplicate_note: str = ""


@dataclass
class Stop:
    start: dt.datetime
    end: Optional[dt.datetime]
    room: str
    entries: list[RouteEntry] = field(default_factory=list)


@dataclass
class Report:
    day: dt.date
    at: dt.time
    total_students: int
    selected_students: int
    stops: list[Stop]
    no_course: list[RouteEntry]
    unresolved: list[RouteEntry]
    pronote_requests: int
    # Personnes a retrouver sans aucune salle connue : elles ne disparaissent
    # ni de l'ecran ni de la feuille, aucune salle n'est inventee.
    sans_salle: list[RouteEntry] = field(default_factory=list)
    personnel: list[RouteEntry] = field(default_factory=list)
    off_pause: list[RouteEntry] = field(default_factory=list)
    off_eps: list[RouteEntry] = field(default_factory=list)
    sort_mode: str = DEFAULT_SORT_MODE
    day_start: Optional[dt.time] = None  # None = mode instantane (defaut)
    day_end: Optional[dt.time] = None
    mode: str = MODE_INSTANT
    tournee_minutes: int = DEFAULT_TOURNEE_MINUTES
    pause_notice: dict[str, Any] = field(default_factory=dict)
    # Toutes les salles lues dans les emplois du temps de la tournee, pas
    # seulement celles des eleves retenus. Sert a proposer les zones.
    rooms_seen: list[str] = field(default_factory=list)


@dataclass
class Zone:
    """Zone de l'etablissement, identifiee par un code et triee par ``ordre``.

    ``mode`` decide seulement de l'ordre des salles dans la zone : numero
    simple, etage puis numero, ou ordre manuel. Le tri par creneau reste
    prioritaire, car on ne peut pas passer apres la fin d'un cours.
    """

    id: str
    nom: str = ""
    ordre: int = 0
    mode: str = ZONE_MODE_SIMPLE


@dataclass
class RoomRule:
    """Rattachement d'un motif de salle (``L1*`` ou ``L120``) a une zone.

    ``batiment``, ``etage`` et ``numero`` sont declares explicitement, par
    saisie manuelle ou par paquet. Tant que ``batiment`` est vide, le tri
    retombe exactement sur l'ancienne lecture du nom.
    """

    motif: str
    zone: str
    ordre: Optional[int] = None
    batiment: str = ""
    etage: str = ""
    numero: str = ""


@dataclass
class Layout:
    """Disposition d'un etablissement, chargee depuis un fichier JSON."""

    etablissement: str = ""
    zones: dict[str, Zone] = field(default_factory=dict)
    rules: list[RoomRule] = field(default_factory=list)
    default_zone: str = DEFAULT_ZONE_ID
    default_name: str = DEFAULT_ZONE_NAME
    source: Optional[Path] = None
    signature: str = ""
    origin: str = ""
    version: int = LAYOUT_VERSION


@dataclass
class PronoteGateway:
    """Passerelle injectee : aucune dependance a whereis ou pronotepy ici.

    La CLI branche ces callables sur ``whereis`` ; PretGo pourra fournir les
    memes fonctions avec sa propre session Pronote, sans embarquer la CLI.
    """

    classes: list[Any]
    class_kinds: dict[str, int]
    roster: Callable[[Any, int], list[Any]]
    timetable: Callable[[Any, dt.date], Any]
    summarize: Callable[
        [list[Any], dt.datetime], tuple[list[Any], Any, list[Any]]
    ]
    personnel: Callable[[], tuple[list[Person], int]]
    # Emploi du temps d'un adulte (professeur), ressource Pronote G=3. Absent
    # si la passerelle ne le fournit pas : la tournee reste alors honnete.
    person_timetable: Optional[Callable[[Person, dt.date], Any]] = None


# ---------------------------------------------------------------------------
# PretGo : lecture seule
# ---------------------------------------------------------------------------


def _normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value or "")
    without_accents = "".join(
        char for char in decomposed if not unicodedata.combining(char)
    )
    return " ".join(without_accents.casefold().split())


def _label(value: Any, default: str = "") -> str:
    """Lit un libelle Pronote simple ou emboite (``{"V": {"L": ...}}``)."""
    if isinstance(value, str):
        return value.strip() or default
    if isinstance(value, dict):
        for key in ("L", "label", "name"):
            text = value.get(key)
            if isinstance(text, str) and text.strip():
                return text.strip()
        if "V" in value:
            return _label(value.get("V"), default)
        return default
    if value is None:
        return default
    return str(value).strip() or default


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


def _name_exact(query: str, name: str) -> bool:
    left = set(_normalize(query).split())
    right = set(_normalize(name).split())
    return bool(left) and left == right


def _dedupe_records(records: list[Any]) -> list[Any]:
    seen: set[tuple[str, str, str]] = set()
    unique: list[Any] = []
    for record in records:
        key = (
            str(getattr(record, "student_id", "") or ""),
            _normalize(str(getattr(record, "class_name", "") or "")),
            _normalize(str(getattr(record, "name", "") or "")),
        )
        if key not in seen:
            seen.add(key)
            unique.append(record)
    return unique


_CIVILITIES = {
    "m",
    "mme",
    "mlle",
    "mr",
    "mrs",
    "monsieur",
    "madame",
    "mademoiselle",
}


def _compact(value: str) -> str:
    return "".join(char for char in _normalize(value) if char.isalnum())


def _person_tokens(value: str) -> list[str]:
    text = _normalize(value).replace("#", " ")
    tokens: list[str] = []
    for raw in text.split():
        token = raw.strip(".,;:()")
        if token and token not in _CIVILITIES:
            tokens.append(token)
    return tokens


def _person_display(value: Any) -> str:
    text = _label(value, "").replace("#", " ")
    return " ".join(text.split())


_FUNCTION_CATEGORIES: dict[str, tuple[str, str, int]] = {
    "professeur": ("professeur", "Professeur", 80),
    "chef d'etablissement": (
        "personnel_de_direction",
        "Personnel de direction",
        100,
    ),
    "chef d'etablissement adjoint": (
        "personnel_de_direction",
        "Personnel de direction",
        100,
    ),
    "proviseur": ("personnel_de_direction", "Personnel de direction", 100),
    "proviseur adjoint": ("personnel_de_direction", "Personnel de direction", 100),
    "principal": ("personnel_de_direction", "Personnel de direction", 100),
    "principal adjoint": ("personnel_de_direction", "Personnel de direction", 100),
    "directeur": ("personnel_de_direction", "Personnel de direction", 100),
    "directrice": ("personnel_de_direction", "Personnel de direction", 100),
    "directeur adjoint": ("personnel_de_direction", "Personnel de direction", 100),
    "directrice adjointe": ("personnel_de_direction", "Personnel de direction", 100),
    "inspecteur": ("inspection", "Inspection", 95),
    "inspectrice": ("inspection", "Inspection", 95),
    "cpe": ("vie_scolaire", "Vie scolaire", 90),
    "assistant d'education": ("vie_scolaire", "Vie scolaire", 90),
    "aed": ("vie_scolaire", "Vie scolaire", 90),
    "aed tice": ("vie_scolaire", "Vie scolaire", 90),
    "aesh": ("aesh", "AESH", 88),
    "infirmier": ("sante", "Santé", 86),
    "infirmiere": ("sante", "Santé", 86),
    "infirmier(e)": ("sante", "Santé", 86),
    "psychologue": ("psychologue", "Psychologue", 86),
    "psychologue e.n.": ("psychologue", "Psychologue", 86),
    "documentaliste": ("documentaliste", "Documentaliste", 86),
    "enseignant referent": ("enseignant_referent", "Enseignant référent", 86),
    "enseignante referente": ("enseignant_referent", "Enseignant référent", 86),
    "secretaire": ("secretariat", "Secrétariat", 85),
    "gestionnaire": ("gestion", "Gestion", 85),
    "intendance": ("intendance", "Intendance", 85),
    "technicien de laboratoire": ("laboratoire", "Laboratoire", 84),
    "technicien informatique": ("informatique", "Informatique", 84),
    "assistant ingenieur": ("technique", "Technique", 84),
    "maintenance": ("maintenance", "Maintenance", 83),
    "electricien": ("maintenance", "Maintenance", 83),
    "peintre": ("maintenance", "Maintenance", 83),
    "plombier": ("maintenance", "Maintenance", 83),
    "cuisinier": ("cuisine", "Cuisine", 83),
    "aide cuisiniere": ("cuisine", "Cuisine", 83),
    "magasinier alimentaire": ("magasinage", "Magasinage", 83),
    "service general": ("agent", "Agent", 82),
    "loge": ("agent", "Agent", 82),
    "veilleur de nuit": ("agent", "Agent", 82),
}


def _staff_category(function: str) -> tuple[str, str, int]:
    """Traduit la fonction Pronote en categorie lisible, sans inventer."""
    key = _normalize(function)
    if not key:
        return "personnel", "Personnel", 10
    found = _FUNCTION_CATEGORIES.get(key)
    if found is not None:
        return found
    if key.startswith("intendant"):
        return "intendance", "Intendance", 85
    if key.startswith("inspect"):
        return "inspection", "Inspection", 95
    if key.startswith("infirmier"):
        return "sante", "Santé", 86
    if key.startswith("psychologue"):
        return "psychologue", "Psychologue", 86
    if key.startswith("chef d'etablissement") or key.startswith("proviseur"):
        return "personnel_de_direction", "Personnel de direction", 100
    return "personnel", "Personnel", 10


def _person_category_text(label: str, function: str) -> str:
    """Categorie lisible, suivie du libelle exact s'il apporte une precision."""
    readable = label or "Personnel"
    if function and _normalize(function) != _normalize(readable):
        return f"{readable} — {function}"
    return readable


def _person_summary(person: Person) -> str:
    return f"{person.name} ({_person_category_text(person.label, person.function)})"


def _person_identity(value: str) -> tuple[str, str]:
    tokens = _person_tokens(value)
    if not tokens:
        return "", ""
    return _compact(" ".join(tokens[:-1])), _compact(tokens[-1])


def _same_person_label(left: str, right: str) -> bool:
    """Reconnait ``M. MARTIN E.`` et ``M. MARTIN Eric`` comme la meme personne."""
    if _compact(left) == _compact(right):
        return True
    left_surname, left_given = _person_identity(left)
    right_surname, right_given = _person_identity(right)
    if not left_surname or not right_surname or left_surname != right_surname:
        return False
    if not left_given or not right_given:
        return False
    if len(left_given) == 1:
        return right_given.startswith(left_given)
    if len(right_given) == 1:
        return left_given.startswith(right_given)
    return False


def _merge_person(people: list[Person], candidate: Person) -> None:
    """Fusionne les doublons en gardant la categorie la plus precise."""
    for index, existing in enumerate(people):
        if not _same_person_label(existing.name, candidate.name):
            continue
        if candidate.priority > existing.priority or (
            candidate.priority == existing.priority
            and not existing.function
            and candidate.function
        ):
            people[index] = candidate
            if not candidate.identifier:
                candidate.identifier = existing.identifier
        elif candidate.identifier and not existing.identifier:
            existing.identifier = candidate.identifier
        return
    people.append(candidate)


def _person_matches(student: Student, person: Person) -> bool:
    """Nom de famille exact + initiale (ou prenom) exacte.

    Pronote affiche souvent ``M. DORN D.`` : le prenom n'est qu'une initiale.
    On ne rapproche donc jamais un seul nom de famille sans initiale coherente.
    """
    surname_tokens = _person_tokens(student.nom)
    label_tokens = _person_tokens(person.name)
    if not surname_tokens or len(label_tokens) <= len(surname_tokens):
        return False
    head = label_tokens[: len(surname_tokens)]
    if [_compact(token) for token in head] != [
        _compact(token) for token in surname_tokens
    ]:
        return False
    rest = label_tokens[len(surname_tokens) :]
    falls = _compact(student.prenom)
    if not falls:
        return True
    candidate = _compact(rest[0])
    if not candidate:
        return False
    if len(candidate) == 1:
        return falls.startswith(candidate)
    return (
        candidate == falls
        or candidate.startswith(falls)
        or falls.startswith(candidate)
    )


def _match_personnel(student: Student, people: list[Person]) -> list[Person]:
    matches: list[Person] = []
    for person in people:
        if not _person_matches(student, person):
            continue
        if any(_same_person_label(existing.name, person.name) for existing in matches):
            continue
        matches.append(person)
    return matches


def _person_key_text(value: str) -> str:
    """Nom compact pour comparer deux fiches de la meme personne."""
    return "".join(_person_tokens(value))


def _entry_person_key(entry: RouteEntry) -> Optional[tuple[str, str]]:
    """Identite d'une personne pour fusionner ses doublons d'identifiant.

    Deux fiches PretGo (``DORN Daniel`` et ``#DORN``) qui pointent vers le
    meme personnel Pronote partagent la meme cle. Les eleves d'une vraie
    classe ne sont jamais fusionnes entre eux.
    """
    if entry.matched_name:
        return ("personnel", _person_key_text(entry.matched_name))
    if entry.status in (
        "personnel",
        "personnel_ambigue",
        "classe_inconnue",
        "classe_introuvable",
    ):
        name = _person_key_text(entry.student.name)
        return ("nom", name) if name else None
    return None


def _display_score(entry: RouteEntry) -> tuple[int, int, int, int]:
    """Garde de preference la fiche qui a un cours et un nom complet lisible."""
    name = entry.student.name
    return (
        1 if entry.lesson is not None else 0,
        0 if "#" in name else 1,
        len(_person_tokens(name)),
        len(name),
    )


def _merge_duplicate_entry(first: RouteEntry, second: RouteEntry) -> RouteEntry:
    """Une seule ligne par personne : materiels repris, doublon signale."""
    preferred, other = first, second
    if _display_score(second) > _display_score(first):
        preferred, other = second, first
    # La fiche gardee donne le nom lisible ; l'autre apporte son materiel.
    student = preferred.student
    for item in other.student.materiel:
        if item and item not in student.materiel:
            student.materiel.append(item)
    for date in other.student.dates_pret:
        if date and date not in student.dates_pret:
            student.dates_pret.append(date)
    overdue = [
        value
        for value in (student.overdue_hours, other.student.overdue_hours)
        if value is not None
    ]
    if overdue:
        student.overdue_hours = max(overdue)
    merged = replace(preferred, student=student)

    labels: list[str] = []
    for candidate in (first, second):
        name = " ".join(candidate.student.name.split())
        if name and name != " ".join(merged.student.name.split()) and name not in labels:
            labels.append(name)
    if labels:
        merged.duplicate_note = (
            "Doublon d'identifiant : " + ", ".join(labels) + " fusionné."
        )
    return merged


def _family_name(name: str) -> str:
    tokens = _person_tokens(name)
    return tokens[0] if tokens else ""


def _single_token_name(entry: RouteEntry) -> str:
    """``#DORN`` : un seul mot, souvent un identifiant saisi sans prenom."""
    tokens = _person_tokens(entry.student.name)
    return tokens[0] if len(tokens) == 1 else ""


def _same_place(first: RouteEntry, second: RouteEntry) -> bool:
    """Deux lignes ne sont un doublon que si elles decrivent le meme lieu.

    Un professeur peut legitimement avoir deux cours a deux endroits dans la
    journee : ces deux arrets restent, seul le meme cours saisi deux fois est
    fusionne.
    """
    if first.lesson is None or second.lesson is None:
        return True
    return (
        first.lesson.start == second.lesson.start
        and first.lesson.end == second.lesson.end
        and _normalize(first.lesson.room or "")
        == _normalize(second.lesson.room or "")
    )


def _dedupe_person_entries(entries: list[RouteEntry]) -> list[RouteEntry]:
    """Fusionne les doublons d'identifiant avant de creer les arrets.

    Meme professeur sous deux formes : une seule ligne, jamais deux arrets
    distincts ni deux salles contradictoires. Un nom seul (``#DORN``) n'est
    rapproche que s'il ne correspond qu'a une seule personne de la tournee.
    """
    kept: list[RouteEntry] = []
    by_key: dict[tuple[str, str], int] = {}
    for entry in entries:
        key = _entry_person_key(entry)
        if key is not None and key in by_key:
            existing = kept[by_key[key]]
            if _same_place(existing, entry):
                kept[by_key[key]] = _merge_duplicate_entry(existing, entry)
                continue
        if key is not None:
            by_key[key] = len(kept)
        kept.append(entry)

    merged_indexes: set[int] = set()
    for index, entry in enumerate(kept):
        if index in merged_indexes or entry.matched_name or entry.lesson is not None:
            continue
        # Un eleve sans cours n'est jamais rapproche d'un adulte du meme nom :
        # seules les fiches sans classe exploitable peuvent etre un identifiant.
        if entry.status not in (
            "personnel",
            "personnel_ambigue",
            "classe_inconnue",
            "classe_introuvable",
        ):
            continue
        surname = _single_token_name(entry)
        if not surname:
            continue
        candidates = [
            other_index
            for other_index, other in enumerate(kept)
            if other_index != index
            and other_index not in merged_indexes
            and _family_name(other.student.name) == surname
            and len(_person_tokens(other.student.name)) > 1
        ]
        # Plusieurs personnes portent ce nom : aucun rapprochement au hasard.
        if len(candidates) != 1:
            continue
        target = candidates[0]
        kept[target] = _merge_duplicate_entry(kept[target], entry)
        merged_indexes.add(index)
    return [
        entry for index, entry in enumerate(kept) if index not in merged_indexes
    ]


def load_personnel(client: Any) -> tuple[list[Person], int]:
    """Charge professeurs (login) et personnels (onglet 131), en lecture seule."""
    people: list[Person] = []
    if client is None:
        return people, 0

    try:
        ressource = client.parametres_utilisateur["dataSec"]["data"]["ressource"]
        teachers = list((ressource.get("listeProfesseurs") or {}).get("V") or [])
    except Exception:  # noqa: BLE001
        teachers = []

    def add(
        name_value: Any,
        *,
        kind: str,
        category: str,
        label: str,
        priority: int,
        function: str = "",
        source: str = "",
        identifier: str = "",
    ) -> None:
        name = _person_display(name_value)
        if not name:
            return
        _merge_person(
            people,
            Person(
                name=name,
                kind=kind,
                function=function,
                category=category,
                label=label,
                priority=priority,
                source=source,
                identifier=identifier,
            ),
        )

    for item in teachers:
        if not isinstance(item, dict):
            continue
        try:
            kind = int(item.get("G") or 0)
        except (TypeError, ValueError):
            kind = 0
        if kind == 3:
            add(
                item.get("L"),
                kind="professeur",
                category="professeur",
                label="Professeur",
                priority=80,
                source="listeProfesseurs",
                identifier=str(item.get("N") or "").strip(),
            )

    requests = 0
    try:
        response = client.post(
            "ListeRessourcesPourCommunication",
            PERSONNEL_TAB,
            {"onglet": {"N": 0, "G": 34}},
        )
        requests = 1
        data = (response.get("dataSec") or {}).get("data") or {}
        staff = list(
            (data.get("listeRessourcesPourCommunication") or {}).get("V") or []
        )
    except Exception:  # noqa: BLE001
        requests = 1
        staff = []

    for item in staff:
        if not isinstance(item, dict):
            continue
        function = _person_display(item.get("fonction"))
        category, label, priority = _staff_category(function)
        add(
            item.get("L"),
            kind="professeur" if category == "professeur" else "personnel",
            function=function,
            category=category,
            label=label,
            priority=priority,
            source="communication",
            identifier=str(item.get("N") or "").strip(),
        )
    return people, requests


def _lesson_exclusion(lesson: Any) -> str:
    subject = _normalize(lesson.subject)
    if not subject:
        return ""
    if any(label in subject for label in PAUSE_LABELS):
        return "pause"
    tokens = subject.replace(".", " ").replace("-", " ").split()
    if any(label in subject for label in EPS_LABELS) or "eps" in tokens:
        return "eps"
    return ""


def _truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "vrai", "oui", "yes")
    return False


def _parse_datetime(value: Any) -> Optional[dt.datetime]:
    if value is None:
        return None
    text = str(value).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def _parse_precise_date(value: Any, heure_fin: str) -> Optional[dt.datetime]:
    text = str(value or "").strip()[:10]
    if not text:
        return None
    try:
        day = dt.date.fromisoformat(text)
    except ValueError:
        try:
            day = dt.datetime.strptime(text, "%d/%m/%Y").date()
        except ValueError:
            return None
    try:
        hour, minute = (int(part) for part in heure_fin.split(":", 1))
        if not (0 <= hour < 24 and 0 <= minute < 60):
            raise ValueError
    except (TypeError, ValueError):
        hour, minute = 17, 45
    return dt.datetime.combine(day, dt.time(hour, minute))


def _retour_theorique(
    *,
    date_emprunt: Any,
    duree_heures: Any,
    duree_jours: Any,
    date_retour_prevue: Any,
    duree_defaut: float,
    unite_defaut: str,
    heure_fin: str,
) -> Optional[dt.datetime]:
    """Meme echeance que calcul_depassement_heures() de PretGo."""
    depart = _parse_datetime(date_emprunt)
    if depart is None:
        return None

    if date_retour_prevue:
        precise = _parse_precise_date(date_retour_prevue, heure_fin)
        if precise is not None:
            return precise

    if duree_heures is not None:
        try:
            return depart + dt.timedelta(hours=float(duree_heures))
        except (TypeError, ValueError):
            return None
    if duree_jours is not None:
        try:
            return depart + dt.timedelta(days=float(duree_jours))
        except (TypeError, ValueError):
            return None
    if unite_defaut == "heures":
        return depart + dt.timedelta(hours=duree_defaut)
    return depart + dt.timedelta(days=duree_defaut)


def _db_uri(path: Path) -> str:
    """URI SQLite en lecture seule, compatible Windows et POSIX."""
    absolute = path.resolve().as_posix()
    return "file:" + quote(absolute, safe="/:") + "?mode=ro"


@contextmanager
def _open_pretgo_backup(
    path: Path, *, temp_parent: Optional[Path] = None
) -> Iterator[Path]:
    """Extrait uniquement la base d'une sauvegarde .pretgo de PretGo.

    Le .pretgo est le ZIP produit par PretGo : la base SQLite est à la racine
    sous le nom ``gestion_prets.db``. Les images et documents ne sont jamais
    extraits. Le dossier temporaire est supprimé à la sortie, même en erreur.
    """
    if not path.is_file():
        raise DataError(f"Sauvegarde PretGo introuvable : {path}")

    try:
        archive = zipfile.ZipFile(path, "r")
    except (zipfile.BadZipFile, OSError) as exc:
        raise DataError(
            f"Sauvegarde PretGo corrompue ou illisible : {path}"
        ) from exc

    with archive:
        infos = [
            info
            for info in archive.infolist()
            if info.filename == BACKUP_DB_MEMBER
        ]
        if not infos:
            raise DataError(
                "Sauvegarde PretGo invalide : "
                f"{BACKUP_DB_MEMBER} absent de l'archive."
            )
        if len(infos) > 1:
            raise DataError(
                "Sauvegarde PretGo invalide : "
                f"plusieurs entrées {BACKUP_DB_MEMBER}."
            )
        info = infos[0]
        if info.is_dir():
            raise DataError(
                "Sauvegarde PretGo invalide : "
                f"{BACKUP_DB_MEMBER} n'est pas un fichier."
            )

        with tempfile.TemporaryDirectory(
            prefix=BACKUP_TEMP_PREFIX,
            dir=str(temp_parent) if temp_parent else None,
        ) as temp_dir:
            # Le chemin cible est toujours fixe : aucun nom d'entrée de
            # l'archive n'est utilisé pour construire un chemin d'extraction.
            target = Path(temp_dir) / BACKUP_DB_MEMBER
            try:
                with archive.open(info, "r") as source, target.open(
                    "wb"
                ) as destination:
                    shutil.copyfileobj(source, destination, length=1024 * 1024)
            except (
                zipfile.BadZipFile,
                EOFError,
                NotImplementedError,
                OSError,
                RuntimeError,
            ) as exc:
                raise DataError(
                    "Extraction de la sauvegarde PretGo impossible : "
                    f"{type(exc).__name__}."
                ) from exc
            try:
                with target.open("rb") as db_file:
                    header = db_file.read(16)
            except OSError as exc:
                raise DataError(
                    "Lecture de la sauvegarde PretGo impossible : "
                    f"{type(exc).__name__}."
                ) from exc
            if header != b"SQLite format 3\x00":
                raise DataError(
                    "Sauvegarde PretGo invalide : "
                    f"{BACKUP_DB_MEMBER} n'est pas une base SQLite."
                )
            yield target


def default_db_path() -> Path:
    """Trouve la base PretGo sans supposer un chemin de deploiement unique."""
    for env_name in ("PRETGO_DB_PATH", "PRETGO_DB"):
        value = os.environ.get(env_name)
        if value:
            return Path(value).expanduser()

    data_env = os.environ.get("PRETGO_DATA_PATH")
    if data_env:
        return Path(data_env).expanduser() / "gestion_prets.db"

    # Le module vit dans PretGo/ : la racine du depot est son parent.
    repo = Path(__file__).resolve().parents[1]
    candidates = [repo / item for item in DEFAULT_DB_CANDIDATES]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return candidates[0]


def _setting(conn: sqlite3.Connection, key: str, default: str) -> str:
    try:
        row = conn.execute(
            "SELECT valeur FROM parametres WHERE cle = ?", (key,)
        ).fetchone()
    except sqlite3.Error:
        return default
    return str(row[0]) if row and row[0] is not None else default


def _setting_float(conn: sqlite3.Connection, key: str, default: float) -> float:
    try:
        value = float(_setting(conn, key, str(default)))
    except (TypeError, ValueError):
        return default
    return value if value >= 0 else default


def read_fallback_place(db_path: Optional[Path | str]) -> str:
    """Lieu de repli du personnel, lu sans ecrire dans la base PretGo."""
    if not db_path:
        return ""
    path = Path(str(db_path)).expanduser()
    if not path.is_file():
        return ""
    try:
        conn = sqlite3.connect(_db_uri(path), uri=True)
    except sqlite3.Error:
        return ""
    try:
        conn.execute("PRAGMA query_only = ON")
        value = _setting(conn, FALLBACK_SETTING_KEY, "")
    except sqlite3.Error:
        return ""
    finally:
        conn.close()
    return " ".join(str(value or "").split())


def _split_materiel(value: str) -> list[str]:
    text = " ".join((value or "").split())
    if not text:
        return ["(non précisé)"]
    # Les prêts multi-objets sont enregistrés avec " + " par PretGo.
    parts = [part.strip() for part in text.split(" + ") if part.strip()]
    return parts or [text]


def read_pretgo_loans(path: Path, now: dt.datetime) -> list[Loan]:
    """Lit les prets ouverts en retard, sans ecrire dans la base.

    Un pret sans echeance (type « aucune » ou longue duree) ne cree jamais de
    ligne de tournee : la page reste une liste de retards. Si l'eleve est deja
    retenu pour un vrai retard, son materiel sans echeance s'ajoute a sa ligne,
    sans heures de retard ni `retard_heures` cote FabBoard.
    """
    if not path.is_file():
        raise DataError(f"Base PretGo introuvable : {path}")

    try:
        conn = sqlite3.connect(_db_uri(path), uri=True)
    except sqlite3.Error as exc:
        raise DataError(f"Base PretGo illisible : {type(exc).__name__}") from exc

    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only = ON")
        duree_defaut = _setting_float(
            conn, "duree_alerte_defaut", float(DEFAULT_DUREE_ALERTE)
        )
        unite_defaut = _setting(conn, "duree_alerte_unite", DEFAULT_UNITE_ALERTE)
        heure_fin = _setting(conn, "heure_fin_journee", DEFAULT_HEURE_FIN_JOURNEE)

        # Bases anciennes (sauvegardes .pretgo) : la colonne peut manquer.
        colonnes = {
            str(info["name"])
            for info in conn.execute("PRAGMA table_info(prets)").fetchall()
        }
        type_expr = "p.type_duree" if "type_duree" in colonnes else "''"
        rows = conn.execute(
            f"""
            SELECT p.id AS pret_id, p.personne_id, p.descriptif_objets,
                   p.date_emprunt, p.duree_pret_heures, p.duree_pret_jours,
                   p.date_retour_prevue, {type_expr} AS type_duree,
                   p.classe_snapshot,
                   pe.nom, pe.prenom, pe.classe AS personne_classe
            FROM prets p
            JOIN personnes pe ON pe.id = p.personne_id
            WHERE IFNULL(p.retour_confirme, 0) = 0
            ORDER BY p.date_emprunt ASC
            """
        ).fetchall()

        items_by_loan: dict[int, list[sqlite3.Row]] = {}
        try:
            item_rows = conn.execute(
                "SELECT pret_id, description, retour_confirme "
                "FROM pret_materiels ORDER BY id"
            ).fetchall()
            for item in item_rows:
                items_by_loan.setdefault(int(item["pret_id"]), []).append(item)
        except sqlite3.Error:
            items_by_loan = {}

        prepares: list[tuple[sqlite3.Row, list[str], bool, float | None]] = []
        for row in rows:
            # Meme regle que retard_pret() / pret_sans_echeance().
            sans_echeance = str(row["type_duree"] or "").strip().lower() in (
                "aucune", "longue_duree",
            )
            overdue_hours: float | None = None
            if not sans_echeance:
                echeance = _retour_theorique(
                    date_emprunt=row["date_emprunt"],
                    duree_heures=row["duree_pret_heures"],
                    duree_jours=row["duree_pret_jours"],
                    date_retour_prevue=row["date_retour_prevue"],
                    duree_defaut=duree_defaut,
                    unite_defaut=unite_defaut,
                    heure_fin=heure_fin,
                )
                if echeance is None or now <= echeance:
                    continue
                overdue_hours = (now - echeance).total_seconds() / 3600.0

            items = items_by_loan.get(int(row["pret_id"]), [])
            if items:
                open_items = [
                    item
                    for item in items
                    if not _truthy(item["retour_confirme"])
                ]
                if not open_items:
                    # Pret parent encore ouvert mais tous ses objets sont rendus.
                    continue
                materiel = [
                    str(item["description"]).strip()
                    for item in open_items
                    if str(item["description"] or "").strip()
                ] or _split_materiel(str(row["descriptif_objets"] or ""))
            else:
                materiel = _split_materiel(str(row["descriptif_objets"] or ""))

            prepares.append((row, materiel, sans_echeance, overdue_hours))

        # Une ligne de tournee = un vrai retard. Le materiel sans echeance ne
        # s'ajoute qu'aux eleves deja retenus, pour ne pas gonfler les retards.
        retenus = {
            row["personne_id"]
            for row, _, sans_echeance, _ in prepares
            if not sans_echeance
        }
        loans: list[Loan] = []
        for row, materiel, sans_echeance, overdue_hours in prepares:
            if sans_echeance and row["personne_id"] not in retenus:
                continue
            classe = str(
                row["classe_snapshot"] or row["personne_classe"] or ""
            ).strip()
            loans.append(
                Loan(
                    person_key=f"pretgo:{row['personne_id']}",
                    nom=str(row["nom"] or "").strip(),
                    prenom=str(row["prenom"] or "").strip(),
                    classe=classe,
                    materiel=materiel,
                    date_pret=str(row["date_emprunt"] or "").strip(),
                    overdue_hours=overdue_hours,
                )
            )
        return loans
    except sqlite3.Error as exc:
        raise DataError(f"Lecture PretGo impossible : {type(exc).__name__}") from exc
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# CSV de repli
# ---------------------------------------------------------------------------


def _header_key(value: str) -> str:
    text = unicodedata.normalize("NFKD", value or "")
    ascii_text = "".join(char for char in text if not unicodedata.combining(char))
    return "".join(
        char if char.isalnum() else "_" for char in ascii_text.casefold()
    ).strip("_")


def _read_csv_text(path: Path) -> str:
    if not path.is_file():
        raise DataError(f"Fichier CSV introuvable : {path}")
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise DataError(f"Fichier CSV illisible : {path}") from exc
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise DataError(f"Fichier CSV illisible (encodage) : {path}")


def read_csv_loans(path: Path) -> list[Loan]:
    """Lit le repli CSV : nom, prenom, classe, materiel, date de pret."""
    text = _read_csv_text(path)
    first_line = next((line for line in text.splitlines() if line.strip()), "")
    delimiter = max((";", "\t", ","), key=first_line.count)
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    if not reader.fieldnames:
        raise DataError("CSV vide : en-tete attendu.")
    headers = {_header_key(name): name for name in reader.fieldnames}
    aliases = {
        "date_de_pret": "date_pret",
        "date_emprunt": "date_pret",
        "date_de_emprunt": "date_pret",
        "materiel_pret": "materiel",
    }
    canonical = {aliases.get(key, key): source for key, source in headers.items()}
    missing = [key for key in CSV_REQUIRED if key not in canonical]
    if missing:
        raise DataError(
            "Colonnes CSV manquantes : "
            + ", ".join(missing)
            + " (attendu : nom, prenom, classe, materiel, date de pret)."
        )

    loans: list[Loan] = []
    for line_no, row in enumerate(reader, start=2):
        def value(key: str) -> str:
            return str(row.get(canonical[key], "") or "").strip()

        nom, prenom = value("nom"), value("prenom")
        if not nom and not prenom:
            continue
        if not nom or not prenom:
            raise DataError(f"Ligne {line_no} : nom et prenom sont obligatoires.")
        classe = value("classe")
        materiel = _split_materiel(value("materiel"))
        date_pret = value("date_pret")
        loans.append(
            Loan(
                person_key=(
                    "csv:"
                    + _normalize(nom)
                    + ":"
                    + _normalize(prenom)
                    + ":"
                    + _normalize(classe)
                ),
                nom=nom,
                prenom=prenom,
                classe=classe,
                materiel=materiel,
                date_pret=date_pret,
            )
        )
    return loans


# ---------------------------------------------------------------------------
# Aggregation des prets par eleve
# ---------------------------------------------------------------------------


def aggregate_loans(loans: list[Loan]) -> list[Student]:
    by_key: dict[str, Student] = {}
    for loan in loans:
        student = by_key.get(loan.person_key)
        if student is None:
            student = Student(
                key=loan.person_key,
                nom=loan.nom,
                prenom=loan.prenom,
                classe=loan.classe,
            )
            by_key[loan.person_key] = student
        for item in loan.materiel:
            if item and item not in student.materiel:
                student.materiel.append(item)
        if loan.date_pret and loan.date_pret not in student.dates_pret:
            student.dates_pret.append(loan.date_pret)
        if loan.overdue_hours is not None:
            student.overdue_hours = max(
                student.overdue_hours or 0.0, loan.overdue_hours
            )
    students = list(by_key.values())
    students.sort(
        key=lambda item: (
            _normalize(item.classe),
            _normalize(item.nom),
            _normalize(item.prenom),
            item.key,
        )
    )
    return students


# ---------------------------------------------------------------------------
# Pronote : passerelle injectee par la CLI ou par PretGo
# ---------------------------------------------------------------------------


def _class_state(
    student: Student,
    ctx: PronoteGateway,
    states: dict[str, ClassState],
) -> ClassState:
    class_name = student.classe.strip()
    if not class_name:
        return ClassState(status="classe_inconnue", message="classe inconnue")

    key = _normalize(class_name)
    cached = states.get(key)
    if cached is not None:
        return cached

    exact_classes = _exact_classes(ctx.classes, class_name)
    if not exact_classes:
        # Aucun prefixe, sous-chaine ni similarite ici : un code 999 ne doit
        # jamais etre rapproche d'une classe 919A par exemple.
        state = ClassState(
            status="classe_introuvable",
            message=(
                "classe introuvable dans Pronote "
                f"(code demandé : {class_name})"
            ),
        )
        states[key] = state
        return state
    if len(exact_classes) > 1:
        state = ClassState(
            status="classe_ambigue",
            message=(
                "plusieurs classes portent exactement "
                f"le code {class_name}"
            ),
        )
        states[key] = state
        return state

    class_obj = exact_classes[0]

    label = _class_label(class_obj)
    identifier = _class_identifier(class_obj)
    key = identifier or _normalize(label)
    cached = states.get(key)
    if cached is not None:
        states[_normalize(class_name)] = cached
        return cached

    try:
        kind = int(ctx.class_kinds.get(identifier, 1)) if identifier else 1
    except (TypeError, ValueError):
        kind = 1
    try:
        roster = ctx.roster(class_obj, kind)
    except Exception as exc:  # noqa: BLE001
        state = ClassState(
            status="liste_indisponible",
            message=f"liste de classe indisponible ({type(exc).__name__})",
        )
        states[_normalize(class_name)] = state
        states[key] = state
        return state

    state = ClassState(status="ok", roster=roster)
    states[_normalize(class_name)] = state
    states[key] = state
    return state


def _student_match(
    student: Student, state: ClassState
) -> tuple[Optional[Any], list[Any], list[Any]]:
    """Retourne (eleve exact, doublons exacts, suggestions sures).

    Seul un nom complet exact, unique, peut etre retenu. Une ressemblance,
    meme avec le bon nom de famille, ne suffit jamais a placer un eleve dans
    un cours. Les suggestions ne servent qu'a la lecture.
    """
    exact = _dedupe_records(
        [
            record
            for record in state.roster
            if _name_exact(student.name, record.name)
        ]
    )
    if len(exact) == 1:
        return exact[0], exact, []
    if len(exact) > 1:
        return None, exact, []
    return None, [], _same_surname_suggestions(state.roster, student, limit=3)


def _exact_classes(classes: list[Any], code: str) -> list[Any]:
    """Classes dont le libelle est exactement le code demande."""
    target = _normalize(code)
    if not target:
        return []
    return [
        class_obj
        for class_obj in classes
        if _normalize(_class_label(class_obj)) == target
    ]


def _same_surname_suggestions(
    records: list[Any], student: Student, *, limit: int = 3
) -> list[Any]:
    """Suggestions fortes : meme nom de famille exact, jamais un choix."""
    surname_tokens = set(_normalize(student.nom).split())
    if not surname_tokens:
        return []
    matches = [
        record
        for record in records
        if surname_tokens <= set(_normalize(record.name).split())
    ]
    return _dedupe_records(matches)[:limit]


def _fetch_class_timetable(
    ctx: PronoteGateway,
    state: ClassState,
    hit: Any,
    day: dt.date,
) -> tuple[Optional[Any], str]:
    if state.timetable is not None:
        return state.timetable, ""
    try:
        result = ctx.timetable(hit, day)
    except Exception as exc:  # noqa: BLE001
        state.timetable = SimpleNamespace(
            status="error",
            tab=None,
            detail=type(exc).__name__,
            lessons=[],
            attempts=[],
        )
        return state.timetable, f"emploi du temps indisponible ({type(exc).__name__})"
    state.timetable = result
    return result, ""


def _lesson_entry(student: Student, status: str, lesson: Any) -> RouteEntry:
    exclusion = _lesson_exclusion(lesson)
    if exclusion == "pause":
        return RouteEntry(
            student=student,
            status="pause",
            lesson=lesson,
            message="hors tournée (pause)",
        )
    if exclusion == "eps":
        return RouteEntry(
            student=student,
            status="eps",
            lesson=lesson,
            message="hors tournée (EPS)",
        )
    return RouteEntry(student=student, status=status, lesson=lesson)


def _schedule_entry(
    student: Student,
    ctx: PronoteGateway,
    result: Any,
    day: dt.date,
    at_dt: dt.datetime,
) -> RouteEntry:
    if result.status in ("empty", "outside_window"):
        return RouteEntry(
            student=student,
            status="sans_cours",
            message="aucun cours aujourd'hui",
        )
    if result.status != "ok":
        return RouteEntry(
            student=student,
            status="edt_indisponible",
            message=f"emploi du temps indisponible ({result.status})",
        )

    lessons = [item for item in result.lessons if item.start.date() == day]
    current, next_lesson, canceled = ctx.summarize(lessons, at_dt)
    if current:
        return _lesson_entry(student, "en_cours", current[0])
    if next_lesson:
        return _lesson_entry(student, "prochain", next_lesson)
    message = "aucun cours restant aujourd'hui"
    if canceled:
        message = "cours annule, aucun autre cours aujourd'hui"
    return RouteEntry(student=student, status="sans_cours", message=message)


def normalize_day_range(
    start: Optional[dt.time], end: Optional[dt.time]
) -> Optional[tuple[dt.time, dt.time]]:
    """Plage valide, ou ``None`` pour le mode instantane historique."""
    if start is None or end is None or start >= end:
        return None
    return (
        start.replace(second=0, microsecond=0),
        end.replace(second=0, microsecond=0),
    )


def _is_staff_room(room: str) -> bool:
    """Vrai uniquement pour un libelle explicite de salle des professeurs."""
    text = _normalize(room)
    return bool(text) and any(label in text for label in STAFF_ROOM_LABELS)


def _is_outside_room(room: str) -> bool:
    """Vrai pour un lieu sportif ou exterieur, qui peut sortir du lycee."""
    text = _normalize(room)
    return bool(text) and any(label in text for label in OUTSIDE_ROOM_LABELS)


def _in_window(
    lesson: Any, start_dt: dt.datetime, end_dt: dt.datetime
) -> bool:
    lesson_end = lesson.end or lesson.start
    return lesson.start < end_dt and lesson_end > start_dt


def _lesson_status(lesson: Any, at_dt: dt.datetime) -> str:
    if lesson.start <= at_dt and (
        lesson.end is None or at_dt < lesson.end
    ):
        return "en_cours"
    if lesson.start > at_dt:
        return "prochain"
    return "termine"


def _next_known_lesson(lessons: list[Any], at_dt: dt.datetime) -> Optional[Any]:
    """Prochain vrai cours avec une salle, dans l'enceinte."""
    for lesson in sorted(lessons, key=lambda item: item.start):
        if lesson.start < at_dt or lesson.canceled:
            continue
        if _lesson_exclusion(lesson):
            continue
        if (lesson.room or "").strip():
            return lesson
    return None


def normalize_tournee_minutes(value: Any) -> int:
    """Duree de tournee proposee (30, 45 ou 60 min), sinon le defaut."""
    try:
        minutes = int(value)
    except (TypeError, ValueError):
        return DEFAULT_TOURNEE_MINUTES
    return minutes if minutes in TOURNEE_MINUTES_CHOICES else DEFAULT_TOURNEE_MINUTES


def _annotate_tour_span(
    entry: RouteEntry,
    lessons: list[Any],
    at_dt: dt.datetime,
    tour_end: dt.datetime,
) -> RouteEntry:
    """Signale un changement de salle ou une fin de cours pendant la tournee.

    Aucune salle n'est inventee et aucun arret n'est ajoute : on lit seulement
    les cours deja fournis par Pronote pour rester honnete sur le parcours.
    """
    lesson = entry.lesson
    if lesson is None or entry.deduction or entry.status in ("pause", "eps"):
        return entry

    if lesson.end is not None and lesson.end <= tour_end:
        entry.ends_before_tour = lesson.end.strftime("%H:%M")

    current_room = _normalize(lesson.room or "")
    for following in sorted(lessons, key=lambda item: item.start):
        if following.start <= at_dt or following.canceled:
            continue
        if following.start > tour_end:
            break
        if _lesson_exclusion(following):
            continue
        room = (following.room or "").strip()
        if not room or _is_outside_room(room):
            continue
        if _normalize(room) != current_room:
            entry.room_change = {
                "at": following.start.strftime("%H:%M"),
                "room": room,
            }
        break
    return entry


def _pause_notice(
    entries: list[RouteEntry],
    selected_students: int,
    at_dt: dt.datetime,
) -> dict[str, Any]:
    """Bandeau de pause meridienne : jamais une tournee vide sans explication."""
    # Le denominateur ne compte que les eleves : un personnel sans cours ne
    # doit pas masquer une pause majoritaire (et laisser une tournee vide).
    student_entries = [entry for entry in entries if entry.status != "personnel"]
    total = len(student_entries) or selected_students
    pause_entries = [entry for entry in student_entries if entry.status == "pause"]
    count = len(pause_entries)
    deducted = sum(1 for entry in pause_entries if entry.deduction)
    active = bool(
        total > 0
        and count > 0
        and (count * 2 >= total or deducted * 2 > total)
    )
    ends = [
        entry.lesson.end
        for entry in pause_entries
        if entry.lesson is not None and entry.lesson.end is not None
    ]
    resume = max(ends) if ends else None
    notice: dict[str, Any] = {
        "active": active,
        "count": count,
        "total": total,
        "at": at_dt.strftime("%H:%M"),
        "resume_at": resume.strftime("%H:%M") if resume else "",
    }
    if active:
        people = "élève" if count == 1 else "élèves"
        if resume:
            notice["message"] = (
                f"La tournée de {at_dt:%H:%M} tombe pendant la pause méridienne "
                f"({count} {people} sur {total}). "
                f"Reprendre à {resume:%H:%M}."
            )
        else:
            notice["message"] = (
                f"La tournée de {at_dt:%H:%M} tombe pendant la pause méridienne "
                f"({count} {people} sur {total}). "
                "Aucune heure de reprise connue."
            )
    return notice


def _with_alternative(
    entry: RouteEntry,
    lessons: list[Any],
    at_dt: dt.datetime,
    *,
    eps: bool,
) -> RouteEntry:
    """Ajoute un lieu deduit, jamais une certitude ni une salle inventee.

    Pause : la salle indiquee pour la pause si elle existe (cantine, self…),
    sinon le prochain cours avec une salle. EPS : uniquement le prochain cours
    en salle, car le gymnase peut etre hors de l'enceinte. Sans information,
    on ecrit noir sur blanc qu'aucun lieu n'est connu.
    """
    if entry.lesson is not None and not eps:
        room = (entry.lesson.room or "").strip()
        if room and not _is_outside_room(room):
            entry.recommended_room = room
            entry.recommendation = (
                f"Déduction : {room} — salle indiquée pour cette pause."
            )
            entry.deduction = True
            return entry

    following = _next_known_lesson(lessons, at_dt)
    if following is not None:
        room = (following.room or "").strip()
        entry.recommended_room = room
        entry.recommendation = (
            "Déduction : prochain lieu connu — "
            f"{room} à {following.start:%H:%M}."
        )
        entry.deduction = True
    else:
        entry.recommendation = NO_KNOWN_PLACE
    return entry


def _window_entries(
    student: Student,
    result: Any,
    day: dt.date,
    at_dt: dt.datetime,
    start_dt: dt.datetime,
    end_dt: dt.datetime,
) -> list[RouteEntry]:
    """Tous les cours de la plage, pour lire la journee entiere d'un coup."""
    lessons = [
        lesson
        for lesson in result.lessons
        if lesson.start.date() == day
        and _in_window(lesson, start_dt, end_dt)
        # Un cours termine n'a plus d'utilite pour aller chercher quelqu'un :
        # la journee complete reste la plage, mais on n'affiche pas l'historique.
        and (lesson.end is None or lesson.end > at_dt)
    ]
    if not lessons:
        return [
            RouteEntry(
                student=student,
                status="sans_cours",
                message=(
                    "aucun cours restant sur la plage "
                    f"{start_dt:%H:%M}–{end_dt:%H:%M}"
                ),
            )
        ]

    entries: list[RouteEntry] = []
    for lesson in sorted(lessons, key=lambda item: item.start):
        if lesson.canceled:
            continue
        exclusion = _lesson_exclusion(lesson)
        status = _lesson_status(lesson, at_dt)
        if exclusion == "pause":
            if status == "en_cours":
                entries.append(
                    _with_alternative(
                        RouteEntry(
                            student=student,
                            status="pause",
                            lesson=lesson,
                            message="hors tournée (pause)",
                        ),
                        lessons,
                        at_dt,
                        eps=False,
                    )
                )
            continue
        if exclusion == "eps":
            if status == "en_cours":
                entries.append(
                    _with_alternative(
                        RouteEntry(
                            student=student,
                            status="eps",
                            lesson=lesson,
                            message="hors tournée (EPS)",
                        ),
                        lessons,
                        at_dt,
                        eps=True,
                    )
                )
            continue
        entries.append(
            RouteEntry(student=student, status=status, lesson=lesson)
        )

    if not entries:
        entries.append(
            RouteEntry(
                student=student,
                status="sans_cours",
                message="aucun cours à retrouver sur cette plage (pause/EPS)",
            )
        )
    return entries


def _staff_room_for(lessons: list[Any]) -> str:
    for lesson in sorted(lessons, key=lambda item: item.start):
        room = (lesson.room or "").strip()
        if room and _is_staff_room(room):
            return room
    return ""


def _personnel_entry(
    student: Student,
    person: Person,
    *,
    fallback_place: str,
) -> RouteEntry:
    """Direction et agents : lieu de repli configure, sinon « Sans salle ». """
    entry = RouteEntry(
        student=student,
        status="personnel",
        message=f"personnel Pronote ({person.label})",
        matched_name=person.name,
        matched_kind=person.kind,
        matched_category=person.category,
        matched_label=person.label,
        matched_function=person.function,
    )
    place = (fallback_place or "").strip()
    if place:
        entry.recommended_room = place
        entry.recommendation = f"{FALLBACK_LABEL} (configuré dans PretGo)"
        entry.fallback = True
    else:
        entry.recommendation = (
            f"{NO_FALLBACK_LABEL} — aucun lieu de repli configuré."
        )
    return entry


def _teacher_entries(
    student: Student,
    person: Person,
    ctx: PronoteGateway,
    result: Any,
    day: dt.date,
    at_dt: dt.datetime,
    window: Optional[tuple[dt.datetime, dt.datetime]],
    tour_end: Optional[dt.datetime] = None,
) -> list[RouteEntry]:
    """Cours d'un professeur, avec la salle des professeurs prioritaire."""
    day_lessons = [
        lesson
        for lesson in getattr(result, "lessons", []) or []
        if lesson.start.date() == day and not lesson.canceled
    ]
    if window is not None:
        start_dt, end_dt = window
        lessons = [
            lesson
            for lesson in day_lessons
            if _in_window(lesson, start_dt, end_dt)
            and (lesson.end is None or lesson.end > at_dt)
        ]
    else:
        # Mode instantane : une seule salle par personne. Le cours suivant
        # n'est pas un second arret, il sert au signalement de changement.
        current, _following, _canceled = ctx.summarize(day_lessons, at_dt)
        # Une seule salle par personne, y compris en co-enseignement : le
        # premier cours en cours fait foi, comme pour les eleves.
        lessons = list(current[:1])

    # La salle des professeurs reste un lieu connu meme si le creneau qui la
    # mentionnait est deja termine : c'est la seule deduction autorisee.
    staff_room = _staff_room_for(day_lessons)
    entries: list[RouteEntry] = []
    for lesson in sorted(lessons, key=lambda item: item.start):
        if _lesson_exclusion(lesson):
            continue
        entry = RouteEntry(
            student=student,
            status=_lesson_status(lesson, at_dt),
            lesson=lesson,
            matched_name=person.name,
            matched_kind=person.kind,
            matched_category=person.category,
            matched_label=person.label,
            matched_function=person.function,
        )
        if _is_staff_room(lesson.room):
            entry.staff_room = True
            entry.message = "Salle des professeurs indiquée par l'emploi du temps"
        if tour_end is not None:
            _annotate_tour_span(entry, day_lessons, at_dt, tour_end)
        entries.append(entry)

    # Professeur libre a cet instant mais salle des professeurs connue : on la
    # propose en premier, explicitement comme deduction.
    has_current = any(entry.status == "en_cours" for entry in entries)
    if staff_room and not has_current:
        synthetic = SimpleNamespace(
            start=at_dt,
            end=None,
            subject="Salle des professeurs",
            teacher=person.name,
            room=staff_room,
            group="",
            canceled=False,
        )
        entries.insert(
            0,
            RouteEntry(
                student=student,
                status="deduction",
                lesson=synthetic,
                message="Déduction : salle des professeurs",
                matched_name=person.name,
                matched_kind=person.kind,
                matched_category=person.category,
                matched_label=person.label,
                matched_function=person.function,
                recommended_room=staff_room,
                recommendation=(
                    f"Déduction : {staff_room} — emploi du temps du professeur."
                ),
                deduction=True,
                staff_room=True,
            ),
        )

    if not entries:
        entries.append(
            RouteEntry(
                student=student,
                status="personnel",
                message="professeur sans cours connu sur cette plage",
                matched_name=person.name,
                matched_kind=person.kind,
                matched_category=person.category,
                matched_label=person.label,
                matched_function=person.function,
                recommendation=f"{NO_FALLBACK_LABEL} — aucun cours ni salle des professeurs connu.",
            )
        )
    return entries


def _person_entries(
    student: Student,
    person: Person,
    ctx: PronoteGateway,
    day: dt.date,
    at_dt: dt.datetime,
    window: Optional[tuple[dt.datetime, dt.datetime]],
    fallback_place: str,
    cache: dict[str, tuple[Any, int]],
    tour_end: Optional[dt.datetime] = None,
) -> tuple[list[RouteEntry], int]:
    """Professeur : son emploi du temps. Personnel : lieu de repli.

    Un professeur et une proviseure adjointe ou un agent ne sont jamais
    traites de la meme facon : seul le professeur a un emploi du temps.
    """
    if person.category == "professeur" and (
        not person.identifier or ctx.person_timetable is None
    ):
        # Un professeur n'est jamais envoye au lieu de repli du personnel :
        # sans emploi du temps, on dit honnetement qu'aucune salle n'est connue.
        entry = _personnel_entry(student, person, fallback_place="")
        entry.recommendation = (
            "Sans salle — aucun emploi du temps de professeur disponible."
        )
        return [entry], 0
    if person.category != "professeur":
        return [_personnel_entry(student, person, fallback_place=fallback_place)], 0

    cached = cache.get(person.identifier)
    if cached is None:
        try:
            result = ctx.person_timetable(person, day)
        except Exception as exc:  # noqa: BLE001
            result = SimpleNamespace(
                status="error",
                lessons=[],
                attempts=[],
                detail=type(exc).__name__,
            )
        cost = 1 + len(getattr(result, "attempts", []) or [])
        cache[person.identifier] = (result, cost)
        cached = (result, cost)
    result, cost = cached

    if getattr(result, "status", "") != "ok":
        entry = _personnel_entry(student, person, fallback_place="")
        entry.recommendation = (
            "Sans salle — emploi du temps du professeur indisponible "
            f"({getattr(result, 'status', 'inconnu')})."
        )
        return [entry], cost

    entries = _teacher_entries(
        student, person, ctx, result, day, at_dt, window, tour_end
    )
    return entries, cost


def build_report(
    students: list[Student],
    ctx: PronoteGateway,
    day: dt.date,
    at: dt.time,
    *,
    total_students: Optional[int] = None,
    sort_mode: str = DEFAULT_SORT_MODE,
    layout: Optional[Layout] = None,
    day_start: Optional[dt.time] = None,
    day_end: Optional[dt.time] = None,
    fallback_place: str = "",
    tournee_minutes: int = DEFAULT_TOURNEE_MINUTES,
) -> Report:
    """Construit la feuille de route en cachant roster et EDT par classe.

    Sans plage, le mode principal est l'heure de depart : un seul arret par
    personne, dans sa salle a cet instant. ``day_start`` et ``day_end`` sont
    reserves au planning imprime et aux appelants qui demandent explicitement
    une plage. ``tournee_minutes`` ne cree aucun arret : elle signale les
    changements de salle et les cours qui se terminent pendant le parcours.
    """
    mode = normalize_sort_mode(sort_mode)
    if mode == SORT_ETABLISSEMENT and layout is None:
        mode = DEFAULT_SORT_MODE
    at_dt = dt.datetime.combine(day, at)
    day_range = normalize_day_range(day_start, day_end)
    window: Optional[tuple[dt.datetime, dt.datetime]] = None
    if day_range is not None:
        window = (
            dt.datetime.combine(day, day_range[0]),
            dt.datetime.combine(day, day_range[1]),
        )
    minutes = normalize_tournee_minutes(tournee_minutes)
    tour_end = at_dt + dt.timedelta(minutes=minutes) if window is None else None
    class_states: dict[str, ClassState] = {}
    counted_rosters: set[int] = set()
    person_cache: dict[str, tuple[Any, int]] = {}
    entries: list[RouteEntry] = []
    requests = 0
    personnel_people: Optional[list[Person]] = None
    rooms_seen: set[str] = set()

    for student in students:
        state = _class_state(student, ctx, class_states)
        if state.status == "classe_inconnue":
            if personnel_people is None:
                personnel_people, extra_requests = ctx.personnel()
                requests += extra_requests
            matches = _match_personnel(student, personnel_people)
            if len(matches) == 1:
                person = matches[0]
                person_entries, extra_requests = _person_entries(
                    student,
                    person,
                    ctx,
                    day,
                    at_dt,
                    window,
                    fallback_place,
                    person_cache,
                    tour_end,
                )
                entries.extend(person_entries)
                requests += extra_requests
            elif len(matches) > 1:
                entries.append(
                    RouteEntry(
                        student=student,
                        status="personnel_ambigue",
                        message="plusieurs personnels Pronote correspondent",
                        candidates=_dedupe_labels(
                            _person_summary(person) for person in matches[:3]
                        ),
                    )
                )
            else:
                entries.append(
                    RouteEntry(
                        student=student,
                        status="classe_inconnue",
                        message=(
                            "aucune classe exploitable et aucun personnel "
                            "Pronote ne correspond à ce nom"
                        ),
                    )
                )
            continue
        if state.status != "ok":
            entries.append(
                RouteEntry(
                    student=student,
                    status=state.status,
                    message=state.message,
                    suggestions=state.suggestions,
                )
            )
            continue
        if id(state) not in counted_rosters:
            requests += 1  # ListeRessources de la classe (une fois par classe).
            counted_rosters.add(id(state))

        hit, matches, suggestions = _student_match(student, state)
        if hit is None:
            if len(matches) > 1:
                entries.append(
                    RouteEntry(
                        student=student,
                        status="homonyme",
                        message="plusieurs élèves portent exactement ce nom",
                        candidates=_dedupe_labels(
                            f"{item.name} ({item.class_name or 'classe inconnue'})"
                            for item in matches[:3]
                        ),
                    )
                )
            else:
                entries.append(
                    RouteEntry(
                        student=student,
                        status="introuvable",
                        message="élève introuvable avec ce nom complet exact",
                        suggestions=_dedupe_labels(
                            f"{item.name} ({item.class_name or 'classe inconnue'})"
                            for item in suggestions
                        ),
                    )
                )
            continue

        result = state.timetable
        if result is None:
            # Le cache est par classe : un seul élève représentatif interroge
            # PageEmploiDuTemps pour tous les élèves de la classe.
            result, error = _fetch_class_timetable(ctx, state, hit, day)
            if result is None:
                requests += 1
                entries.append(
                    RouteEntry(
                        student=student,
                        status="edt_indisponible",
                        message=error,
                    )
                )
                continue
            requests += 1 + len(getattr(result, "attempts", []))
        if result is None:
            entries.append(
                RouteEntry(
                    student=student,
                    status="edt_indisponible",
                    message="emploi du temps indisponible",
                )
            )
            continue
        for lesson in getattr(result, "lessons", None) or []:
            room = " ".join(str(getattr(lesson, "room", "") or "").split())
            if room and room != UNKNOWN_ROOM:
                rooms_seen.add(room)
        if window is not None:
            entries.extend(
                _window_entries(
                    student, result, day, at_dt, window[0], window[1]
                )
            )
            continue
        entry = _schedule_entry(student, ctx, result, day, at_dt)
        if tour_end is not None:
            _annotate_tour_span(entry, result.lessons, at_dt, tour_end)
        if entry.status in ("pause", "eps") and entry.lesson is not None:
            entry = _with_alternative(
                entry,
                result.lessons,
                at_dt,
                eps=entry.status == "eps",
            )
        entries.append(entry)

    # Un meme professeur saisi sous deux identifiants ne doit produire ni
    # deux arrets ni deux lignes contradictoires.
    entries = _dedupe_person_entries(entries)

    stops_by_key: dict[tuple[Any, ...], Stop] = {}
    no_course: list[RouteEntry] = []
    unresolved: list[RouteEntry] = []
    personnel: list[RouteEntry] = []
    off_pause: list[RouteEntry] = []
    off_eps: list[RouteEntry] = []
    for entry in entries:
        if entry.status == "personnel":
            personnel.append(entry)
            continue
        if entry.status == "pause":
            off_pause.append(entry)
            continue
        if entry.status == "eps":
            off_eps.append(entry)
            continue
        if entry.lesson is None:
            if entry.status == "sans_cours":
                no_course.append(entry)
            else:
                unresolved.append(entry)
            continue
        lesson = entry.lesson
        room = " ".join(str(lesson.room or "").split())
        if not room or _normalize(room) == UNKNOWN_ROOM:
            # Salle absente de l'emploi du temps : on ne l'invente pas, on le
            # dit sur la ligne elle-meme.
            room = NO_ROOM_LABEL
            if not entry.recommendation:
                entry.recommendation = (
                    f"{NO_ROOM_LABEL} — salle non précisée dans "
                    "l'emploi du temps."
                )
        key = (lesson.start, lesson.end, _normalize(room))
        stop = stops_by_key.get(key)
        if stop is None:
            stop = Stop(start=lesson.start, end=lesson.end, room=room)
            stops_by_key[key] = stop
        stop.entries.append(entry)

    stops = sort_stops(stops_by_key.values(), mode, layout)
    no_course.sort(
        key=lambda entry: (
            _normalize(entry.student.classe),
            _normalize(entry.student.nom),
            _normalize(entry.student.prenom),
        )
    )
    unresolved.sort(
        key=lambda entry: (
            _normalize(entry.student.classe),
            _normalize(entry.student.nom),
            _normalize(entry.student.prenom),
            entry.status,
        )
    )
    personnel.sort(
        key=lambda entry: (
            _normalize(entry.student.nom),
            _normalize(entry.student.prenom),
            entry.student.key,
        )
    )

    def off_sort_key(entry: RouteEntry) -> tuple[Any, ...]:
        start = entry.lesson.start if entry.lesson is not None else dt.datetime.min
        return (
            start,
            _normalize(entry.student.nom),
            _normalize(entry.student.prenom),
        )

    off_pause.sort(key=off_sort_key)
    off_eps.sort(key=off_sort_key)

    sans_salle = [entry for entry in personnel if not entry.recommended_room]

    return Report(
        day=day,
        at=at,
        total_students=total_students if total_students is not None else len(students),
        selected_students=len(students),
        stops=stops,
        no_course=no_course,
        unresolved=unresolved,
        sans_salle=sans_salle,
        pronote_requests=requests,
        personnel=personnel,
        off_pause=off_pause,
        off_eps=off_eps,
        sort_mode=mode,
        day_start=day_start if window is not None else None,
        day_end=day_end if window is not None else None,
        mode=MODE_WINDOW if window is not None else MODE_INSTANT,
        tournee_minutes=minutes,
        pause_notice=(
            _pause_notice(entries, len(students), at_dt)
            if window is None
            else {
                "active": False,
                "count": 0,
                "total": len(students),
                "at": "",
                "resume_at": "",
            }
        ),
        rooms_seen=sorted(rooms_seen, key=lambda value: (_normalize(value), value)),
    )


# ---------------------------------------------------------------------------
# Serialisation JSON
# ---------------------------------------------------------------------------


def _dedupe_labels(values: Any) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        text = str(value).strip()
        key = _normalize(text)
        if text and key not in seen:
            result.append(text)
            seen.add(key)
    return result


def _sans_salle_reason(entry: RouteEntry) -> str:
    """Raison courte affichee a cote de « Salle inconnue », sans prefixe."""
    text = " ".join((entry.recommendation or "").split())
    for prefix in (f"{NO_FALLBACK_LABEL} — ", f"{NO_ROOM_LABEL} — "):
        if text.startswith(prefix):
            text = text[len(prefix) :]
    return text.rstrip(".")


def entries_to_dict(entries: list[RouteEntry]) -> list[dict[str, Any]]:
    payload: list[dict[str, Any]] = []
    for entry in entries:
        item: dict[str, Any] = {
            "key": entry.student.key,
            "name": entry.student.name,
            "class": entry.student.classe,
            "materiel": entry.student.materiel,
            "dates_pret": entry.student.dates_pret,
            "status": entry.status,
        }
        if entry.student.overdue_hours is not None:
            item["retard_heures"] = round(entry.student.overdue_hours, 1)
        if entry.lesson is not None:
            item.update(
                {
                    "subject": entry.lesson.subject,
                    "teacher": entry.lesson.teacher,
                    "room": entry.lesson.room,
                    "start": entry.lesson.start.strftime("%H:%M"),
                    "end": (
                        entry.lesson.end.strftime("%H:%M")
                        if entry.lesson.end
                        else None
                    ),
                }
            )
        if entry.matched_name:
            item["personnel"] = entry.matched_name
        if entry.matched_category:
            item["personnel_type"] = entry.matched_category
        if entry.matched_label:
            item["personnel_label"] = entry.matched_label
        if entry.matched_kind:
            item["personnel_kind"] = entry.matched_kind
        if entry.matched_function:
            item["personnel_fonction"] = entry.matched_function
        if entry.recommended_room:
            item["recommended_room"] = entry.recommended_room
        if entry.recommendation:
            item["recommendation"] = entry.recommendation
        if entry.deduction:
            item["deduction"] = True
        if entry.staff_room:
            item["staff_room"] = True
        if entry.fallback:
            item["fallback"] = True
        if entry.room_change:
            item["room_change"] = dict(entry.room_change)
        if entry.ends_before_tour:
            item["ends_before_tour"] = entry.ends_before_tour
        if entry.lesson is None and not entry.recommended_room:
            # La personne reste visible avec sa raison, jamais une salle inventee.
            item["sans_salle"] = True
            reason = _sans_salle_reason(entry)
            if reason:
                item["sans_salle_raison"] = reason
        if entry.duplicate_note:
            item["duplicate_note"] = entry.duplicate_note
        if entry.message:
            item["message"] = entry.message
        if entry.suggestions:
            item["suggestions"] = entry.suggestions
        if entry.candidates:
            item["candidates"] = entry.candidates
        payload.append(item)
    return payload


def report_to_dict(report: Report) -> dict[str, Any]:
    stops: list[dict[str, Any]] = []
    for stop in report.stops:
        stops.append(
            {
                "start": stop.start.strftime("%H:%M"),
                "end": stop.end.strftime("%H:%M") if stop.end else None,
                "room": stop.room,
                "students": entries_to_dict(stop.entries),
            }
        )
    payload: dict[str, Any] = {
        "date": report.day.isoformat(),
        "at": report.at.strftime("%H:%M"),
        "sort_mode": report.sort_mode,
        "count": report.selected_students,
        "total": report.total_students,
        "truncated": report.selected_students < report.total_students,
        "tournee_count": sum(len(stop.entries) for stop in report.stops),
        "stops": stops,
        "pause": entries_to_dict(report.off_pause),
        "eps": entries_to_dict(report.off_eps),
        "personnel": entries_to_dict(report.personnel),
        "no_course": entries_to_dict(report.no_course),
        "unresolved": entries_to_dict(report.unresolved),
        "sans_salle": entries_to_dict(report.sans_salle),
        "pronote_requests": report.pronote_requests,
        "mode": report.mode,
        "pause_notice": dict(report.pause_notice),
        "rooms_seen": list(report.rooms_seen),
    }
    if report.mode == MODE_INSTANT:
        payload["tournee_minutes"] = report.tournee_minutes
    if report.day_start is not None and report.day_end is not None:
        payload["day_start"] = report.day_start.strftime("%H:%M")
        payload["day_end"] = report.day_end.strftime("%H:%M")
    return payload


def load_students(
    source: Path | str,
    *,
    source_kind: str = "auto",
    reference: Optional[dt.datetime] = None,
) -> tuple[list[Student], str]:
    """Charge les prets en retard depuis CSV, base PretGo ou sauvegarde.

    Lecture seule : la base est ouverte en SQLite ``ro`` et une sauvegarde
    ``.pretgo`` est seulement extraite dans un dossier temporaire.
    """
    path = Path(source).expanduser()
    now = reference or dt.datetime.now()
    kind = source_kind.lower().strip()
    if kind == "auto":
        suffix = path.suffix.lower()
        if suffix == ".csv":
            kind = "csv"
        elif suffix == ".pretgo":
            kind = "backup"
        else:
            kind = "db"

    if kind == "csv":
        return aggregate_loans(read_csv_loans(path)), f"CSV {path}"
    if kind == "backup":
        with _open_pretgo_backup(path) as db_path:
            loans = read_pretgo_loans(db_path, now)
        return aggregate_loans(loans), f"Sauvegarde PretGo {path}"
    if kind == "db":
        return aggregate_loans(read_pretgo_loans(path, now)), f"PretGo {path}"
    raise DataError(f"Type de source inconnu : {source_kind!r}.")


def _urgency_key(student: Student) -> tuple[Any, ...]:
    """Ordre de selection : retard le plus long, puis pret le plus ancien.

    Ce tri sert uniquement a choisir qui entre dans la tournee quand elle est
    partielle. L'affichage reste groupe par creneau, salle puis nom : lire la
    feuille de route par heure et par salle ne change pas.
    """
    overdue = student.overdue_hours
    earliest = min((date for date in student.dates_pret if date), default="")
    return (
        0 if overdue is not None else 1,
        -(overdue or 0.0),
        earliest or "\uffff",
        _normalize(student.classe),
        _normalize(student.nom),
        _normalize(student.prenom),
        student.key,
    )


def select_students(
    students: list[Student], limit: int = DEFAULT_LIMIT
) -> tuple[list[Student], int]:
    """Selectionne au plus ``limit`` eleves, les plus anciens retards d'abord.

    ``limit == 0`` garde son sens : tous les eleves, sans plafond. Quand tout
    rentre, la liste d'entree (deja triee pour l'affichage) est rendue telle
    quelle : aucune coupe silencieuse et aucun reordonnancement.
    """
    if limit < 0:
        raise DataError("La limite doit etre positive ou nulle.")
    total = len(students)
    if limit == 0 or total <= limit:
        return students, total
    ordered = sorted(students, key=_urgency_key)
    return ordered[:limit], total


# ---------------------------------------------------------------------------
# Ordre de visite et disposition de l'etablissement
# ---------------------------------------------------------------------------


def normalize_sort_mode(value: Any) -> str:
    """Ramene un mode inconnu ou vide au tri par defaut, sans erreur."""
    text = str(value or "").strip().lower()
    return text if text in SORT_MODES else DEFAULT_SORT_MODE


def layout_path(path: Optional[Path | str] = None) -> Path:
    """Chemin du fichier de disposition.

    Priorite : argument explicite, ``PRETGO_ETABLISSEMENT_CONFIG``, puis
    ``PRETGO_DATA_PATH`` (meme dossier que la base), puis ``PretGo/data``.
    """
    if path:
        return Path(path).expanduser()
    override = os.environ.get(LAYOUT_ENV_VAR)
    if override:
        return Path(override).expanduser()
    data_env = os.environ.get("PRETGO_DATA_PATH")
    base = (
        Path(data_env).expanduser()
        if data_env
        else Path(__file__).resolve().parent / "data"
    )
    return base / LAYOUT_FILENAME


def new_layout() -> Layout:
    """Disposition vide, prete a recevoir des zones et des motifs."""
    return Layout()


def _layout_int(value: Any, label: str) -> int:
    if isinstance(value, bool):
        raise LayoutError(f"{label} doit être un nombre entier.")
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise LayoutError(f"{label} doit être un nombre entier.") from exc


def _layout_text(value: Any, label: str) -> str:
    """Champ texte facultatif d'une salle, borné et sans espaces superflus."""
    if value is None:
        return ""
    text = " ".join(str(value).split())
    if len(text) > MAX_ROOM_FIELD_LENGTH:
        raise LayoutError(
            f"{label} est limité à {MAX_ROOM_FIELD_LENGTH} caractères."
        )
    return text


def _validate_motif(motif: Any, label: str) -> str:
    """Nom de salle exact ou prefixe termine par ``*``, rien d'autre."""
    text = " ".join(str(motif or "").split())
    if not text:
        raise LayoutError(f"{label} : le nom de la salle est obligatoire.")
    if any(char in text for char in "?[]{}"):
        raise LayoutError(
            f"{label} : seuls les caractères simples et un « * » final "
            "sont acceptés."
        )
    if "*" in text:
        if text.count("*") > 1 or not text.endswith("*"):
            raise LayoutError(
                f"{label} : le « * » n'est accepté qu'une fois, en fin de nom."
            )
        if not text[:-1].strip():
            raise LayoutError(
                f"{label} : le nom ne peut pas être seulement « * »."
            )
    return text


def _room_matches(motif: str, room: str) -> bool:
    target = _normalize(room)
    pattern = _normalize(motif)
    if not target or not pattern:
        return False
    if pattern.endswith("*"):
        return target.startswith(pattern[:-1])
    return target == pattern


def _default_zone(layout: Layout) -> Zone:
    return Zone(
        id=layout.default_zone,
        nom=layout.default_name,
        ordre=0,
        mode=ZONE_MODE_MANUEL,
    )


def matching_rule(room: str, layout: Optional[Layout]) -> Optional[RoomRule]:
    """Regle qui correspond a la salle : l'exacte prime sur le joker.

    Une salle declaree explicitement (L115 → VALLIN) ne doit jamais etre
    avalee par une ancienne regle large (L1* → LOBEAU).
    """
    if layout is None:
        return None
    wildcard: Optional[RoomRule] = None
    for rule in layout.rules:
        if not _room_matches(rule.motif, room):
            continue
        if "*" not in rule.motif:
            return rule
        if wildcard is None:
            wildcard = rule
    return wildcard


def zone_for_room(room: str, layout: Optional[Layout]) -> Optional[Zone]:
    """Zone d'une salle : premiere regle qui correspond, sinon zone par defaut."""
    if layout is None:
        return None
    rule = matching_rule(room, layout)
    if rule is None:
        return _default_zone(layout)
    zone = layout.zones.get(_normalize(rule.zone))
    return zone if zone is not None else _default_zone(layout)


def normalize_zone_mode(value: Any) -> str:
    """Mode inconnu ramene a « numero simple », jamais une erreur muette."""
    text = str(value or "").strip().lower()
    return text if text in ZONE_MODES else ZONE_MODE_SIMPLE


def proposed_building(room: str) -> str:
    """Bâtiment proposé par la migration, jamais appliqué sans confirmation.

    L → LOBEAU, V → VALLIN, G → GÉOMÈTRES, sans préfixe → cas particuliers.
    Un préfixe inconnu ne reçoit aucune proposition : rien n'est inventé.
    """
    prefix = room_prefix(room)
    if prefix:
        return BUILDING_PREFIX_NAMES.get(prefix, "")
    return SPECIAL_BUILDING_NAME


def _explicit_rule(layout: Layout, room: str) -> Optional[RoomRule]:
    key = _normalize(room)
    for rule in layout.rules:
        if "*" in rule.motif:
            continue
        if _normalize(rule.motif) == key:
            return rule
    return None


def set_room_details(
    layout: Layout,
    room: Any,
    *,
    zone: Any = None,
    batiment: Any = None,
    etage: Any = None,
    numero: Any = None,
) -> RoomRule:
    """Déclare bâtiment, étage, numéro et zone d'une salle, sans doublon.

    ``None`` laisse le champ inchangé ; une chaîne vide l'efface. La salle
    garde son ordre manuel : changer de mode ne l'efface jamais.
    """
    name = _validate_motif(room, "La salle")
    rule = _explicit_rule(layout, name)
    if rule is None:
        current = zone_for_room(name, layout)
        zone_id = (
            str(zone or "").strip()
            or (current.id if current is not None else "")
            or layout.default_zone
        )
        rule = RoomRule(motif=name, zone=zone_id)
        layout.rules.append(rule)
    if zone is not None:
        zone_id = str(zone or "").strip()
        if not zone_id:
            zone_id = layout.default_zone
        if (
            _normalize(zone_id) not in layout.zones
            and _normalize(zone_id) != _normalize(layout.default_zone)
        ):
            raise LayoutError(
                f"La zone « {zone_id} » n'existe pas. Choisissez une zone "
                "de la liste, puis réessayez."
            )
        rule.zone = zone_id
    for field_name, value in (
        ("batiment", batiment),
        ("etage", etage),
        ("numero", numero),
    ):
        if value is not None:
            setattr(
                rule,
                field_name,
                _layout_text(value, f"Le champ {field_name} de « {name} »"),
            )
    return rule


def apply_building_proposals(
    layout: Layout, rooms: Optional[list[str]] = None
) -> int:
    """Applique les préfills de bâtiment à toutes les salles connues.

    ``rooms`` apporte les salles lues dans Pronote qui n'ont pas encore de
    règle : elles sont créées dans les cas particuliers avant de recevoir
    leur proposition. Action explicite : rien n'est écrit sans clic.
    """
    names = [rule.motif for rule in layout.rules if "*" not in rule.motif]
    known = {_normalize(name) for name in names}
    for raw in rooms or []:
        name = " ".join(str(raw or "").split())
        if not name or _normalize(name) in known:
            continue
        known.add(_normalize(name))
        names.append(name)
    applied = 0
    for name in names:
        rule = _explicit_rule(layout, name)
        if rule is None:
            rule = RoomRule(motif=name, zone=layout.default_zone)
            layout.rules.append(rule)
        if rule.batiment:
            continue
        proposal = proposed_building(name)
        if not proposal:
            continue
        rule.batiment = proposal
        applied += 1
    return applied


def zone_conflicts(
    layout: Layout, rooms: Any, zone_id: str
) -> list[dict[str, str]]:
    """Salles déjà classées ailleurs, à signaler avant tout déplacement."""
    target = _normalize(zone_id)
    conflicts: list[dict[str, str]] = []
    if target == _normalize(layout.default_zone):
        # Renvoyer vers les cas particuliers n'est pas un conflit de zone.
        return conflicts
    for raw in rooms or []:
        name = " ".join(str(raw or "").split())
        if not name:
            continue
        rule = matching_rule(name, layout)
        if rule is None:
            continue
        if _normalize(rule.zone) == target:
            continue
        if _normalize(rule.zone) == _normalize(layout.default_zone):
            # Passer des cas particuliers à une vraie zone n'est pas un conflit.
            continue
        zone = layout.zones.get(_normalize(rule.zone))
        label = zone.nom if zone is not None else layout.default_name
        conflicts.append({"salle": name, "zone": label})
    return conflicts


def parse_layout(
    data: Any,
    *,
    source: Optional[Path] = None,
    signature: str = "",
    origin: str = "",
) -> Layout:
    """Valide le schema JSON commun et renvoie une ``Layout``."""
    if not isinstance(data, dict):
        raise LayoutError(
            "Le fichier de configuration doit contenir des zones et des salles."
        )
    version = data.get("version")
    if version not in SUPPORTED_LAYOUT_VERSIONS:
        raise LayoutError(
            "Ce fichier de configuration n'est pas pris en charge "
            f"(version {version!r})."
        )

    zones_raw = data.get("zones") or []
    if not isinstance(zones_raw, list):
        raise LayoutError("La liste des zones est illisible.")
    zones: dict[str, Zone] = {}
    for index, item in enumerate(zones_raw, start=1):
        if not isinstance(item, dict):
            raise LayoutError(f"La zone n° {index} est illisible.")
        zone_id = str(item.get("id") or "").strip()
        if not zone_id:
            raise LayoutError(f"La zone n° {index} n'a pas de nom.")
        key = _normalize(zone_id)
        if key in zones:
            raise LayoutError(
                f"La zone « {zone_id} » apparaît deux fois."
            )
        nom = str(item.get("nom") or zone_id).strip() or zone_id
        if len(nom) > 120:
            raise LayoutError(
                f"Le nom de la zone n° {index} est limité à 120 caractères."
            )
        ordre = _layout_int(item.get("ordre", 0), f"zones[{index}].ordre")
        mode = str(item.get("mode") or ZONE_MODE_SIMPLE).strip().lower()
        if mode not in ZONE_MODES:
            raise LayoutError(
                f"Le mode d'ordre « {mode} » de la zone « {nom} » "
                "n'est pas reconnu. Choisissez Numéro simple, "
                "Étage puis numéro ou Ordre manuel."
            )
        zones[key] = Zone(id=zone_id, nom=nom, ordre=ordre, mode=mode)

    defaut_raw = data.get("defaut") or {}
    if not isinstance(defaut_raw, dict):
        raise LayoutError("Les cas particuliers sont illisibles.")
    default_zone = (
        str(defaut_raw.get("zone") or DEFAULT_ZONE_ID).strip()
        or DEFAULT_ZONE_ID
    )
    if _normalize(default_zone) in zones:
        raise LayoutError(
            "Les cas particuliers ne doivent pas réutiliser une zone "
            f"déjà déclarée (« {default_zone} »)."
        )
    default_name = (
        str(defaut_raw.get("nom") or DEFAULT_ZONE_NAME).strip()
        or DEFAULT_ZONE_NAME
    )

    salles_raw = data.get("salles") or []
    if not isinstance(salles_raw, list):
        raise LayoutError("La liste des salles est illisible.")
    rules: list[RoomRule] = []
    for index, item in enumerate(salles_raw, start=1):
        if not isinstance(item, dict):
            raise LayoutError(f"La salle n° {index} est illisible.")
        motif = _validate_motif(
            item.get("motif"), f"La salle n° {index}"
        )
        zone = str(item.get("zone") or "").strip()
        if not zone:
            raise LayoutError(f"La salle « {motif} » n'a pas de zone.")
        if (
            _normalize(zone) not in zones
            and _normalize(zone) != _normalize(default_zone)
        ):
            raise LayoutError(
                f"La salle « {motif} » est rattachée à une zone qui n'existe "
                f"pas (« {zone} »). Choisissez une zone de la liste."
            )
        ordre_salle: Optional[int] = None
        if item.get("ordre") is not None:
            ordre_salle = _layout_int(
                item.get("ordre"), f"salles[{index}].ordre"
            )
            if ordre_salle < 0:
                raise LayoutError(
                    f"L'ordre manuel de la salle « {motif} » doit être positif."
                )
        batiment = _layout_text(
            item.get("batiment"), f"salles[{index}].batiment"
        )
        etage = _layout_text(item.get("etage"), f"salles[{index}].etage")
        numero = _layout_text(item.get("numero"), f"salles[{index}].numero")
        rules.append(
            RoomRule(
                motif=motif,
                zone=zone,
                ordre=ordre_salle,
                batiment=batiment,
                etage=etage,
                numero=numero,
            )
        )

    return Layout(
        etablissement=str(data.get("etablissement") or "").strip(),
        zones=zones,
        rules=rules,
        default_zone=default_zone,
        default_name=default_name,
        source=source,
        signature=signature,
        origin=origin,
        version=int(version),
    )


def _read_layout_file(
    path: Optional[Path | str] = None,
) -> tuple[Optional[Layout], str]:
    """Lit le fichier de repli, sans jamais lever d'exception."""
    target = layout_path(path)
    try:
        raw = target.read_text(encoding="utf-8-sig")
        stat = target.stat()
    except FileNotFoundError:
        return None, ""
    except OSError as exc:
        return None, (
            f"Fichier de repli illisible ({target}) : "
            f"{type(exc).__name__}. Tri par défaut utilisé."
        )
    if not raw.strip():
        return None, ""
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return None, (
            f"Fichier de repli invalide ({target}) : fichier de "
            f"configuration illisible (ligne {exc.lineno}). "
            "Tri par défaut utilisé."
        )
    signature = f"{target.resolve()}:{stat.st_mtime_ns}:{stat.st_size}"
    try:
        layout = parse_layout(
            data,
            source=target,
            signature=signature,
            origin=str(target),
        )
    except LayoutError as exc:
        return None, (
            f"Fichier de repli invalide ({target}) : {exc} "
            "Tri par défaut utilisé."
        )
    return layout, ""


def _layout_setting(
    db_path: Optional[Path | str],
) -> tuple[Optional[str], str]:
    """Lit la valeur brute de la configuration dans la base, sans ecrire."""
    if not db_path:
        return None, ""
    path = Path(db_path).expanduser()
    if not path.is_file():
        return None, ""
    try:
        conn = sqlite3.connect(_db_uri(path), uri=True)
    except sqlite3.Error:
        return None, ""
    try:
        conn.execute("PRAGMA query_only = ON")
        row = conn.execute(
            "SELECT valeur FROM parametres WHERE cle = ?",
            (LAYOUT_DB_KEY,),
        ).fetchone()
    except sqlite3.Error:
        return None, ""
    finally:
        conn.close()
    if row is None or row[0] is None:
        return None, ""
    value = str(row[0]).strip()
    return (value, "") if value else (None, "")


def parse_layout_text(text: str, *, origin: str = "import") -> Layout:
    """Valide un fichier de configuration sans toucher au disque."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise LayoutError(
            "Fichier de configuration illisible "
            f"(ligne {exc.lineno}, colonne {exc.colno})."
        ) from exc
    return parse_layout(data, origin=origin)


def read_layout(
    path: Optional[Path | str] = None,
    *,
    db_path: Optional[Path | str] = None,
) -> tuple[Optional[Layout], str]:
    """Lit la disposition effective, sans jamais lever d'exception.

    Priorite : base PretGo (cle ``tournee_etablissement_json``), puis fichier
    ``etablissement.json``, puis tri par defaut. Une valeur invalide en base ou
    dans le fichier produit un message lisible et ne bloque jamais la tournee.
    """
    raw_db, _db_message = _layout_setting(db_path)
    db_problem = ""
    if raw_db:
        try:
            return parse_layout_text(raw_db, origin="base PretGo"), ""
        except LayoutError as exc:
            db_problem = f"Configuration en base invalide : {exc}"

    file_layout, file_problem = _read_layout_file(path)
    if file_layout is not None:
        if db_problem:
            return (
                file_layout,
                db_problem
                + f" Fichier de repli utilisé ({file_layout.origin}).",
            )
        return file_layout, ""
    if db_problem:
        return None, db_problem + " Tri par défaut utilisé."
    return None, file_problem


def _read_setting_value(
    db_path: Optional[Path | str], key: str
) -> Optional[str]:
    """Lit une valeur de ``parametres`` sans jamais ecrire dans la base."""
    if not db_path:
        return None
    path = Path(str(db_path)).expanduser()
    if not path.is_file():
        return None
    try:
        conn = sqlite3.connect(_db_uri(path), uri=True)
    except sqlite3.Error:
        return None
    try:
        conn.execute("PRAGMA query_only = ON")
        row = conn.execute(
            "SELECT valeur FROM parametres WHERE cle = ?", (key,)
        ).fetchone()
    except sqlite3.Error:
        return None
    finally:
        conn.close()
    if row is None or row[0] is None:
        return None
    value = str(row[0]).strip()
    return value or None


def read_room_catalog(
    db_path: Optional[Path | str], *, today: Optional[dt.date] = None
) -> dict[str, dict[str, Any]]:
    """Catalogue des salles deja vues : ``{nom normalise: infos}``.

    Une valeur invalide est ignoree : la page doit rester utilisable et
    proposer de recreer le catalogue, jamais afficher une erreur muette.
    """
    raw = _read_setting_value(db_path, ROOM_CATALOG_DB_KEY)
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    salles = data.get("salles") if isinstance(data, dict) else None
    if not isinstance(salles, list):
        return {}
    current = today or dt.date.today()
    catalog: dict[str, dict[str, Any]] = {}
    for item in salles:
        if not isinstance(item, dict):
            continue
        name = " ".join(str(item.get("nom") or "").split())
        if not name or len(name) > 60:
            continue
        seen = str(item.get("derniere_vue") or "").strip()
        try:
            seen_day = dt.date.fromisoformat(seen)
        except ValueError:
            seen_day = current
        first = str(item.get("premiere_vue") or "").strip()
        try:
            first_day = dt.date.fromisoformat(first)
        except ValueError:
            first_day = seen_day
        key = _normalize(name)
        if key in catalog:
            continue
        catalog[key] = {
            "nom": name,
            "premiere_vue": first_day.isoformat(),
            "derniere_vue": seen_day.isoformat(),
        }
    return catalog


def merge_room_catalog(
    catalog: dict[str, dict[str, Any]],
    rooms: Any,
    *,
    today: Optional[dt.date] = None,
) -> dict[str, dict[str, Any]]:
    """Ajoute les salles lues du jour, sans effacer les anciennes."""
    current = (today or dt.date.today()).isoformat()
    merged = {key: dict(value) for key, value in catalog.items()}
    for raw in rooms or []:
        name = " ".join(str(raw or "").split())
        if not name or len(name) > 60 or name == UNKNOWN_ROOM:
            continue
        key = _normalize(name)
        if not key:
            continue
        existing = merged.get(key)
        if existing is None:
            merged[key] = {
                "nom": name,
                "premiere_vue": current,
                "derniere_vue": current,
            }
        else:
            existing["nom"] = name
            existing["derniere_vue"] = current
    return merged


def save_room_catalog(
    catalog: dict[str, dict[str, Any]], db_path: Path | str
) -> None:
    """Ecrit le catalogue en une transaction, uniquement sur action explicite."""
    target = Path(db_path).expanduser()
    if not target.is_file():
        raise LayoutError(
            "Base PretGo introuvable pour enregistrer les salles vues."
        )
    salles = sorted(
        catalog.values(), key=lambda item: _normalize(item.get("nom", ""))
    )
    text = json.dumps(
        {"version": 1, "salles": salles},
        ensure_ascii=False,
        separators=(",", ":"),
    )
    try:
        conn = sqlite3.connect(str(target))
    except sqlite3.Error as exc:
        raise LayoutError(
            "Base PretGo illisible pour enregistrer les salles "
            f"({type(exc).__name__})."
        ) from exc
    try:
        with conn:
            conn.execute(
                "INSERT OR REPLACE INTO parametres (cle, valeur) "
                "VALUES (?, ?)",
                (ROOM_CATALOG_DB_KEY, text),
            )
    except sqlite3.Error as exc:
        raise LayoutError(
            "Enregistrement des salles vues impossible "
            f"({type(exc).__name__})."
        ) from exc
    finally:
        conn.close()


def catalog_rows(
    catalog: dict[str, dict[str, Any]], *, today: Optional[dt.date] = None
) -> list[dict[str, Any]]:
    """Liste triee, avec le drapeau « ancienne » calcule sur 30 jours."""
    current = today or dt.date.today()
    rows: list[dict[str, Any]] = []
    for item in catalog.values():
        raw_seen = str(item.get("derniere_vue") or "").strip()
        if raw_seen:
            try:
                seen = dt.date.fromisoformat(raw_seen)
            except ValueError:
                seen = current
        else:
            # Salle ajoutée à la main : aucune date de passage dans Pronote.
            seen = None
        age = (current - seen).days if seen is not None else 0
        rows.append(
            {
                "nom": item.get("nom", ""),
                "derniere_vue": seen.isoformat() if seen is not None else "",
                "ancienne": age > ROOM_HISTORY_DAYS,
            }
        )
    rows.sort(
        key=lambda row: (
            row["ancienne"],
            _room_sequence_key(row["nom"]),
            _normalize(row["nom"]),
        )
    )
    return rows


def _room_prefix_parts(room: str) -> tuple[str, str]:
    """Sépare le préfixe alphabétique (1 à 3 lettres) du numéro de salle.

    Lecture linéaire, sans expression régulière sur la saisie : un nom très
    long ou rempli d'espaces ne peut pas ralentir la page.
    """
    text = str(room or "").strip()
    count = 0
    while (
        count < len(text)
        and count < 3
        and text[count].isascii()
        and text[count].isalpha()
    ):
        count += 1
    if count == 0:
        return "", ""
    if count < len(text) and text[count].isascii() and text[count].isalpha():
        return "", ""
    rest = text[count:].lstrip(" -_")
    if not rest or not rest[0].isdigit():
        return "", ""
    return text[:count].upper(), rest


def room_prefix(room: str) -> str:
    """Prefixe alphabétique d'une vraie salle numérotée, sinon vide.

    ``Forum``, ``Multimédia`` ou ``PSDS`` ne sont pas des préfixes : ils vont
    dans les cas particuliers, jamais dans une zone inventée.
    """
    prefix, _rest = _room_prefix_parts(room)
    return prefix


def proposed_zone_mode(room: str) -> str:
    """Proposition visible, jamais appliquée sans confirmation."""
    _prefix, rest = _room_prefix_parts(room)
    if not rest:
        return ZONE_MODE_MANUEL
    digits = "".join(char for char in rest if char.isdigit())
    return ZONE_MODE_ETAGE if len(digits) >= 3 else ZONE_MODE_SIMPLE


def propose_layout_from_rooms(
    rooms: Any, *, etablissement: str = ""
) -> Layout:
    """Construit une proposition a partir des seules salles deja lues."""
    grouped: dict[str, list[str]] = {}
    special: list[str] = []
    seen: set[str] = set()
    for raw in rooms or []:
        name = " ".join(str(raw or "").split())
        key = _normalize(name)
        if not name or not key or key in seen:
            continue
        seen.add(key)
        prefix = room_prefix(name)
        if prefix:
            grouped.setdefault(prefix, []).append(name)
        else:
            special.append(name)

    layout = Layout(
        etablissement=" ".join(str(etablissement or "").split())[:120],
        default_name=DEFAULT_ZONE_NAME,
    )
    for position, prefix in enumerate(sorted(grouped), start=1):
        names = grouped[prefix]
        modes = {proposed_zone_mode(name) for name in names}
        mode = (
            ZONE_MODE_ETAGE
            if modes == {ZONE_MODE_ETAGE}
            else ZONE_MODE_SIMPLE
        )
        layout.zones[_normalize(prefix)] = Zone(
            id=prefix,
            nom=PREFIX_ZONE_NAMES.get(prefix, f"Bâtiment {prefix}"),
            ordre=position * 10,
            mode=mode,
        )
        for name in names:
            layout.rules.append(RoomRule(motif=name, zone=prefix))
    for name in special:
        layout.rules.append(RoomRule(motif=name, zone=layout.default_zone))
    return layout


def layout_to_dict(layout: Layout) -> dict[str, Any]:
    """Schema JSON stable, relisible et modifiable a la main."""
    zones = sorted(
        layout.zones.values(),
        key=lambda zone: (zone.ordre, _normalize(zone.id)),
    )
    return {
        "version": LAYOUT_VERSION,
        "etablissement": layout.etablissement,
        "zones": [
            {
                "id": zone.id,
                "nom": zone.nom,
                "ordre": zone.ordre,
                "mode": zone.mode,
            }
            for zone in zones
        ],
        "salles": [
            {
                "motif": rule.motif,
                "zone": rule.zone,
                **({"ordre": rule.ordre} if rule.ordre is not None else {}),
                **({"batiment": rule.batiment} if rule.batiment else {}),
                **({"etage": rule.etage} if rule.etage else {}),
                **({"numero": rule.numero} if rule.numero else {}),
            }
            for rule in layout.rules
        ],
        "defaut": {"zone": layout.default_zone, "nom": layout.default_name},
    }


def layout_to_json(layout: Layout, *, indent: Optional[int] = 2) -> str:
    """JSON standard exportable, lisible et rechargeable tel quel."""
    text = json.dumps(layout_to_dict(layout), ensure_ascii=False, indent=indent)
    return text + "\n"


def save_layout(layout: Layout, db_path: Path | str) -> None:
    """Enregistre la disposition dans la base PretGo, en une transaction.

    Le schema est revalide avant l'ecriture : une ``Layout`` incoherente est
    refusee et la base garde sa valeur precedente. Une seule ligne (cle
    unique) est ecrite ; aucune autre table n'est touchee.
    """
    target = Path(db_path).expanduser()
    if not target.is_file():
        raise LayoutError(
            "Base PretGo introuvable pour enregistrer la disposition : "
            f"{target}"
        )
    payload = layout_to_dict(layout)
    parse_layout(payload)  # validation finale avant toute ecriture
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    try:
        conn = sqlite3.connect(str(target))
    except sqlite3.Error as exc:
        raise LayoutError(
            "Base PretGo illisible pour enregistrer la disposition "
            f"({type(exc).__name__})."
        ) from exc
    try:
        with conn:  # commit si tout passe, rollback sinon
            conn.execute(
                "INSERT OR REPLACE INTO parametres (cle, valeur) "
                "VALUES (?, ?)",
                (LAYOUT_DB_KEY, text),
            )
    except sqlite3.Error as exc:
        raise LayoutError(
            "Enregistrement de la disposition impossible dans la base "
            f"PretGo ({type(exc).__name__})."
        ) from exc
    finally:
        conn.close()


def write_layout(layout: Layout, path: Optional[Path | str] = None) -> Path:
    """Ecrit la disposition dans un fichier JSON, par remplacement atomique.

    Reserve au repli fichier, aux tests et a un usage manuel : la page
    enregistre dans la base PretGo, pas dans ce fichier.
    """
    target = layout_path(path)
    payload = layout_to_json(layout)
    temporary = target.with_name(target.name + ".tmp")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary.write_text(payload, encoding="utf-8")
        os.replace(temporary, target)
    except OSError as exc:
        try:
            temporary.unlink()
        except OSError:
            pass
        raise LayoutError(
            f"Enregistrement impossible dans {target} : "
            f"{type(exc).__name__}."
        ) from exc
    return target


def add_zone(
    layout: Layout,
    zone_id: Any,
    nom: Any = "",
    ordre: Any = 0,
    mode: Any = ZONE_MODE_SIMPLE,
) -> Layout:
    value = " ".join(str(zone_id or "").split())
    if not value:
        raise LayoutError("L'identifiant de zone est obligatoire.")
    if _normalize(value) == _normalize(layout.default_zone):
        raise LayoutError(
            f"La zone « {value} » est réservée aux salles non déclarées."
        )
    if _normalize(value) in layout.zones:
        raise LayoutError(f"La zone « {value} » existe déjà.")
    order = _layout_int(ordre, "L'ordre de la zone")
    label = " ".join(str(nom or "").split()) or value
    if len(label) > 120:
        raise LayoutError("Le nom de la zone est limité à 120 caractères.")
    chosen_mode = normalize_zone_mode(mode)
    layout.zones[_normalize(value)] = Zone(
        id=value, nom=label, ordre=order, mode=chosen_mode
    )
    return layout


def add_room(
    layout: Layout, motif: Any, zone_id: Any, ordre: Any = None
) -> Layout:
    text = _validate_motif(motif, "La salle")
    key = _normalize(text)
    for existing in layout.rules:
        if _normalize(existing.motif) == key:
            raise LayoutError(f"La salle « {text} » est déjà classée.")
    zone = str(zone_id or "").strip()
    if not zone:
        raise LayoutError("Choisissez la zone de la salle.")
    if (
        _normalize(zone) not in layout.zones
        and _normalize(zone) != _normalize(layout.default_zone)
    ):
        raise LayoutError(
            f"La zone « {zone} » n'existe pas. Choisissez une zone de la "
            "liste, puis réessayez."
        )
    order: Optional[int] = None
    if ordre not in (None, ""):
        order = _layout_int(ordre, "L'ordre de la salle")
        if order < 0:
            raise LayoutError("L'ordre de la salle doit être positif ou nul.")
    layout.rules.append(RoomRule(motif=text, zone=zone, ordre=order))
    return layout


def remove_zone(layout: Layout, zone_id: Any) -> Layout:
    key = _normalize(zone_id)
    if key not in layout.zones:
        raise LayoutError(f"La zone « {zone_id} » n'existe pas.")
    used = [rule.motif for rule in layout.rules if _normalize(rule.zone) == key]
    if used:
        raise LayoutError(
            "Impossible de retirer la zone : "
            + ", ".join(used)
            + " y sont encore classées. Classez d'abord ces salles "
            "dans une autre zone."
        )
    del layout.zones[key]
    return layout


def remove_room(layout: Layout, index: Any) -> Layout:
    position = _layout_int(index, "La salle à retirer")
    if not 0 <= position < len(layout.rules):
        raise LayoutError("Cette salle n'existe pas dans l'ordre.")
    del layout.rules[position]
    return layout


def set_layout_meta(
    layout: Layout, etablissement: Any, default_nom: Any
) -> Layout:
    name = " ".join(str(etablissement or "").split())
    if len(name) > 120:
        raise LayoutError(
            "Le nom de l'établissement est limité à 120 caractères."
        )
    layout.etablissement = name
    label = " ".join(str(default_nom or "").split())
    if label:
        if len(label) > 120:
            raise LayoutError(
                "Le nom de la zone par défaut est limité à 120 caractères."
            )
        layout.default_name = label
    return layout


def _declared_number_key(value: Any) -> tuple[Any, ...]:
    """Numéro déclaré : les nombres d'abord, puis le texte, puis l'absence."""
    text = " ".join(str(value or "").split())
    if not text:
        return (2, 0, "")
    if text.isdigit():
        return (0, int(text), text)
    return (1, 0, text.casefold())


def _declared_floor_key(value: Any) -> tuple[Any, ...]:
    text = " ".join(str(value or "").split())
    if not text:
        return (2, 0, "")
    if text.lstrip("-").isdigit():
        return (0, int(text), text)
    return (1, 0, text.casefold())


def _name_digits(room: str) -> Optional[tuple[int, int, int]]:
    """Ancienne lecture du nom : nombre complet, étage, reste. Jamais stockée."""
    match = re.search(r"\d+", _normalize(room))
    if not match:
        return None
    digits = match.group(0)
    return (
        int(digits),
        int(digits[0]),
        int(digits[1:]) if len(digits) > 1 else 0,
    )


def _room_sequence_key(
    room: str, rule: Optional[RoomRule] = None
) -> tuple[Any, ...]:
    """Numéro déclaré quand il existe, sinon ancienne lecture du nom."""
    text = _normalize(room)
    if rule is not None and rule.numero:
        return _declared_number_key(rule.numero) + (text,)
    digits = _name_digits(room)
    if digits is not None:
        return (0, digits[0], "") + (text,)
    return (1, 0, "") + (text,)


def _room_floor_key(
    room: str, rule: Optional[RoomRule] = None
) -> tuple[Any, ...]:
    """Étage puis numéro déclarés, sinon ancienne lecture du nom.

    L'ancienne lecture (L115 -> étage 1 salle 15 ; V302 -> 3, 2) sert de
    repli, y compris pour un champ déclaré laissé vide : aucune valeur
    n'est devinée puis stockée.
    """
    text = _normalize(room)
    digits = _name_digits(room)
    name_floor = (0, digits[1], "") if digits is not None else (2, 0, "")
    name_rest = (0, digits[2], "") if digits is not None else (2, 0, "")
    if rule is None or not (rule.etage or rule.numero):
        # Repli exact sur l'ancienne lecture : étage puis reste du nombre.
        return (0,) + name_floor + name_rest + (text,)
    floor = _declared_floor_key(rule.etage) if rule.etage else name_floor
    number = (
        _declared_number_key(rule.numero)
        if rule.numero
        else (0, digits[0], "") if digits is not None else (2, 0, "")
    )
    return (0,) + floor + number + (text,)


def _room_order_key(
    room: str, layout: Optional[Layout]
) -> tuple[Any, ...]:
    """Ordre complet : zone, ordre manuel éventuel, puis mode de la zone."""
    if layout is None:
        return (0, 0, "", 1, _room_sequence_key(room))
    zone = zone_for_room(room, layout)
    if zone is None or _normalize(zone.id) == _normalize(layout.default_zone):
        base: tuple[Any, ...] = (1, 0, "")
    else:
        base = (0, zone.ordre, _normalize(zone.id))
    rule = matching_rule(room, layout)
    # Un ordre manuel n'est prioritaire que dans une zone réglée en manuel :
    # repasser la zone en numéro simple ou en étage ignore ces valeurs sans
    # les effacer, pour pouvoir revenir au manuel sans tout ressaisir.
    if (
        rule is not None
        and rule.ordre is not None
        and zone is not None
        and zone.mode == ZONE_MODE_MANUEL
    ):
        return base + (0, rule.ordre, _normalize(room))
    if zone is None:
        return base + (1, _room_sequence_key(room, rule))
    if zone.mode == ZONE_MODE_MANUEL:
        return base + (2, 0, _normalize(room))
    if zone.mode == ZONE_MODE_ETAGE:
        return base + (1, _room_floor_key(room, rule))
    return base + (1, _room_sequence_key(room, rule))


def _room_rank(room: str, layout: Optional[Layout]) -> tuple[Any, ...]:
    return _room_order_key(room, layout)


def _default_room_key(room: str) -> tuple[Any, ...]:
    if room == UNKNOWN_ROOM:
        return (1, "\uffff", room.casefold())
    return (0, _normalize(room), room.casefold())


def _entry_name_key(entry: RouteEntry) -> tuple[Any, ...]:
    return (
        _normalize(entry.student.nom),
        _normalize(entry.student.prenom),
        entry.student.key,
    )


def _entry_urgency_key(entry: RouteEntry) -> tuple[Any, ...]:
    return _urgency_key(entry.student)


def sort_stops(
    stops: Any,
    sort_mode: str = DEFAULT_SORT_MODE,
    layout: Optional[Layout] = None,
) -> list[Stop]:
    """Trie les arrets et les eleves d'un arret selon le mode demande."""
    mode = normalize_sort_mode(sort_mode)
    stop_list = list(stops)
    if mode == SORT_SALLE:
        ordered = sorted(
            stop_list,
            key=lambda stop: (
                _default_room_key(stop.room),
                stop.start,
                stop.end or dt.datetime.min,
            ),
        )
    elif mode == SORT_ETABLISSEMENT and layout is not None:
        ordered = sorted(
            stop_list,
            key=lambda stop: (
                stop.start,
                stop.end or dt.datetime.min,
                _room_rank(stop.room, layout),
                _normalize(stop.room),
                stop.room.casefold(),
            ),
        )
    else:
        ordered = sorted(
            stop_list,
            key=lambda stop: (
                stop.start,
                _normalize(stop.room)
                if stop.room != UNKNOWN_ROOM
                else "\uffff",
                stop.room.casefold(),
            ),
        )
    entry_key = _entry_urgency_key if mode == SORT_URGENCE else _entry_name_key
    for stop in ordered:
        stop.entries.sort(key=entry_key)
    return ordered


def _payload_stop_key(
    stop: dict[str, Any], layout: Layout
) -> tuple[Any, ...]:
    room = str(stop.get("room") or "")
    return (
        str(stop.get("start") or ""),
        str(stop.get("end") or ""),
        _room_rank(room, layout),
        _normalize(room),
        room.casefold(),
    )


def _payload_urgency_key(entry: dict[str, Any]) -> tuple[Any, ...]:
    retard = entry.get("retard_heures")
    if retard is None:
        return (1, 0.0)
    try:
        return (0, -float(retard))
    except (TypeError, ValueError):
        return (1, 0.0)


def sort_payload(
    data: dict[str, Any],
    sort_mode: str = DEFAULT_SORT_MODE,
    layout: Optional[Layout] = None,
) -> dict[str, Any]:
    """Reordonne une tournee deja serialisee, sans modifier le cache.

    La page garde ainsi un seul resultat Pronote par date/heure : changer de
    mode ou de disposition ne relance aucune requete.
    """
    mode = normalize_sort_mode(sort_mode)
    if mode == SORT_ETABLISSEMENT and layout is None:
        mode = DEFAULT_SORT_MODE
    stops = list(data.get("stops") or [])
    if mode == SORT_SALLE:
        stops.sort(
            key=lambda stop: (
                _default_room_key(str(stop.get("room") or "")),
                str(stop.get("start") or ""),
                str(stop.get("end") or ""),
            )
        )
    elif mode == SORT_ETABLISSEMENT and layout is not None:
        stops.sort(key=lambda stop: _payload_stop_key(stop, layout))
    else:
        stops.sort(
            key=lambda stop: (
                str(stop.get("start") or ""),
                _default_room_key(str(stop.get("room") or "")),
            )
        )
    ordered: list[dict[str, Any]] = []
    for stop in stops:
        students = list(stop.get("students") or [])
        if mode == SORT_URGENCE:
            students.sort(key=_payload_urgency_key)
        ordered.append({**stop, "students": students})
    result = dict(data)
    result["stops"] = ordered
    result["sort_mode"] = mode
    return result


def layout_preview(
    stops: list[dict[str, Any]], layout: Layout
) -> list[dict[str, Any]]:
    """Ordre de visite lisible, calcule sur les arrets deja serialises."""
    rows: list[dict[str, Any]] = []
    for stop in sorted(
        stops or [], key=lambda item: _payload_stop_key(item, layout)
    ):
        room = str(stop.get("room") or "")
        zone = zone_for_room(room, layout)
        rows.append(
            {
                "start": stop.get("start") or "",
                "end": stop.get("end") or "",
                "room": room,
                "zone": zone.nom if zone is not None else "",
                "count": len(stop.get("students") or []),
            }
        )
    return rows


def run_report(
    source: Path | str,
    *,
    day: dt.date,
    at: dt.time,
    limit: int = DEFAULT_LIMIT,
    pronote: Optional[PronoteGateway] = None,
    source_kind: str = "auto",
    reference: Optional[dt.datetime] = None,
    sort_mode: str = DEFAULT_SORT_MODE,
    layout: Optional[Layout] = None,
    day_start: Optional[dt.time] = None,
    day_end: Optional[dt.time] = None,
    fallback_place: str = "",
    tournee_minutes: int = DEFAULT_TOURNEE_MINUTES,
) -> Report:
    """Construit la representation interne de la tournee, sans affichage."""
    students, _source_label = load_students(
        source, source_kind=source_kind, reference=reference
    )
    selected, total = select_students(students, limit)
    if not selected:
        mode = normalize_sort_mode(sort_mode)
        if mode == SORT_ETABLISSEMENT and layout is None:
            mode = DEFAULT_SORT_MODE
        return Report(
            day=day,
            at=at,
            total_students=total,
            selected_students=0,
            stops=[],
            no_course=[],
            unresolved=[],
            pronote_requests=0,
            sort_mode=mode,
            day_start=day_start,
            day_end=day_end,
            tournee_minutes=normalize_tournee_minutes(tournee_minutes),
        )
    if pronote is None:
        raise TourneeError(
            "Une passerelle Pronote est requise pour construire la tournee."
        )
    return build_report(
        selected,
        pronote,
        day,
        at,
        total_students=total,
        sort_mode=sort_mode,
        layout=layout,
        day_start=day_start,
        day_end=day_end,
        fallback_place=fallback_place,
        tournee_minutes=tournee_minutes,
    )


def run_tournee(
    source: Path | str,
    *,
    day: dt.date,
    at: dt.time,
    limit: int = DEFAULT_LIMIT,
    pronote: Optional[PronoteGateway] = None,
    source_kind: str = "auto",
    reference: Optional[dt.datetime] = None,
    sort_mode: str = DEFAULT_SORT_MODE,
    layout: Optional[Layout] = None,
    day_start: Optional[dt.time] = None,
    day_end: Optional[dt.time] = None,
    fallback_place: str = "",
    tournee_minutes: int = DEFAULT_TOURNEE_MINUTES,
) -> dict[str, Any]:
    """Contrat public PretGo : renvoie directement le dict serialisable."""
    return report_to_dict(
        run_report(
            source,
            day=day,
            at=at,
            limit=limit,
            pronote=pronote,
            source_kind=source_kind,
            reference=reference,
            sort_mode=sort_mode,
            layout=layout,
            day_start=day_start,
            day_end=day_end,
            fallback_place=fallback_place,
            tournee_minutes=tournee_minutes,
        )
    )
