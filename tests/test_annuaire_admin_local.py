"""FabHome — l'Annuaire reste lisible en session admin locale sans Keycloak.

Cas signale sur le serveur reel : un administrateur connecte avec le compte
local de secours (sans jeton OIDC) ouvre « L'Annuaire » alors que Keycloak
n'est pas joignable. La page doit repondre 200 et rester lisible.
"""

import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FABHOME = os.path.join(ROOT, "FabHome")


class AnnuaireAdminLocalTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if FABHOME not in sys.path:
            sys.path.insert(0, FABHOME)
        cls._tmpdir = tempfile.mkdtemp(prefix="fabhome-annuaire-admin-local-")
        cls._old_db = os.environ.get("FABHOME_DB")
        cls._old_data = os.environ.get("FABHOME_DATA")
        os.environ["FABHOME_DB"] = os.path.join(cls._tmpdir, "fabhome.db")
        os.environ["FABHOME_DATA"] = cls._tmpdir

        import models as fabhome_models
        cls._old_models_db = fabhome_models.DB_PATH
        fabhome_models.DB_PATH = os.environ["FABHOME_DB"]
        fabhome_models.init_db()

        import keycloak_comptes as keycloak_comptes_module
        cls.keycloak_comptes = keycloak_comptes_module

        import app as app_module
        app_module.app.config["TESTING"] = True
        cls.client = app_module.app.test_client()
        with cls.client.session_transaction() as session:
            session["admin_logged_in"] = True
            session["admin_username"] = "admin"
            session["admin_role"] = "admin"
            session["admin_unlocked_at"] = time.time()

    @classmethod
    def tearDownClass(cls):
        import models as fabhome_models
        fabhome_models.DB_PATH = cls._old_models_db
        for key, value in (("FABHOME_DB", cls._old_db),
                           ("FABHOME_DATA", cls._old_data)):
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def test_admin_local_sans_jeton_oidc_et_keycloak_injoignable(self):
        with self.client.session_transaction() as session:
            self.assertFalse(session.get("oidc_email"))
            self.assertFalse(session.get("oidc_sub"))
        tmp = tempfile.mkdtemp(prefix="fabhome-kc-local-")
        self.addCleanup(shutil.rmtree, tmp, True)
        chemin = os.path.join(tmp, "config.json")
        with open(chemin, "w", encoding="utf-8") as handle:
            json.dump({
                "issuer": "http://keycloak.invalid:8080",
                "realm": "fabsuite",
                "console_admin": {"username": "svc", "password": "x"},
            }, handle)
        env = patch.dict(os.environ, {
            "FABSUITE_KEYCLOAK_CONFIG": chemin,
            "FABSUITE_KEYCLOAK_COMPTES_MODE": "normal",
            "FABSUITE_KEYCLOAK_TIMEOUT": "1",
        })
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(self.keycloak_comptes.reinitialiser_cache)
        self.keycloak_comptes.reinitialiser_cache()

        with patch.object(
            self.keycloak_comptes, "_requete_json",
            side_effect=OSError("connexion refusée"),
        ):
            page = self.client.get("/annuaire")
        texte = page.get_data(as_text=True)
        self.assertEqual(page.status_code, 200)
        self.assertIn("L'Annuaire", texte)
        self.assertIn("Ajouter une personne", texte)
        self.assertIn("Comptes Keycloak indisponibles", texte)
        self.assertNotIn("Erreur interne", texte)


if __name__ == "__main__":
    unittest.main()
