"""Suggestion des noms déclarés sur un poste de comptoir PretGo.

PretGo n'a pas d'annuaire d'adultes : la personne tape son nom une fois sur
le poste, et les noms déjà utilisés sont proposés en suggestion. La clé
stable est le nom normalisé (``fabsuite_core.poste.normaliser_nom``) ; le nom
affiché reste ce qui a été tapé.

Le fichier vit dans ``<DATA_DIR>/comptoir_personnes.json`` (0600, écriture
atomique). Il ne contient aucun droit ni mot de passe : seulement des noms
affichés pour éviter de retaper. Toute erreur de lecture ou d'écriture est
silencieuse : une suggestion manquante ne doit jamais bloquer un prêt.
"""

from __future__ import annotations

import json
import os
import tempfile

import database
from fabsuite_core.poste import normaliser_nom

FICHIER = "comptoir_personnes.json"
MAX_NOMS = 50


def _chemin() -> str:
    """Chemin lu à chaque appel : les tests déplacent ``database.DATA_DIR``."""
    return os.path.join(database.DATA_DIR, FICHIER)


def lister() -> list:
    """Noms déjà déclarés, du plus récent au plus ancien."""
    try:
        with open(_chemin(), encoding="utf-8") as fichier:
            donnees = json.load(fichier)
    except (OSError, ValueError):
        return []
    if not isinstance(donnees, list):
        return []
    noms = []
    for entree in donnees:
        if not isinstance(entree, dict):
            continue
        cle = str(entree.get("cle") or "").strip()
        nom = str(entree.get("nom") or "").strip()
        if cle and nom:
            noms.append({"cle": cle, "nom": nom})
    return noms[:MAX_NOMS]


def enregistrer(nom) -> None:
    """Ajoute le nom tapé en tête de liste, sans doublon de clé."""
    nom = str(nom or "").strip()
    cle = normaliser_nom(nom)
    if not cle or not nom:
        return
    noms = [entree for entree in lister() if entree["cle"] != cle]
    noms.insert(0, {"cle": cle, "nom": nom})
    noms = noms[:MAX_NOMS]

    dossier = os.path.dirname(_chemin()) or "."
    try:
        os.makedirs(dossier, exist_ok=True)
        descripteur, temporaire = tempfile.mkstemp(
            dir=dossier, prefix=".comptoir-personnes-"
        )
        try:
            with os.fdopen(descripteur, "w", encoding="utf-8") as fichier:
                json.dump(noms, fichier, ensure_ascii=False, indent=2)
                fichier.write("\n")
                fichier.flush()
                os.fsync(fichier.fileno())
            os.chmod(temporaire, 0o600)
            os.replace(temporaire, _chemin())
        except BaseException:
            try:
                os.unlink(temporaire)
            except OSError:
                pass
            raise
    except OSError:
        return
