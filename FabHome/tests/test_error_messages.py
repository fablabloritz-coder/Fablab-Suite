"""FabHome — une erreur interne ne renvoie pas son détail au navigateur.

Le message technique (chemin, SQL, valeur de réglage) reste dans le journal
du serveur ; la réponse HTTP reste générique.
"""

import glob
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)


class ErrorMessageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="fabhome-errors-")
        os.environ["FABHOME_DB"] = os.path.join(cls._tmpdir, "fabhome.db")
        os.environ["FABHOME_DATA"] = cls._tmpdir

        import models as fabhome_models

        fabhome_models.DB_PATH = os.environ["FABHOME_DB"]
        fabhome_models.init_db()

        import app as app_module

        app_module.app.config["TESTING"] = True
        cls.app = app_module.app
        cls.client = app_module.app.test_client()
        with cls.client.session_transaction() as session:
            session["admin_logged_in"] = True
            session["admin_username"] = "admin"
            session["admin_role"] = "admin"

    def test_profile_creation_error_hides_details(self):
        marker = "LEAK-/srv/fablab/secret-db.sqlite"
        with patch("models.create_profile", side_effect=RuntimeError(marker)):
            response = self.client.post("/api/profiles", json={"name": "Test"})
        self.assertEqual(response.status_code, 500)
        body = response.get_data(as_text=True)
        self.assertNotIn(marker, body)
        self.assertNotIn("secret-db.sqlite", body)
        self.assertIn("Erreur interne", body)

    def test_no_route_echoes_exception_text(self):
        offenders = []
        for path in glob.glob(os.path.join(_APP_DIR, "routes", "*.py")):
            with open(path, encoding="utf-8") as handle:
                for number, line in enumerate(handle, 1):
                    if "Erreur: {str(e)}" in line or "error=str(e)), 500" in line:
                        offenders.append(f"{os.path.basename(path)}:{number}")
        self.assertEqual(offenders, [], "détail d'exception renvoyé au client")


if __name__ == "__main__":
    unittest.main()
