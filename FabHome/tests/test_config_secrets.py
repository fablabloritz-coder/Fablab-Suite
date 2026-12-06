"""Tests FabHome : les secrets ne sortent ni des pages ni des exports anonymes."""

import io
import os
import shutil
import sys
import tempfile
import unittest

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

CALDAV_SECRET = "caldav-secret-8f3a1c"
API_SECRET = "api-secret-51d9be"


class FabHomeConfigSecretsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="fabhome-secrets-")
        cls._old_db = os.environ.get("FABHOME_DB")
        cls._old_data = os.environ.get("FABHOME_DATA")
        os.environ["FABHOME_DB"] = os.path.join(cls._tmpdir, "fabhome_secrets.db")
        os.environ["FABHOME_DATA"] = cls._tmpdir

        import models as fabhome_models

        fabhome_models.DB_PATH = os.environ["FABHOME_DB"]
        fabhome_models.init_db()
        cls.models = fabhome_models

        import app as app_module

        app_module.app.config["TESTING"] = True
        cls.app = app_module.app
        cls.audit_path = app_module.app.extensions["fabsuite_audit"].path
        cls.admin = app_module.app.test_client()
        with cls.admin.session_transaction() as session:
            session["admin_logged_in"] = True
            session["admin_username"] = "admin"
            session["admin_role"] = "admin"

    @classmethod
    def tearDownClass(cls):
        for key, value in (("FABHOME_DB", cls._old_db),
                           ("FABHOME_DATA", cls._old_data)):
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        self.models.update_setting("caldav_password", CALDAV_SECRET, 1)
        service = next(
            (s for s in self.models.get_services()
             if s["name"] == "Service secret"),
            None)
        if service is None:
            self.service_id = self.models.create_service(
                "Service secret", "generic", "http://service.test", API_SECRET)
        else:
            self.service_id = service["id"]
            self.models.update_service(
                self.service_id, "Service secret", "generic",
                "http://service.test", API_SECRET)

    def test_tableau_de_bord_anonyme_ne_divulgue_aucun_secret(self):
        client = self.app.test_client()
        response = client.get("/tableau-de-bord")
        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        self.assertNotIn(CALDAV_SECRET, body)
        self.assertNotIn(API_SECRET, body)
        self.assertIn('"has_caldav_password": true', body)
        self.assertIn('"has_api_key": true', body)

    def test_export_anonyme_refuse(self):
        response = self.app.test_client().get("/api/config/export")
        self.assertEqual(response.status_code, 401)
        body = response.get_data(as_text=True)
        self.assertNotIn(CALDAV_SECRET, body)
        self.assertNotIn(API_SECRET, body)

    def test_export_admin_masque_les_secrets_par_defaut(self):
        response = self.admin.get("/api/config/export")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers.get("Cache-Control"), "no-store")
        payload = response.get_json()
        self.assertNotIn("caldav_password", payload["settings"])
        self.assertTrue(all("api_key" not in s for s in payload["services"]))
        body = response.get_data(as_text=True)
        self.assertNotIn(CALDAV_SECRET, body)
        self.assertNotIn(API_SECRET, body)

    def test_export_avec_secrets_reserve_admin_et_audite(self):
        response = self.admin.get("/api/config/export?include_secrets=1")
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["settings"]["caldav_password"], CALDAV_SECRET)
        service = next(
            s for s in payload["services"] if s["id"] == self.service_id)
        self.assertEqual(service["api_key"], API_SECRET)
        with open(self.audit_path, encoding="utf-8") as handle:
            audit = handle.read()
        self.assertIn("config_export_secrets", audit)

    def test_import_anonyme_refuse(self):
        response = self.app.test_client().post(
            "/api/config/import", json={"settings": {}})
        self.assertEqual(response.status_code, 401)

    def test_import_export_masque_conserve_les_secrets(self):
        exported = self.admin.get("/api/config/export").get_json()
        response = self.admin.post("/api/config/import", json=exported)
        self.assertEqual(response.status_code, 200)

        settings = self.models.get_settings(1)
        self.assertEqual(settings["caldav_password"], CALDAV_SECRET)
        service = next(
            s for s in self.models.get_services()
            if s["name"] == "Service secret")
        self.assertEqual(service["api_key"], API_SECRET)

    def test_creation_service_anonyme_refusee(self):
        response = self.app.test_client().post(
            "/api/services", json={"name": "Anonyme"})
        self.assertEqual(response.status_code, 401)

    def test_service_sans_cle_conserve_puis_clear_efface(self):
        body = {
            "name": "Service secret",
            "type": "generic",
            "url": "http://service.test",
            "api_key": "",
        }
        response = self.admin.put(
            f"/api/services/{self.service_id}", json=body)
        self.assertEqual(response.status_code, 200)
        service = next(
            s for s in self.models.get_services() if s["id"] == self.service_id)
        self.assertEqual(service["api_key"], API_SECRET)

        body["clear_api_key"] = True
        response = self.admin.put(
            f"/api/services/{self.service_id}", json=body)
        self.assertEqual(response.status_code, 200)
        service = next(
            s for s in self.models.get_services() if s["id"] == self.service_id)
        self.assertEqual(service["api_key"], "")

    def test_settings_mot_de_passe_vide_conserve_puis_clear_efface(self):
        response = self.admin.put("/api/settings", json={"caldav_password": ""})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            self.models.get_settings(1)["caldav_password"], CALDAV_SECRET)

        response = self.admin.put(
            "/api/settings", json={"clear_caldav_password": True})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.models.get_settings(1)["caldav_password"], "")

    def test_uploads_anonymes_refuses(self):
        client = self.app.test_client()
        response = client.post(
            "/api/upload/icon",
            data={"file": (io.BytesIO(b"x"), "icone.png")},
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(
            client.delete("/api/icons/inconnue.png").status_code, 401)
        self.assertEqual(
            client.post("/api/upload/background").status_code, 401)


if __name__ == "__main__":
    unittest.main()
