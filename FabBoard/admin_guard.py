"""Garde des réglages FabBoard : session admin de la suite, rôle admin.

Réutilise le décorateur ``admin_required`` du socle commun pour le cas sans
session (page renvoyée vers la connexion, API en 401 JSON) et ajoute le
contrôle du rôle ``admin`` : une session authentifiée sans ce rôle reçoit un
refus 403.

L'affichage TV reste public : les endpoints de lecture dont le dashboard a
besoin sont déclarés dans ``PUBLIC_ENDPOINTS`` et ne passent jamais par cette
garde, même si un compte non admin est ouvert dans le navigateur.
"""

from functools import wraps

from flask import abort, jsonify, request, session

from fabsuite_core.auth import admin_required as _suite_admin_required

ROLE_ADMIN = "admin"

# Chemins/endpoints qui restent publics : l'affichage TV, ses lectures en
# lecture seule, les flux de connexion et le socle de la suite.
PUBLIC_ENDPOINTS = frozenset({
    # Pages publiques du Board
    "pages.dashboard",
    "pages.dashboard_ecran",
    "legacy_manifest",
    "_fabsuite_robots",
    # Lectures d'affichage du dashboard TV
    "api_dashboard.display_config",
    "api_dashboard.server_time",
    "api_dashboard.get_theme_config",
    "api_dashboard.meteo",
    "api_dashboard.display_status_banner",
    "api_dashboard.display_override_status",
    "api_dashboard.dashboard_data",
    "api_dashboard.widget_data",
    "api_dashboard.resolve_gif_url",
    "api_slides.display_slides",
    "api_slides.render_widget",
    "api_sources.fabtrack_summary",
    "api_sources.fabtrack_consommations",
    "api_pretgo.pretgo_tournee",
    "api_pretgo.pretgo_menus",
    # Flux d'accès communs (confirmation de mot de passe, préflight)
    "fabsuite_acces.api_verifier",
    "fabsuite_acces.api_confirmer",
})

PUBLIC_PREFIXES = (
    "fabsuite.",          # manifest, health, widgets, notifications
    "fabsuite_admin.",    # connexion / déconnexion / mot de passe / CSRF
    "oidc_sso.",          # parcours OIDC
    "fabsuite_profil.",   # sélecteur de profil et ses fichiers statiques
)


def is_public_endpoint(endpoint):
    """Vrai pour un endpoint public ou un fichier statique."""
    if not endpoint:
        return True
    if endpoint == "static" or endpoint.endswith(".static"):
        return True
    if endpoint in PUBLIC_ENDPOINTS:
        return True
    return endpoint.startswith(PUBLIC_PREFIXES)


def current_role():
    """Rôle de la session, fail-closed : seul ``admin`` ouvre les réglages.

    La session partagée d'un admin local (cookie commun validé par le socle)
    est reconnue même avant que Flask n'ait persisté ``admin_role`` dans le
    cookie local : une première requête d'API de fond ne réécrit pas la
    session. Une session SSO porte déjà explicitement ``admin_role``.
    """
    if not session.get("admin_logged_in"):
        return None
    if session.get("admin_role") == ROLE_ADMIN:
        return ROLE_ADMIN
    if (
        session.get("fabsuite_shared_admin")
        and not session.get("oidc_sub")
    ):
        return ROLE_ADMIN
    return None


def is_admin_session():
    return current_role() == ROLE_ADMIN


def _refus_role():
    if "/api/" in request.path or request.path.endswith("/api"):
        return jsonify(error="Action réservée aux administrateurs"), 403
    abort(403)


def admin_required(view):
    """Page ou API de réglages : session admin de la suite et rôle admin.

    Le cas anonyme est délégué au décorateur du socle commun (redirection vers
    la connexion pour une page, 401 JSON pour une API). Une session ouverte
    sans rôle admin reçoit un 403, en JSON pour les API.
    """
    @_suite_admin_required
    @wraps(view)
    def decorated(*args, **kwargs):
        if not is_admin_session():
            return _refus_role()
        return view(*args, **kwargs)

    decorated.fabsuite_admin_required = True
    return decorated
