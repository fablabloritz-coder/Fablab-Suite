"""Ancien fichier de noms libres du comptoir PretGo — neutralisé.

La barre « Je suis… » lit désormais les fiches de l'Annuaire FabHome, via la
règle ``pretgo.comptoir_personne`` (profil Administrateur par défaut). Ce
module n'est plus une source de noms : il ne lit ni n'écrit le fichier
``<DATA_DIR>/comptoir_personnes.json``, qui reste en place, intact.

Les deux fonctions restent présentes par compatibilité d'import :
``lister()`` renvoie une liste vide et ``enregistrer()`` ne fait rien.
"""

from __future__ import annotations

FICHIER = "comptoir_personnes.json"
MAX_NOMS = 50


def lister() -> list:
    """Plus aucun nom libre n'est proposé ni lu depuis le fichier local."""
    return []


def enregistrer(nom) -> None:
    """Neutralisé : le choix de la personne vient de l'Annuaire."""
    return None
