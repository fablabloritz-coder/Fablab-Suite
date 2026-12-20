"""FabHome — enveloppe locale du SSO FabDesk (socle partagé).

Toute la mécanique OIDC vit dans ``fabsuite_core/oidc_routes.py``, identique
dans les cinq applications. Ce fichier ne fait que rattacher, en lecture seule,
la fiche de l'Annuaire dont le courriel correspond au compte Keycloak.
"""

import logging

from fabsuite_core import oidc  # noqa: F401  (double de test / compatibilité)
from fabsuite_core.oidc_routes import init_oidc_sso as _init_oidc_sso

logger = logging.getLogger(__name__)


def _rattacher_annuaire(identite, revendications):
    """Lit la fiche Annuaire liée au courriel ; aucun droit n'est écrit."""
    try:
        import annuaire

        fiche = annuaire.find_humain_pour_compte_keycloak(identite.get("email"))
    except Exception:
        logger.warning("OIDC FabHome : rattachement Annuaire indisponible", exc_info=True)
        return None
    if not fiche:
        return None
    return {
        "oidc_fiche_id": fiche.get("id"),
        "oidc_profil": fiche.get("profil_code") or "",
        "oidc_profil_nom": fiche.get("profil_nom") or "",
    }


def init_oidc_sso(app):
    """Enregistre le SSO FabHome après ``init_admin_auth`` (page et logout connus)."""
    _init_oidc_sso(app, app_label="FabHome", on_login=_rattacher_annuaire)
