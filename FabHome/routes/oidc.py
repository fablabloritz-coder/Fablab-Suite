"""FabHome — enveloppe locale du SSO FabDesk (socle partagé).

Toute la mécanique OIDC vit dans ``fabsuite_core/oidc_routes.py``, identique
dans les cinq applications. Ce fichier ne fait que rattacher, en lecture seule,
la fiche de l'Annuaire liée à l'identifiant stable (sub) du compte Keycloak.
"""

import logging

from fabsuite_core import oidc  # noqa: F401  (double de test / compatibilité)
from fabsuite_core.oidc_routes import init_oidc_sso as _init_oidc_sso

logger = logging.getLogger(__name__)


def _sans_fiche():
    """Marqueurs de session : compte Keycloak sans personne rattachée."""
    return {
        "oidc_annuaire_rattache": False,
        "oidc_profil": "",
        "oidc_profil_nom": "",
    }


def _est_admin_partage(identite):
    """Compte Keycloak de service de la Suite, hors Annuaire."""
    try:
        import keycloak_comptes

        return keycloak_comptes.est_admin_partage(identite.get("username"))
    except Exception:
        logger.warning(
            "OIDC FabHome : configuration du compte partagé illisible",
            exc_info=True,
        )
        return False


def _rattacher_annuaire(identite, revendications):
    """Lit la fiche Annuaire liée au sub du compte ; aucun droit n'est écrit."""
    if _est_admin_partage(identite):
        # Le compte admin partagé reste hors Annuaire : il garde les droits
        # d'administration de la Suite et ne demande jamais de fiche. Le
        # bandeau et l'Annuaire le reconnaissent au même contrôle de
        # configuration à chaque rendu.
        marqueurs = _sans_fiche()
        marqueurs["fabsuite_admin_partage"] = True
        return marqueurs
    try:
        import annuaire

        fiche = annuaire.find_humain_pour_compte_keycloak(identite.get("sub"))
    except Exception:
        logger.warning("OIDC FabHome : rattachement Annuaire indisponible", exc_info=True)
        return _sans_fiche()
    if not fiche:
        return _sans_fiche()
    return {
        "oidc_fiche_id": fiche.get("id"),
        "oidc_profil": fiche.get("profil_code") or "",
        "oidc_profil_nom": fiche.get("profil_nom") or "",
        "oidc_annuaire_rattache": True,
        "fabsuite_admin_partage": False,
    }


def init_oidc_sso(app):
    """Enregistre le SSO FabHome après ``init_admin_auth`` (page et logout connus)."""
    _init_oidc_sso(app, app_label="FabHome", on_login=_rattacher_annuaire)
