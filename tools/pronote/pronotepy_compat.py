"""Correctifs de compatibilite locaux pour pronotepy.

Ce module ne remplace pas pronotepy : il ajoute uniquement les valeurs par
defaut observees comme manquantes sur certaines instances Pronote recentes.

Correctif actif : `estResponsable`
----------------------------------
`VieScolaireClient` construit un `StudentClass` pour chaque classe. Dans
pronotepy 2.15.7, `StudentClass.__init__` lit `estResponsable` en mode strict.
Certaines instances Pronote 2026.x ne renvoient pas ce champ pour un compte
vie scolaire, ce qui leve :

    ParsingError: Could not follow path ('estResponsable',)

Le patch copie le dictionnaire de la classe et ajoute `estResponsable=False`
uniquement lorsqu'il manque. Il ne modifie pas la reponse du serveur.

A retirer lorsque `StudentClass.__init__` de la version pronotepy installee
utilise `default=False` (ou `strict=False`) pour `estResponsable`, ou lorsque
la version minimale de `requirements.txt` contient ce correctif.
"""

from __future__ import annotations

from functools import wraps
from typing import Any

_PATCHED = False


def install() -> bool:
    """Installe le correctif. Retourne True s'il vient d'etre applique."""
    global _PATCHED
    if _PATCHED:
        return False

    from pronotepy.dataClasses import StudentClass  # type: ignore[import-not-found]

    original_init = StudentClass.__init__

    @wraps(original_init)
    def compatible_init(self: Any, client: Any, json_dict: dict[str, Any]) -> None:
        if isinstance(json_dict, dict) and "estResponsable" not in json_dict:
            json_dict = dict(json_dict)
            json_dict["estResponsable"] = False
        original_init(self, client, json_dict)

    StudentClass.__init__ = compatible_init
    _PATCHED = True
    return True
