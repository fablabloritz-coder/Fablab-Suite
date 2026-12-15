"""Ouverture d'une session administrateur dans les tests Fabtrack."""


def login_admin(client):
    """Marque le client de test comme connecté (sans passer par le formulaire)."""
    with client.session_transaction() as session:
        session["admin_logged_in"] = True
        session.pop("must_change_password", None)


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
