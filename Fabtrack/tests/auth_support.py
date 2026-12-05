"""Ouverture d'une session administrateur dans les tests Fabtrack."""


def login_admin(client):
    """Marque le client de test comme connecté (sans passer par le formulaire)."""
    with client.session_transaction() as session:
        session["admin_logged_in"] = True
        session.pop("must_change_password", None)
