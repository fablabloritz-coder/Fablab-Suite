"""Utilitaires partages par les tests FabInventory.

Les tests tournent sur une base temporaire propre a chaque module (voir l'entete
de chaque fichier) ; ce module fournit la remise a zero entre deux cas de test.
"""

import os
import sqlite3

from werkzeug.security import generate_password_hash

LOCAL_PASSWORD = "FabInventory-Local-2026!"


def seed_admin(db, username="admin", password=LOCAL_PASSWORD, role="admin"):
    """Cree le compte de secours local de test s'il n'existe pas."""
    row = db.execute(
        "SELECT id FROM admin_users WHERE username = ?", (username,)
    ).fetchone()
    if row:
        return row["id"]
    cursor = db.execute(
        "INSERT INTO admin_users (username, password_hash, role, is_active) "
        "VALUES (?, ?, ?, 1)",
        (username, generate_password_hash(password), role),
    )
    db.commit()
    return cursor.lastrowid


def login_admin(client):
    """Ouvre une session administrateur dans le client de test.

    Le role est explicite : l'application est fail-closed et une session sans
    role ou avec un role inconnu n'ouvre aucun droit. Les tests de connexion
    passent par une vraie connexion (`test_admin_roles.py`).
    """
    epoch = 0
    chemin = os.environ.get("DB_PATH")
    if chemin and os.path.isfile(chemin):
        try:
            connexion = sqlite3.connect(chemin)
            ligne = connexion.execute(
                "SELECT value FROM app_meta WHERE key = 'auth_epoch'"
            ).fetchone()
            connexion.close()
            if ligne:
                epoch = max(0, int(ligne[0]))
        except (sqlite3.Error, TypeError, ValueError):
            epoch = 0

    with client.session_transaction() as session:
        session["admin_logged_in"] = True
        session["admin_username"] = "admin"
        session["admin_user_id"] = 1
        session["admin_role"] = "admin"
        session["auth_epoch"] = epoch


def reset_temp_db(init_db, seed_password=None):
    """Repart d'une base vide avant un cas de test.

    Supprime le fichier SQLite temporaire (et ses fichiers WAL) puis recree le
    schema. Les tests qui inserent des lignes avec des identifiants fixes ne se
    marchent donc pas dessus. Si ``seed_password`` est fourni, cree le compte
    de secours local de test avec ce mot de passe (explicite, sans dependre
    d'une variable d'environnement partagee entre modules).
    """
    chemin = os.environ.get("DB_PATH")
    if chemin:
        for suffixe in ("", "-wal", "-shm"):
            try:
                os.remove(chemin + suffixe)
            except FileNotFoundError:
                pass
    init_db()
    if seed_password:
        from app import get_db

        seed_admin(get_db(), password=seed_password)


def simuler_base_ancienne(db):
    """Ramene le suivi de schema a zero, comme une base v2.1.4.

    Les migrations sont enregistrees dans `schema_version` et ne sont plus
    rejouees sur une base a jour. Un test qui verifie une migration doit donc
    retirer ce suivi avant d'appeler `init_db()`, sinon il testerait une base
    qui n'a rien a migrer.
    """
    db.execute("DROP TABLE IF EXISTS schema_version")
    db.commit()
