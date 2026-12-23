"""Écran et API d'arbitrage de la correspondance FabTrack → Annuaire.

La table de correspondance et le snapshot Annuaire sont des fichiers JSON du
dossier de données FabTrack. Ce module n'écrit jamais dans les tables métier
de la base FabTrack : il ne lit que les référentiels pour rejouer la table.
"""

import hmac
import logging
import os
from functools import wraps

from flask import (
    Blueprint, Response, current_app, jsonify, render_template, request,
)
from fabsuite_core.auth import admin_required

import correspondance_annuaire as corr
import models
import referents_annuaire

bp = Blueprint("correspondance_annuaire", __name__)
logger = logging.getLogger(__name__)


def _erreur(message, code=400):
    return jsonify({"success": False, "error": message}), code


def _referentiels():
    db = models.get_db()
    try:
        return corr.lire_referentiels_fabtrack(db)
    finally:
        db.close()


def _chemins():
    return (
        corr.chemin_table(models.DATA_DIR),
        corr.chemin_snapshot(models.DATA_DIR),
    )


def _detail_fiche(fiche):
    return {
        "id": fiche.get("id"),
        "type_code": fiche.get("type_code"),
        "type_libelle": fiche.get("type_libelle"),
        "statut": fiche.get("statut") or "actif",
        "est_archive": str(fiche.get("statut") or "actif") == "archive",
        "classe": fiche.get("classe") or "",
        "annee_naissance": fiche.get("annee_naissance") or "",
        "date_renseignee": bool(fiche.get("date_renseignee")),
        "libelle": corr.decrire_candidat(fiche),
        "tri_action": fiche.get("tri_action") or "",
        "tri_action_libelle": fiche.get("tri_action_libelle") or "",
        "tri_regle_id": fiche.get("tri_regle_id"),
        "tri_regle_nom": fiche.get("tri_regle_nom") or "",
    }


def _serialiser_entree(entree, fiches_par_id):
    candidats = [
        _detail_fiche(fiches_par_id[aid])
        for aid in entree.get("candidats") or []
        if aid in fiches_par_id
    ]
    annuaire_id = entree.get("annuaire_id") or ""
    fiche = (
        _detail_fiche(fiches_par_id[annuaire_id])
        if annuaire_id and annuaire_id in fiches_par_id else None
    )
    classement = None
    stocke = entree.get("classement")
    if isinstance(stocke, dict) and stocke.get("regle_nom"):
        classement = {
            "regle_id": stocke.get("regle_id"),
            "regle_nom": stocke.get("regle_nom") or "",
            "action": stocke.get("action") or "",
            "action_libelle": stocke.get("action_libelle") or "",
            "prioritaire_manuel": bool(stocke.get("prioritaire_manuel")),
        }
    if classement is None:
        candidates_classement = []
        if fiche and fiche.get("tri_regle_nom"):
            candidates_classement.append(fiche)
        for candidat in candidats:
            if candidat.get("tri_regle_nom"):
                candidates_classement.append(candidat)
                break
        if candidates_classement:
            source_cl = candidates_classement[0]
            classement = {
                "regle_id": source_cl.get("tri_regle_id"),
                "regle_nom": source_cl.get("tri_regle_nom") or "",
                "action": source_cl.get("tri_action") or "",
                "action_libelle": source_cl.get("tri_action_libelle") or "",
            }
    return {
        "cle": entree.get("cle"),
        "type_local": entree.get("type_local"),
        "id_local": entree.get("id_local"),
        "role": entree.get("role") or "",
        "actif": bool(entree.get("actif", True)),
        "statut": entree.get("statut") or "",
        "statut_base": entree.get("statut_base") or "",
        "motif": entree.get("motif") or "",
        "methode": entree.get("methode") or "",
        "annuaire_id": annuaire_id,
        "fiche": fiche,
        "nb_candidats": entree.get("nb_candidats", len(candidats)),
        "candidats": entree.get("candidats") or [],
        "source_nom": entree.get("source_nom") or "",
        "libelle": corr.decrire_cas(entree, fiches_par_id),
        "candidats_details": candidats,
        "classement": classement,
        "classe_par_regle": entree.get("classe_par_regle") or "",
        "copie_secondaire": bool(entree.get("copie_secondaire")),
        "a_rattacher_regle": bool(entree.get("a_rattacher_regle")),
    }


def _etat_payload(referentiels=None, forcer=False):
    table_path, snapshot_path = _chemins()
    table = corr.charger_table_chemin(table_path)
    fiches_raw = corr.charger_snapshot_chemin(snapshot_path)
    classements = corr.recuperer_classements_fabhome(forcer=forcer)
    fiches_eff = fiches_raw
    if fiches_raw is not None and classements is not None:
        fiches_eff = corr.appliquer_classements_aux_fiches(
            fiches_raw, classements)
    snapshot = {
        "present": fiches_raw is not None,
        "actifs": sum(
            1 for f in fiches_raw or []
            if str(f.get("statut") or "actif") == "actif"
        ),
        "archivees": sum(
            1 for f in fiches_raw or []
            if str(f.get("statut") or "") == "archive"
        ),
        "empreinte": (
            corr.empreinte_annuaire(fiches_raw) if fiches_raw else None
        ),
    }
    if table is None:
        return {
            "table": {
                "present": False,
                "schema": corr.TABLE_SCHEMA_VERSION,
                "validee": False,
                "annuaire_empreinte": None,
                "annuaire_actifs": 0,
                "annuaire_archivees": 0,
                "compteurs": corr.compteurs_vides(),
                "decisions_manuelles": [],
                "snapshot_correspond": False,
                "referentiels_correspond": False,
            },
            "snapshot": snapshot,
            "entrees": [],
        }
    if referentiels is None:
        referentiels = _referentiels()
    if fiches_raw is not None and classements is not None:
        # Recalcule les entrées avec les règles actives sans effacer les
        # empreintes stockées : la garde de fraîcheur doit rester effective.
        empreinte_annuaire = table.get("annuaire_empreinte")
        empreinte_referentiels = table.get("referentiels_empreinte")
        table = corr.construire_table(
            fiches_eff, referentiels,
            decisions=table.get("decisions_manuelles") or {},
            validee=bool(table.get("validee")),
        )
        table["annuaire_empreinte"] = empreinte_annuaire
        table["referentiels_empreinte"] = empreinte_referentiels
    fiches_par_id = {f["id"]: f for f in fiches_eff or ()}
    decisions = [
        {"cle": cle, "annuaire_id": aid}
        for cle, aid in sorted((table.get("decisions_manuelles") or {}).items())
    ]
    entrees = [
        _serialiser_entree(entree, fiches_par_id)
        for entree in table.get("entrees") or []
    ]
    return {
        "table": {
            "present": True,
            "schema": table.get("schema"),
            "validee": bool(table.get("validee")),
            "annuaire_empreinte": table.get("annuaire_empreinte"),
            "annuaire_actifs": table.get("annuaire_actifs", 0),
            "annuaire_archivees": table.get("annuaire_archivees", 0),
            "compteurs": table.get("compteurs") or corr.compteurs_vides(),
            "decisions_manuelles": decisions,
            "snapshot_correspond": bool(
                fiches_raw
                and table.get("annuaire_empreinte") == snapshot["empreinte"]
            ),
            "referentiels_correspond": (
                table.get("referentiels_empreinte")
                == corr.empreinte_referentiels(referentiels)
            ),
        },
        "snapshot": snapshot,
        "entrees": entrees,
    }


def _table_avec_classes(table, fiches_raw, referentiels, classements):
    """Recalcule la table avec les classements live pour l'écriture locale."""
    if table is None or fiches_raw is None:
        return table
    fiches_eff = corr.appliquer_classements_aux_fiches(fiches_raw, classements)
    effective = corr.construire_table(
        fiches_eff, referentiels,
        decisions=table.get("decisions_manuelles") or {},
        validee=bool(table.get("validee")),
    )
    # Conserve les empreintes de la table stockée pour que la validation
    # refuse toujours une table périmée.
    effective["annuaire_empreinte"] = table.get("annuaire_empreinte")
    effective["referentiels_empreinte"] = table.get("referentiels_empreinte")
    return effective


def _appliquer_liens(table, fiches):
    db = models.get_db()
    try:
        referents_annuaire.appliquer_liens_table(db, table, fiches)
    finally:
        db.close()


def _reponse_etat(referentiels=None, forcer=False):
    return jsonify({
        "success": True,
        "data": _etat_payload(referentiels, forcer=forcer),
    })


def _jeton_inter_apps():
    if "PRETGO_API_TOKEN" in current_app.config:
        attendu = str(current_app.config.get("PRETGO_API_TOKEN") or "").strip()
    else:
        attendu = (os.environ.get("PRETGO_API_TOKEN") or "").strip()
    fourni = (request.headers.get("X-FabSuite-Token") or "").strip()
    if not fourni:
        auth = (request.headers.get("Authorization") or "").strip()
        if auth.lower().startswith("bearer "):
            fourni = auth[7:].strip()
    return bool(
        attendu and fourni
        and hmac.compare_digest(fourni.encode("utf-8"), attendu.encode("utf-8"))
    )


def _inter_app_requis(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not _jeton_inter_apps():
            return _erreur("Jeton inter-apps absent ou invalide.", 401)
        return view(*args, **kwargs)
    return wrapped


@bp.route("/api/fabsuite/compteurs-correspondance", methods=["GET"])
@_inter_app_requis
def api_compteurs_correspondance_fabsuite():
    """Compteurs effectifs de l'écran de correspondance (bilan d'application).

    Lecture seule, réservée au jeton partagé. Relit les classements FabHome
    sans cache court pour refléter immédiatement l'application ou le retrait
    d'une règle. Aucune donnée nominative n'est renvoyée.
    """
    try:
        data = _etat_payload(forcer=True)
        table = data.get("table") or {}
        return jsonify({
            "success": True,
            "present": bool(table.get("present")),
            "compteurs": table.get("compteurs") or corr.compteurs_vides(),
        })
    except corr.CorrespondanceErreur as erreur:
        return _erreur(str(erreur))
    except Exception:
        logger.exception("Lecture des compteurs de correspondance impossible")
        return _erreur("Lecture des compteurs impossible.", 500)


@bp.route("/correspondance-annuaire")
@admin_required
def page_correspondance():
    return render_template("correspondance_annuaire.html", page="correspondance_annuaire")


@bp.route("/api/correspondance-annuaire/etat", methods=["GET"])
@admin_required
def api_etat():
    try:
        referents_annuaire.synchroniser_si_besoin()
        return _reponse_etat()
    except corr.CorrespondanceErreur as erreur:
        return _erreur(str(erreur))
    except Exception:
        logger.exception("Lecture de la correspondance Annuaire impossible")
        return _erreur("Lecture de la correspondance impossible.", 500)


@bp.route("/api/correspondance-annuaire/snapshot", methods=["POST"])
@admin_required
def api_upload_snapshot():
    data = request.get_json(silent=True) or {}
    contenu = data.get("contenu")
    if not isinstance(contenu, str) or not contenu.strip():
        return _erreur("Fichier Annuaire vide ou illisible.")
    try:
        fiches, ignorees = corr.lire_annuaire_texte(contenu)
        referentiels = _referentiels()
        table_path, snapshot_path = _chemins()
        existante = None
        try:
            existante = corr.lire_table_chemin(table_path)
        except corr.CorrespondanceErreur:
            logger.warning("Table existante illisible ignorée lors de l'import Annuaire")
        classements = corr.recuperer_classements_fabhome(forcer=True)
        fiches_table = fiches
        if classements is not None:
            fiches_table = corr.appliquer_classements_aux_fiches(
                fiches, classements)
        table = corr.regenerer_table(fiches_table, referentiels, existante)
        if classements is not None:
            table["annuaire_empreinte"] = corr.empreinte_annuaire(fiches)
            table["referentiels_empreinte"] = corr.empreinte_referentiels(referentiels)
        corr.ecrire_snapshot(snapshot_path, fiches)
        corr.ecrire_table(table_path, table)
        _appliquer_liens(table, fiches_table)
    except corr.CorrespondanceErreur as erreur:
        return _erreur(str(erreur))
    except Exception:
        logger.exception("Import du snapshot Annuaire impossible")
        return _erreur("Import du snapshot Annuaire impossible.", 500)
    reponse = _reponse_etat(referentiels).get_json()
    reponse["data"]["ignorees"] = ignorees
    return jsonify(reponse)


@bp.route("/api/correspondance-annuaire/annuaire", methods=["GET"])
@admin_required
def api_annuaire():
    try:
        _, snapshot_path = _chemins()
        fiches = corr.lire_snapshot_chemin(snapshot_path)
        if not fiches:
            return _erreur("Snapshot Annuaire absent : chargez l'Annuaire d'abord.")
        classements = corr.recuperer_classements_fabhome()
        if classements is not None:
            fiches = corr.appliquer_classements_aux_fiches(fiches, classements)
        resultats = corr.rechercher_fiches(fiches, request.args.get("q", ""))
        return jsonify({
            "success": True,
            "data": {"resultats": [_detail_fiche(f) for f in resultats]},
        })
    except corr.CorrespondanceErreur as erreur:
        return _erreur(str(erreur))
    except Exception:
        logger.exception("Recherche dans l'Annuaire impossible")
        return _erreur("Recherche dans l'Annuaire impossible.", 500)


@bp.route("/api/correspondance-annuaire/decision", methods=["POST"])
@admin_required
def api_decision():
    data = request.get_json(silent=True) or {}
    cle = str(data.get("cle") or "").strip()
    annuaire_id = str(data.get("annuaire_id") or "").strip()
    if not cle:
        return _erreur("Personne locale manquante.")
    try:
        table_path, snapshot_path = _chemins()
        table = corr.lire_table_chemin(table_path)
        if table is None:
            return _erreur("Aucune table : chargez d'abord l'Annuaire.")
        fiches = corr.lire_snapshot_chemin(snapshot_path)
        if not fiches:
            return _erreur("Snapshot Annuaire absent : chargez l'Annuaire d'abord.")
        referentiels = _referentiels()
        cles_valides = {
            f"referent:{ref['id']}" for ref in referentiels.get("referents", [])
        } | {
            f"preparateur:{prep['id']}" for prep in referentiels.get("preparateurs", [])
        }
        if cle not in cles_valides:
            return _erreur("Personne locale inconnue.")
        if annuaire_id:
            candidates = corr.indexer_fiches(fiches)["fiches"]
            if annuaire_id not in candidates:
                if any(f.get("id") == annuaire_id for f in fiches):
                    return _erreur(
                        "Cette fiche archivée fait doublon avec une fiche active. "
                        "Choisissez la fiche active."
                    )
                return _erreur("Fiche Annuaire inconnue ou inactive.")
        decisions = dict(table.get("decisions_manuelles") or {})
        if annuaire_id:
            decisions[cle] = annuaire_id
        else:
            decisions.pop(cle, None)
        classements = corr.recuperer_classements_fabhome(forcer=True)
        fiches_table = fiches
        if classements is not None:
            fiches_table = corr.appliquer_classements_aux_fiches(
                fiches, classements)
        nouvelle = corr.regenerer_table(
            fiches_table, referentiels, table, decisions=decisions
        )
        if classements is not None:
            nouvelle["annuaire_empreinte"] = corr.empreinte_annuaire(fiches)
            nouvelle["referentiels_empreinte"] = corr.empreinte_referentiels(referentiels)
        corr.ecrire_table(table_path, nouvelle)
        _appliquer_liens(nouvelle, fiches_table)
    except corr.CorrespondanceErreur as erreur:
        return _erreur(str(erreur))
    except Exception:
        logger.exception("Enregistrement d'une décision de correspondance impossible")
        return _erreur("Enregistrement de la décision impossible.", 500)
    return _reponse_etat(referentiels)


@bp.route("/api/correspondance-annuaire/regenerer", methods=["POST"])
@admin_required
def api_regenerer():
    try:
        referents_annuaire.synchroniser_si_besoin(forcer=True)
        table_path, snapshot_path = _chemins()
        fiches = corr.lire_snapshot_chemin(snapshot_path)
        if not fiches:
            return _erreur("Snapshot Annuaire absent : chargez l'Annuaire d'abord.")
        referentiels = _referentiels()
        existante = None
        try:
            existante = corr.lire_table_chemin(table_path)
        except corr.CorrespondanceErreur:
            logger.warning("Table existante illisible ignorée à la régénération")
        classements = corr.recuperer_classements_fabhome(forcer=True)
        fiches_table = fiches
        if classements is not None:
            fiches_table = corr.appliquer_classements_aux_fiches(
                fiches, classements)
        table = corr.regenerer_table(fiches_table, referentiels, existante)
        if classements is not None:
            table["annuaire_empreinte"] = corr.empreinte_annuaire(fiches)
            table["referentiels_empreinte"] = corr.empreinte_referentiels(referentiels)
        corr.ecrire_table(table_path, table)
        _appliquer_liens(table, fiches_table)
    except corr.CorrespondanceErreur as erreur:
        return _erreur(str(erreur))
    except Exception:
        logger.exception("Régénération de la correspondance impossible")
        return _erreur("Régénération de la table impossible.", 500)
    return _reponse_etat(referentiels)


@bp.route("/api/correspondance-annuaire/validation", methods=["POST"])
@admin_required
def api_validation():
    data = request.get_json(silent=True) or {}
    validee = data.get("validee")
    if not isinstance(validee, bool):
        return _erreur("Valeur de validation attendue (true ou false).")
    try:
        table_path, snapshot_path = _chemins()
        table = corr.lire_table_chemin(table_path)
        if table is None:
            return _erreur("Aucune table à valider.")
        fiches = corr.lire_snapshot_chemin(snapshot_path)
        referentiels = _referentiels() if validee else None
        classements = corr.recuperer_classements_fabhome(forcer=True)
        if classements is not None and fiches is not None:
            ref = referentiels if referentiels is not None else _referentiels()
            table = _table_avec_classes(
                table, fiches, ref, classements)
        corr.definir_validation(
            table, validee, fiches=fiches, referentiels=referentiels
        )
        corr.ecrire_table(table_path, table)
        if fiches is not None:
            _appliquer_liens(table, fiches)
    except corr.CorrespondanceErreur as erreur:
        return _erreur(str(erreur))
    except Exception:
        logger.exception("Validation de la correspondance impossible")
        return _erreur("Validation de la table impossible.", 500)
    return _reponse_etat()


@bp.route("/correspondance-annuaire/rapport.md", methods=["GET"])
@admin_required
def rapport_markdown():
    try:
        table_path, snapshot_path = _chemins()
        table = corr.lire_table_chemin(table_path)
        if table is None:
            return Response(
                "# Correspondance FabTrack → Annuaire\n\nAucune table générée.\n",
                mimetype="text/markdown; charset=utf-8",
            )
        fiches = corr.lire_snapshot_chemin(snapshot_path) or []
        texte = corr.generer_rapport_cas(table, fiches)
    except corr.CorrespondanceErreur as erreur:
        return Response(f"# Erreur\n\n{erreur}\n", status=400,
                        mimetype="text/markdown; charset=utf-8")
    return Response(
        texte,
        mimetype="text/markdown; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="cas-a-trancher.md"'
        },
    )
