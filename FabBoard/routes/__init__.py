"""
FabBoard — Enregistrement des blueprints
"""

from models import get_db
from fabsuite_core.manifest import create_fabsuite_blueprint
from fabsuite_core.profile import create_profile_blueprint
from fabsuite_core.sso_mode import init_sso_mode
from fabsuite_core.widgets import counter

# Source unique de la version : manifeste FabSuite et pages (À propos).
APP_VERSION = "3.43.0"


def _health_check():
    """Vérifie que la DB est accessible."""
    db = get_db()
    try:
        db.execute("SELECT 1")
        return True
    except Exception:
        return False
    finally:
        db.close()


def _widget_active_slides():
    """Widget counter : nombre de slides actifs."""
    db = get_db()
    try:
        row = db.execute("SELECT COUNT(*) as total FROM slides WHERE actif = 1").fetchone()
        return counter(
            value=row['total'] if row else 0,
            label="Slides actifs",
            unit="slides"
        )
    finally:
        db.close()


def _get_notifications():
    """Notifications publiques génériques : le détail reste côté admin."""
    from fabsuite_core.widgets import notification

    notifications = []
    db = get_db()
    try:
        error_sources = db.execute(
            "SELECT id FROM sources WHERE derniere_erreur != '' AND actif = 1"
        ).fetchall()
        for src in error_sources:
            notifications.append(notification(
                id=f"source-error-{src['id']}",
                type="warning",
                title="Source en erreur",
                message="Une source de données est en erreur. Consultez les paramètres.",
                link="/parametres"
            ))
    except Exception as e:
        print(f'[FabSuite] Erreur notifications: {e}')
    finally:
        db.close()

    return notifications


def register_blueprints(app):
    """Enregistre tous les blueprints sur l'application Flask."""
    from routes.pages import bp as pages_bp
    from routes.api_slides import bp as slides_bp
    from routes.api_sources import bp as sources_bp
    from routes.api_media import bp as media_bp
    from routes.api_dashboard import bp as dashboard_bp
    from routes.api_pretgo import bp as pretgo_bp, warn_if_token_missing
    from fabsuite_core.access_policy import create_access_blueprint

    app.register_blueprint(pages_bp)
    app.register_blueprint(slides_bp)
    app.register_blueprint(sources_bp)
    app.register_blueprint(media_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(pretgo_bp)

    # FabSuite — via fabsuite_core (manifest + health + widgets + CORS + notifications)
    fabsuite_bp = create_fabsuite_blueprint(
        app_id="fabboard",
        name="FabBoard",
        version=APP_VERSION,
        description="Dashboard TV temps réel pour le FabLab",
        icon="bi-tv",
        color="#6f42c1",
        capabilities=["display"],
        widgets=[
            {
                "id": "active-slides",
                "label": "Slides actifs",
                "description": "Nombre de slides configurés sur le dashboard TV",
                "type": "counter",
                "refresh_interval": 300,
                "fn": _widget_active_slides,
            },
        ],
        notifications_fn=_get_notifications,
        notification_types=["warning", "error"],
        health_fn=_health_check,
    )
    app.register_blueprint(fabsuite_bp)

    # Sélecteur de profil commun (pièce 3 du plan SSO) : gabarit, CSS, JS et
    # changement de profil. Inerte tant que le gabarit n'est pas inclus.
    app.register_blueprint(create_profile_blueprint())

    # Politique d'accès commune : page de réglages /acces-admin, API et
    # confirmation ponctuelle du mot de passe admin.
    app.register_blueprint(create_access_blueprint())

    # Mode SSO / local / secours : en mode SSO, la page de connexion locale est
    # redirigée vers /oidc/login. Enregistré avant `init_admin_auth()` pour
    # passer avant le contrôle CSRF sur un POST /admin/login.
    init_sso_mode(app)

    # Démarrage sans jeton autorisé : les widgets PretGo seront indisponibles,
    # mais FabBoard continue de servir et le journal explique la configuration.
    warn_if_token_missing(app)

    # Version exposée aux templates (carte « À propos » des paramètres).
    app.jinja_env.globals["app_version"] = APP_VERSION
