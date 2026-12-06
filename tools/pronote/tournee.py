#!/usr/bin/env python3
"""Tournee du jour des eleves qui n'ont pas rendu un pret.

Les prets de materiel de la FabLab Suite sont stockes par PretGo dans
``PretGo/data/gestion_prets.db`` (ou ``PretGo/docker-data/data`` en Docker),
pas dans les tables de Fabtrack (machines/consommations). Ce script lit cette
base en mode SQLite ``ro``, sans jamais ecrire ni modifier un pret.

Pour chaque eleve en retard, il cherche son cours en cours ou son prochain
cours du jour dans Pronote, puis regroupe les eleves par creneau et par salle.
La connexion, la recherche des eleves et la lecture de l'emploi du temps sont
celles de ``whereis.py`` ; aucun secret n'est ecrit dans ce fichier.

Exemples :
    python tools/pronote/tournee.py
    python tools/pronote/tournee.py --json
    python tools/pronote/tournee.py --file tools/pronote/exemple_retards.csv
    python tools/pronote/tournee.py --db PretGo/data/gestion_prets.db --limit 15
    python tools/pronote/tournee.py --backup "C:\\...\\sauvegarde.pretgo"

Documentation : tools/pronote/README.md
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unicodedata
import zipfile
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator, Optional
from urllib.parse import quote

try:
    from . import probe, whereis
except ImportError:  # execution directe : python tools/pronote/tournee.py
    import probe  # type: ignore[no-redef]
    import whereis  # type: ignore[no-redef]


EXIT_OK = 0
EXIT_UNEXPECTED = 1
EXIT_CONFIG = 2
EXIT_AUTH = 3
EXIT_LOOKUP = 4
EXIT_NETWORK = 5

DEFAULT_LIMIT = 25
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

PERSONNEL_TAB = 131


class TourneeError(Exception):
    """Erreur lisible qui doit etre affichee sans trace Python."""


class DataError(TourneeError):
    """Fichier CSV, base PretGo ou sauvegarde .pretgo inexploitable."""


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


@dataclass
class ClassState:
    status: str = "ok"
    roster: list[whereis.StudentRef] = field(default_factory=list)
    timetable: Optional[whereis.TimetableResult] = None
    message: str = ""
    suggestions: list[str] = field(default_factory=list)


@dataclass
class RouteEntry:
    student: Student
    status: str
    lesson: Optional[whereis.Lesson] = None
    message: str = ""
    suggestions: list[str] = field(default_factory=list)
    candidates: list[str] = field(default_factory=list)
    matched_name: str = ""
    matched_kind: str = ""
    matched_category: str = ""
    matched_label: str = ""
    matched_function: str = ""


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
    personnel: list[RouteEntry] = field(default_factory=list)
    off_pause: list[RouteEntry] = field(default_factory=list)
    off_eps: list[RouteEntry] = field(default_factory=list)


# ---------------------------------------------------------------------------
# PretGo : lecture seule
# ---------------------------------------------------------------------------


def _normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value or "")
    without_accents = "".join(
        char for char in decomposed if not unicodedata.combining(char)
    )
    return " ".join(without_accents.casefold().split())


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
    text = probe._label(value, "").replace("#", " ")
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


def _load_personnel(
    client: Any, *, verbose: bool = False
) -> tuple[list[Person], int]:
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
    except Exception as exc:  # noqa: BLE001
        requests = 1
        staff = []
        if verbose:
            info(f"  [!] Liste des personnels indisponible : {type(exc).__name__}")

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
        )
    return people, requests


def _lesson_exclusion(lesson: whereis.Lesson) -> str:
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

    repo = Path(__file__).resolve().parents[2]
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


def _split_materiel(value: str) -> list[str]:
    text = " ".join((value or "").split())
    if not text:
        return ["(non précisé)"]
    # Les prêts multi-objets sont enregistrés avec " + " par PretGo.
    parts = [part.strip() for part in text.split(" + ") if part.strip()]
    return parts or [text]


def read_pretgo_loans(path: Path, now: dt.datetime) -> list[Loan]:
    """Lit les prets ouverts en retard dans PretGo, sans ecrire dans la base."""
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

        rows = conn.execute(
            """
            SELECT p.id AS pret_id, p.personne_id, p.descriptif_objets,
                   p.date_emprunt, p.duree_pret_heures, p.duree_pret_jours,
                   p.date_retour_prevue, p.classe_snapshot,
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

        loans: list[Loan] = []
        for row in rows:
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

            classe = str(row["classe_snapshot"] or row["personne_classe"] or "").strip()
            loans.append(
                Loan(
                    person_key=f"pretgo:{row['personne_id']}",
                    nom=str(row["nom"] or "").strip(),
                    prenom=str(row["prenom"] or "").strip(),
                    classe=classe,
                    materiel=materiel,
                    date_pret=str(row["date_emprunt"] or "").strip(),
                    overdue_hours=(now - echeance).total_seconds() / 3600.0,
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
# Pronote : reutilisation de whereis.py
# ---------------------------------------------------------------------------


def _class_state(
    student: Student,
    ctx: whereis.Context,
    states: dict[str, ClassState],
    *,
    verbose: bool,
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

    label = whereis.class_label(class_obj)
    identifier = whereis.class_identifier(class_obj)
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
        roster = whereis.fetch_roster(
            ctx.client,
            class_obj,
            ctx.period,
            kind=kind,
            verbose=verbose,
        )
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
) -> tuple[
    Optional[whereis.StudentRef],
    list[whereis.StudentRef],
    list[whereis.StudentRef],
]:
    """Retourne (eleve exact, doublons exacts, suggestions sures).

    Seul un nom complet exact, unique, peut etre retenu. Une ressemblance,
    meme avec le bon nom de famille, ne suffit jamais a placer un eleve dans
    un cours. Les suggestions ne servent qu'a la lecture.
    """
    exact = whereis.dedupe_records(
        [
            record
            for record in state.roster
            if whereis.name_exact(student.name, record.name)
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
        if _normalize(whereis.class_label(class_obj)) == target
    ]


def _same_surname_suggestions(
    records: list[whereis.StudentRef], student: Student, *, limit: int = 3
) -> list[whereis.StudentRef]:
    """Suggestions fortes : meme nom de famille exact, jamais un choix."""
    surname_tokens = set(_normalize(student.nom).split())
    if not surname_tokens:
        return []
    matches = [
        record
        for record in records
        if surname_tokens <= set(_normalize(record.name).split())
    ]
    return whereis.dedupe_records(matches)[:limit]


def _fetch_class_timetable(
    client: Any,
    state: ClassState,
    hit: whereis.StudentRef,
    day: dt.date,
    *,
    verbose: bool,
) -> tuple[Optional[whereis.TimetableResult], str]:
    if state.timetable is not None:
        return state.timetable, ""
    try:
        result = whereis.fetch_timetable(
            client,
            hit,
            day,
            window_days=1,
            verbose=verbose,
        )
    except Exception as exc:  # noqa: BLE001
        state.timetable = whereis.TimetableResult(
            status="error", tab=None, detail=type(exc).__name__
        )
        return state.timetable, f"emploi du temps indisponible ({type(exc).__name__})"
    state.timetable = result
    return result, ""


def _lesson_entry(student: Student, status: str, lesson: whereis.Lesson) -> RouteEntry:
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
    result: whereis.TimetableResult,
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
    current, next_lesson, canceled = whereis.summarize_lessons(lessons, at_dt)
    if current:
        return _lesson_entry(student, "en_cours", current[0])
    if next_lesson:
        return _lesson_entry(student, "prochain", next_lesson)
    message = "aucun cours restant aujourd'hui"
    if canceled:
        message = "cours annule, aucun autre cours aujourd'hui"
    return RouteEntry(student=student, status="sans_cours", message=message)


def build_report(
    students: list[Student],
    ctx: whereis.Context,
    day: dt.date,
    at: dt.time,
    *,
    total_students: Optional[int] = None,
    verbose: bool = False,
) -> Report:
    """Construit la feuille de route en cachant roster et EDT par classe."""
    at_dt = dt.datetime.combine(day, at)
    class_states: dict[str, ClassState] = {}
    counted_rosters: set[int] = set()
    entries: list[RouteEntry] = []
    requests = 0
    personnel_people: Optional[list[Person]] = None

    for student in students:
        state = _class_state(student, ctx, class_states, verbose=verbose)
        if state.status == "classe_inconnue":
            if personnel_people is None:
                personnel_people, extra_requests = _load_personnel(
                    ctx.client, verbose=verbose
                )
                requests += extra_requests
            matches = _match_personnel(student, personnel_people)
            if len(matches) == 1:
                person = matches[0]
                entries.append(
                    RouteEntry(
                        student=student,
                        status="personnel",
                        message=f"personnel Pronote ({person.label})",
                        matched_name=person.name,
                        matched_kind=person.kind,
                        matched_category=person.category,
                        matched_label=person.label,
                        matched_function=person.function,
                    )
                )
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
            result, error = _fetch_class_timetable(
                ctx.client, state, hit, day, verbose=verbose
            )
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
            requests += 1 + len(result.attempts)
        if result is None:
            entries.append(
                RouteEntry(
                    student=student,
                    status="edt_indisponible",
                    message="emploi du temps indisponible",
                )
            )
            continue
        entries.append(_schedule_entry(student, result, day, at_dt))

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
        room = (lesson.room or "inconnue").strip()
        key = (lesson.start, lesson.end, _normalize(room))
        stop = stops_by_key.get(key)
        if stop is None:
            stop = Stop(start=lesson.start, end=lesson.end, room=room)
            stops_by_key[key] = stop
        stop.entries.append(entry)

    def room_sort_key(stop: Stop) -> tuple[Any, ...]:
        return (
            stop.start,
            _normalize(stop.room) if stop.room != "inconnue" else "\uffff",
            stop.room.casefold(),
        )

    stops = sorted(stops_by_key.values(), key=room_sort_key)
    for stop in stops:
        stop.entries.sort(
            key=lambda entry: (
                _normalize(entry.student.nom),
                _normalize(entry.student.prenom),
                entry.student.key,
            )
        )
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

    return Report(
        day=day,
        at=at,
        total_students=total_students if total_students is not None else len(students),
        selected_students=len(students),
        stops=stops,
        no_course=no_course,
        unresolved=unresolved,
        pronote_requests=requests,
        personnel=personnel,
        off_pause=off_pause,
        off_eps=off_eps,
    )


# ---------------------------------------------------------------------------
# Sortie texte et JSON
# ---------------------------------------------------------------------------


def _date_label(day: dt.date) -> str:
    return f"{whereis.FRENCH_WEEKDAYS[day.weekday()]} {day:%d/%m/%Y}"


def _student_label(student: Student) -> str:
    return f"{student.name} ({student.classe or 'classe inconnue'})"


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


def _materiel_label(student: Student) -> str:
    return " + ".join(student.materiel) if student.materiel else "(non précisé)"


def _time_label(lesson: whereis.Lesson) -> str:
    end = lesson.end.strftime("%H:%M") if lesson.end else "fin inconnue"
    return f"{lesson.start:%H:%M}-{end}"


def entries_to_dict(entries: list[RouteEntry]) -> list[dict[str, Any]]:
    payload: list[dict[str, Any]] = []
    for entry in entries:
        item: dict[str, Any] = {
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
    return {
        "date": report.day.isoformat(),
        "at": report.at.strftime("%H:%M"),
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
        "pronote_requests": report.pronote_requests,
    }


def _entry_text(entry: RouteEntry, *, with_slot: bool = False) -> str:
    student = entry.student
    if entry.status == "personnel":
        category = _person_category_text(entry.matched_label, entry.matched_function)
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
    entry: RouteEntry, *, room: str = "", show_message: bool = False
) -> str:
    """Une seule ligne lisible dans un couloir : heure, salle, nom, matériel."""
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


def format_report(report: Report, *, verbose: bool = False) -> str:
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
            f"Limite --limit : {report.selected_students} élèves traités "
            f"sur {report.total_students} en retard."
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


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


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
        help=f"Nombre maximal d'élèves traités (défaut : {DEFAULT_LIMIT} ; 0 = tous).",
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


def _load_students(args: argparse.Namespace, reference: dt.datetime) -> tuple[list[Loan], str]:
    if args.csv_file:
        path = Path(args.csv_file).expanduser()
        return read_csv_loans(path), f"CSV {path}"
    if args.backup_file:
        backup = Path(args.backup_file).expanduser()
        with _open_pretgo_backup(backup) as db_path:
            loans = read_pretgo_loans(db_path, reference)
        return loans, f"Sauvegarde PretGo {backup}"
    path = Path(args.db).expanduser() if args.db else default_db_path()
    return read_pretgo_loans(path, reference), f"PretGo {path}"


def _select_limit(students: list[Student], limit: int) -> tuple[list[Student], int]:
    if limit <= 0 or len(students) <= limit:
        return students, len(students)
    return students[:limit], len(students)


def main(argv: Optional[list[str]] = None) -> int:
    _configure_console()
    args = parse_args(argv)
    try:
        reference = _reference_datetime(args)
        loans, source = _load_students(args, reference)
        students = aggregate_loans(loans)
        total = len(students)
        if not students:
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
            info(f"Source : {source} ; aucun prêt en retard.")
            return EXIT_OK

        selected, total = _select_limit(students, args.limit)
        cfg = _pronote_config(args, reference)
        pronotepy, client = whereis.connect(cfg)
        ctx = whereis.build_context(client, pronotepy, cfg)
        info(
            f"Connecté : {len(ctx.classes)} classe(s) accessible(s), "
            f"période {getattr(ctx.period, 'name', 'inconnue')}."
        )
        report = build_report(
            selected,
            ctx,
            cfg.day,
            cfg.at_time or reference.time().replace(second=0, microsecond=0),
            total_students=total,
            verbose=args.verbose,
        )
        if args.as_json:
            print(json.dumps(report_to_dict(report), ensure_ascii=False, indent=2))
        else:
            print(format_report(report, verbose=args.verbose))
        return EXIT_OK
    except probe.ConfigError as exc:
        print(f"[ECHEC] Configuration incomplète : {exc}", file=sys.stderr)
        return EXIT_CONFIG
    except whereis.LoginFailed as exc:
        print(f"[ECHEC] {exc}", file=sys.stderr)
        return exc.code
    except DataError as exc:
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
