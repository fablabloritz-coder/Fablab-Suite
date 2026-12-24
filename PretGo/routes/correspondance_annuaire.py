"""Écran et API de correspondance PretGo → Annuaire FabHome.

Les liens confirmés, les personnes laissées sans fiche et leur historique sont
stockés dans un fichier JSON du dossier de données PretGo. La base PretGo et
la base de l'Annuaire ne sont jamais modifiées par cet écran.
"""

import hmac
import logging
import os
from functools import wraps

from flask import Blueprint, current_app, jsonify, render_template, request, session
from fabsuite_core.auth import admin_required

import correspondance_annuaire as corr
import database
from utils import get_app_db

bp = Blueprint("correspondance_annuaire", __name__)
logger = logging.getLogger(__name__)

_SESSION_ACTIFS = "corr_actifs_seulement"


def _bool_arg(valeur, defaut=False):
    if isinstance(valeur, bool):
        return valeur
    texte = str(valeur or "").strip().lower()
    if texte in ("1", "true", "oui", "yes", "on"):
        return True
    if texte in ("0", "false", "non", "no", "off"):
        return False
    return defaut


def _filtre_session():
    return bool(session.get(_SESSION_ACTIFS, False))


def _erreur(message, code=400):
    return jsonify({"success": False, "error": message}), code


def _chemins():
    return (
        corr.chemin_table(database.DATA_DIR),
        corr.chemin_snapshot(database.DATA_DIR),
    )


def _personnes():
    return corr.lire_personnes_pretgo(get_app_db())


_ACTIONS_HISTORIQUE = {
    "rattacher": "Lien confirmé",
    "changer": "Lien changé",
    "detacher": "Lien détaché",
    "laisser_tel_quel": "Laissée telle quelle",
    "retablir": "Alerte rétablie",
    "confirmer_liens_surs": "Liens sûrs confirmés en lot",
}


def _table_meta(table, presente):
    historique = list(table.get("historique") or [])
    recents = []
    for evenement in reversed(historique[-30:]):
        if not isinstance(evenement, dict):
            continue
        evenement = dict(evenement)
        action = str(evenement.get("action") or "")
        evenement["libelle_action"] = _ACTIONS_HISTORIQUE.get(action, action)
        recents.append(evenement)
    return {
        "present": bool(presente),
        "liens_enregistres": len(table.get("liens") or {}),
        "laisses": len(table.get("laisses") or {}),
        "historique": len(historique),
        "historique_recent": recents,
        "mis_a_jour_le": table.get("mis_a_jour_le") or "",
    }


def _payload(actifs_seulement=None, classements=None, charger_classements=True):
    table_path, snapshot_path = _chemins()
    table = corr.lire_table_chemin(table_path) or corr.table_vide()
    if classements is None and charger_classements:
        classements = corr.recuperer_classements_fabhome()
    personnes = _personnes()
    total_tous = len(personnes)
    total_actifs = sum(1 for personne in personnes if personne.get("actif"))
    if actifs_seulement is None:
        actifs_seulement = _filtre_session()
    actifs_seulement = bool(actifs_seulement)
    personnes_filtrees = (
        [p for p in personnes if p.get("actif")]
        if actifs_seulement else personnes
    )
    actifs = sum(1 for personne in personnes_filtrees if personne.get("actif"))
    filtre = {
        "actifs_seulement": actifs_seulement,
        "total_tous": total_tous,
        "total_actifs": total_actifs,
    }
    snapshot = corr.lire_snapshot_complet(snapshot_path)
    if not snapshot:
        return {
            "snapshot": {
                "present": False,
                "actifs": 0,
                "archivees": 0,
                "empreinte": None,
                "enregistre_le": "",
                "nom_fichier": "",
                "source": "",
            },
            "table": _table_meta(table, False),
            "compteurs": corr.compteurs_vides(len(personnes_filtrees), actifs),
            "filtre": filtre,
            "liens_surs": 0,
            "entrees": [],
        }
    etat = corr.construire_etat(
        snapshot["fiches"], personnes_filtrees, table, classements=classements)
    return {
        "snapshot": {
            "present": True,
            "actifs": snapshot["actifs"],
            "archivees": snapshot.get("archivees", 0),
            "empreinte": snapshot["empreinte"],
            "enregistre_le": snapshot["enregistre_le"],
            "nom_fichier": snapshot["nom_fichier"],
            "source": snapshot.get("source") or "",
        },
        "table": _table_meta(table, True),
        "compteurs": etat["compteurs"],
        "filtre": filtre,
        "liens_surs": sum(1 for e in etat["entrees"] if corr.est_lien_sur(e)),
        "entrees": etat["entrees"],
    }


def _reponse_etat(extra=None, actifs_seulement=None, charger_classements=True):
    data = _payload(
        actifs_seulement, charger_classements=charger_classements)
    if extra:
        data.update(extra)
    return jsonify({"success": True, "data": data})


def _fiche_detail(fiche):
    return corr.detail_fiche(fiche)


@bp.route("/correspondance-annuaire")
@bp.route("/personnes/correspondance-annuaire")
@admin_required
def page_correspondance():
    if "actifs" in request.args:
        session[_SESSION_ACTIFS] = _bool_arg(request.args.get("actifs"), False)
    return render_template(
        "correspondance_annuaire.html",
        actifs_seulement=_filtre_session(),
    )


@bp.route("/api/correspondance-annuaire/etat", methods=["GET"])
@admin_required
def api_etat():
    try:
        if "actifs" in request.args:
            actifs_seulement = _bool_arg(request.args.get("actifs"), False)
        else:
            actifs_seulement = _filtre_session()
        return _reponse_etat(actifs_seulement=actifs_seulement)
    except corr.CorrespondanceErreur as erreur:
        return _erreur(str(erreur))
    except Exception:
        logger.exception("Lecture de la correspondance Annuaire impossible")
        return _erreur("Lecture de la correspondance impossible.", 500)


@bp.route("/api/correspondance-annuaire/filtre", methods=["POST"])
@admin_required
def api_filtre():
    """Mémorise le filtre « comptes actifs seulement » dans la session."""
    data = request.get_json(silent=True) or {}
    valeur = data.get("actifs_seulement")
    if isinstance(valeur, bool):
        actifs_seulement = valeur
    elif isinstance(valeur, str):
        actifs_seulement = _bool_arg(valeur, False)
    else:
        return _erreur("Valeur booléenne attendue pour actifs_seulement.")
    session[_SESSION_ACTIFS] = actifs_seulement
    try:
        return _reponse_etat()
    except corr.CorrespondanceErreur as erreur:
        return _erreur(str(erreur))
    except Exception:
        logger.exception("Filtre de correspondance impossible")
        return _erreur("Enregistrement du filtre impossible.", 500)


@bp.route("/api/correspondance-annuaire/snapshot", methods=["POST"])
@admin_required
def api_upload_snapshot():
    data = request.get_json(silent=True) or {}
    contenu = data.get("contenu")
    if not isinstance(contenu, str) or not contenu.strip():
        return _erreur("Fichier Annuaire vide ou illisible.")
    if len(contenu) > 16 * 1024 * 1024:
        return _erreur("Fichier Annuaire trop volumineux (max 16 Mo).")
    try:
        fiches, ignorees = corr.lire_annuaire_texte(contenu)
        _, snapshot_path = _chemins()
        nom_fichier = data.get("nom_fichier")
        if not isinstance(nom_fichier, str):
            nom_fichier = ""
        corr.ecrire_snapshot(snapshot_path, fiches, nom_fichier)
    except corr.CorrespondanceErreur as erreur:
        return _erreur(str(erreur))
    except Exception:
        logger.exception("Import du snapshot Annuaire impossible")
        return _erreur("Import du snapshot Annuaire impossible.", 500)
    return _reponse_etat({"ignorees": ignorees})


@bp.route("/api/correspondance-annuaire/mettre-a-jour", methods=["POST"])
@admin_required
def api_mettre_a_jour():
    """Lit l'Annuaire sur FabHome et remplace le snapshot local."""
    try:
        _, snapshot_path = _chemins()
        rafraichissement = corr.mettre_a_jour_depuis_fabhome(snapshot_path)
    except corr.CorrespondanceErreur as erreur:
        return _erreur(str(erreur), 502)
    except Exception:
        logger.exception("Mise à jour de l'Annuaire depuis FabHome impossible")
        return _erreur(
            "Mise à jour depuis FabHome impossible. "
            "Le snapshot précédent est conservé.",
            500,
        )
    return _reponse_etat(
        {"rafraichissement": rafraichissement}, charger_classements=False)


@bp.route("/api/correspondance-annuaire/confirmer-liens-surs", methods=["POST"])
@admin_required
def api_confirmer_liens_surs():
    """Confirme en une fois toutes les propositions non ambiguës."""
    try:
        table_path, snapshot_path = _chemins()
        snapshot = corr.lire_snapshot_complet(snapshot_path)
        if not snapshot:
            return _erreur("Chargez l'Annuaire d'abord.")
        actifs_seulement = _filtre_session()
        personnes = _personnes()
        if actifs_seulement:
            personnes = [p for p in personnes if p.get("actif")]
        classements, disponibles = corr.lire_classements_fabhome(forcer=True)
        if not disponibles:
            return _erreur(
                "Classements des règles de tri indisponibles : confirmation en lot annulée pour ne relier aucun compte sans vérifier les règles.",
                503,
            )
        confirmes = corr.confirmer_liens_surs(
            table_path, snapshot["fiches"], personnes,
            classements=classements,
        )
        data = _payload(actifs_seulement)
        compteurs = data.get("compteurs") or {}
        data["confirmation"] = {
            "confirmes": confirmes,
            "restant_a_trancher": (
                int(compteurs.get("a_confirmer") or 0)
                + int(compteurs.get("ambigues") or 0)
                + int(compteurs.get("sans_fiche_a_rattacher") or 0)
            ),
        }
    except corr.CorrespondanceErreur as erreur:
        return _erreur(str(erreur))
    except Exception:
        logger.exception("Confirmation en lot des liens sûrs impossible")
        return _erreur("Confirmation des liens sûrs impossible.", 500)
    return jsonify({"success": True, "data": data})


@bp.route("/api/correspondance-annuaire/decision", methods=["POST"])
@admin_required
def api_decision():
    data = request.get_json(silent=True) or {}
    try:
        personne_id = int(data.get("personne_id"))
    except (TypeError, ValueError):
        return _erreur("Identifiant de personne PretGo invalide.")
    action = str(data.get("action") or "").strip()
    annuaire_id = str(data.get("annuaire_id") or "").strip()

    conn = get_app_db()
    ligne = conn.execute(
        "SELECT id, nom, prenom, categorie, classe, actif, pronote_id, date_naissance "
        "FROM personnes WHERE id = ?",
        (personne_id,),
    ).fetchone()
    if not ligne:
        return _erreur("Personne PretGo introuvable.", 404)
    personne = dict(ligne)
    personne["nom_complet"] = corr.nom_complet(
        personne.get("nom"), personne.get("prenom")
    )

    try:
        table_path, snapshot_path = _chemins()
        if action == "rattacher":
            if not corr.est_identifiant_annuaire(annuaire_id):
                return _erreur("Identifiant Annuaire attendu au format h-XXXX.")
            snapshot = corr.lire_snapshot_complet(snapshot_path)
            if not snapshot:
                return _erreur("Chargez l'Annuaire d'abord.")
            candidates = corr.indexer_fiches(snapshot["fiches"])["fiches"]
            if annuaire_id not in candidates:
                if any(
                    f.get("id") == annuaire_id for f in snapshot["fiches"]
                ):
                    return _erreur(
                        "Cette fiche archivée fait doublon avec une fiche active. "
                        "Choisissez la fiche active."
                    )
                return _erreur(
                    "Fiche Annuaire introuvable dans l'Annuaire chargé. "
                    "Mettez-le à jour depuis FabHome puis réessayez."
                )
        corr.enregistrer_decision(
            table_path, personne, action, annuaire_id=annuaire_id
        )
    except corr.CorrespondanceErreur as erreur:
        return _erreur(str(erreur))
    except Exception:
        logger.exception("Enregistrement de la décision de correspondance impossible")
        return _erreur("Enregistrement de la décision impossible.", 500)
    return _reponse_etat()


@bp.route("/api/correspondance-annuaire/reinitialiser", methods=["POST"])
@admin_required
def api_reinitialiser():
    """Vide les liens et décisions locales (récupération d'un fichier corrompu)."""
    try:
        table_path, _ = _chemins()
        corr.reinitialiser_table(table_path)
    except Exception:
        logger.exception("Réinitialisation de la correspondance locale impossible")
        return _erreur("Réinitialisation des liens locaux impossible.", 500)
    return _reponse_etat()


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

    Lecture seule. ``?fresh=1`` relit les classements FabHome sans le cache
    court pour que le bilan reflète immédiatement l'application ou le retrait
    d'une règle. Aucune donnée nominative n'est renvoyée.
    """
    try:
        forcer = _bool_arg(request.args.get("fresh"), False)
        classements = corr.recuperer_classements_fabhome(forcer=forcer)
        data = _payload(
            actifs_seulement=False,
            classements=classements,
            charger_classements=False,
        )
        data_actifs = _payload(
            actifs_seulement=True,
            classements=classements,
            charger_classements=False,
        )
        return jsonify({
            "success": True,
            "compteurs": data.get("compteurs") or {},
            "compteurs_actifs": data_actifs.get("compteurs") or {},
            "snapshot_present": bool((data.get("snapshot") or {}).get("present")),
        })
    except corr.CorrespondanceErreur as erreur:
        return _erreur(str(erreur))
    except Exception:
        logger.exception("Lecture des compteurs de correspondance impossible")
        return _erreur("Lecture des compteurs impossible.", 500)


@bp.route("/api/fabsuite/comptes-annuaire", methods=["GET"])
@_inter_app_requis
def api_comptes_annuaire_fabsuite():
    """Comptes PretGo et situation de correspondance pour l'aperçu FabHome.

    Lecture seule, réservée au jeton partagé de la Suite. Ne renvoie que les
    champs nécessaires aux règles de tri (aucune date de naissance, aucun
    courriel, aucun historique détaillé ; seule la date agrégée de dernière
    activité et l'indicateur de prêt en cours sont exposés pour le critère
    « ancien compte »).
    """
    try:
        table_path, snapshot_path = _chemins()
        table = corr.lire_table_chemin(table_path) or corr.table_vide()
        personnes = _personnes()
        activites = corr.lire_activite_personnes(get_app_db())
        snapshot = corr.lire_snapshot_complet(snapshot_path)
        par_id = {}
        if snapshot:
            etat = corr.construire_etat(snapshot["fiches"], personnes, table)
            par_id = {
                int(e["personne_id"]): e for e in etat["entrees"]
            }
        comptes = []
        for personne in personnes:
            pid = int(personne["id"])
            entree = par_id.get(pid) or {}
            statut = str(entree.get("statut") or "sans_fiche")
            fiche = entree.get("fiche")
            if not fiche:
                candidats = entree.get("candidats") or []
                if len(candidats) == 1:
                    fiche = candidats[0]
            activite = activites.get(pid) or {}
            comptes.append({
                "id": pid,
                "nom": personne.get("nom") or "",
                "prenom": personne.get("prenom") or "",
                "categorie": personne.get("categorie") or "",
                "classe": personne.get("classe") or "",
                "actif": bool(personne.get("actif")),
                "pret_en_cours": bool(activite.get("pret_en_cours")),
                "derniere_activite": str(
                    activite.get("derniere_activite") or ""
                ),
                "situation": statut,
                "fiche_archivee": bool(
                    fiche and str(fiche.get("statut") or "") == "archive"
                ),
            })
        return jsonify({
            "success": True,
            "comptes": comptes,
            "snapshot_present": bool(snapshot),
        })
    except Exception:
        logger.exception("Lecture des comptes pour les règles de tri impossible")
        return _erreur("Lecture des comptes impossible.", 500)


@bp.route("/api/correspondance-annuaire/annuaire", methods=["GET"])
@admin_required
def api_annuaire():
    requete = (request.args.get("q") or "").strip()
    try:
        _, snapshot_path = _chemins()
        snapshot = corr.lire_snapshot_complet(snapshot_path)
        if not snapshot:
            return _erreur("Chargez l'Annuaire d'abord.")
        resultats = corr.rechercher_fiches(snapshot["fiches"], requete)
    except corr.CorrespondanceErreur as erreur:
        return _erreur(str(erreur))
    except Exception:
        logger.exception("Recherche dans l'Annuaire impossible")
        return _erreur("Recherche dans l'Annuaire impossible.", 500)
    return jsonify({
        "success": True,
        "data": {"resultats": [_fiche_detail(fiche) for fiche in resultats]},
    })
