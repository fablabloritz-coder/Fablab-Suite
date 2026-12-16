"""Intégration Pronote coupée par défaut : aucune requête, pages propres."""

from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

os.environ["TESTING"] = "1"

import database  # noqa: E402
import menus_service  # noqa: E402
import pronote_annuaire  # noqa: E402
import pronote_config  # noqa: E402
import pronote_connection_test  # noqa: E402
import pronote_menus  # noqa: E402
import pronote_tournee  # noqa: E402
import tournee_service  # noqa: E402
from routes import admin as admin_routes  # noqa: E402
from routes import api_pronote  # noqa: E402


class PronoteDesactiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="pretgo-pronote-off-")
        cls._orig_db = database.DATABASE_PATH
        cls._orig_data = database.DATA_DIR
        database.DATA_DIR = cls._tmpdir
        database.DATABASE_PATH = os.path.join(cls._tmpdir, "test.db")
        database.init_db()

        import app as app_module
        from access_support import enable_auto_access

        enable_auto_access(app_module.app)
        app_module.app.config.update(
            TESTING=True,
            SECRET_KEY="test-pronote-desactive",
            PRETGO_API_TOKEN="jeton-test",
        )
        cls.app = app_module.app

    @classmethod
    def tearDownClass(cls):
        database.DATA_DIR = cls._orig_data
        database.DATABASE_PATH = cls._orig_db
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        menus_service.clear_cache()
        tournee_service.clear_cache()
        env = mock.patch.dict(
            os.environ,
            {"FABSUITE_PRONOTE_ENABLED": "0"},
            clear=False,
        )
        env.start()
        self.addCleanup(env.stop)

        self.client = self.app.test_client()
        self.admin = self.app.test_client()
        with self.admin.session_transaction() as session:
            session["admin_logged_in"] = True
            session["admin_username"] = "admin"
            session["must_change_password"] = False

    def test_drapeau_desactive_par_defaut(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("FABSUITE_PRONOTE_ENABLED", None)
            self.assertFalse(pronote_config.pronote_enabled())
        with mock.patch.dict(os.environ, {"FABSUITE_PRONOTE_ENABLED": "1"}):
            self.assertTrue(pronote_config.pronote_enabled())

    def test_pages_pronote_redirigent_sans_appel(self):
        checks = [
            (self.admin.get, "/tournee?date=2026-12-07", 302),
            (self.admin.get, "/tournee/imprimer?date=2026-12-07", 302),
            (self.admin.get, "/tournee/etablissement", 302),
            (self.admin.get, "/tournee/etablissement/export", 302),
            (self.admin.get, "/annuaire/synchronisation", 302),
            (self.admin.post, "/tournee/rafraichir", 302),
            (self.admin.post, "/personnes/importer/pronote", 302),
            (self.admin.post, "/annuaire/synchronisation/appliquer", 302),
        ]
        with mock.patch.object(pronote_tournee, "build_client") as build, \
                mock.patch.object(pronote_annuaire, "fetch_students") as fetch, \
                mock.patch.object(tournee_service, "refresh_tournee") as refresh:
            for method, path, expected in checks:
                with self.subTest(path=path):
                    response = method(path)
                    self.assertEqual(response.status_code, expected)
            build.assert_not_called()
            fetch.assert_not_called()
            refresh.assert_not_called()

    def test_api_et_test_connexion_repondent_desactive_sans_acces(self):
        headers = {"X-FabSuite-Token": "jeton-test"}
        with mock.patch.object(api_pronote, "get_tournee") as get_tournee, \
                mock.patch.object(api_pronote, "get_menus") as get_menus, \
                mock.patch.object(admin_routes, "check_connection") as check, \
                mock.patch.object(admin_routes, "build_test_config") as build:
            for path in ("/api/fabsuite/tournee", "/api/fabsuite/menus"):
                response = self.client.get(path, headers=headers)
                self.assertEqual(response.status_code, 503)
                body = json.loads(response.data)
                self.assertEqual(body["code"], "feature_disabled")
                self.assertEqual(
                    body["error"], "Cette fonctionnalité est désactivée."
                )
            response = self.admin.post("/admin/reglages/pronote/test", data={})
            self.assertEqual(response.status_code, 503)
            self.assertEqual(
                response.get_json()["code"], "feature_disabled"
            )
        get_tournee.assert_not_called()
        get_menus.assert_not_called()
        check.assert_not_called()
        build.assert_not_called()

    def test_reglages_et_import_ne_montrent_plus_pronote(self):
        reglages = self.admin.get("/admin/reglages").get_data(as_text=True)
        self.assertNotIn("section-pronote", reglages)
        self.assertNotIn("Connexion Pronote", reglages)
        self.assertNotIn("testerConnexionPronote", reglages)
        accueil = self.admin.get("/").get_data(as_text=True)
        self.assertNotIn("Tournée", accueil)
        self.assertNotIn("Synchro annuaire", accueil)
        importer = self.admin.get("/personnes/importer").get_data(as_text=True)
        self.assertNotIn("Préparer depuis Pronote", importer)
        self.assertNotIn("Réglages Pronote", importer)
        personnes = self.admin.get("/personnes").get_data(as_text=True)
        self.assertNotIn("Synchro Pronote", personnes)

    def test_actions_pronote_masquees_de_la_page_acces(self):
        response = self.admin.get("/acces-admin/api/policy")
        self.assertEqual(response.status_code, 200)
        ids = [
            action["id"]
            for app in response.get_json()["apps"]
            for action in app["actions"]
        ]
        self.assertNotIn("pretgo.tournee.refresh", ids)
        self.assertNotIn("pretgo.annuaire.sync", ids)

    def test_enregistrement_config_refuse_sans_modifier(self):
        with mock.patch.object(admin_routes, "save_pronote_config") as save:
            response = self.admin.post(
                "/admin/reglages",
                data={"action": "pronote_config", "pronote_url": "https://x"},
            )
        self.assertEqual(response.status_code, 302)
        save.assert_not_called()

    def test_services_bloquent_avant_tout_appel(self):
        with mock.patch.object(pronote_tournee, "pronote_enabled") as flag:
            flag.return_value = False
            with self.assertRaises(pronote_tournee.PronoteUnavailable):
                pronote_tournee.build_client()

        with mock.patch.object(pronote_annuaire, "build_client") as build:
            with self.assertRaises(pronote_annuaire.AnnuaireUnavailable) as ctx:
                pronote_annuaire.fetch_students()
            self.assertEqual(ctx.exception.code, "feature_disabled")
        build.assert_not_called()

        with mock.patch.object(pronote_connection_test, "_probe") as probe:
            result = pronote_connection_test.check_connection(
                pronote_config.PronoteConfig(
                    url="https://x", username="u", password="p"
                )
            )
        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], "feature_disabled")
        probe.assert_not_called()

        with mock.patch.object(menus_service, "build_menus_gateway") as gateway:
            with self.assertRaises(pronote_menus.MenusError) as ctx:
                menus_service.get_menus()
            self.assertEqual(ctx.exception.code, "feature_disabled")
        gateway.assert_not_called()

        with mock.patch.object(tournee_service, "build_gateway") as gateway:
            with self.assertRaises(tournee_service.TourneeUnavailable):
                tournee_service.get_tournee(
                    database.DATABASE_PATH,
                    dt.date(2026, 12, 7),
                    dt.time(10, 30),
                    cache_only=True,
                )
            with self.assertRaises(tournee_service.TourneeUnavailable):
                tournee_service.refresh_tournee(
                    database.DATABASE_PATH,
                    dt.date(2026, 12, 7),
                    dt.time(10, 30),
                )
        gateway.assert_not_called()

    def test_avertissement_jeton_supprime_quand_desactive(self):
        fake_app = mock.Mock()
        fake_app.config = {"PRETGO_API_TOKEN": ""}
        fake_app.logger = mock.Mock()
        self.assertFalse(api_pronote.warn_if_token_missing(fake_app))
        fake_app.logger.warning.assert_not_called()


if __name__ == "__main__":
    unittest.main()
