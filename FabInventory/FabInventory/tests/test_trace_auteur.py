"""Trace d'auteur des écritures FabInventory (contrat docs/IDENTITY.md §3).

Le journal et l'historique des checklists enregistrent l'identifiant stable de
``current_identity()`` (``sub`` en SSO) à côté du nom affiché figé. Les entrées
antérieures, qui n'ont qu'un nom, restent lisibles sans réécriture.
"""
import os
import sys
import tempfile
import unittest

_MODULE_TMP = tempfile.mkdtemp(prefix="fabinventory-p59-")
os.environ["DB_PATH"] = os.path.join(_MODULE_TMP, "test.db")
os.environ["UPLOAD_FOLDER"] = os.path.join(_MODULE_TMP, "uploads")
os.environ["SECRET_KEY"] = "tests-secrets-p59"

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

from app import (  # noqa: E402
    _audit,
    _auteur_trace,
    app,
    get_db,
    init_db,
)
from tests.support import login_admin, reset_temp_db  # noqa: E402


class TraceAuteurTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config.update(TESTING=True)

    def setUp(self):
        with app.app_context():
            reset_temp_db(init_db)

    def _session_sso(self):
        """Session SSO minimale : le sub est la seule clé stable."""
        with app.test_request_context("/admin/journal", method="POST"):
            from flask import session

            session["admin_logged_in"] = True
            session["admin_username"] = "Alice Fablab"
            session["admin_role"] = "admin"
            session["auth_epoch"] = 0
            session["oidc_sub"] = "sub-123"
            session["oidc_email"] = "alice@example.org"
            identifiant, nom = _auteur_trace()
            self.assertEqual(identifiant, "sub-123")
            self.assertEqual(nom, "Alice Fablab")

    def test_session_sso_porte_le_sub_et_pas_le_nom(self):
        self._session_sso()
        with app.test_request_context("/admin/journal", method="POST"):
            from flask import session

            session["admin_logged_in"] = True
            session["admin_username"] = "Alice Fablab"
            session["admin_role"] = "admin"
            session["auth_epoch"] = 0
            session["oidc_sub"] = "sub-123"
            db = get_db()
            _audit(db, "test_action", "master", 1, "M1", "résumé")
            db.commit()
            ligne = db.execute(
                "SELECT username, identifiant FROM audit_log "
                "WHERE action = 'test_action'"
            ).fetchone()
        self.assertEqual(ligne["username"], "Alice Fablab")
        self.assertEqual(ligne["identifiant"], "sub-123")

    def test_compte_local_porte_lidentifiant_admin(self):
        with app.test_request_context("/admin/journal", method="POST"):
            from flask import session

            session["admin_logged_in"] = True
            session["admin_username"] = "admin"
            session["admin_role"] = "admin"
            session["auth_epoch"] = 0
            db = get_db()
            _audit(db, "test_local", "master", 1, "M1", "")
            db.commit()
            ligne = db.execute(
                "SELECT identifiant FROM audit_log WHERE action = 'test_local'"
            ).fetchone()
        self.assertEqual(ligne["identifiant"], "admin")

    def test_ancienne_entree_sans_identifiant_reste_lisible(self):
        with app.app_context():
            db = get_db()
            db.execute(
                "INSERT INTO audit_log (username, action, target_label, summary) "
                "VALUES ('ancien', 'test_ancien', 'M0', 'avant P59')"
            )
            db.commit()

        client = app.test_client()
        login_admin(client)
        response = client.get("/admin/journal")
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        self.assertIn("ancien", page)
        self.assertIn("avant P59", page)

        with app.app_context():
            ligne = get_db().execute(
                "SELECT username, identifiant FROM audit_log "
                "WHERE action = 'test_ancien'"
            ).fetchone()
        self.assertEqual(ligne["username"], "ancien")
        self.assertEqual(ligne["identifiant"], "")

    def test_migration_17_preserve_les_anciennes_entrees(self):
        with app.app_context():
            db = get_db()
            db.execute(
                "INSERT INTO audit_log (username, action, target_label) "
                "VALUES ('ancien', 'test_migration', 'M0')"
            )
            db.commit()
            db.execute("DROP TABLE IF EXISTS schema_version")
            db.commit()

        with app.app_context():
            init_db()
            db = get_db()
            colonnes = {
                row[1] for row in db.execute("PRAGMA table_info(audit_log)").fetchall()
            }
            self.assertIn("identifiant", colonnes)
            colonnes = {
                row[1]
                for row in db.execute("PRAGMA table_info(checklist_runs)").fetchall()
            }
            self.assertIn("created_by_identifiant", colonnes)
            ligne = db.execute(
                "SELECT username, identifiant FROM audit_log "
                "WHERE action = 'test_migration'"
            ).fetchone()
        self.assertEqual(ligne["username"], "ancien")
        self.assertEqual(ligne["identifiant"], "")

    def test_sans_session_aucun_auteur_invente(self):
        with app.test_request_context("/api/compare", method="POST"):
            identifiant, nom = _auteur_trace()
        self.assertEqual(identifiant, "")
        self.assertEqual(nom, "")


if __name__ == "__main__":
    unittest.main()
