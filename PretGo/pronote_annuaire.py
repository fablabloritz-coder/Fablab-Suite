"""Lecture de la liste des élèves Pronote pour la synchro de l'annuaire.

Tout l'accès Pronote reste ici : PretGo normalise les élèves en
``SourcePerson`` et ne renvoie jamais la réponse Pronote brute. Le module ne
modifie aucune donnée Pronote.

La lecture passe par la même route que la tournée du jour
(``ListeRessources``, onglet 105, JSON brut). Elle évite
``Class.students()``, qui construit des objets ``Student`` stricts et fait
échouer toute la synchro sur une seule classe dont un champ manque
(``ParsingError: Could not follow path``).

Un échec sur une classe est journalisé avec la classe, ``repr(exc)`` et la
traceback, puis la lecture continue. Le résultat porte la liste des classes
en échec : la route refuse alors de calculer le diff, afin qu'une classe
illisible ne produise jamais de désactivation proposée pour ses élèves.

Droits nécessaires : le compte doit voir les classes (liste des classes de
l'établissement) **et** la liste des élèves d'une classe (``ListeRessources``,
onglet 105), exactement comme la tournée du jour. Le droit « consulter le
menu » ne suffit pas. Ces libellés exacts dépendent de la version de Pronote ;
ce qui compte est que le compte voie les classes et leurs élèves.
"""

from __future__ import annotations

import datetime as dt
import logging
import traceback
from dataclasses import dataclass
from typing import Iterable, Optional

from annuaire_sync import SourcePerson
from pronote_config import (
    CONFIGURE_HINT,
    PRONOTE_DISABLED_MESSAGE,
    PronoteConfigError,
    pronote_enabled,
)
from pronote_tournee import (
    PronoteNotConfigured,
    PronoteUnavailable,
    RosterReadError,
    StudentRef,
    _pick_period,
    build_client,
    fetch_roster,
)

logger = logging.getLogger(__name__)

ANNUAIRE_FORBIDDEN_MESSAGE = (
    "Pronote n'a pas autorisé la lecture de la liste des élèves. Le compte "
    "Pronote doit pouvoir consulter les élèves et leurs classes : faites "
    "accorder ce droit par l'administrateur Pronote, puis réessayez dans "
    "PretGo → Réglages → Connexion Pronote. Si le droit est déjà accordé, "
    "vérifiez la connexion Pronote."
)
ANNUAIRE_EMPTY_MESSAGE = (
    "Pronote n'a renvoyé aucun élève pour les classes visibles. "
    "L'établissement peut être vide, ou le compte ne voit peut-être pas "
    "encore les élèves de ses classes. Vérifiez la connexion et les droits "
    "dans PretGo → Réglages → Connexion Pronote, sans conclure à un refus "
    "tant que Pronote n'a pas renvoyé d'erreur explicite."
)
ANNUAIRE_NOT_CONFIGURED_MESSAGE = (
    "Pronote n'est pas configuré : la synchro de l'annuaire est indisponible. "
    + CONFIGURE_HINT
)
ANNUAIRE_CONNECTION_MESSAGE = (
    "Impossible de lire la liste des élèves : Pronote n'a pas répondu ou la "
    "connexion a échoué. Vérifiez la connexion Pronote dans PretGo → Réglages "
    "→ Connexion Pronote, puis réessayez. Si la connexion fonctionne mais que "
    "Pronote refuse explicitement l'accès, le droit de consulter les élèves "
    "devra être accordé par l'administrateur Pronote."
)
ANNUAIRE_INCOMPLET_MESSAGE = (
    "Lecture Pronote incomplète : {echecs} classe(s) sur {total} n'ont pas pu "
    "être lues. Le diff n'a pas été calculé et aucune personne n'a été "
    "désactivée. Classes concernées : {details}. Signalez la classe et "
    "l'erreur si elle persiste, puis relancez « Recalculer le diff »."
)
ANNUAIRE_MIXTE_MESSAGE = (
    "Pronote n'a pas pu lire les élèves : {refus} classe(s) ont refusé "
    "l'accès (droit Pronote) et {inattendues} ont renvoyé une réponse "
    "inattendue. Le diff n'a pas été calculé et aucune personne n'a été "
    "désactivée. Détail : {details}."
)
ANNUAIRE_UNEXPECTED_MESSAGE = (
    "Pronote a renvoyé une réponse inattendue pour la lecture des élèves : "
    "ce n'est pas un refus de droit. Le diff n'a pas été calculé et aucune "
    "personne n'a été désactivée. Détail : {details}. Le champ exact et la "
    "traceback sont dans le journal PretGo ; transmettez-les si le problème "
    "persiste."
)


class AnnuaireUnavailable(Exception):
    """La source Pronote est absente, refuse l'accès ou ne renvoie rien."""

    def __init__(self, message: str, *, code: str = "annuaire_indisponible") -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ClassFailure:
    """Une classe dont la lecture Pronote a échoué, sans interrompre les autres."""

    classe: str
    erreur: str
    champ: str = ""
    droits: bool = False


class AnnuaireEleves(list):
    """Liste des élèves lus, avec l'état de lecture des classes.

    Sous-classe de ``list`` pour rester compatible avec les appelants qui
    attendent une simple liste d'élèves. ``echecs`` est vide quand toutes les
    classes ont été lues ; dans ce cas seulement le diff peut être calculé.
    """

    def __init__(
        self,
        eleves: Iterable[SourcePerson] = (),
        *,
        echecs: Iterable[ClassFailure] = (),
        classes_lues: int = 0,
        classes_total: int = 0,
    ) -> None:
        super().__init__(eleves)
        self.echecs = list(echecs)
        self.classes_lues = classes_lues
        self.classes_total = classes_total

    @property
    def complet(self) -> bool:
        return not self.echecs

    @property
    def details_echecs(self) -> str:
        return _details_echecs(self.echecs)

    @property
    def message_incomplet(self) -> str:
        return ANNUAIRE_INCOMPLET_MESSAGE.format(
            echecs=len(self.echecs),
            total=self.classes_total or len(self.echecs),
            details=self.details_echecs,
        )


def _clean(value: object, limit: int = 120) -> str:
    text = " ".join(str(value or "").replace("\r", " ").replace("\n", " ").split())
    return text[:limit]


def _split_full_name(full_name: str) -> tuple[str, str]:
    parts = [part for part in full_name.split() if part]
    if not parts:
        return "", ""
    if len(parts) == 1:
        return parts[0], ""
    # Pronote renvoie le plus souvent « NOM Prénom » : le premier mot en
    # capitales est le nom. Sinon, on garde l'ordre usuel « Prénom NOM ».
    if parts[0].isupper() and not parts[-1].isupper():
        return parts[0], " ".join(parts[1:])
    return parts[-1], " ".join(parts[:-1])


def _refus_droits(exc: Exception) -> bool:
    """Vrai seulement pour un refus de droit explicite.

    ``ParsingError`` / ``Could not follow path`` est une réponse Pronote
    inattendue, jamais un refus : le message de droits ne doit pas être affiché
    dans ce cas.
    """
    nom = type(exc).__name__.casefold()
    texte = f"{nom} {exc}".casefold()
    if "could not follow path" in texte or nom in {
        "parsingerror",
        "dataerror",
        "dateparsingerror",
    }:
        return False
    return any(
        marqueur in texte
        for marqueur in (
            "droit",
            "refus",
            "forbidden",
            "permission",
            "not allowed",
            "access denied",
            "non autoris",
            "interdit",
        )
    )


def _detail_erreur(exc: Exception) -> str:
    message = _clean(exc, 180)
    nom = type(exc).__name__
    return f"{nom}: {message}" if message else nom


def _champ_erreur(exc: Exception) -> str:
    chemin = getattr(exc, "path", ()) or getattr(exc, "champ", "") or ()
    if isinstance(chemin, str):
        return chemin
    return ".".join(str(partie) for partie in chemin)


def _details_echecs(echecs: list[ClassFailure]) -> str:
    return "; ".join(
        f"{echec.classe} ({echec.erreur}"
        + (f", champ {echec.champ}" if echec.champ else "")
        + (", refus de droit" if echec.droits else ", réponse inattendue")
        + ")"
        for echec in echecs
    )


def _lire_classe(
    client: object, classe: object, period: object
) -> list[StudentRef]:
    """Lit une classe par la route brute de la tournée, sans `Class.students`.

    Le mode strict transforme une réponse sans `listeRessources` ou un élève
    non exploitable en échec de classe, au lieu de rendre une liste partielle
    qui pourrait faire proposer des désactivations.
    """
    return fetch_roster(client, classe, period, kind=1, strict=True)


def _normaliser_classe(
    students: list[StudentRef], nom_classe: str
) -> list[SourcePerson]:
    """Convertit une classe lue en personnes ; refuse une fiche incomplète."""
    personnes: list[SourcePerson] = []
    for student in students:
        student_id = _clean(student.student_id)
        if not student_id:
            raise RosterReadError(
                "élève sans identifiant exploitable", champ="N"
            )
        nom = _clean(getattr(student, "nom", "") or "")
        prenom = _clean(getattr(student, "prenom", "") or "")
        if not nom or not prenom:
            nom_lu, prenom_lu = _split_full_name(_clean(student.name))
            nom = nom or nom_lu
            prenom = prenom or prenom_lu
        if not nom:
            raise RosterReadError("élève sans nom exploitable", champ="L")
        personnes.append(
            SourcePerson(
                source_id=student_id,
                nom=nom,
                prenom=prenom,
                classe=nom_classe,
                date_naissance=_clean(
                    getattr(student, "date_naissance", "") or ""
                ),
                categorie="eleve",
            )
        )
    return personnes


def fetch_students(day: Optional[dt.date] = None) -> AnnuaireEleves:
    """Liste normalisée des élèves visibles par le compte Pronote.

    Une classe illisible n'interrompt plus les autres : elle est nommée,
    comptée et exposée dans ``AnnuaireEleves.echecs``. ``AnnuaireUnavailable``
    n'est levée que si aucune classe n'a pu être lue, avec un message qui
    distingue un vrai refus de droit d'une réponse Pronote inattendue.
    """
    if not pronote_enabled():
        raise AnnuaireUnavailable(
            PRONOTE_DISABLED_MESSAGE, code="feature_disabled"
        )
    day = day or dt.date.today()
    try:
        client = build_client(detailed=True)
    except PronoteNotConfigured as exc:
        raise AnnuaireUnavailable(
            ANNUAIRE_NOT_CONFIGURED_MESSAGE, code="pronote_non_configure"
        ) from exc
    except PronoteConfigError as exc:
        raise AnnuaireUnavailable(
            f"Configuration Pronote invalide : {exc} Corrigez-la dans PretGo → "
            "Réglages → Connexion Pronote, puis réessayez.",
            code="config_invalide",
        ) from exc
    except PronoteUnavailable as exc:
        # Les erreurs typées (identifiants, double auth, URL) gardent leur
        # message. Une erreur générique peut cacher un refus de droit élèves
        # survenu pendant le login : le message couvre les deux causes.
        code = getattr(exc, "code", "")
        if code:
            raise AnnuaireUnavailable(str(exc), code=code) from exc
        raise AnnuaireUnavailable(
            ANNUAIRE_CONNECTION_MESSAGE, code="pronote_indisponible"
        ) from exc

    try:
        classes = list(getattr(client, "classes", []) or [])
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "Annuaire Pronote : lecture des classes refusée (%r)\n%s",
            exc,
            traceback.format_exc(),
        )
        if _refus_droits(exc):
            raise AnnuaireUnavailable(
                ANNUAIRE_FORBIDDEN_MESSAGE, code="annuaire_refuse"
            ) from exc
        raise AnnuaireUnavailable(
            ANNUAIRE_UNEXPECTED_MESSAGE.format(
                details=f"liste des classes ({_detail_erreur(exc)})"
            ),
            code="annuaire_inattendu",
        ) from exc

    if not classes:
        raise AnnuaireUnavailable(ANNUAIRE_EMPTY_MESSAGE, code="annuaire_vide")

    period = _pick_period(client, day)
    eleves: dict[str, SourcePerson] = {}
    echecs: list[ClassFailure] = []
    classes_lues = 0

    for classe in classes:
        nom_classe = _clean(getattr(classe, "name", "") or "")
        if not nom_classe:
            nom_classe = _clean(getattr(classe, "id", "") or "classe sans nom")
        try:
            students = _lire_classe(client, classe, period)
            personnes = _normaliser_classe(students, nom_classe)
        except Exception as exc:  # noqa: BLE001
            failure = ClassFailure(
                classe=nom_classe,
                erreur=_detail_erreur(exc),
                champ=_champ_erreur(exc),
                droits=_refus_droits(exc),
            )
            echecs.append(failure)
            # Diagnostic demandé pour identifier le champ Pronote exact : classe,
            # chemin, repr et traceback, sans réponse Pronote brute.
            logger.warning(
                "Annuaire Pronote : classe %s illisible (repr=%r, champ=%s, "
                "droits=%s)\n%s",
                nom_classe,
                exc,
                failure.champ or "?",
                failure.droits,
                traceback.format_exc(),
            )
            continue

        classes_lues += 1
        for personne in personnes:
            eleves.setdefault(personne.source_id, personne)

    if not echecs and not eleves:
        raise AnnuaireUnavailable(ANNUAIRE_EMPTY_MESSAGE, code="annuaire_vide")

    if not classes_lues:
        details = _details_echecs(echecs)
        refus = sum(1 for echec in echecs if echec.droits)
        if echecs and refus == len(echecs):
            raise AnnuaireUnavailable(
                ANNUAIRE_FORBIDDEN_MESSAGE, code="annuaire_refuse"
            )
        if refus:
            raise AnnuaireUnavailable(
                ANNUAIRE_MIXTE_MESSAGE.format(
                    refus=refus,
                    inattendues=len(echecs) - refus,
                    details=details,
                ),
                code="annuaire_inattendu",
            )
        raise AnnuaireUnavailable(
            ANNUAIRE_UNEXPECTED_MESSAGE.format(details=details),
            code="annuaire_inattendu",
        )

    return AnnuaireEleves(
        eleves.values(),
        echecs=echecs,
        classes_lues=classes_lues,
        classes_total=len(classes),
    )
