"""Rapprochement automatique des référents FabTrack avec l'Annuaire.

Le moteur existant de ``correspondance_annuaire`` est rejoué sur tous les
référents déjà en base dès que l'Annuaire FabHome est joignable :

- fiche active unique et rôle compatible → lien automatique (``✅``) ;
- homonymie ou rôle divergent → ``🟡`` à confirmer ;
- aucune fiche ou nom incomplet → ``❌`` à rattacher.

Aucune fiche n'est jamais créée et aucun nom figé n'est modifié. Le lien est
mémorisé dans ``referents.annuaire_id`` ; l'ancien identifiant local reste
valable et les lignes historiques gardent leur nom d'origine.
"""

from __future__ import annotations

import logging
import os
import threading
import time

import correspondance_annuaire as corr
import models
import utilisateur_actif

logger = logging.getLogger(__name__)

_LOCK = threading.Lock()
_ETAT = {"succes": 0.0, "echec": 0.0, "resume": None}
_INTERVALLE_SUCCES = 20.0
_INTERVALLE_ECHEC = 5.0


def reinitialiser_cache():
    with _LOCK:
        _ETAT.update({"succes": 0.0, "echec": 0.0, "resume": None})


def _fiche_active(fiches_par_id, annuaire_id):
    fiche = (fiches_par_id or {}).get(str(annuaire_id or ""))
    if not fiche:
        return None
    if str(fiche.get("statut") or "actif").strip().casefold() == "archive":
        return None
    return fiche


def appliquer_liens_table(db, table, fiches=None):
    """Reporte les liens actifs de la table dans ``referents.annuaire_id``.

    Seuls les référents reliés à une fiche active sont mémorisés. Les noms
    figés ne sont jamais modifiés. Les colonnes ``referent_fiche_id`` et
    ``fiche_id`` des saisies historiques encore vides sont complétées, sans
    jamais écraser une valeur déjà présente.
    """
    if not isinstance(table, dict) or not isinstance(table.get("entrees"), list):
        return 0
    fiches_par_id = {
        str(f.get("id") or ""): f for f in (fiches or []) if isinstance(f, dict)
    }
    existants = {}
    for row in db.execute("SELECT id, annuaire_id FROM referents").fetchall():
        existants[int(row["id"])] = str(row["annuaire_id"] or "")

    modifies = 0
    for entree in table.get("entrees") or []:
        if entree.get("type_local") != "referent":
            continue
        try:
            id_local = int(entree.get("id_local"))
        except (TypeError, ValueError):
            continue
        if id_local not in existants:
            continue
        lien = ""
        if entree.get("statut") == "rattache":
            candidat = str(entree.get("annuaire_id") or "").strip()
            if candidat and _fiche_active(fiches_par_id, candidat):
                lien = candidat
        if lien != existants[id_local]:
            db.execute(
                "UPDATE referents SET annuaire_id=? WHERE id=?",
                (lien, id_local),
            )
            existants[id_local] = lien
            modifies += 1

    # Trace stable de la fiche sur les saisies historiques, sans toucher au
    # nom figé ni à l'identifiant local.
    db.execute(
        """
        UPDATE consommations
        SET referent_fiche_id = COALESCE(
            (SELECT NULLIF(annuaire_id, '') FROM referents
             WHERE referents.id = consommations.referent_id), '')
        WHERE referent_id IS NOT NULL
          AND COALESCE(referent_fiche_id, '') = ''
        """
    )
    db.execute(
        """
        UPDATE consommation_referents
        SET fiche_id = COALESCE(
            (SELECT NULLIF(annuaire_id, '') FROM referents
             WHERE referents.id = consommation_referents.referent_id), '')
        WHERE referent_id IS NOT NULL
          AND COALESCE(fiche_id, '') = ''
        """
    )
    # Les saisies historiques à preparateur_id local suivent le lien de la
    # table de correspondance (sans écraser une fiche déjà connue).
    models.backfill_consommations_preparateur_fiche(db)
    db.commit()
    return modifies


def _compter_referents(table, fiches):
    fiches_par_id = {
        str(f.get("id") or ""): f for f in (fiches or []) if isinstance(f, dict)
    }
    compteurs = {
        "total": 0, "relies": 0, "a_confirmer": 0, "sans_fiche": 0,
        "ignore": 0, "technique": 0, "ambigus": 0,
    }
    for entree in (table or {}).get("entrees") or []:
        if entree.get("type_local") != "referent":
            continue
        compteurs["total"] += 1
        statut = entree.get("statut")
        if statut == "rattache":
            if _fiche_active(fiches_par_id, entree.get("annuaire_id")):
                compteurs["relies"] += 1
            else:
                compteurs["a_confirmer"] += 1
        elif statut == "a_verifier":
            compteurs["a_confirmer"] += 1
            if entree.get("motif") == "lien_auto_interdit":
                compteurs["ambigus"] += 1
        elif statut == "non_rattache":
            compteurs["sans_fiche"] += 1
        elif statut in ("ignore", "technique"):
            compteurs[statut] += 1
    return compteurs


def synchroniser(db=None, env=None, humains=None, forcer=False):
    """Rejoue le rapprochement sur tous les référents et met à jour les liens.

    Renvoie ``None`` si l'Annuaire n'est pas configuré ou injoignable : les
    liens et fichiers locaux existants restent alors intacts.
    """
    env = os.environ if env is None else env
    if humains is None:
        base = corr.adresse_fabhome(env)
        jeton = str(env.get("PRETGO_API_TOKEN") or "").strip()
        if not base or not jeton:
            return None
        humains = utilisateur_actif.lire_humains_fabhome(env=env, forcer=forcer)
        if humains is None:
            return None
    try:
        fiches, _ = corr.normaliser_fiches(humains)
    except Exception:
        logger.exception("Normalisation de l'Annuaire pour les référents impossible")
        return None
    if not fiches:
        return None

    propre = db is None
    conn = models.get_db() if propre else db
    try:
        referentiels = corr.lire_referentiels_fabtrack(conn)
        classements = corr.recuperer_classements_fabhome(env=env, forcer=forcer)
        fiches_table = fiches
        if classements is not None:
            fiches_table = corr.appliquer_classements_aux_fiches(
                fiches, classements
            )
        table_path = corr.chemin_table(models.DATA_DIR)
        snapshot_path = corr.chemin_snapshot(models.DATA_DIR)
        existante = None
        try:
            existante = corr.lire_table_chemin(table_path)
        except corr.CorrespondanceErreur:
            logger.warning("Table de correspondance existante illisible ignorée")
        table = corr.regenerer_table(fiches_table, referentiels, existante)
        if classements is not None:
            table["annuaire_empreinte"] = corr.empreinte_annuaire(fiches)
            table["referentiels_empreinte"] = corr.empreinte_referentiels(
                referentiels
            )
        corr.ecrire_snapshot(snapshot_path, fiches)
        corr.ecrire_table(table_path, table)
        appliquer_liens_table(conn, table, fiches_table)
        return {
            "synchronise": True,
            "compteurs": _compter_referents(table, fiches_table),
            "fiches": len(fiches),
        }
    except Exception:
        logger.exception("Rapprochement automatique des référents impossible")
        return None
    finally:
        if propre:
            conn.close()


def synchroniser_si_besoin(db=None, env=None, forcer=False):
    """Synchronisation throttlée, sans réseau si FabHome n'est pas configuré."""
    env = os.environ if env is None else env
    base = corr.adresse_fabhome(env)
    jeton = str(env.get("PRETGO_API_TOKEN") or "").strip()
    if not base or not jeton:
        return None
    maintenant = time.monotonic()
    with _LOCK:
        if not forcer:
            if (_ETAT["succes"] and maintenant - _ETAT["succes"] < _INTERVALLE_SUCCES):
                return _ETAT["resume"]
            if (_ETAT["echec"] and maintenant - _ETAT["echec"] < _INTERVALLE_ECHEC):
                return None
    resume = synchroniser(db=db, env=env, forcer=forcer)
    with _LOCK:
        if resume is None:
            _ETAT["echec"] = maintenant
            return None
        _ETAT["succes"] = maintenant
        _ETAT["echec"] = 0.0
        _ETAT["resume"] = resume
    return resume
