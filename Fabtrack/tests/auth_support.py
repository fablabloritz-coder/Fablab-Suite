"""Ouverture d'une session administrateur dans les tests Fabtrack."""


def login_admin(client):
    """Marque le client de test comme connecté (sans passer par le formulaire)."""
    with client.session_transaction() as session:
        session["admin_logged_in"] = True
        session.pop("must_change_password", None)


def annuaire_preparateurs_disponibles(testcase):
    """Simule un Annuaire joignable pour les tests qui créent avec un id local.

    Depuis FT-8, une saisie avec un préparateur local est refusée quand
    l'Annuaire FabHome est indisponible. Ces tests métier historiques portent
    sur un autre sujet et gardent donc un Annuaire joignable (sans fiches).
    """
    from unittest import mock

    import annuaire_personnes

    patcher = mock.patch.object(
        annuaire_personnes, "fiches_preparateurs", return_value=[]
    )
    patcher.start()
    testcase.addCleanup(patcher.stop)


def droits_sso_test(app, actions=None):
    """Simule un profil Annuaire complet pour les sessions SSO de test.

    Depuis le socle des droits par profil, une session avec ``oidc_sub``
    interroge le résolveur FabHome ; les tests métier sans serveur FabHome
    installent donc un résolveur de test, sans toucher à la règle de refus
    par défaut des applications.
    """
    from fabsuite_core.access_policy import catalogue

    droits = list(actions) if actions is not None else [
        item["id"] for item in catalogue()
    ]
    config = app.extensions.setdefault("fabsuite_droits", {})
    original = config.get("resolver")

    def _resoudre(sub, username, session=None):
        return {
            "droits": droits,
            "profil_code": "administrateur",
            "profil_nom": "Administrateur",
            "source": "annuaire",
        }

    config["resolver"] = _resoudre

    def _restaurer():
        if original is None:
            config.pop("resolver", None)
        else:
            config["resolver"] = original

    return _restaurer


def access_headers(app, action_id):
    """Jeton court de confirmation pour une action protégée (tests métier).

    Les tests de la politique d'accès elle-même passent par l'API de
    confirmation avec le mot de passe ; les tests métier existants simulent
    une confirmation déjà accordée par la fenêtre.
    """
    from fabsuite_core.access_policy import signer_jeton

    with app.app_context():
        token = signer_jeton(action_id)
    return {"X-FabSuite-Access-Token": token}
