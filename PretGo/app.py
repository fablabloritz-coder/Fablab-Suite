"""
==============================================
  PRETGO v1.10.2 — Gestion de Prêt de Matériel
  Application Flask avec base SQLite locale
==============================================
Pour lancer : python app.py
Puis ouvrir http://localhost:5000
"""

from flask import Flask, request, session, g, abort, render_template, jsonify
from werkzeug.exceptions import BadRequest, UnsupportedMediaType
from database import (
    init_db, get_db, get_setting, purge_legacy_admin_settings,
    DATA_DIR, PRETGO_SCHEMA_VERSION,
)
from utils import (get_app_db, register_filters, register_context_processors,
                   register_alertes_cache_invalidation, check_and_run_backup)
from fabsuite_core.access_policy import init_access_policy
from fabsuite_core.auth import init_admin_auth
from fabsuite_core.security import load_secret_key
from fabsuite_core.schema import assert_min_schema_version, get_schema_version
from fabsuite_core.poste import declarer_personnes, init_poste
from fabsuite_core.observabilite import init_glitchtip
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
init_glitchtip(app, 'pretgo')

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

# ── Administration : Keycloak par defaut, compte local de secours regle par
# le lanceur ou suite_admin.py, cookie propre a PretGo ──
# Une installation existante garde son mot de passe (hash werkzeug repris).
# Les anciennes bases SHA-256, non verifiables par le module commun, ne creent
# plus de compte par defaut : le secours local se regle avec suite_admin.py.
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

# ── Postes de comptoir : ouverture sans mot de passe, personne déclarée ──
# Le registre partagé vit dans <parent du data>/comptoir (ou
# FABSUITE_COMPTOIR_DIR). Aucun compte administrateur n'est créé ni prolongé :
# le poste n'ouvre que les écritures réversibles (voir require_poste_ou_admin).
from poste_personne import init_poste_personne, personnes_socle  # noqa: E402

init_poste(app, app_name='pretgo', data_dir=DATA_DIR)
declarer_personnes(app, {'mode': 'liste', 'liste': personnes_socle})
init_poste_personne(app)

# SSO FabDesk optionnel : routes /oidc/*, bouton de connexion et deconnexion
# vers le fournisseur. Sans FABSUITE_OIDC_*, rien ne change (voir routes/oidc.py).
init_oidc_sso(app)

# Droits réels : profils de l'Annuaire rattachés aux comptes Keycloak.
from fabsuite_core.droits import installer_droits  # noqa: E402

installer_droits(app, app_label="PretGo")


@app.context_processor
def _droits_contexte_admin_pretgo():
    """Un compte Keycloak sans droit d'administration PretGo n'est pas admin."""
    from flask import session as _session
    from fabsuite_core.droits import a_un_droit, est_admin_suite
    actif = bool(_session.get("admin_logged_in"))
    admin = actif and (est_admin_suite() or a_un_droit(PRETGO_ADMIN_ACTIONS))
    return {"is_admin": admin}

# Le marqueur evite de reimporter l'ancien hash apres une reinitialisation
# volontaire (suppression de data/admin_auth.json).
try:
    with open(_AUTH_MIGRATION_MARKER, 'a', encoding='utf-8'):
        pass
except OSError:
    pass

# Les réglages de l'ancienne authentification ne servent plus.
purge_legacy_admin_settings()

# Correspondance route d'écriture PretGo -> action de la politique d'accès.
PRETGO_ACCESS_ROUTES = {
    # Prêts et réservations : gestes du comptoir (libres par défaut)
    'prets.nouveau_pret': 'pretgo.loan.create',
    'prets.confirmer_retour': 'pretgo.loan.return',
    'prets.retourner_objet_pret': 'pretgo.loan.return',
    'prets.retour_masse': 'pretgo.loan.return',
    'prets.modifier_pret': 'pretgo.loan.edit',
    'prets.prolonger_pret': 'pretgo.loan.extend',
    'reservations.reservations': 'pretgo.reservation.edit',
    'reservations.modifier_reservation': 'pretgo.reservation.edit',
    'reservations.annuler_reservation': 'pretgo.reservation.edit',
    'inventaire.imprimer_zebra': 'pretgo.zebra.print',
    'tournee.rafraichir': 'pretgo.tournee.refresh',
    # Proposés : suppressions, référentiels, réglages
    'prets.supprimer_pret': 'pretgo.loan.delete',
    'reservations.supprimer_reservation': 'pretgo.reservation.delete',
    'personnes.relancer_rapprochement': 'pretgo.people.manage',
    'personnes.importer_personnes': 'pretgo.people.manage',
    'personnes.preparer_import_pronote': 'pretgo.people.manage',
    'personnes.appliquer_import': 'pretgo.people.manage',
    'personnes.categories_personnes_admin': 'pretgo.people.categories',
    'personnes.modifier_categorie_personne': 'pretgo.people.categories',
    'personnes.supprimer_categorie_personne': 'pretgo.people.categories',
    'inventaire.categories': 'pretgo.inventory.manage',
    'inventaire.modifier_prefixe_categorie': 'pretgo.inventory.manage',
    'inventaire.supprimer_categorie': 'pretgo.inventory.manage',
    'inventaire.ajouter_materiel': 'pretgo.inventory.manage',
    'inventaire.modifier_materiel': 'pretgo.inventory.manage',
    'inventaire.supprimer_materiel': 'pretgo.inventory.manage',
    'inventaire.importer_inventaire': 'pretgo.inventory.manage',
    'inventaire.gestion_lieux': 'pretgo.inventory.manage',
    'inventaire.gestion_images': 'pretgo.inventory.manage',
    'inventaire.images_bulk_assign': 'pretgo.inventory.manage',
    'api.api_upload_image': 'pretgo.inventory.manage',
    'api.api_supprimer_image': 'pretgo.inventory.manage',
    'annuaire.appliquer': 'pretgo.annuaire.sync',
    'correspondance_annuaire.api_upload_snapshot': 'pretgo.people.manage',
    'correspondance_annuaire.api_mettre_a_jour': 'pretgo.people.manage',
    'correspondance_annuaire.api_filtre': 'pretgo.people.manage',
    'correspondance_annuaire.api_confirmer_liens_surs': 'pretgo.people.manage',
    'correspondance_annuaire.api_decision': 'pretgo.people.manage',
    'correspondance_annuaire.api_reinitialiser': 'pretgo.people.manage',
    'liste_rouge.ajouter_liste_rouge': 'pretgo.redlist.manage',
    'liste_rouge.retirer_liste_rouge': 'pretgo.redlist.manage',
    'admin.ajouter_champ_personnalise': 'pretgo.loan.custom_fields',
    'admin.supprimer_champ_personnalise': 'pretgo.loan.custom_fields',
    'admin.modifier_champ_personnalise': 'pretgo.loan.custom_fields',
    'admin.reordonner_champs': 'pretgo.loan.custom_fields',
    'admin.admin_reglages': 'pretgo.settings',
    'admin.admin_pronote_test': 'pretgo.settings',
    'admin.admin_rappel_mail': 'pretgo.settings',
    'admin.admin_test_zebra_url': 'pretgo.settings',
    'admin.api_email_actions': 'pretgo.settings',
    # Configuration de l'établissement de la tournée : point non nommé par
    # le document, classé dans les réglages par prudence (protéger plutôt que
    # libérer).
    'tournee.etablissement': 'pretgo.settings',
    'admin.rentree_retour_groupe': 'pretgo.rentree',
    # Toujours protégés : sauvegarde, base, démonstration
    'admin.admin_restaurer': 'pretgo.backup.restore',
    'admin.admin_reset_db': 'pretgo.reset',
    'admin.admin_reset_db_partiel': 'pretgo.reset',
    'admin.admin_generer_demo': 'pretgo.demo',
}

# Routes GET d'export CSV branchées sur la confirmation admin.
PRETGO_ACCESS_EXPORT_ROUTES = {
    'export.export_prets': 'suite.screen_export',
    'export.export_prets_en_cours': 'suite.screen_export',
    'export.export_alertes': 'suite.screen_export',
    'export.export_personnes': 'suite.screen_export',
    'export.export_inventaire': 'suite.screen_export',
    'export.export_reservations': 'suite.screen_export',
    'admin.export_statistiques': 'suite.screen_export',
    'admin.api_rappels_export': 'suite.screen_export',
    'tournee.etablissement_export': 'suite.screen_export',
}

# Actions qui ouvrent l'espace d'administration PretGo (menu Admin).
PRETGO_ADMIN_ACTIONS = (
    'pretgo.settings', 'pretgo.people.manage', 'pretgo.people.categories',
    'pretgo.inventory.manage', 'pretgo.redlist.manage',
    'pretgo.loan.custom_fields', 'pretgo.rentree', 'pretgo.backup.restore',
    'pretgo.reset', 'pretgo.demo', 'pretgo.loan.delete',
    'pretgo.reservation.delete', 'pretgo.annuaire.sync',
)

# Droits du profil Annuaire : pages, lectures et API comprises.
PRETGO_DROITS_ROUTES = {
    'core.index': 'pretgo.consulter',
    'core.recherche': 'pretgo.consulter',
    'core.historique': 'pretgo.consulter',
    'core.alertes': 'pretgo.consulter',
    'core.prets_longue_duree': 'pretgo.consulter',
    'core.fiche_pret_vierge': 'pretgo.consulter',
    'prets.nouveau_pret': 'pretgo.loan.create',
    'prets.retour': 'pretgo.loan.return',
    'prets.detail_pret': 'pretgo.consulter',
    'prets.fiche_pret': 'pretgo.consulter',
    'prets.modifier_pret': 'pretgo.loan.edit',
    'reservations.reservations': 'pretgo.consulter',
    'reservations.modifier_reservation': 'pretgo.reservation.edit',
    'reservations.convertir_reservation': 'pretgo.reservation.edit',
    'reservations.supprimer_reservation': 'pretgo.reservation.delete',
    'reservations.annuler_reservation': 'pretgo.reservation.edit',
    'inventaire.inventaire': 'pretgo.inventory.manage',
    'inventaire.ajouter_materiel': 'pretgo.inventory.manage',
    'inventaire.modifier_materiel': 'pretgo.inventory.manage',
    'inventaire.importer_inventaire': 'pretgo.inventory.manage',
    'inventaire.categories': 'pretgo.inventory.manage',
    'inventaire.gestion_lieux': 'pretgo.inventory.manage',
    'inventaire.gestion_images': 'pretgo.inventory.manage',
    'inventaire.images_bulk_assign': 'pretgo.inventory.manage',
    'inventaire.historique_materiel': 'pretgo.inventory.manage',
    'inventaire.telecharger_gabarit_inventaire': 'pretgo.inventory.manage',
    'inventaire.etiquettes': 'pretgo.zebra.print',
    'inventaire.imprimer_etiquettes': 'pretgo.zebra.print',
    'inventaire.imprimer_zebra': 'pretgo.zebra.print',
    'api.api_personnes': 'pretgo.consulter',
    'api.api_annuaire_emprunteurs': 'pretgo.consulter',
    'api.api_prets_actifs_personne': 'pretgo.consulter',
    'api.api_inventaire': 'pretgo.consulter',
    'api.api_inventaire_random_scan': 'pretgo.consulter',
    'api.api_scan': 'pretgo.consulter',
    'api.api_last_error': 'pretgo.consulter',
    'api.api_liste_images': 'pretgo.inventory.manage',
    'api.api_parcourir_dossiers': 'pretgo.inventory.manage',
    'api.api_annuaire_liste_rouge': 'pretgo.redlist.manage',
    'tournee.index': 'pretgo.consulter',
    'tournee.imprimer': 'pretgo.consulter',
    'tournee.etablissement': 'pretgo.settings',
    'tournee.etablissement_page': 'pretgo.settings',
    'tournee.etablissement_export': 'pretgo.settings',
    'export.export_page': 'suite.screen_export',
    'admin.admin_dashboard': PRETGO_ADMIN_ACTIONS,
    'admin.statistiques': PRETGO_ADMIN_ACTIONS,
    'admin.admin_rentree': 'pretgo.rentree',
    'admin.admin_reglages': 'pretgo.settings',
    'admin.admin_pronote_test': 'pretgo.settings',
    'admin.admin_rappel_mail': 'pretgo.settings',
    'admin.admin_test_zebra_url': 'pretgo.settings',
    'admin.api_email_preview': 'pretgo.settings',
    'admin.api_email_actions': 'pretgo.settings',
    'admin.historique_rappels': 'pretgo.settings',
    'admin.api_rappels_export': 'suite.screen_export',
    'admin.admin_sauvegarder': 'pretgo.backup.restore',
    'admin.admin_restaurer': 'pretgo.backup.restore',
    'admin.admin_reset_db': 'pretgo.reset',
    'admin.admin_reset_db_partiel': 'pretgo.reset',
    'admin.admin_generer_demo': 'pretgo.demo',
    'admin.champs_personnalises': 'pretgo.loan.custom_fields',
    'admin.ajouter_champ_personnalise': 'pretgo.loan.custom_fields',
    'admin.supprimer_champ_personnalise': 'pretgo.loan.custom_fields',
    'admin.modifier_champ_personnalise': 'pretgo.loan.custom_fields',
    'admin.reordonner_champs': 'pretgo.loan.custom_fields',
    'liste_rouge.admin_liste_rouge': 'pretgo.redlist.manage',
    'personnes.personnes': 'pretgo.people.manage',
    'personnes.importer_personnes': 'pretgo.people.manage',
    'personnes.preparer_import_pronote': 'pretgo.people.manage',
    'personnes.telecharger_gabarit': 'pretgo.people.manage',
    'personnes.historique_personne': 'pretgo.people.manage',
    'personnes.categories_personnes_admin': 'pretgo.people.categories',
    'annuaire.synchronisation': 'pretgo.people.manage',
    'correspondance_annuaire.page_correspondance': 'pretgo.people.manage',
    'correspondance_annuaire.api_etat': 'pretgo.people.manage',
    'correspondance_annuaire.api_annuaire': 'pretgo.people.manage',
    'correspondance_annuaire.api_filtre': 'pretgo.people.manage',
}

init_access_policy(
    app,
    app_name='pretgo',
    action_routes=PRETGO_ACCESS_ROUTES,
    export_routes=PRETGO_ACCESS_EXPORT_ROUTES,
    droit_routes=PRETGO_DROITS_ROUTES,
    fallback_file=os.path.join(DATA_DIR, 'access_policy.json'),
    accent='#75c4ed',
)

# ── Démarrer le scheduler des rappels email automatiques ──
email_scheduler.start(app)


# ============================================================
#  PAGES D'ERREUR PERSONNALISÉES
# ============================================================

@app.errorhandler(404)
def page_not_found(e):
    return render_template('404.html'), 404


# Page de secours : elle ne lit ni la base ni les réglages. Si la base est
# injoignable, le modèle 500.html (qui étend base.html) ne peut pas s'afficher
# et Flask renverrait sa page anglaise « Internal Server Error ».
PAGE_500_MINIMALE = """<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Erreur serveur — PretGo</title>
<style>
body { font-family: system-ui, sans-serif; background: #f8f9fa; color: #212529;
       display: flex; min-height: 100vh; align-items: center;
       justify-content: center; margin: 0; padding: 1rem; }
main { background: #fff; border-radius: .5rem; padding: 2rem;
       max-width: 32rem; box-shadow: 0 0 1rem rgba(0,0,0,.08); }
h1 { margin-top: 0; font-size: 1.5rem; }
a { display: inline-block; margin-top: 1rem; padding: .5rem 1rem;
    background: #0d6efd; color: #fff; border-radius: .375rem;
    text-decoration: none; }
</style>
</head>
<body>
<main>
<h1>Erreur interne</h1>
<p>Une erreur interne s'est produite. Veuillez réessayer dans un instant.</p>
<p>Si le problème continue, contactez l'administrateur du FabLab.</p>
<a href="/">Retour à l'accueil</a>
</main>
</body>
</html>"""


@app.errorhandler(BadRequest)
@app.errorhandler(UnsupportedMediaType)
def requete_invalide(e):
    """JSON malforme ou requete invalide : erreur francaise, jamais de trace."""
    code = getattr(e, 'code', 400) or 400
    if request.path.startswith(('/api/', '/admin/')) or request.is_json:
        return jsonify({
            'error': 'Requête invalide : données JSON mal formées ou incomplètes.'
        }), code
    return (
        '<!doctype html><html lang="fr"><head><meta charset="utf-8">'
        '<title>Requête invalide — PretGo</title></head><body>'
        '<main><h1>Requête invalide</h1>'
        '<p>La requête envoyée est incomplète ou mal formée.</p>'
        '<a href="/">Retour à l\'accueil</a></main></body></html>',
        code,
        {'Content-Type': 'text/html; charset=utf-8'},
    )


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
    try:
        return render_template('500.html'), 500
    except Exception:
        # La base est probablement illisible : afficher la page de secours
        # plutôt que la page anglaise par défaut de Flask.
        app.logger.exception("Page 500 indisponible, page de secours")
        return PAGE_500_MINIMALE, 500, {
            "Content-Type": "text/html; charset=utf-8"}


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
