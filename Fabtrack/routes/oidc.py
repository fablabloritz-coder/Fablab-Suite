"""FabTrack — enveloppe locale du SSO FabDesk (socle partagé).

La mécanique OIDC vit dans ``fabsuite_core/oidc_routes.py``, identique dans les
cinq applications : tout compte valide du realm ouvre la session existante
(``admin_logged_in`` / ``admin_role``), sans groupe ni rôle dans Keycloak.
"""

from fabsuite_core import oidc  # noqa: F401  (double de test / compatibilité)
from fabsuite_core.oidc_routes import init_oidc_sso as _init_oidc_sso


def init_oidc_sso(app):
    """Enregistre le SSO FabTrack après ``init_admin_auth``."""
    _init_oidc_sso(app, app_label="FabTrack")
