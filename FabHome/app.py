"""FabHome — Page d'accueil personnalisée avec grille configurable."""

import os
import gzip
import hashlib
import logging
import mimetypes

from flask import (
    Flask, request, jsonify, redirect, send_from_directory, url_for, session)

from fabsuite_core.auth import init_admin_auth
from fabsuite_core.access_policy import init_access_policy
from fabsuite_core.security import load_secret_key
from fabsuite_core.schema import assert_min_schema_version, get_schema_version
from fabsuite_core.observabilite import init_glitchtip
from routes import register_blueprints
from routes.oidc import init_oidc_sso
import models

# ============================================================
#  CRÉATION DE L'APPLICATION
# ============================================================

app = Flask(__name__)
mimetypes.add_type('application/manifest+json', '.webmanifest')
init_glitchtip(app, 'fabhome')
app.config['MAX_CONTENT_LENGTH'] = 2 * 1024 * 1024
# Cache navigateur des fichiers statiques : evite une revalidation a chaque page.
app.config['SEND_FILE_MAX_AGE_DEFAULT'] = 3600


def static_asset(filename):
    """URL versionnée d'un asset local, basée sur le contenu du fichier.

    L'empreinte change avec le fichier : après une mise à jour, le navigateur
    demande la nouvelle URL dès le premier rechargement au lieu de réutiliser
    le CSS/JS gardé en cache.
    """
    path = os.path.join(app.static_folder, filename)
    try:
        with open(path, 'rb') as handle:
            version = hashlib.sha256(handle.read()).hexdigest()[:12]
    except OSError:
        return url_for('static', filename=filename)
    return url_for('static', filename=filename, v=version)


app.jinja_env.globals['static_asset'] = static_asset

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

# ── Clé secrète : env > fichier persisté > génération automatique ──
DATA_DIR = os.environ.get('FABHOME_DATA', 'data')
app.config['SECRET_KEY'] = load_secret_key(DATA_DIR, env_var='FABHOME_SECRET')

# Créer les dossiers nécessaires
UPLOAD_DIR = os.path.join(DATA_DIR, 'uploads')
ICON_DIR = os.path.join(UPLOAD_DIR, 'icons')
BG_DIR = os.path.join(UPLOAD_DIR, 'bg')
os.makedirs(ICON_DIR, exist_ok=True)
os.makedirs(BG_DIR, exist_ok=True)

logging.basicConfig(level=logging.INFO,
                    format='%(asctime)s [%(levelname)s] %(message)s')
logger = logging.getLogger(__name__)

# Initialiser la base de données au démarrage
models.init_db()
_db = models.get_db()
try:
    assert_min_schema_version(_db, models.FABHOME_SCHEMA_VERSION, app_name='fabhome')
    logger.info("Schéma SQLite FabHome OK (v%s)", get_schema_version(_db))
finally:
    _db.close()

# ============================================================
#  ENREGISTREMENT DES BLUEPRINTS
# ============================================================

register_blueprints(app)

# ============================================================
#  ICÔNE CARRÉE DE FABHOME
#  Les boutons de la Suite lisent le favicon de chaque app : FabHome
#  expose le même carré 256 px que son onglet, y compris pour iOS.
# ============================================================

_ICON_DIR = os.path.join(app.static_folder, 'img')


def _square_icon():
    return send_from_directory(
        _ICON_DIR, 'icon-256.png', mimetype='image/png', max_age=300)


@app.route('/apple-touch-icon.png')
@app.route('/apple-touch-icon-precomposed.png')
def apple_touch_icon():
    return _square_icon()


@app.route('/favicon.ico')
def favicon_ico():
    """Même carré pour les clients qui ne lisent que /favicon.ico."""
    return _square_icon()


# Le cache des favicons (mémoire du processus) est vidé au démarrage : après
# une mise à jour, personne ne doit voir les anciens logos des apps.
from routes.api_suite import _reset_favicon_cache  # noqa: E402

_reset_favicon_cache()

# ============================================================
#  ADMINISTRATION
#  Connexion Keycloak par defaut ; compte local de secours regle par le
#  lanceur ou suite_admin.py (1234 n'ouvre jamais une application sans
#  changement). Le cookie est propre a FabHome.
# ============================================================

init_admin_auth(
    app,
    data_dir=DATA_DIR,
    app_name='fabhome',
    brand='FabHome',
    login_redirect='/',
    logo_url='/static/img/logo-home.png',
    # Réglages rarement touchés : mot de passe redemandé à l'entrée, puis
    # verrouillé après 30 minutes. Le tableau de bord et le lanceur restent
    # des pages normales.
    admin_zone_paths=('/admin',),
    # Éditeur de la page d'accueil (réglages, groupes, liens, widgets,
    # icônes) : seules les écritures demandent le déverrouillage, les
    # lectures du dashboard restent libres.
    admin_zone_write_paths=(
        '/api/settings',
        '/api/config/',
        '/api/groups',
        '/api/links',
        '/api/pages',
        '/api/grid-widgets',
        '/api/widgets',
        '/api/upload/',
        '/api/icons',
    ),
)

# SSO FabDesk optionnel : routes /oidc/*, bouton de connexion et déconnexion
# vers le fournisseur. Sans FABSUITE_OIDC_*, rien ne change (voir routes/oidc.py).
init_oidc_sso(app)

# Correspondance route d'écriture FabHome -> action de la politique d'accès.
FABHOME_ACCESS_ROUTES = {
    # Gestes quotidiens : lecture du tableau de bord, profil, thème
    'api_profiles.api_switch_profile': 'fabhome.profile.display',
    'api_profiles.api_update_theme': 'fabhome.theme',
    # Proposés : raccourcis, tableau de bord, applis, services, profils, config
    'launcher.shortcut_group_create': 'fabhome.shortcuts.manage',
    'launcher.shortcut_group_update': 'fabhome.shortcuts.manage',
    'launcher.shortcut_group_move': 'fabhome.shortcuts.manage',
    'launcher.shortcut_group_delete': 'fabhome.shortcuts.manage',
    'launcher.shortcut_create': 'fabhome.shortcuts.manage',
    'launcher.shortcut_update': 'fabhome.shortcuts.manage',
    'launcher.shortcut_delete': 'fabhome.shortcuts.manage',
    'launcher.shortcut_move': 'fabhome.shortcuts.manage',
    'launcher.tool_update': 'fabhome.suite_apps.manage',
    'api_dashboard.api_create_group': 'fabhome.dashboard.manage',
    'api_dashboard.api_update_group': 'fabhome.dashboard.manage',
    'api_dashboard.api_delete_group': 'fabhome.dashboard.manage',
    'api_dashboard.api_move_group': 'fabhome.dashboard.manage',
    'api_dashboard.api_create_link': 'fabhome.dashboard.manage',
    'api_dashboard.api_update_link': 'fabhome.dashboard.manage',
    'api_dashboard.api_delete_link': 'fabhome.dashboard.manage',
    'api_dashboard.api_reorder_links': 'fabhome.dashboard.manage',
    'api_dashboard.api_create_grid_widget': 'fabhome.dashboard.manage',
    'api_dashboard.api_update_grid_widget': 'fabhome.dashboard.manage',
    'api_dashboard.api_move_grid_widget': 'fabhome.dashboard.manage',
    'api_dashboard.api_delete_grid_widget': 'fabhome.dashboard.manage',
    'api_dashboard.api_update_widgets': 'fabhome.dashboard.manage',
    'api_dashboard.api_create_page': 'fabhome.dashboard.manage',
    'api_dashboard.api_update_page': 'fabhome.dashboard.manage',
    'api_dashboard.api_delete_page': 'fabhome.dashboard.manage',
    'api_dashboard.api_reorder_pages': 'fabhome.dashboard.manage',
    'api_suite.api_suite_app_background_upload': 'fabhome.suite_apps.manage',
    'api_suite.api_suite_app_background_opacity': 'fabhome.suite_apps.manage',
    'api_suite.api_suite_app_background_delete': 'fabhome.suite_apps.manage',
    'api_suite.api_suite_register': 'fabhome.suite_apps.manage',
    'api_suite.api_suite_delete': 'fabhome.suite_apps.manage',
    'api_suite.api_suite_test_url': 'fabhome.suite_apps.manage',
    'api_services.api_create_service': 'fabhome.services.manage',
    'api_services.api_update_service': 'fabhome.services.manage',
    'api_services.api_delete_service': 'fabhome.services.manage',
    'api_profiles.api_create_profile': 'fabhome.profiles.manage',
    'api_profiles.api_update_profile': 'fabhome.profiles.manage',
    'api_profiles.api_delete_profile': 'fabhome.profiles.manage',
    'api_config.api_import_config': 'fabhome.config.import_icon',
    'api_config.api_upload_icon': 'fabhome.config.import_icon',
    'api_config.api_delete_icon': 'fabhome.config.import_icon',
    'api_config.api_upload_background': 'fabhome.config.import_icon',
    # Les réglages généraux du tableau de bord relèvent de la configuration.
    'api_profiles.api_update_settings': 'fabhome.config.import_icon',
    # Toujours protégé : accès sécurisé (HTTPS, certificat)
    'tls_access.page': 'fabhome.secure_access',
    # Annuaire : écritures réservées à l'administration (mêmes actions que
    # les autres réglages FabHome tant que le noyau partagé n'a pas d'action
    # dédiée à l'Annuaire).
    'annuaire.add': 'fabhome.profiles.manage',
    'annuaire.edit': 'fabhome.profiles.manage',
    'annuaire.compte_keycloak': 'fabhome.profiles.manage',
    'annuaire.archive_filter': 'fabhome.profiles.manage',
    'annuaire.types': 'fabhome.profiles.manage',
    'annuaire.regles_tri': 'fabhome.profiles.manage',
    'annuaire.champs_lies': 'fabhome.profiles.manage',
    'annuaire.annee': 'fabhome.profiles.manage',
    'annuaire.profils': 'fabhome.profiles.manage',
    'annuaire.import_csv': 'fabhome.config.import_icon',
}

# Seules les ecritures d'administration exigent une connexion. La consultation
# du tableau de bord et le changement de profil restent libres : l'admin ne
# doit pas empecher l'usage courant.
_ADMIN_EXEMPT_API_WRITES = {
    '/api/profiles/switch',
    # Relit les manifestes des apps (versions/statuts) : rafraîchissement
    # du launchpad, sans modification d'un réglage utilisateur.
    '/api/suite/apps/refresh',
    # Préférence d'affichage personnelle du profil courant : chaque visiteur
    # peut basculer clair/sombre sans être administrateur.
    '/api/theme',
}


@app.before_request
def _require_admin_for_api_writes():
    if request.method not in ('POST', 'PUT', 'PATCH', 'DELETE'):
        return None
    if not request.path.startswith('/api/'):
        return None
    if request.path in _ADMIN_EXEMPT_API_WRITES:
        return None
    if request.path.startswith('/api/fabsuite/'):
        return None
    if not session.get('admin_logged_in'):
        return jsonify(error='Authentification administrateur requise'), 401
    return None


# Politique d'accès commune : la page de réglages /acces-admin est disponible
# depuis FabHome, et la garde couvre les écritures mappées ci-dessus.
init_access_policy(
    app,
    app_name='fabhome',
    action_routes=FABHOME_ACCESS_ROUTES,
    fallback_file=os.path.join(DATA_DIR, 'access_policy.json'),
    accent='#F9DD70',
)

# ============================================================
#  PAGES D'ERREUR PERSONNALISÉES
# ============================================================

@app.errorhandler(404)
def err_404(e):
    if request.path.startswith('/api/'):
        return jsonify(error='Ressource non trouvée'), 404
    return redirect(url_for('launcher.home'))


@app.errorhandler(400)
def err_400(e):
    if request.path.startswith('/api/'):
        return jsonify(error='Requête invalide'), 400
    return e


@app.errorhandler(405)
def err_405(e):
    if request.path.startswith('/api/'):
        return jsonify(error='Méthode non autorisée'), 405
    return e


@app.errorhandler(500)
def err_500(e):
    logger.exception("Erreur interne")
    return jsonify(error='Erreur interne du serveur'), 500


@app.errorhandler(413)
def err_413(e):
    return jsonify(error='Fichier trop volumineux (max 2 Mo)'), 413

# ============================================================
#  DÉMARRAGE
# ============================================================

if __name__ == '__main__':
    from fabsuite_core.config import debug_enabled
    debug = debug_enabled()
    port = int(os.environ.get('FABHOME_APP_PORT', os.environ.get('PORT', '3000')))
    app.run(host='0.0.0.0', port=port, debug=debug)
