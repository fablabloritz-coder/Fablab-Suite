"""Correctifs de compatibilite locaux pour pronotepy.

Ce module ne remplace pas pronotepy : il ajoute uniquement les valeurs par
defaut observees comme manquantes sur certaines instances Pronote recentes.

Correctifs actifs
-----------------
1. `estResponsable` sur `StudentClass`
   `VieScolaireClient` construit un `StudentClass` pour chaque classe. Dans
   pronotepy 2.15.7, `StudentClass.__init__` lit `estResponsable` en mode
   strict. Certaines instances Pronote 2026.x ne renvoient pas ce champ pour
   un compte vie scolaire, ce qui leve :

       ParsingError: Could not follow path ('estResponsable',)

2. Champs obligatoires de `Student`
   `Class.students()` construit des `Student` stricts. Une classe peut omet-
   tre `sexe`, `entree`, `neLe` ou `listeProjets` ; la lecture echoue alors
   avec `ParsingError: Could not follow path`, sans que ce soit un refus de
   droit. Le patch ajoute uniquement le champ absent, journalise le chemin
   exact (`ParsingError.path`) et la traceback, puis relance la construction.
   Les dates techniques ajoutees pour permettre le parsing sont remises a
   `None` apres l'initialisation : aucune date de naissance n'est inventee.

Les deux patchs copient le dictionnaire d'entree et ne modifient jamais la
reponse du serveur ni les donnees Pronote.

A retirer lorsque la version minimale de `requirements.txt` contient ces
correctifs (champs lus avec `default=` ou `strict=False`).
"""

from __future__ import annotations

import logging
import traceback
from functools import wraps
from typing import Any

logger = logging.getLogger(__name__)

_PATCHED = False


def _valeur_student(champ: str, json_dict: dict[str, Any]) -> Any:
    """Valeur minimale pour un champ `Student` absent de la reponse Pronote."""
    if champ in {"entree", "neLe"}:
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


def _patch_student_class() -> bool:
    from pronotepy.dataClasses import StudentClass  # type: ignore[import-not-found]

    if getattr(StudentClass.__init__, "_sos_compat", False):
        return False
    original_init = StudentClass.__init__

    @wraps(original_init)
    def compatible_init(self: Any, client: Any, json_dict: dict[str, Any]) -> None:
        if isinstance(json_dict, dict) and "estResponsable" not in json_dict:
            json_dict = dict(json_dict)
            json_dict["estResponsable"] = False
        original_init(self, client, json_dict)

    compatible_init._sos_compat = True  # type: ignore[attr-defined]
    StudentClass.__init__ = compatible_init
    return True


def _patch_student() -> bool:
    from pronotepy.dataClasses import Student  # type: ignore[import-not-found]
    from pronotepy.exceptions import ParsingError  # type: ignore[import-not-found]

    if getattr(Student.__init__, "_sos_compat", False):
        return False
    original_init = Student.__init__

    @wraps(original_init)
    def compatible_init(self: Any, client: Any, json_dict: dict[str, Any]) -> None:
        if not isinstance(json_dict, dict):
            original_init(self, client, json_dict)
            return
        courant = dict(json_dict)
        remplis: set[str] = set()
        for _ in range(8):
            try:
                original_init(self, client, courant)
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
                courant[champ] = _valeur_student(champ, courant)
                remplis.add(champ)
        original_init(self, client, courant)

    compatible_init._sos_compat = True  # type: ignore[attr-defined]
    Student.__init__ = compatible_init
    return True


def install() -> bool:
    """Installe les correctifs. Retourne True si au moins un vient d'etre pose."""
    global _PATCHED
    if _PATCHED:
        return False

    applique = _patch_student_class()
    applique = _patch_student() or applique
    _PATCHED = True
    return applique
