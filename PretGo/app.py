"""
==============================================
  PRETGO v1.10.2 — Gestion de Prêt de Matériel
  Application Flask avec base SQLite locale
==============================================
Pour lancer : python app.py
Puis ouvrir http://localhost:5000
"""

from flask import Flask, request, session, g, abort, render_template
from database import (
    init_db, get_db, get_setting, purge_legacy_admin_settings,
    DATA_DIR, PRETGO_SCHEMA_VERSION,
)
from utils import (get_app_db, register_filters, register_context_processors,
                   register_alertes_cache_invalidation, check_and_run_backup)
from fabsuite_core.auth import init_admin_auth
from fabsuite_core.security import load_secret_key
from fabsuite_core.schema import assert_min_schema_version, get_schema_version
from routes import APP_VERSION, register_blueprints
from routes.oidc import init_oidc_sso
from scheduler import email_scheduler
from password_reset import smtp_configured
import os
import gzip
import mimetypes

# ============================================================
#  CRÉATION DE L'APPLICATION
# ============================================================

app = Flask(__name__)
mimetypes.add_type('application/manifest+json', '.webmanifest')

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

# ── Clé secrète : env > fichier persisté > génération automatique ──
app.secret_key = load_secret_key(DATA_DIR, env_var='FLASK_SECRET_KEY')

# Initialiser la base de données au démarrage
with app.app_context():
    try:
        init_db()
        _db = get_db()
        try:
            assert_min_schema_version(_db, PRETGO_SCHEMA_VERSION, app_name='pretgo')
            print(f"[PretGo] Schéma SQLite OK (v{get_schema_version(_db)})")
        finally:
            _db.close()
    except Exception as e:
        import traceback as _tb
        print("\n[ERREUR INIT_DB]", e)
        _tb.print_exc()
        raise


# ============================================================
#  SÉCURITÉ : CSRF, HEADERS, TEARDOWN DB
# ============================================================

CSRF_EXEMPT_ENDPOINTS = {
    'api.api_personnes', 'api.api_inventaire', 'api.api_scan',
    'api.api_liste_images', 'api.api_statistiques', 'api.api_parcourir_dossiers',
    'fabsuite.fabsuite_manifest', 'fabsuite.fabsuite_health',
    'fabsuite.fabsuite_widget', 'fabsuite.fabsuite_notifications',
}


@app.before_request
def _auto_backup_check():
    """Déclenche le check de backup automatique (throttlé à 5 min)."""
    if app.config.get('TESTING') or request.path.startswith('/static'):
        return
    check_and_run_backup(app)


@app.after_request
def _set_security_headers(response):
    """Ajoute les headers de sécurité à chaque réponse."""
    # CORS pour /api/fabsuite/* géré par fabsuite_core
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'SAMEORIGIN'
    response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
    # CSP : autoriser inline styles (thème dynamique) et les CDN utilisés
    response.headers['Content-Security-Policy'] = (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://unpkg.com https://cdnjs.cloudflare.com; "
        "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
        "font-src 'self' https://cdn.jsdelivr.net; "
        "img-src 'self' data: blob:; "
        "connect-src 'self'; "
        "frame-ancestors 'self'"
    )
    return response


@app.teardown_appcontext
def _close_db(exception):
    """Ferme automatiquement la connexion DB si stockée dans g."""
    db = g.pop('_db', None)
    if db is not None:
        db.close()


# ============================================================
#  ENREGISTREMENT DES FILTRES, CONTEXT PROCESSORS & BLUEPRINTS
# ============================================================

register_filters(app)
register_context_processors(app)
register_alertes_cache_invalidation(app)
register_blueprints(app)

# ── Administration : compte commun admin / 1234, cookie propre a PretGo ──
# Une installation existante garde son mot de passe (hash werkzeug repris).
# Les anciennes bases SHA-256, non verifiables par le module commun, repartent
# sur le mot de passe par defaut avec changement impose.
_AUTH_MIGRATION_MARKER = os.path.join(DATA_DIR, '.admin_auth_legacy_imported')
_legacy_hash = None
_legacy_must_change = None
if not os.path.exists(_AUTH_MIGRATION_MARKER):
    _legacy_hash = get_setting('admin_password')
    _legacy_must_change = get_setting('password_changed', '0') != '1'


def _forgot_password_url():
    """N'affiche le lien que si l'email de récupération est configuré."""
    try:
        conn = get_db()
        try:
            return '/mot-de-passe-oublie' if smtp_configured(conn) else None
        finally:
            conn.close()
    except Exception:
        return None

init_admin_auth(
    app,
    data_dir=DATA_DIR,
    app_name='pretgo',
    brand='PretGo',
    login_redirect='/',
    legacy_hash=_legacy_hash,
    legacy_must_change=_legacy_must_change,
    csrf_exempt_endpoints=CSRF_EXEMPT_ENDPOINTS,
    forgot_password_url=_forgot_password_url,
    logo_url='/static/img/combo_pretgo.png',
    # Réglages rarement touchés : mot de passe redemandé à l'entrée, puis
    # verrouillé après 30 minutes. Les prêts et les réservations restent des
    # pages normales.
    admin_zone_paths=(
        '/admin/reglages',
        '/admin/champs-personnalises',
        '/admin/sauvegarder',
        '/admin/restaurer',
        '/admin/reset-db',
        '/admin/reset-db-partiel',
        '/admin/generer-demo',
    ),
)

# SSO FabDesk optionnel : routes /oidc/*, bouton de connexion et deconnexion
# vers le fournisseur. Sans FABSUITE_OIDC_*, rien ne change (voir routes/oidc.py).
init_oidc_sso(app)

# Le marqueur evite de reimporter l'ancien hash apres une reinitialisation
# volontaire (suppression de data/admin_auth.json).
try:
    with open(_AUTH_MIGRATION_MARKER, 'a', encoding='utf-8'):
        pass
except OSError:
    pass

# Les réglages de l'ancienne authentification ne servent plus.
purge_legacy_admin_settings()

# ── Démarrer le scheduler des rappels email automatiques ──
email_scheduler.start(app)


# ============================================================
#  PAGES D'ERREUR PERSONNALISÉES
# ============================================================

@app.errorhandler(404)
def page_not_found(e):
    return render_template('404.html'), 404


@app.errorhandler(500)
def internal_error(e):
    import traceback
    traceback.print_exc()
    # Écrire le traceback dans un fichier pour diagnostic distant
    try:
        import os
        err_path = os.path.join(DATA_DIR, 'last_error.log')
        with open(err_path, 'w', encoding='utf-8') as f:
            f.write(f'[{__import__("datetime").datetime.now()}] {e}\n')
            f.write(traceback.format_exc())
    except Exception:
        pass
    return render_template('500.html'), 500


# ============================================================
#  LANCEMENT DE L'APPLICATION
# ============================================================

if __name__ == '__main__':
    import signal
    import subprocess
    import sys
    from fabsuite_core.config import debug_enabled

    PORT = 5000

    def kill_existing_instance(port):
        """Tue automatiquement toute instance Python qui occupe déjà le port."""
        try:
            result = subprocess.run(
                ['netstat', '-ano', '-p', 'TCP'],
                capture_output=True, text=True,
                encoding='utf-8', errors='replace', timeout=5
            )
            current_pid = os.getpid()
            for line in result.stdout.splitlines():
                if f':{port}' in line and 'LISTENING' in line:
                    parts = line.split()
                    pid = int(parts[-1])
                    if pid != current_pid and pid != 0:
                        try:
                            os.kill(pid, signal.SIGTERM)
                            print(f"   [Info] Ancienne instance (PID {pid}) arrêtée.")
                            import time
                            time.sleep(0.5)
                        except (ProcessLookupError, PermissionError):
                            pass
        except Exception:
            pass

    kill_existing_instance(PORT)

    print()
    print("=" * 55)
    print(f"   PRETGO v{APP_VERSION} — Gestion de Prêt de Matériel")
    print("   ----------------------------")
    print("   Ouvrez votre navigateur à l'adresse :")
    print(f"   http://localhost:{PORT}")
    print("=" * 55)
    print()
    # Utiliser waitress (serveur de production) si disponible, sinon Flask dev server
    try:
        from waitress import serve
        serve(app, host='0.0.0.0', port=PORT, threads=4)
    except ImportError:
        app.run(host='0.0.0.0', port=PORT, debug=debug_enabled())
