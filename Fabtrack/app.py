"""
FabTrack v2.7.0 — Application Flask principale
Suivi de consommation pour Fablab (Loritz)
"""

from flask import Flask, render_template, request, jsonify, session
from models import get_db, init_db, DATA_DIR, FABTRACK_SCHEMA_VERSION
from fabsuite_core.auth import init_admin_auth
from fabsuite_core.poste import init_poste, declarer_personnes, poste_courant
from fabsuite_core.security import load_secret_key
from fabsuite_core.schema import assert_min_schema_version, get_schema_version
from routes import APP_VERSION, register_blueprints
from routes.oidc import init_oidc_sso
from routes.api_admin import check_auto_backup
import os, gzip, logging
import mimetypes

# ── App Flask ──
app = Flask(__name__)
mimetypes.add_type('application/manifest+json', '.webmanifest')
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

# ── Administration : compte unique admin / 1234, cookie propre a Fabtrack ──
init_admin_auth(
    app,
    data_dir=DATA_DIR,
    app_name='fabtrack',
    brand='Fabtrack',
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


# ── Postes de comptoir : registre partagé et personne déclarée ──
# Le poste ouvre les écritures réversibles (saisies, stock, missions). Il ne
# crée jamais de session administrateur et ces écritures ne durent pas : la
# révocation coupe l'accès à la requête suivante (voir fabsuite_core/poste.py).
def _personnes_comptoir():
    """Préparateurs actifs proposés sur un poste de comptoir."""
    try:
        db = get_db()
        try:
            lignes = db.execute(
                'SELECT id, nom FROM preparateurs WHERE actif = 1 ORDER BY nom'
            ).fetchall()
        finally:
            db.close()
        return [
            {'cle': f"preparateur:{ligne['id']}", 'nom': ligne['nom']}
            for ligne in lignes
        ]
    except Exception:
        # Un référentiel illisible ne casse pas la page : liste vide.
        logging.exception('Liste des préparateurs indisponible pour le comptoir')
        return []


init_poste(app, app_name='fabtrack', data_dir=DATA_DIR)
declarer_personnes(app, {'mode': 'liste', 'liste': _personnes_comptoir})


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

@app.errorhandler(404)
def page_not_found(e):
    if request.path.startswith('/api/'):
        return jsonify({'error': 'Ressource introuvable'}), 404
    return render_template('base.html', page='erreur'), 404

@app.errorhandler(500)
def internal_error(e):
    if request.path.startswith('/api/'):
        return jsonify({'error': 'Erreur interne du serveur'}), 500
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
