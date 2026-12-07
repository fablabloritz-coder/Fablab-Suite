"""Lecture de la liste des élèves Pronote pour la synchro de l'annuaire.

Tout l'accès Pronote reste ici : PretGo normalise les élèves en
``SourcePerson`` et ne renvoie jamais la réponse Pronote brute. Le module ne
modifie aucune donnée Pronote.

Droits nécessaires : le compte doit voir les classes (liste des classes de
l'établissement) **et** la liste des élèves d'une classe (``ListeRessources``,
onglet 105), exactement comme la tournée du jour. Le droit « consulter le
menu » ne suffit pas. Ces libellés exacts dépendent de la version de Pronote ;
ce qui compte est que le compte voie les classes et leurs élèves.
"""

from __future__ import annotations

import datetime as dt
import logging
from typing import Optional

from annuaire_sync import SourcePerson
from pronote_config import CONFIGURE_HINT, PronoteConfigError
from pronote_tournee import (
    PronoteNotConfigured,
    PronoteUnavailable,
    _pick_period,
    build_client,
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
    "Pronote n'a renvoyé aucune classe ni aucun élève. Le compte n'a "
    "probablement pas le droit de consulter les élèves, ou l'établissement "
    "n'a pas encore de classes. Faites vérifier ce droit par l'administrateur "
    "Pronote, puis réessayez dans PretGo → Réglages → Connexion Pronote."
)
ANNUAIRE_NOT_CONFIGURED_MESSAGE = (
    "Pronote n'est pas configuré : la synchro de l'annuaire est indisponible. "
    + CONFIGURE_HINT
)
ANNUAIRE_CONNECTION_MESSAGE = (
    "Impossible de lire la liste des élèves : Pronote n'a pas répondu, ou le "
    "compte n'a pas le droit de consulter les élèves et leurs classes. Vérifiez "
    "la connexion Pronote et faites accorder ce droit par l'administrateur "
    "Pronote, puis réessayez dans PretGo → Réglages → Connexion Pronote."
)


class AnnuaireUnavailable(Exception):
    """La source Pronote est absente, refuse l'accès ou ne renvoie rien."""

    def __init__(self, message: str, *, code: str = "annuaire_indisponible") -> None:
        super().__init__(message)
        self.code = code


def _clean(value: object, limit: int = 120) -> str:
    text = " ".join(str(value or "").replace("\r", " ").replace("\n", " ").split())
    return text[:limit]


def _split_full_name(full_name: str) -> tuple[str, str]:
    parts = [part for part in full_name.split() if part]
    if not parts:
        return "", ""
    if len(parts) == 1:
        return parts[0], ""
    return parts[-1], " ".join(parts[:-1])


def fetch_students(day: Optional[dt.date] = None) -> list[SourcePerson]:
    """Liste normalisée des élèves visibles par le compte Pronote.

    Lève ``AnnuaireUnavailable`` avec un message français actionnable ; aucune
    exception pronotepy brute ne remonte vers l'interface.
    """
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
        logger.warning("Annuaire Pronote : lecture des classes refusée : %s", exc)
        raise AnnuaireUnavailable(ANNUAIRE_FORBIDDEN_MESSAGE, code="annuaire_refuse") from exc

    if not classes:
        raise AnnuaireUnavailable(ANNUAIRE_EMPTY_MESSAGE, code="annuaire_vide")

    period = _pick_period(client, day)
    eleves: dict[str, SourcePerson] = {}
    for classe in classes:
        nom_classe = _clean(getattr(classe, "name", "") or "")
        try:
            students = list(classe.students(period))
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "Annuaire Pronote : lecture des élèves refusée pour %s : %s",
                nom_classe or "une classe",
                exc,
            )
            raise AnnuaireUnavailable(ANNUAIRE_FORBIDDEN_MESSAGE, code="annuaire_refuse") from exc

        for student in students:
            student_id = _clean(getattr(student, "id", "") or "")
            if not student_id or student_id in eleves:
                continue
            nom = _clean(getattr(student, "last_name", "") or "")
            prenom = _clean(getattr(student, "first_names", "") or "")
            if not nom and not prenom:
                nom, prenom = _split_full_name(_clean(getattr(student, "full_name", "") or ""))
            if not nom:
                continue
            dob = getattr(student, "date_of_birth", None)
            eleves[student_id] = SourcePerson(
                source_id=student_id,
                nom=nom,
                prenom=prenom,
                classe=nom_classe,
                date_naissance=dob.isoformat() if isinstance(dob, (dt.date, dt.datetime)) else "",
                categorie="eleve",
            )

    if not eleves:
        raise AnnuaireUnavailable(ANNUAIRE_EMPTY_MESSAGE, code="annuaire_vide")
    return list(eleves.values())
