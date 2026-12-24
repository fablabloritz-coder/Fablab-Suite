"""Annuaire FabHome — champs des applications liés à l'Annuaire.

Table ``annuaire_champs_lies`` : une ligne par champ d'une application. Une
règle dit quelle liste de fiches l'application propose pour ce champ :

- ``source.mode = 'tout'`` : tout l'Annuaire ;
- ``source.mode = 'types'`` : un ou plusieurs types (codes stables) ;
- ``source.mode = 'profils'`` : un ou plusieurs profils (codes stables).

Les valeurs par défaut vivent à UN seul endroit :
``fabsuite_core/annuaire_champs.json``. La migration crée les clés manquantes
et actualise ``libelle``, ``description`` et ``ordre`` des clés existantes,
sans jamais écraser les choix faits dans l'écran (source, choix multiple,
texte libre, modifiable).
"""

from __future__ import annotations

import json
import sqlite3

import annuaire
import models
from fabsuite_core import annuaire_champs as socle

_TABLE_SQL = """
    CREATE TABLE IF NOT EXISTS annuaire_champs_lies (
        cle            TEXT PRIMARY KEY,
        app            TEXT NOT NULL,
        libelle        TEXT NOT NULL,
        description    TEXT NOT NULL DEFAULT '',
        source_mode    TEXT NOT NULL DEFAULT 'tout'
                       CHECK (source_mode IN ('tout', 'types', 'profils')),
        source_valeurs TEXT NOT NULL DEFAULT '[]',
        choix_multiple INTEGER NOT NULL DEFAULT 0,
        texte_libre    INTEGER NOT NULL DEFAULT 0,
        modifiable     INTEGER NOT NULL DEFAULT 1,
        ordre          INTEGER NOT NULL DEFAULT 0,
        modifie_le     TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
"""


def _vers_bool(valeur):
    if isinstance(valeur, bool):
        return valeur
    return str(valeur or "").strip().casefold() in ("1", "true", "on", "oui", "yes")


def initialiser_champs(conn):
    """Crée la table, sème les champs manquants et actualise leurs libellés."""
    conn.execute(_TABLE_SQL)
    existants = {
        row["cle"] for row in conn.execute(
            "SELECT cle FROM annuaire_champs_lies"
        ).fetchall()
    }
    for ordre, regle in enumerate(socle.charger_defaults()):
        if regle["cle"] in existants:
            conn.execute(
                "UPDATE annuaire_champs_lies "
                "SET libelle=?, description=?, ordre=? "
                "WHERE cle=? AND (libelle<>? OR description<>? OR ordre<>?)",
                (
                    regle["libelle"],
                    regle["description"],
                    ordre,
                    regle["cle"],
                    regle["libelle"],
                    regle["description"],
                    ordre,
                ),
            )
            continue
        conn.execute(
            "INSERT OR IGNORE INTO annuaire_champs_lies "
            "(cle, app, libelle, description, source_mode, source_valeurs, "
            " choix_multiple, texte_libre, modifiable, ordre) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                regle["cle"],
                regle["app"],
                regle["libelle"],
                regle["description"],
                regle["source"]["mode"],
                json.dumps(regle["source"]["valeurs"], ensure_ascii=False),
                1 if regle["choix_multiple"] else 0,
                1 if regle["texte_libre"] else 0,
                1 if regle["modifiable"] else 0,
                ordre,
            ),
        )


def _regle_depuis_ligne(ligne):
    try:
        valeurs = json.loads(ligne["source_valeurs"] or "[]")
    except (TypeError, ValueError):
        valeurs = []
    if not isinstance(valeurs, list):
        valeurs = []
    brut = {
        "cle": ligne["cle"],
        "app": ligne["app"],
        "libelle": ligne["libelle"],
        "description": ligne["description"],
        "source": {"mode": ligne["source_mode"], "valeurs": valeurs},
        "choix_multiple": bool(ligne["choix_multiple"]),
        "texte_libre": bool(ligne["texte_libre"]),
        "modifiable": bool(ligne["modifiable"]),
    }
    regle = socle.normaliser_regle(brut)
    if regle is not None:
        return regle
    # Ligne ancienne ou abîmée : repli sûr sur « tout l'Annuaire ».
    brut["source"] = {"mode": "tout", "valeurs": []}
    return socle.normaliser_regle(brut)


def lister_champs(conn=None):
    """Toutes les règles enregistrées, dans l'ordre de l'écran."""
    propre = conn is None
    conn = models.get_db() if propre else conn
    try:
        return [
            _regle_depuis_ligne(ligne)
            for ligne in conn.execute(
                "SELECT cle, app, libelle, description, source_mode, "
                "source_valeurs, choix_multiple, texte_libre, modifiable, "
                "ordre FROM annuaire_champs_lies ORDER BY ordre, cle"
            ).fetchall()
        ]
    finally:
        if propre:
            conn.close()


def get_champs_pour_apps(conn=None):
    """Contrat JSON inter-apps : règles uniquement, sans champ interne."""
    return lister_champs(conn=conn)


def enregistrer_champ(cle, source_mode, source_valeurs=None,
                      choix_multiple=False, texte_libre=False, conn=None):
    """Valide et enregistre une règle. Renvoie un message d'erreur ou ``''``."""
    cle = str(cle or "").strip()
    if not cle:
        return "Champ obligatoire."
    propre = conn is None
    conn = models.get_db() if propre else conn
    try:
        ligne = conn.execute(
            "SELECT cle, modifiable FROM annuaire_champs_lies WHERE cle=?",
            (cle,),
        ).fetchone()
        if not ligne:
            return "Champ inconnu."
        if not ligne["modifiable"]:
            return "Ce champ est en lecture seule."

        def _codes_valeurs():
            brut = source_valeurs
            if brut is None:
                return []
            if isinstance(brut, str):
                brut = [brut]
            codes = []
            vus = set()
            for valeur in brut:
                texte = str(valeur or "").strip()
                if texte and texte.casefold() not in vus:
                    vus.add(texte.casefold())
                    codes.append(texte)
            return codes

        mode = str(source_mode or "tout").strip().casefold()
        if mode not in ("tout", "types", "profils"):
            return "Source invalide."
        valeurs = _codes_valeurs()
        if mode == "tout":
            valeurs = []
        elif mode == "types":
            codes = []
            for valeur in valeurs:
                resultat = annuaire.resolve_type(conn, valeur)
                if not resultat:
                    return f"Type inconnu : « {valeur} »."
                if resultat["code"] not in codes:
                    codes.append(resultat["code"])
            if not codes:
                return "Choisissez au moins un type."
            valeurs = codes
        else:
            disponibles = {
                row["code"]: row["code"] for row in conn.execute(
                    "SELECT code FROM annuaire_profils_autorisations"
                ).fetchall()
            }
            par_fold = {code.casefold(): code for code in disponibles}
            codes = []
            for valeur in valeurs:
                code = disponibles.get(valeur) or par_fold.get(valeur.casefold())
                if not code:
                    return f"Profil inconnu : « {valeur} »."
                if code not in codes:
                    codes.append(code)
            if not codes:
                return "Choisissez au moins un profil."
            valeurs = codes
        try:
            conn.execute(
                "UPDATE annuaire_champs_lies SET source_mode=?, "
                "source_valeurs=?, choix_multiple=?, texte_libre=?, "
                "modifie_le=CURRENT_TIMESTAMP WHERE cle=?",
                (
                    mode,
                    json.dumps(valeurs, ensure_ascii=False),
                    1 if _vers_bool(choix_multiple) else 0,
                    1 if _vers_bool(texte_libre) else 0,
                    cle,
                ),
            )
            conn.commit()
        except sqlite3.Error:
            conn.rollback()
            raise
        return ""
    finally:
        if propre:
            conn.close()
