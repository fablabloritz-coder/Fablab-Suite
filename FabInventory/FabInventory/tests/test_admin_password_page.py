"""Écran dédié du mot de passe partagé : /admin/password dans FabInventory.

L'écran existe comme dans les quatre autres applications : un changement,
cinq applications. L'agent est simulé ici ; aucune écriture réelle de la
suite n'est tentée.
"""
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

_MODULE_TMP = tempfile.mkdtemp(prefix="fabinventory-password-page-")
os.environ["DB_PATH"] = os.path.join(_MODULE_TMP, "test.db")
os.environ["UPLOAD_FOLDER"] = os.path.join(_MODULE_TMP, "uploads")
os.environ["SECRET_KEY"] = "tests"
os.environ["ADMIN_PASSWORD"] = ""

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

from werkzeug.security import check_password_hash  # noqa: E402

import app as app_module  # noqa: E402
from app import app, get_db, init_db  # noqa: E402
from tests.support import (  # noqa: E402
    LOCAL_PASSWORD,
    login_admin,
    reset_temp_db,
    seed_admin,
)

NOUVEAU = "phrase-solide-2026"


class AdminPasswordPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config.update(TESTING=True)

    def setUp(self):
        with app.app_context():
            reset_temp_db(init_db)
            seed_admin(get_db())
        self.client = app.test_client()

    def _connexion(self):
        login_admin(self.client)

    def test_page_exige_la_connexion_puis_s_affiche(self):
        anonyme = self.client.get("/admin/password")
        self.assertEqual(anonyme.status_code, 302)
        self.assertIn("/admin/login", anonyme.headers["Location"])
        self.assertIn("next=", anonyme.headers["Location"])

        self._connexion()
        page = self.client.get("/admin/password")
        self.assertEqual(page.status_code, 200)
        self.assertIn(
            "Ce mot de passe sera celui des cinq applications",
            page.get_data(as_text=True),
        )

    def test_succes_appelle_l_agent_avec_le_mot_de_passe(self):
        self._connexion()
        resultat = {
            "ok": True,
            "results": [{"app": "fabinventory", "ok": True}],
            "failed": [],
        }
        with mock.patch.object(
            app_module.suite_password,
            "change_admin_password",
            return_value=resultat,
        ) as agent:
            response = self.client.post(
                "/admin/password",
                data={
                    "current_password": LOCAL_PASSWORD,
                    "new_password": NOUVEAU,
                    "confirm_password": NOUVEAU,
                },
            )
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn("Mot de passe enregistré", html)
        self.assertIn("Les sessions ouvertes sur les cinq applications", html)
        self.assertIn("Continuer vers FabInventory", html)
        agent.assert_called_once()
        self.assertEqual(agent.call_args.kwargs.get("password"), NOUVEAU)

    def test_mot_de_passe_trop_court_refuse_sans_agent(self):
        self._connexion()
        with mock.patch.object(
            app_module.suite_password, "change_admin_password"
        ) as agent:
            response = self.client.post(
                "/admin/password",
                data={
                    "current_password": LOCAL_PASSWORD,
                    "new_password": "1234",
                    "confirm_password": "1234",
                },
            )
        self.assertEqual(response.status_code, 200)
        self.assertIn("⚠️", response.get_data(as_text=True))
        agent.assert_not_called()

    def test_echec_partiel_affiche_les_causes_et_le_bouton(self):
        self._connexion()
        resultat = {
            "ok": False,
            "error": "Certaines applications n'ont pas accepté le mot de passe.",
            "failed": [{"app": "fabtrack", "cause": "dossier de données absent"}],
        }
        with mock.patch.object(
            app_module.suite_password,
            "change_admin_password",
            return_value=resultat,
        ):
            response = self.client.post(
                "/admin/password",
                data={
                    "current_password": LOCAL_PASSWORD,
                    "new_password": NOUVEAU,
                    "confirm_password": NOUVEAU,
                },
            )
        html = response.get_data(as_text=True)
        self.assertIn("Fabtrack", html)
        self.assertIn("dossier de données absent", html)
        self.assertIn("Réessayer ces applications", html)
        with self.client.session_transaction() as session:
            self.assertEqual(session["fabsuite_retry"]["apps"], ["fabtrack"])

    def test_reprise_exige_le_meme_mot_de_passe(self):
        self._connexion()
        with self.client.session_transaction() as session:
            session["fabsuite_retry"] = {
                "apps": ["fabtrack"],
                "hash": app_module._empreinte_reprise(NOUVEAU),
                "at": time.time(),
            }
        with mock.patch.object(
            app_module.suite_password, "change_admin_password"
        ) as agent:
            refuse = self.client.post(
                "/admin/password/retry",
                data={"new_password": "un-autre-mot-de-passe", "confirm_password": "un-autre-mot-de-passe"},
            )
        self.assertEqual(refuse.status_code, 200)
        self.assertIn(
            "Tape exactement le mot de passe que tu viens de choisir",
            refuse.get_data(as_text=True),
        )
        agent.assert_not_called()

        resultat = {
            "ok": True,
            "results": [{"app": "fabtrack", "ok": True}],
            "failed": [],
        }
        with mock.patch.object(
            app_module.suite_password,
            "change_admin_password",
            return_value=resultat,
        ) as agent:
            accepte = self.client.post(
                "/admin/password/retry",
                data={"new_password": NOUVEAU, "confirm_password": NOUVEAU},
            )
        self.assertEqual(accepte.status_code, 200)
        self.assertIn("Mot de passe enregistré", accepte.get_data(as_text=True))
        self.assertEqual(agent.call_args.kwargs.get("apps"), ["fabtrack"])
        self.assertEqual(agent.call_args.kwargs.get("password"), NOUVEAU)

    def test_ancien_format_de_reprise_refuse(self):
        self._connexion()
        with self.client.session_transaction() as session:
            session["fabsuite_retry"] = {
                "apps": ["fabtrack"],
                # Ancien SHA-256 sans sel : impossible a verifier avec un vrai
                # hachage, donc la personne recommence le changement.
                "hash": "a" * 64,
                "at": time.time(),
            }
        with mock.patch.object(
            app_module.suite_password, "change_admin_password"
        ) as agent:
            response = self.client.post(
                "/admin/password/retry",
                data={"new_password": NOUVEAU, "confirm_password": NOUVEAU},
            )
        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "La reprise a expiré", response.get_data(as_text=True)
        )
        agent.assert_not_called()

    def test_mode_sso_change_seulement_le_compte_local(self):
        self._connexion()
        with mock.patch.dict(os.environ, {"FABSUITE_OIDC_ENABLED": "1"}):
            with mock.patch.object(
                app_module.suite_password, "change_admin_password"
            ) as agent:
                response = self.client.post(
                    "/admin/password",
                    data={
                        "current_password": LOCAL_PASSWORD,
                        "new_password": NOUVEAU,
                        "confirm_password": NOUVEAU,
                    },
                )
        self.assertEqual(response.status_code, 200)
        self.assertIn("compte de secours local", response.get_data(as_text=True))
        agent.assert_not_called()
        with app.app_context():
            ligne = get_db().execute(
                "SELECT password_hash FROM admin_users WHERE username='admin'"
            ).fetchone()
        self.assertTrue(check_password_hash(ligne["password_hash"], NOUVEAU))


if __name__ == "__main__":
    unittest.main()
