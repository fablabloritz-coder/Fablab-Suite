"""Garde des réglages FabBoard : session de la suite et droit du profil.

Réutilise le décorateur ``admin_required`` du socle commun pour le cas sans
session (page renvoyée vers la connexion, API en 401 JSON). Une session
authentifiée par Keycloak n'obtient plus l'administration par défaut : chaque
endpoint de réglage demande l'action correspondante du profil de l'Annuaire
FabHome (ou le compte admin partagé, qui garde tous les droits).

L'affichage TV reste public : les endpoints de lecture dont le dashboard a
besoin sont déclarés dans ``PUBLIC_ENDPOINTS`` et ne passent jamais par cette
garde, même si un compte non admin est ouvert dans le navigateur.
"""

from functools import wraps

from flask import jsonify, request, session

from fabsuite_core.auth import admin_required as _suite_admin_required
from fabsuite_core.droits import (
    a_droit,
    a_un_droit,
    est_admin_suite,
    refus_droit,
)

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

# Actions du profil Annuaire qui ouvrent chaque endpoint de réglage.
# Une liste signifie « une de ces actions suffit ».
_ENDPOINT_DROITS = {
    # Pages HTML
    "pages.slides": "fabboard.slide.manage",
    "pages.parametres": "fabboard.settings",
    "pages.medias": "fabboard.media.manage",
    "pages.test_api": "fabboard.settings",
    # Slides
    "api_slides.get_slides": "fabboard.slide.manage",
    "api_slides.get_slide": "fabboard.slide.manage",
    "api_slides.create_slide": "fabboard.slide.manage",
    "api_slides.update_slide": "fabboard.slide.manage",
    "api_slides.delete_slide": "fabboard.slide.manage",
    "api_slides.reorder_slides": "fabboard.slide.manage",
    "api_slides.delete_all_slides": "fabboard.slides.delete_all",
    "api_slides.generate_demo_slides": "fabboard.demo",
    "api_slides.get_layouts": "fabboard.slide.manage",
    "api_slides.get_widgets": "fabboard.slide.manage",
    # Médias
    "api_media.upload": "fabboard.media.manage",
    "api_media.upload_video": "fabboard.media.manage",
    "api_media.list_medias": "fabboard.media.manage",
    "api_media.delete_media": "fabboard.media.manage",
    # Sources de données
    "api_sources.sources_by_type": "fabboard.source.manage",
    "api_sources.notifications_details": "fabboard.source.manage",
    "api_sources.get_sources": "fabboard.source.manage",
    "api_sources.get_source_types": "fabboard.source.manage",
    "api_sources.create_source": "fabboard.source.manage",
    "api_sources.update_source": "fabboard.source.manage",
    "api_sources.delete_source": "fabboard.source.manage",
    "api_sources.test_source": "fabboard.source.manage",
    "api_sources.resync_source": "fabboard.source.manage",
    "api_sources.worker_status": "fabboard.source.manage",
    "api_sources.get_cache": "fabboard.source.manage",
    "api_sources.cleanup_cache": "fabboard.source.manage",
    "api_sources.refresh_cache": "fabboard.source.manage",
    # Politique d'accès de la Suite (réglages réservés à l'administrateur)
    "fabsuite_acces.page": "suite.all_data",
    "fabsuite_acces.api_policy_get": "suite.all_data",
    "fabsuite_acces.api_policy_put": "suite.all_data",
    "fabsuite_acces.reinitialiser_page": "suite.all_data",
    "fabsuite_acces.api_reinitialiser": "suite.all_data",
    # Paramètres et thème
    "api_dashboard.get_parametres": "fabboard.settings",
    "api_dashboard.update_parametre": "fabboard.settings",
    "api_dashboard.update_theme_config": "fabboard.settings",
}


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
    """Rôle de la session, fail-closed : seul l'admin effectif ouvre tout.

    - compte admin partagé ou session locale de secours : ``admin`` ;
    - compte Keycloak ordinaire : pas de rôle global, seuls les droits de son
      profil sont vérifiés endpoint par endpoint.
    """
    if not session.get("admin_logged_in"):
        return None
    if est_admin_suite():
        return ROLE_ADMIN
    return None


def is_admin_session():
    return current_role() == ROLE_ADMIN


def actions_endpoint(endpoint):
    mapped = _ENDPOINT_DROITS.get(endpoint)
    if not mapped:
        return []
    if isinstance(mapped, str):
        return [mapped]
    return list(mapped)


def peut_acceder_endpoint(endpoint):
    """Vrai si la session a le droit d'ouvrir cet endpoint de réglage."""
    if is_admin_session():
        return True
    actions = actions_endpoint(endpoint)
    if not actions:
        return False
    return a_un_droit(actions)


def refuser_endpoint(endpoint=None):
    """Refus lisible et cohérent (page HTML claire ou JSON) pour l'endpoint."""
    actions = actions_endpoint(endpoint)
    return refus_droit(actions[0] if actions else None, app_label="FabBoard")


def _refus_role():
    return refuser_endpoint(request.endpoint)


def admin_required(view):
    """Page ou API de réglages : session de la suite et droit du profil.

    Le cas anonyme est délégué au décorateur du socle commun (redirection vers
    la connexion pour une page, 401 JSON pour une API). Une session ouverte
    sans le droit demandé reçoit un refus clair, en JSON pour les API.
    """
    @_suite_admin_required
    @wraps(view)
    def decorated(*args, **kwargs):
        if not peut_acceder_endpoint(request.endpoint):
            return _refus_role()
        return view(*args, **kwargs)

    decorated.fabsuite_admin_required = True
    return decorated
