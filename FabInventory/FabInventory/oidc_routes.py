"""FabInventory — enveloppe locale du SSO FabDesk (socle partagé).

Le parcours OIDC (``/oidc/login``, ``/oidc/callback``, PKCE S256, state,
nonce, bouton de connexion et déconnexion fournisseur) vit dans
``fabsuite_core/oidc_routes.py``, identique dans les cinq applications.
FabInventory garde ses routes historiques ``/admin/login`` et ``/admin/logout`` :
l'enveloppe les déclare au socle et complète la session avec les clés attendues
par l'application (``auth_epoch``, ``last_activity``), puis journalise l'audit
``login_sso`` une fois la session ouverte.
"""

from __future__ import annotations

import time

from flask import after_this_request

from fabsuite_core import oidc  # noqa: F401  (double de test / compatibilité)
from fabsuite_core.oidc_routes import init_oidc_sso as _init_oidc_sso


def _sur_connexion(identite, revendications):
    """Prépare la session FabInventory et journalise la connexion SSO."""
    from app import _audit, _auth_epoch, get_db

    sous_identifiant = str(identite.get("sub") or "")
    resume = "Connexion SSO FabDesk"

    @after_this_request
    def _journaliser_connexion(response):
        db = get_db()
        _audit(
            db,
            "login_sso",
            "utilisateur",
            None,
            sous_identifiant,
            resume,
        )
        db.commit()
        return response

    return {
        "auth_epoch": _auth_epoch(get_db()),
        "last_activity": time.time(),
    }


def init_oidc_sso(app):
    """Enregistre le parcours OIDC ; à appeler avant ``init_sso_mode``."""
    _init_oidc_sso(
        app,
        app_label="FabInventory",
        on_login=_sur_connexion,
        login_endpoint="admin_login",
        logout_endpoint="admin_logout",
    )
