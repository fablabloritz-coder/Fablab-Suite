"""
FabHome v1.16.1 — Enregistrement des blueprints.
"""

from flask import session

import models

# Source unique de la version : manifeste FabSuite et templates.
APP_VERSION = "1.56.2"


def get_current_profile_id():
    """Récupère l'ID du profil actif depuis la session."""
    return session.get('profile_id', 1)


def _check_health():
    """Health check : vérifie l'accès à la base de données."""
    conn = models.get_db()
    conn.execute("SELECT 1")
    conn.close()
    return True


def register_blueprints(app):
    """Importe et enregistre tous les blueprints auprès de l'application Flask."""
    from routes.launcher import bp as launcher_bp
    from routes.pages import bp as pages_bp
    from routes.api_profiles import bp as api_profiles_bp
    from routes.api_dashboard import bp as api_dashboard_bp
    from routes.api_services import bp as api_services_bp
    from routes.api_config import bp as api_config_bp
    from routes.api_utils import bp as api_utils_bp
    from routes.api_suite import bp as api_suite_bp
    from routes.tls_access import bp as tls_access_bp
    from routes.annuaire import bp as annuaire_bp
    from fabsuite_core.manifest import create_fabsuite_blueprint
    from fabsuite_core.profile import create_profile_blueprint
    from fabsuite_core.access_policy import create_access_blueprint
    from fabsuite_core.sso_mode import init_sso_mode

    # Le lanceur occupe l'accueil ; le tableau de bord configurable vit sur
    # /tableau-de-bord et garde ses pages, groupes et widgets.
    app.register_blueprint(launcher_bp)
    app.register_blueprint(pages_bp)
    app.register_blueprint(api_profiles_bp)
    app.register_blueprint(api_dashboard_bp)
    app.register_blueprint(api_services_bp)
    app.register_blueprint(api_config_bp)
    app.register_blueprint(api_utils_bp)
    app.register_blueprint(api_suite_bp)
    app.register_blueprint(tls_access_bp)
    app.register_blueprint(annuaire_bp)

    # Blueprint FabLab Suite (manifest + health de FabHome lui-même)
    fabsuite_bp = create_fabsuite_blueprint(
        app_id="fabhome",
        name="FabHome",
        version=APP_VERSION,
        description="Hub central de la FabLab Suite",
        capabilities=["x-hub", "x-discovery", "x-notifications-aggregator"],
        icon="bi-house-heart",
        color="#fd7e14",
        widgets=[],
        health_fn=_check_health,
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

    # Version exposée aux templates.
    app.jinja_env.globals["app_version"] = APP_VERSION

    # Un compte Keycloak sans fiche Annuaire est « à rattacher » : les
    # gabarits affichent un état clair et un accès au rattachement explicite.
    # Le compte admin partagé de la Suite reste hors Annuaire et ne voit
    # jamais cet état.
    @app.context_processor
    def _injecter_sso_annuaire():
        # Un seul contrôle pour tout le bandeau : le compte admin partagé est
        # reconnu depuis la configuration à chaque rendu, y compris pour une
        # session ouverte avant l'ajout du contrôle.
        admin_partage = False
        if session.get("oidc_sub"):
            try:
                import keycloak_comptes

                admin_partage = keycloak_comptes.est_admin_partage_session(
                    session
                )
            except Exception:
                admin_partage = False
        sans_fiche = bool(
            session.get("oidc_sub")
            and not session.get("oidc_fiche_id")
            and not admin_partage
        )
        return {
            "sso_sans_annuaire": sans_fiche,
            "sso_username": (
                session.get("oidc_username")
                or session.get("admin_username")
                or ""
            ),
        }

    # Raccourci vers la console Keycloak : dans l'en-tête pour une session
    # admin, dans le menu « Connexion » quand personne n'est connecté. L'URL
    # vient toujours des réglages OIDC existants, sans valeur codée en dur.
    @app.context_processor
    def _injecter_console_keycloak():
        try:
            import keycloak_comptes

            url = keycloak_comptes.url_console()
        except Exception:
            url = ""
        connecte = bool(session.get("admin_logged_in"))
        return {
            "console_keycloak_url": url if connecte else "",
            "console_keycloak_url_connexion": "" if connecte else url,
        }
