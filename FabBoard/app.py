"""
FabBoard v3.5.2 — Application Flask principale
Tableau de bord TV pour Fablab
Architecture blueprints + fabsuite_core
"""

from flask import (Flask, render_template, request, jsonify, session,
                   redirect, url_for, abort)
from models import get_db, init_db, migrate_db, FABBOARD_SCHEMA_VERSION
from fabsuite_core.access_policy import init_access_policy
from fabsuite_core.auth import init_admin_auth
from admin_guard import (
    ROLE_ADMIN,
    is_admin_session,
    is_public_endpoint,
    peut_acceder_endpoint,
    refuser_endpoint,
)
from fabsuite_core.security import load_secret_key
from fabsuite_core.schema import assert_min_schema_version, get_schema_version
from fabsuite_core.observabilite import init_glitchtip
from sync_worker import start_sync_worker, stop_sync_worker
import os
import gzip
import logging
import mimetypes
import requests as http_requests
from urllib.parse import urlparse
import atexit

# ============================================================
# APPLICATION
# ============================================================

app = Flask(__name__)
mimetypes.add_type('application/manifest+json', '.webmanifest')
init_glitchtip(app, 'fabboard')


@app.route('/static/manifest.json')
def legacy_manifest():
    """Ancienne URL du manifeste : redirection pour les installations PWA."""
    return redirect(
        url_for('static', filename='manifest.webmanifest'), code=301)

# Logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')
logger = logging.getLogger(__name__)

# Configuration
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, 'data')
PORT = int(os.environ.get('FABBOARD_PORT', 5580))

app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024
app.config['SEND_FILE_MAX_AGE_DEFAULT'] = 3600

_COMPRESSIBLE_TYPES = ('text/', 'application/json', 'application/javascript', 'image/svg+xml')


@app.after_request
def _compress_text_response(response):
    """Compresse les reponses texte construites en memoire (HTML, JSON, SVG).

    Les fichiers statiques (bootstrap, icones) sont servis en flux direct avec
    ETag : ils ne passent pas par ici, leur cache est gere par
    SEND_FILE_MAX_AGE_DEFAULT.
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

# Clé secrète via fabsuite_core
app.secret_key = load_secret_key(data_dir=DATA_DIR)

# Enregistrer les blueprints
from routes import register_blueprints
from routes.oidc import init_oidc_sso
register_blueprints(app)

# ── Administration : Keycloak par defaut, compte local de secours regle par le lanceur, cookie propre a FabBoard ──
init_admin_auth(
    app,
    data_dir=DATA_DIR,
    app_name='fabboard',
    brand='FabBoard',
    login_redirect='/',
    logo_url='/static/img/combo_fabboard.png',
    # Réglages rarement touchés : mot de passe redemandé à l'entrée, puis
    # verrouillé après 30 minutes. L'affichage TV reste une page normale.
    admin_zone_paths=('/parametres',),
    # Le dashboard public lit /api/display/config ; les réglages complets
    # (/api/parametres et les autres API de configuration) sont réservés admin.
    admin_zone_write_paths=('/api/parametres',),
)

# SSO FabDesk optionnel : routes /oidc/*, bouton de connexion et deconnexion
# vers le fournisseur. Sans FABSUITE_OIDC_*, rien ne change (voir routes/oidc.py).
init_oidc_sso(app)

# Droits réels : profils de l'Annuaire rattachés aux comptes Keycloak.
from fabsuite_core.droits import installer_droits  # noqa: E402

installer_droits(app, app_label="FabBoard", local_role_requis=True)


@app.after_request
def _marquer_role_admin_connexion_locale(response):
    """Le compte local admin de la suite pose le role attendu par FabBoard."""
    if (
        request.endpoint == 'fabsuite_admin.login'
        and session.get('admin_logged_in')
        and 'admin_role' not in session
    ):
        session['admin_role'] = ROLE_ADMIN
    return response


@app.before_request
def _completer_role_admin_partage():
    """Session partagee d'un admin local de la suite : role admin.

    Le cookie commun pose ``admin_logged_in`` sans role ; chaque application
    garde son controle. Une session SSO, elle, porte deja ``admin_role``.
    """
    if (
        session.get('admin_logged_in')
        and session.get('fabsuite_shared_admin')
        and 'admin_role' not in session
        and not session.get('oidc_sub')
    ):
        session['admin_role'] = ROLE_ADMIN
    return None


@app.before_request
def _require_admin_for_api_writes():
    """Les ecritures d'API configurent l'affichage : connexion admin requise.

    Le dashboard TV et ses widgets sont en lecture seule : ils restent
    accessibles sans compte, comme prevu par le mode cle en main.
    """
    if request.method not in ('POST', 'PUT', 'PATCH', 'DELETE'):
        return None
    if not request.path.startswith('/api/'):
        return None
    if request.path.startswith('/api/fabsuite/'):
        return None
    # Rendu des widgets : le dashboard TV l'appelle en POST mais ne fait que
    # lire des donnees. Il doit rester public pour l'affichage.
    if request.path.startswith('/api/widgets/') and request.path.endswith('/render'):
        return None
    if not session.get('admin_logged_in'):
        return jsonify(error='Authentification administrateur requise'), 401
    if not peut_acceder_endpoint(request.endpoint):
        return refuser_endpoint(request.endpoint)
    return None


@app.before_request
def _require_admin_for_settings():
    """Ferme chaque page et API de reglages hors affichage public.

    Sans session : page renvoyee vers la connexion, API refusee en JSON.
    Session sans role admin : refus 403 (JSON pour les API). Les endpoints
    d'affichage public et les flux de connexion sont exemptes.
    """
    if request.endpoint is None or is_public_endpoint(request.endpoint):
        return None
    is_api = '/api/' in request.path or request.path.endswith('/api')
    if not session.get('admin_logged_in'):
        if is_api:
            return jsonify(error='Authentification administrateur requise'), 401
        # Conserver la page demandee et ses parametres d'URL jusqu'a la
        # connexion : sans "next", la personne atterrit sur le tableau de bord.
        next_url = (
            request.full_path.rstrip('?')
            if request.method == 'GET' and request.query_string
            else request.path
        )
        return redirect(url_for('fabsuite_admin.login', next=next_url))
    if not peut_acceder_endpoint(request.endpoint):
        return refuser_endpoint(request.endpoint)
    return None


# Correspondance route d'écriture FabBoard -> action de la politique d'accès.
FABBOARD_ACCESS_ROUTES = {
    'api_slides.create_slide': 'fabboard.slide.manage',
    'api_slides.update_slide': 'fabboard.slide.manage',
    'api_slides.delete_slide': 'fabboard.slide.manage',
    'api_slides.reorder_slides': 'fabboard.slide.manage',
    'api_media.upload': 'fabboard.media.manage',
    'api_media.upload_video': 'fabboard.media.manage',
    'api_media.delete_media': 'fabboard.media.manage',
    'api_sources.create_source': 'fabboard.source.manage',
    'api_sources.update_source': 'fabboard.source.manage',
    'api_sources.delete_source': 'fabboard.source.manage',
    'api_sources.test_source': 'fabboard.source.manage',
    'api_sources.resync_source': 'fabboard.source.manage',
    'api_sources.cleanup_cache': 'fabboard.source.manage',
    'api_sources.refresh_cache': 'fabboard.source.manage',
    'api_dashboard.update_parametre': 'fabboard.settings',
    'api_dashboard.update_theme_config': 'fabboard.settings',
    # Toujours protégés
    'api_slides.delete_all_slides': 'fabboard.slides.delete_all',
    'api_slides.generate_demo_slides': 'fabboard.demo',
}

init_access_policy(
    app,
    app_name='fabboard',
    action_routes=FABBOARD_ACCESS_ROUTES,
    fallback_file=os.path.join(DATA_DIR, 'access_policy.json'),
    accent='#caade5',
)

# Démarrer le sync worker au démarrage de l'app
try:
    print('[App] Démarrage du sync worker au startup...')
    start_sync_worker(poll_interval=10)
    print('[App] Sync worker démarré!')
except Exception as e:
    print(f'[App] Erreur démarrage worker: {e}')


def _shutdown_worker_on_exit():
    """Arrêt propre du worker lors de l'extinction du process."""
    try:
        stop_sync_worker()
    except Exception:
        pass


atexit.register(_shutdown_worker_on_exit)


# ============================================================
# ERROR HANDLERS
# ============================================================

@app.errorhandler(400)
def bad_request(error):
    if request.path.startswith('/api/'):
        return jsonify({'error': 'Requête invalide : données JSON illisibles'}), 400
    return error


@app.errorhandler(415)
def unsupported_media_type(error):
    if request.path.startswith('/api/'):
        return jsonify({'error': 'Requête invalide : corps JSON attendu'}), 400
    return error


@app.errorhandler(404)
def page_not_found(e):
    if request.path.startswith('/api/'):
        return jsonify({'error': 'Ressource introuvable'}), 404
    return render_template('base.html'), 404


@app.errorhandler(403)
def forbidden(error):
    """Session sans role admin : refuse l'acces aux reglages."""
    if request.path.startswith('/api/') or '/api/' in request.path:
        return jsonify({'error': 'Action réservée aux administrateurs'}), 403
    return render_template('403.html'), 403


@app.errorhandler(500)
def internal_error(e):
    logger.error('Erreur interne: %s', e)
    if request.path.startswith('/api/'):
        return jsonify({'error': 'Erreur interne du serveur'}), 500
    return render_template('erreur.html'), 500


@app.errorhandler(413)
def too_large(e):
    return jsonify({'success': False, 'error': 'Fichier trop volumineux (max 16 Mo)'}), 413


# ============================================================
# INIT DB + BOOTSTRAP
# ============================================================

_db_initialized = False


@app.before_request
def ensure_db():
    global _db_initialized
    if not _db_initialized:
        init_db()
        migrate_db()
        db = get_db()
        try:
            assert_min_schema_version(db, FABBOARD_SCHEMA_VERSION, app_name='fabboard')
            logger.info('Schéma SQLite FabBoard OK (v%s)', get_schema_version(db))
        finally:
            db.close()
        _auto_bootstrap_sources()
        _db_initialized = True


def _normalize_base_url(url):
    if not url:
        return ''
    return str(url).strip().rstrip('/')


def _is_running_in_docker():
    return os.path.exists('/.dockerenv')


def _is_localhost_url(url):
    try:
        host = (urlparse(str(url)).hostname or '').lower()
    except Exception:
        return False
    return host in ('localhost', '127.0.0.1', '::1')


def _default_fabtrack_url():
    from_env = _normalize_base_url(os.environ.get('FABTRACK_URL', ''))
    if from_env:
        return from_env
    if _is_running_in_docker():
        return 'http://host.docker.internal:5555'
    return 'http://localhost:5555'


def _auto_bootstrap_sources():
    """Auto-détecte et crée automatiquement les sources connues au premier lancement."""
    db = get_db()
    try:
        fabtrack_url = _default_fabtrack_url()
        existing_fabtrack_rows = db.execute(
            "SELECT id, url FROM sources WHERE type = 'fabtrack' ORDER BY id"
        ).fetchall()

        if not existing_fabtrack_rows:
            actif = 0

            try:
                resp = http_requests.get(f"{fabtrack_url}/api/stats/summary", timeout=3)
                if resp.status_code == 200:
                    actif = 1
                    print(f'[Bootstrap] FabTrack détecté à {fabtrack_url} ✓')
                else:
                    print(f'[Bootstrap] FabTrack trouvé mais erreur HTTP {resp.status_code}')
            except http_requests.RequestException:
                print(f'[Bootstrap] FabTrack non disponible à {fabtrack_url} — source créée inactive')

            db.execute(
                '''INSERT INTO sources (nom, type, url, credentials_json, sync_interval_sec, actif)
                   VALUES (?, ?, ?, '{}', 30, ?)''',
                ('FabTrack', 'fabtrack', fabtrack_url, actif)
            )
            db.commit()
        elif fabtrack_url:
            env_fabtrack_url = _normalize_base_url(os.environ.get('FABTRACK_URL', ''))
            enforce_env_url = bool(env_fabtrack_url)
            updated = 0
            for row in existing_fabtrack_rows:
                current_url = _normalize_base_url(row['url'])
                if current_url == fabtrack_url:
                    continue

                # Migration auto des anciennes URLs localhost, et synchronisation
                # vers l'URL d'env quand elle est explicitement fournie.
                should_update = (
                    not current_url
                    or _is_localhost_url(current_url)
                    or enforce_env_url
                )
                if should_update:
                    db.execute(
                        'UPDATE sources SET url = ?, derniere_erreur = ? WHERE id = ?',
                        (fabtrack_url, '', row['id'])
                    )
                    updated += 1

            if updated:
                db.commit()
                print(f"[Bootstrap] {updated} source(s) FabTrack migrée(s) vers {fabtrack_url}")

    except Exception as e:
        print(f'[Bootstrap] Erreur auto-détection: {e}')
    finally:
        db.close()


# ============================================================
# MAIN
# ============================================================

if __name__ == '__main__':
    from fabsuite_core.config import debug_enabled
    print(f'[FabBoard] Démarrage sur http://localhost:{PORT}')
    from fabsuite_core import SUITE_SPEC_VERSION
    print(f'[FabBoard] FabLab Suite manifest v{SUITE_SPEC_VERSION}')
    debug_mode = debug_enabled()
    app.run(host='0.0.0.0', port=PORT, debug=debug_mode)
