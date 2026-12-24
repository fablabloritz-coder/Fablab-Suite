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
