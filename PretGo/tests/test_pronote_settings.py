"""Tests de la configuration Pronote en base et du test de connexion.

Couvre : enregistrement puis lecture depuis `parametres`, priorite base > env,
repli env, mot de passe jamais renvoye dans le HTML ni les reponses d'API,
test de connexion reussi / refuse / injoignable / espace inconnu / droit menu
manquant, absence d'ecriture pendant le test, acces refuse aux non-admins.
Aucun reseau et aucun compte Pronote reel ne sont utilises.
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

os.environ["TESTING"] = "1"
os.environ["FABSUITE_PRONOTE_ENABLED"] = "1"

import database  # noqa: E402
import menus_service  # noqa: E402
import pronote_config  # noqa: E402
import pronote_connection_test  # noqa: E402
import pronote_menus  # noqa: E402
import pronote_tournee  # noqa: E402
import tournee_service  # noqa: E402

ENV_KEYS = (
    pronote_config.ENV_URL,
    pronote_config.ENV_USERNAME,
    pronote_config.ENV_PASSWORD,
    pronote_config.ENV_SPACE,
    pronote_config.ENV_ACCOUNT_PIN,
    pronote_config.ENV_DEVICE_NAME,
)
PASSWORD = "mot-de-passe-pronote-secret-42"


class PronoteSettingsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="pretgo-pronote-settings-")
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
            SECRET_KEY="test-pronote-settings",
            PRETGO_API_TOKEN="jeton-settings-test",
        )
        cls.app = app_module.app

    @classmethod
    def tearDownClass(cls):
        database.DATA_DIR = cls._orig_data
        database.DATABASE_PATH = cls._orig_db
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        tournee_service.clear_cache()
        menus_service.clear_cache()
        self._saved_env = {name: os.environ.get(name) for name in ENV_KEYS}
        for name in ENV_KEYS:
            os.environ.pop(name, None)
        self.addCleanup(self._restore_env)

        conn = database.get_db()
        try:
            conn.execute("DELETE FROM parametres WHERE cle LIKE 'pronote_%'")
            conn.commit()
        finally:
            conn.close()

        self.client = self.app.test_client()
        self.admin = self.app.test_client()
        with self.admin.session_transaction() as session:
            session["admin_logged_in"] = True
            session["must_change_password"] = False

    def _restore_env(self):
        for name, value in self._saved_env.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value

    def _set_env(self, **overrides):
        values = {
            pronote_config.ENV_URL: "https://env.example/pronote/viescolaire.html",
            pronote_config.ENV_USERNAME: "env-user",
            pronote_config.ENV_PASSWORD: "env-password",
            pronote_config.ENV_SPACE: "viescolaire",
            pronote_config.ENV_ACCOUNT_PIN: "",
            pronote_config.ENV_DEVICE_NAME: "",
        }
        values.update(overrides)
        patcher = mock.patch.dict(os.environ, values)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _save(self, **overrides):
        payload = {
            "action": "pronote_config",
            "pronote_url": "https://db.example/pronote/viescolaire.html?login=true",
            "pronote_username": "db-user",
            "pronote_password": PASSWORD,
            "pronote_space": "viescolaire",
            "pronote_account_pin": "1234",
            "pronote_device_name": "pretgo-test",
        }
        payload.update(overrides)
        return self.admin.post(
            "/admin/reglages", data=payload, follow_redirects=True
        )

    # ── Enregistrement et priorite des sources ─────────────────────────────

    def test_save_then_read_from_database(self):
        response = self._save()

        self.assertEqual(response.status_code, 200)
        config = pronote_config.load_db_config()
        self.assertIsNotNone(config)
        self.assertEqual(config.url, "https://db.example/pronote/viescolaire.html?login=true")
        self.assertEqual(config.username, "db-user")
        self.assertEqual(config.password, PASSWORD)
        self.assertEqual(config.space, "viescolaire")
        self.assertEqual(config.account_pin, "1234")
        self.assertEqual(config.device_name, "pretgo-test")
        self.assertEqual(config.source, "db")

    def test_database_takes_priority_over_environment(self):
        self._set_env()
        self._save()

        config = pronote_config.load_effective_config()

        self.assertIsNotNone(config)
        self.assertEqual(config.source, "db")
        self.assertEqual(config.username, "db-user")
        page = self.admin.get("/admin/reglages").get_data(as_text=True)
        self.assertIn("Base PretGo", page)
        self.assertIn("variables d&#39;environnement ne sont pas utilisées", page)

    def test_environment_is_used_as_fallback_when_database_is_empty(self):
        self._set_env()

        config = pronote_config.load_effective_config()

        self.assertIsNotNone(config)
        self.assertEqual(config.source, "env")
        self.assertEqual(config.username, "env-user")
        page = self.admin.get("/admin/reglages").get_data(as_text=True)
        self.assertIn("Variables d&#39;environnement (repli)", page)

    def test_environment_password_hint_requires_reentry(self):
        self._set_env()

        page = self.admin.get("/admin/reglages").get_data(as_text=True)

        self.assertIn("fourni par le .env", page)
        self.assertIn("saisissez-le à nouveau", page)
        self.assertNotIn("laisser vide pour conserver", page)
        self.assertNotIn("env-password", page)
        self.assertNotIn("PIN n'est pas réaffiché", page)

    def test_incomplete_database_falls_back_to_environment(self):
        database.set_setting(pronote_config.SETTING_URL, "https://partial.example")
        self._set_env()

        config = pronote_config.load_effective_config()

        self.assertIsNotNone(config)
        self.assertEqual(config.source, "env")
        self.assertEqual(config.username, "env-user")

    def test_existing_environment_instance_still_builds_its_config(self):
        self._set_env()
        with mock.patch.dict(
            os.environ,
            {pronote_config.ENV_URL: "https://legacy.example/pronote/viescolaire.html"},
        ):
            config = pronote_tournee._load_config()

        self.assertEqual(config.source, "env")
        self.assertEqual(config.url, "https://legacy.example/pronote/viescolaire.html")

    # ── Mot de passe jamais expose ─────────────────────────────────────────

    def test_password_is_never_rendered_in_the_settings_page(self):
        self._save()

        page = self.admin.get("/admin/reglages").get_data(as_text=True)

        self.assertNotIn(PASSWORD, page)
        self.assertIn("Un mot de passe est déjà enregistré", page)
        self.assertIn('name="pronote_password"', page)
        self.assertIn('value=""', page)

    def test_password_is_never_in_the_post_response(self):
        response = self._save()

        self.assertNotIn(PASSWORD, response.get_data(as_text=True))

    def test_blank_password_keeps_the_stored_one(self):
        self._save()
        self._save(
            pronote_password="",
            pronote_url="https://new.example/pronote/viescolaire.html",
        )

        config = pronote_config.load_db_config()
        self.assertIsNotNone(config)
        self.assertEqual(config.password, PASSWORD)
        self.assertEqual(config.url, "https://new.example/pronote/viescolaire.html")

    def test_blank_password_without_any_stored_password_is_refused(self):
        response = self._save(pronote_password="")

        self.assertIsNone(pronote_config.load_db_config())
        self.assertIn(
            "mot de passe est obligatoire", response.get_data(as_text=True)
        )

    def test_password_is_not_in_describe_sources_or_config_repr(self):
        self._save()

        display = pronote_config.describe_sources()
        config = pronote_config.load_db_config()

        self.assertNotIn("password", display)
        self.assertNotIn(PASSWORD, repr(config))
        self.assertNotIn("1234", repr(config))

    def test_api_errors_include_the_settings_link_without_secrets(self):
        self._save()
        from routes import api_pronote

        with mock.patch.object(
            api_pronote,
            "get_tournee",
            side_effect=tournee_service.TourneeUnavailable(
                "Pronote injoignable, tournée indisponible."
            ),
        ):
            response = self.client.get(
                "/api/fabsuite/tournee",
                headers={"Authorization": "Bearer jeton-settings-test"},
            )

        self.assertEqual(response.status_code, 503)
        payload = response.get_json()
        self.assertEqual(
            payload["config_url"], "/admin/reglages#section-pronote"
        )
        self.assertNotIn(PASSWORD, response.get_data(as_text=True))

    def test_tournee_error_offers_the_settings_link(self):
        from routes import tournee as tournee_route

        with mock.patch.object(
            tournee_route,
            "get_tournee",
            side_effect=tournee_service.TourneeUnavailable(
                "Pronote n'est pas configuré."
            ),
        ):
            response = self.admin.get("/tournee?date=2026-12-07&time=10:30")

        page = response.get_data(as_text=True)
        self.assertIn("/admin/reglages#section-pronote", page)
        self.assertIn("Configurer la connexion Pronote", page)

    # ── Test de connexion en lecture seule ─────────────────────────────────

    def _config(self, **overrides):
        payload = {
            "url": "https://db.example/pronote/viescolaire.html",
            "username": "db-user",
            "password": PASSWORD,
            "space": "viescolaire",
            "account_pin": "",
            "device_name": "",
            "source": "test",
        }
        payload.update(overrides)
        return pronote_config.PronoteConfig(**payload)

    def test_connection_success_with_injected_client(self):
        class FakeClient:
            classes = [object(), object()]

        result = pronote_connection_test.check_connection(
            self._config(),
            client_factory=lambda config: FakeClient(),
            menu_reader=lambda client: None,
        )

        self.assertTrue(result["ok"])
        self.assertEqual(result["code"], "ok")
        self.assertEqual(result["classes"], 2)

    def test_connection_refused_with_injected_error(self):
        marker = "secret-refus-interne-42"

        def factory(config):
            raise pronote_tournee.PronoteAuthError(marker)

        result = pronote_connection_test.check_connection(
            self._config(), client_factory=factory
        )

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], "identifiants_refuses")
        self.assertNotIn(marker, result["message"])

    def test_connection_unreachable_with_injected_error(self):
        marker = "secret-panne-interne-42"

        def factory(config):
            raise pronote_tournee.PronoteUnavailable(marker)

        result = pronote_connection_test.check_connection(
            self._config(), client_factory=factory
        )

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], "injoignable")
        self.assertNotIn(marker, result["message"])

    def test_unknown_space_is_reported_before_connecting(self):
        calls = []

        def factory(config):
            calls.append(config)
            return object()

        result = pronote_connection_test.check_connection(
            self._config(space="direction"), client_factory=factory
        )

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], "espace_inconnu")
        self.assertEqual(calls, [])

    def test_missing_menu_right_is_a_warning_not_a_failure(self):
        class FakeClient:
            classes = [object()]

        def reader(client):
            raise pronote_menus.MenusAccessDenied("refus")

        result = pronote_connection_test.check_connection(
            self._config(),
            client_factory=lambda config: FakeClient(),
            menu_reader=reader,
        )

        self.assertTrue(result["ok"])
        self.assertTrue(result["warning"])
        self.assertEqual(result["code"], "menu_forbidden")
        self.assertIn("consulter le menu", result["message"])

    def test_connection_timeout_is_bounded(self):
        def slow_factory(config):
            time.sleep(0.3)
            return object()

        started = time.monotonic()
        result = pronote_connection_test.check_connection(
            self._config(), client_factory=slow_factory, timeout=0.05
        )
        elapsed = time.monotonic() - started

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], "timeout")
        self.assertLess(elapsed, 0.25)

    def test_test_button_endpoint_saves_nothing(self):
        from routes import admin as admin_route

        with mock.patch.object(
            admin_route,
            "check_connection",
            return_value={"ok": True, "code": "ok", "message": "Connexion réussie"},
        ):
            response = self.admin.post(
                "/admin/reglages/pronote/test",
                data={
                    "pronote_url": "https://db.example/pronote/viescolaire.html",
                    "pronote_username": "db-user",
                    "pronote_password": PASSWORD,
                    "pronote_space": "viescolaire",
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["ok"])
        self.assertIsNone(pronote_config.load_db_config())
        self.assertNotIn(PASSWORD, response.get_data(as_text=True))

    def test_test_button_endpoint_returns_a_clear_invalid_config(self):
        response = self.admin.post(
            "/admin/reglages/pronote/test",
            data={
                "pronote_url": "",
                "pronote_username": "db-user",
                "pronote_password": PASSWORD,
                "pronote_space": "viescolaire",
            },
        )

        self.assertEqual(response.status_code, 400)
        payload = response.get_json()
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["code"], "url_manquante")

    # ── Acces reserve aux admins ───────────────────────────────────────────

    def test_settings_page_requires_login(self):
        response = self.client.get("/admin/reglages")

        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login", response.headers["Location"])

    def test_save_requires_login(self):
        response = self.client.post(
            "/admin/reglages",
            data={
                "action": "pronote_config",
                "pronote_url": "https://db.example/pronote/viescolaire.html",
                "pronote_username": "db-user",
                "pronote_password": PASSWORD,
                "pronote_space": "viescolaire",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertIsNone(pronote_config.load_db_config())

    def test_test_endpoint_requires_login(self):
        response = self.client.post(
            "/admin/reglages/pronote/test",
            data={
                "pronote_url": "https://db.example/pronote/viescolaire.html",
                "pronote_username": "db-user",
                "pronote_password": PASSWORD,
                "pronote_space": "viescolaire",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login", response.headers["Location"])


if __name__ == "__main__":
    unittest.main()
