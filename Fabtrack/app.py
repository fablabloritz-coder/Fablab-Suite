"""
FabTrack v2.7.0 — Application Flask principale
Suivi de consommation pour Fablab (Loritz)
"""

from flask import Flask, render_template, request, jsonify, session
from models import get_db, init_db, DATA_DIR, FABTRACK_SCHEMA_VERSION
from fabsuite_core.auth import init_admin_auth
from fabsuite_core.access_policy import init_access_policy
from fabsuite_core.poste import init_poste, declarer_personnes, poste_courant
from fabsuite_core.security import load_secret_key
from fabsuite_core.schema import assert_min_schema_version, get_schema_version
from fabsuite_core.observabilite import init_glitchtip
from routes import APP_VERSION, register_blueprints
from routes.oidc import init_oidc_sso
from routes.api_admin import check_auto_backup
import os, gzip, logging
import mimetypes

# ── App Flask ──
app = Flask(__name__)
mimetypes.add_type('application/manifest+json', '.webmanifest')
init_glitchtip(app, 'fabtrack')
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024
# Cache navigateur des fichiers statiques : evite une revalidation a chaque page.
app.config['SEND_FILE_MAX_AGE_DEFAULT'] = 3600

_COMPRESSIBLE_TYPES = ('text/', 'application/json', 'application/javascript', 'image/svg+xml')


@app.after_request
def _compress_text_response(response):
    """Compresse les reponses texte construites en memoire (HTML, JSON, SVG).

    Les fichiers statiques sont servis en flux direct avec ETag : ils ne
    passent pas par ici, leur cache est gere par SEND_FILE_MAX_AGE_DEFAULT.
    """
    if (
        response.status_code == 200
        and not response.direct_passthrough
        and not response.headers.get('Content-Encoding')
        and 'gzip' in request.headers.get('Accept-Encoding', '')
        and (response.content_length or 0) > 500
        and response.mimetype
        and any(response.mimetype.startswith(t) or response.mimetype == t
                for t in _COMPRESSIBLE_TYPES)
    ):
        response.set_data(gzip.compress(response.get_data(), 6))
        response.headers['Content-Encoding'] = 'gzip'
        response.headers.add('Vary', 'Accept-Encoding')
    return response

logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')

# ── Clé secrète (env > fichier > génération) ──
app.secret_key = load_secret_key(DATA_DIR)

# ── Enregistrement des blueprints ──
register_blueprints(app)

# ── Administration : Keycloak par defaut, compte local de secours regle par le lanceur, cookie propre a FabTrack ──
init_admin_auth(
    app,
    data_dir=DATA_DIR,
    app_name='fabtrack',
    brand='FabTrack',
    login_redirect='/',
    logo_url='/static/img/combo_track.png',
    # Réglages rarement touchés : mot de passe redemandé à l'entrée, puis
    # verrouillé après 30 minutes. Les missions, le stock et la saisie
    # restent des pages normales.
    admin_zone_paths=('/parametres', '/setup', '/export'),
    # API de réglages : les lectures restent ouvertes aux pages normales,
    # les écritures demandent le déverrouillage.
    admin_zone_write_paths=(
        '/api/settings/',
        '/api/admin/',
        '/api/backup/',
    ),
)

# SSO FabDesk optionnel : routes /oidc/*, bouton de connexion et deconnexion
# vers le fournisseur. Sans FABSUITE_OIDC_*, rien ne change (voir routes/oidc.py).
init_oidc_sso(app)

# Droits réels : profils de l'Annuaire rattachés aux comptes Keycloak.
from fabsuite_core.droits import installer_droits  # noqa: E402

installer_droits(app, app_label="FabTrack")


# ── Postes de comptoir : registre partagé et personne déclarée ──
# Le poste ouvre les écritures réversibles (saisies, stock, missions). Il ne
# crée jamais de session administrateur et ces écritures ne durent pas : la
# révocation coupe l'accès à la requête suivante (voir fabsuite_core/poste.py).
def _personnes_comptoir():
    """Personnes proposées sur un poste de comptoir : fiches de l'Annuaire."""
    try:
        import annuaire_personnes
        return [
            {'cle': personne['key'], 'nom': personne['libelle']}
            for personne in annuaire_personnes.choix_personnes()
        ]
    except Exception:
        # Un référentiel illisible ne casse pas la page : liste vide.
        logging.exception('Liste des personnes indisponible pour le comptoir')
        return []


init_poste(app, app_name='fabtrack', data_dir=DATA_DIR)
declarer_personnes(app, {'mode': 'liste', 'liste': _personnes_comptoir})
from poste_personne import init_poste_personne
init_poste_personne(app)

# Correspondance route d'écriture FabTrack -> action de la politique d'accès.
FABTRACK_ACCESS_ROUTES = {
    # Missions et étapes
    'missions.api_create': 'fabtrack.mission.create',
    'missions.api_update': (
        'fabtrack.mission.edit',
        'fabtrack.draft.referent_class',
    ),
    'missions.api_epingle': 'fabtrack.mission.edit',
    'missions.api_steps_create': 'fabtrack.mission.steps',
    'missions.api_steps_update': 'fabtrack.mission.steps',
    'missions.api_steps_delete': 'fabtrack.mission.delete',
    'missions.api_delete': 'fabtrack.mission.delete',
    # Consommations
    'api_consommations.api_create_consommation': 'fabtrack.consumption.create',
    'api_consommations.api_create_consommation_batch': 'fabtrack.consumption.create',
    'api_consommations.api_update_consommation_surface': 'fabtrack.consumption.edit',
    'api_consommations.api_update_consommation': 'fabtrack.consumption.edit',
    'api_consommations.api_delete_consommation': 'fabtrack.consumption.edit',
    'api_consommations.api_stats_seuils_put': 'fabtrack.custom.settings',
    'api_consommations.api_import_csv': 'fabtrack.import.csv',
    # Correspondance Annuaire (arbitrage et régénération)
    'correspondance_annuaire.api_upload_snapshot': 'fabtrack.ref.manage',
    'correspondance_annuaire.api_decision': 'fabtrack.ref.manage',
    'correspondance_annuaire.api_regenerer': 'fabtrack.ref.manage',
    'correspondance_annuaire.api_validation': 'fabtrack.ref.manage',
    # Stock
    'stock.api_stock_add_mouvement': 'fabtrack.stock.movement',
    'stock.api_stock_mouvement_rapide': 'fabtrack.stock.movement',
    'stock.api_stock_validate_inventaire': 'fabtrack.stock.inventory.validate',
    'stock.api_stock_add_article': 'fabtrack.stock.manage',
    'stock.api_stock_update_article': 'fabtrack.stock.manage',
    'stock.api_stock_archive_article': 'fabtrack.stock.manage',
    'stock.api_stock_add_fournisseur': 'fabtrack.stock.manage',
    'stock.api_stock_update_fournisseur': 'fabtrack.stock.manage',
    'stock.api_stock_archive_fournisseur': 'fabtrack.stock.manage',
    # Référentiels, machines, matériaux, matrice
    'api_reference.api_add_type_activite': 'fabtrack.ref.manage',
    'api_reference.api_update_type_activite': 'fabtrack.ref.manage',
    'api_reference.api_delete_type_activite': 'fabtrack.ref.manage',
    'api_reference.api_add_classe': 'fabtrack.ref.manage',
    'api_reference.api_update_classe': 'fabtrack.ref.manage',
    'api_reference.api_delete_classe': 'fabtrack.ref.manage',
    'missions.api_create_category': 'fabtrack.ref.manage',
    'missions.api_update_category': 'fabtrack.ref.manage',
    'missions.api_delete_category': 'fabtrack.ref.manage',
    'missions.api_create_service': 'fabtrack.ref.manage',
    'missions.api_update_service': 'fabtrack.ref.manage',
    'missions.api_delete_service': 'fabtrack.ref.manage',
    'api_reference.api_add_machine': 'fabtrack.machine.material.manage',
    'api_reference.api_update_machine': 'fabtrack.machine.material.manage',
    'api_reference.api_delete_machine': 'fabtrack.machine.material.manage',
    'api_reference.api_add_materiau': 'fabtrack.machine.material.manage',
    'api_reference.api_update_materiau': 'fabtrack.machine.material.manage',
    'api_reference.api_delete_materiau': 'fabtrack.machine.material.manage',
    'api_reference.api_update_matrix_cell': 'fabtrack.machine.material.manage',
    'api_admin.api_update_machine_statut': 'fabtrack.machine.status',
    'api_reference.api_replace_and_delete': 'fabtrack.ref.bulk',
    'api_reference.api_mass_delete': 'fabtrack.ref.bulk',
    'api_reference.api_usage_count': None,
    # Images
    'api_admin.api_upload_image': 'fabtrack.image.library',
    'api_admin.api_image_library_upload': 'fabtrack.image.library',
    'api_admin.api_image_library_delete': 'fabtrack.image.library',
    # Réglages, champs personnalisés, année scolaire
    'api_admin.api_school_year_put': 'fabtrack.custom.settings',
    'api_admin.api_add_custom_field': 'fabtrack.custom.settings',
    'api_admin.api_update_custom_field': 'fabtrack.custom.settings',
    'api_admin.api_delete_custom_field': 'fabtrack.custom.settings',
    'api_admin.api_save_custom_values': 'fabtrack.custom.settings',
    # Verrouillé : mise en place, sauvegardes, restauration, reset, démo
    'api_admin.api_setup_apply': 'fabtrack.settings',
    'api_admin.api_backup_create': 'fabtrack.backup',
    'api_admin.api_backup_delete': 'fabtrack.backup',
    'api_admin.api_backup_settings_put': 'fabtrack.backup',
    'api_admin.api_backup_validate_path': 'fabtrack.backup',
    'api_admin.api_backup_import': 'fabtrack.restore',
    'api_admin.api_reset': 'fabtrack.reset',
    'api_admin.api_generate_demo': 'fabtrack.demo',
}
# Retirer l'entrée sans action (lecture) pour ne garder que les écritures.
FABTRACK_ACCESS_ROUTES = {
    endpoint: action_id
    for endpoint, action_id in FABTRACK_ACCESS_ROUTES.items()
    if action_id
}

# Droits du profil Annuaire : pages, lectures et API comprises.
FABTRACK_DROITS_ROUTES = {
    'pages.index': 'fabtrack.consult',
    'pages.historique': 'fabtrack.consult',
    'pages.statistiques': 'fabtrack.consult',
    'pages.export_page': 'fabtrack.consult',
    'pages.calculateur': 'fabtrack.consult',
    'pages.etat_machines': 'fabtrack.consult',
    'pages.parametres': 'fabtrack.settings',
    'pages.setup': 'fabtrack.settings',
    'missions.missions_index': 'fabtrack.consult',
    'missions.api_list': 'fabtrack.consult',
    'missions.api_categories': 'fabtrack.consult',
    'missions.api_services': 'fabtrack.consult',
    'missions.api_history': 'fabtrack.consult',
    'missions.api_stats': 'fabtrack.consult',
    'missions.api_steps_list': 'fabtrack.consult',
    'missions.api_history_export': 'suite.screen_export',
    'api_consommations.api_get_consommations': 'fabtrack.consult',
    'api_consommations.api_get_consommation': 'fabtrack.consult',
    'api_consommations.api_stats_summary': 'fabtrack.consult',
    'api_consommations.api_stats_school_year_summary': 'fabtrack.consult',
    'api_consommations.api_stats_school_years': 'fabtrack.consult',
    'api_consommations.api_stats_seuils': 'fabtrack.consult',
    'api_consommations.api_stats_depassements': 'fabtrack.consult',
    'api_consommations.api_stats_surfaces': 'fabtrack.consult',
    'api_consommations.api_stats_activity': 'fabtrack.consult',
    'api_consommations.api_stats_timeline': 'fabtrack.consult',
    'api_consommations.api_download_template': 'fabtrack.consult',
    'api_consommations.api_export_csv': 'suite.screen_export',
    'api_consommations.api_export_depassements_csv': 'suite.screen_export',
    'api_consommations.api_export_stats_csv': 'suite.screen_export',
    'stock.stock_index': 'fabtrack.consult',
    'stock.stock_articles': 'fabtrack.consult',
    'stock.stock_mouvements': 'fabtrack.consult',
    'stock.stock_fournisseurs': 'fabtrack.consult',
    'stock.stock_inventaire': 'fabtrack.consult',
    'stock.stock_categories': 'fabtrack.consult',
    'stock.api_stock_articles': 'fabtrack.consult',
    'stock.api_stock_article': 'fabtrack.consult',
    'stock.api_stock_categories': 'fabtrack.consult',
    'stock.api_stock_fournisseurs': 'fabtrack.consult',
    'stock.api_stock_fournisseur': 'fabtrack.consult',
    'stock.api_stock_unites': 'fabtrack.consult',
    'api_reference.api_reference': 'fabtrack.consult',
    'api_reference.api_usage_count': 'fabtrack.consult',
    'correspondance_annuaire.page_correspondance': 'fabtrack.ref.manage',
    'correspondance_annuaire.api_etat': 'fabtrack.ref.manage',
    'correspondance_annuaire.api_annuaire': 'fabtrack.ref.manage',
    'correspondance_annuaire.rapport_markdown': 'fabtrack.ref.manage',
    'api_admin.api_image_library_list': 'fabtrack.image.library',
    'api_admin.api_image_library_base_pack_file': 'fabtrack.consult',
    'api_admin.api_setup_status': 'fabtrack.consult',
    'api_admin.api_school_year_get': 'fabtrack.consult',
    'api_admin.api_get_custom_fields': 'fabtrack.consult',
    'api_admin.api_get_custom_values': 'fabtrack.consult',
    'api_admin.api_backup_settings_get': 'fabtrack.backup',
    'api_admin.api_backup_list': 'fabtrack.backup',
    'api_admin.api_backup_export': 'fabtrack.backup',
    'api_admin.api_backup_export_current': 'fabtrack.backup',
}

# Routes GET d'export CSV/PDF branchées sur la confirmation admin.
FABTRACK_ACCESS_EXPORT_ROUTES = {
    'api_consommations.api_export_csv': 'suite.screen_export',
    'api_consommations.api_export_depassements_csv': 'suite.screen_export',
    'api_consommations.api_export_stats_csv': 'suite.screen_export',
    'missions.api_history_export': 'suite.screen_export',
}


_API_WRITE_METHODS = frozenset({'POST', 'PUT', 'PATCH', 'DELETE'})


@app.before_request
def _api_writes_require_admin_json():
    """Répond 401 en JSON aux écritures API, y compris sous /missions et /stock.

    ``admin_required`` protège déjà chaque vue ; ce garde central garantit le
    format de réponse attendu par les appels fetch de ces préfixes d'API.
    """
    if request.method not in _API_WRITE_METHODS:
        return None
    if '/api/' not in request.path:
        return None
    if request.endpoint and request.endpoint.startswith('fabsuite.'):
        return None
    if session.get('admin_logged_in'):
        return None
    # Un poste de comptoir valide ouvre les écritures réversibles, jamais une
    # session administrateur : il ne pose pas `admin_logged_in`.
    if poste_courant():
        return None
    return jsonify(error="Authentification administrateur requise"), 401


@app.before_request
def _classes_lecture_seule_avant_confirmation():
    """Refuse tôt les écritures sur les classes en lecture seule.

    La politique d'accès demanderait sinon le mot de passe admin pour une
    action qui ne peut plus aboutir : on répond directement 403 JSON.
    """
    if request.method not in _API_WRITE_METHODS:
        return None
    chemin = request.path or ''
    if chemin != '/api/classes' and not chemin.startswith('/api/classes/'):
        return None
    if not session.get('admin_logged_in'):
        return None
    from routes.api_reference import _ERREUR_CLASSES_LECTURE_SEULE
    return jsonify(
        success=False,
        error=_ERREUR_CLASSES_LECTURE_SEULE,
    ), 403


# Politique d'accès commune : demander le mot de passe avant les actions
# cochées ou verrouillées, sans jamais couper la session du poste.
init_access_policy(
    app,
    app_name='fabtrack',
    action_routes=FABTRACK_ACCESS_ROUTES,
    export_routes=FABTRACK_ACCESS_EXPORT_ROUTES,
    droit_routes=FABTRACK_DROITS_ROUTES,
    fallback_file=os.path.join(DATA_DIR, 'access_policy.json'),
    accent='#8FD9B6',
)


# ── Init DB au premier request ──
_db_initialized = False

@app.before_request
def ensure_db():
    global _db_initialized
    if _db_initialized and not app.config.get('_DB_NEEDS_REINIT'):
        return
    # Toujours appeler init_db() — CREATE TABLE IF NOT EXISTS est safe
    # et garantit que les nouvelles tables (ex: stock_*) sont créées
    # même sur une DB existante.
    init_db()
    db = get_db()
    try:
        assert_min_schema_version(db, FABTRACK_SCHEMA_VERSION, app_name='fabtrack')
        logging.info("Schéma SQLite FabTrack OK (v%s)", get_schema_version(db))
    finally:
        db.close()
    check_auto_backup()
    _db_initialized = True
    app.config.pop('_DB_NEEDS_REINIT', None)


# ── Error handlers ──

API_PATH_PREFIXES = ('/api/', '/stock/api/', '/missions/api/', '/acces-admin/api/')


def _is_api_path():
    return request.path.startswith(API_PATH_PREFIXES)


@app.errorhandler(404)
def page_not_found(e):
    if _is_api_path():
        return jsonify({'success': False, 'error': 'Ressource introuvable'}), 404
    return render_template('base.html', page='erreur'), 404


@app.errorhandler(400)
def bad_request(e):
    """JSON malforme ou requete invalide : reponse JSON courte, jamais de trace."""
    if _is_api_path():
        return jsonify({
            'success': False,
            'error': 'Requête invalide (JSON malformé ou données incorrectes)',
        }), 400
    return render_template('erreur.html'), 400


@app.errorhandler(415)
def unsupported_media_type(e):
    if _is_api_path():
        return jsonify({
            'success': False,
            'error': 'Corps JSON attendu (Content-Type: application/json)',
        }), 415
    return render_template('erreur.html'), 415


@app.errorhandler(500)
def internal_error(e):
    if _is_api_path():
        return jsonify({'success': False, 'error': 'Erreur interne du serveur'}), 500
    return render_template('erreur.html'), 500

@app.errorhandler(413)
def too_large(e):
    return jsonify({'success': False, 'error': 'Fichier trop volumineux (max 16 Mo)'}), 413


# ── Lancement ──

if __name__ == '__main__':
    from fabsuite_core.config import debug_enabled
    init_db()
    print("\n" + "="*50)
    print(f"  🏭 FabTrack v{APP_VERSION} — Suivi Consommation Fablab")
    print("  📡 FabLab Suite manifest v1.0.0")
    print("  📍 http://localhost:5555")
    print("  📍 Réseau: http://<IP>:5555")
    print("="*50 + "\n")
    debug_mode = debug_enabled()
    app.run(host='0.0.0.0', port=5555, debug=debug_mode)
