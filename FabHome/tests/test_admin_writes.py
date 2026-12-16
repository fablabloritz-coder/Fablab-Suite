"""Tests FabHome : écritures réservées à l'admin, lectures publiques."""

import os
import shutil
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)


class _FakeResponse:
    def __init__(self, body=b"{}", status=200):
        self.body = body
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, size=-1):
        if size is None or size < 0:
            return self.body
        return self.body[:size]

    def getcode(self):
        return self.status


class FabHomeAdminWritesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="fabhome-writes-")
        cls._old_db = os.environ.get("FABHOME_DB")
        cls._old_data = os.environ.get("FABHOME_DATA")
        os.environ["FABHOME_DB"] = os.path.join(cls._tmpdir, "fabhome_writes.db")
        os.environ["FABHOME_DATA"] = cls._tmpdir

        import models as fabhome_models

        fabhome_models.DB_PATH = os.environ["FABHOME_DB"]
        fabhome_models.init_db()
        cls.models = fabhome_models

        import app as app_module
        from access_support import enable_auto_access
        enable_auto_access(app_module.app)

        app_module.app.config["TESTING"] = True
        cls.app = app_module.app
        cls.admin = app_module.app.test_client()
        with cls.admin.session_transaction() as session:
            session["admin_logged_in"] = True
            session["admin_username"] = "admin"
            session["admin_role"] = "admin"
        cls.service_id = fabhome_models.create_service(
            "Service test", "generic", "http://192.168.1.10", "secret")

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
        service = next(
            (s for s in self.models.get_services()
             if s["name"] == "Service test"),
            None)
        if service is None:
            self.service_id = self.models.create_service(
                "Service test", "generic", "http://192.168.1.10", "secret")
        else:
            self.service_id = service["id"]

    def test_ecritures_anonymes_refusees(self):
        client = self.app.test_client()
        writes = [
            ("post", "/api/profiles", {"name": "Anonyme"}),
            ("put", "/api/settings", {"title": "Anonyme"}),
            ("post", "/api/services", {"name": "Anonyme"}),
            ("delete", f"/api/services/{self.service_id}", None),
            ("post", "/api/suite/apps", {"url": "http://192.168.1.10"}),
            ("post", "/api/suite/test-url", {"url": "http://192.168.1.10"}),
            ("post", "/api/groups", {"name": "Anonyme"}),
            ("put", "/api/widgets",
             {"clock": {"enabled": False, "config": {}}}),
            ("post", "/api/pages", {"name": "Anonyme"}),
            ("post", "/api/links/reorder", {"group_id": 1, "order": []}),
            ("post", "/api/pages/reorder", {"order": []}),
            ("post", "/api/groups/1/move", {"grid_row": 0, "grid_col": 0}),
            ("post", "/api/grid-widgets/1/move",
             {"grid_row": 0, "grid_col": 0}),
        ]
        for method, path, payload in writes:
            with self.subTest(path=path):
                kwargs = {"json": payload} if payload is not None else {}
                response = getattr(client, method)(path, **kwargs)
                self.assertEqual(response.status_code, 401, path)

    def test_reorganisation_refusee_ne_change_pas_l_ordre(self):
        client = self.app.test_client()
        pages_avant = [(p["id"], p["sort_order"])
                       for p in self.models.get_pages(1)]
        groupes_avant = {
            g["id"]: g.get("sort_order")
            for g in self.models.get_groups()
        }
        client.post("/api/pages/reorder",
                    json={"order": list(reversed([p[0] for p in pages_avant]))})
        client.post("/api/links/reorder",
                    json={"group_id": 1, "order": []})
        client.post("/api/groups/1/move",
                    json={"grid_row": 0, "grid_col": 0})
        self.assertEqual(
            [(p["id"], p["sort_order"]) for p in self.models.get_pages(1)],
            pages_avant)
        self.assertEqual(
            {g["id"]: g.get("sort_order")
             for g in self.models.get_groups()},
            groupes_avant)

    def test_lecture_du_tableau_de_bord_publique(self):
        client = self.app.test_client()
        for path in ("/", "/tableau-de-bord", "/api/icons"):
            with self.subTest(path=path):
                self.assertEqual(client.get(path).status_code, 200, path)

    def test_switch_de_profil_reste_public(self):
        client = self.app.test_client()
        response = client.post("/api/profiles/switch", json={"profile_id": 1})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["ok"])

    def test_admin_peut_creer_modifier_et_supprimer(self):
        creation = self.admin.post(
            "/api/services",
            json={"name": "Service admin", "type": "generic",
                  "url": "http://192.168.1.11", "api_key": "cle"})
        self.assertEqual(creation.status_code, 201)
        service_id = creation.get_json()["id"]

        mise_a_jour = self.admin.put(
            "/api/settings", json={"title": "Titre admin"})
        self.assertEqual(mise_a_jour.status_code, 200)
        self.assertEqual(self.models.get_settings(1)["title"], "Titre admin")

        suppression = self.admin.delete(f"/api/services/{service_id}")
        self.assertEqual(suppression.status_code, 200)

    def test_proxy_service_reste_public(self):
        with patch("routes.api_services.urlopen",
                   return_value=_FakeResponse(b'{"ok": true}')):
            response = self.app.test_client().get(
                f"/api/services/{self.service_id}/proxy")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["ok"])

    def test_diagnostic_service_reserve_admin(self):
        client = self.app.test_client()
        self.assertEqual(
            client.get(f"/api/services/{self.service_id}/test").status_code,
            401)

        with patch("routes.api_services.socket.gethostbyname",
                   return_value="192.168.1.10"), \
                patch("routes.api_services.socket.create_connection",
                      return_value=MagicMock()), \
                patch("routes.api_services.urlopen",
                      return_value=_FakeResponse()):
            response = self.admin.get(
                f"/api/services/{self.service_id}/test")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["http_ok"])

    def test_cors_suite_supprime(self):
        response = self.app.test_client().get("/api/suite/apps")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("Access-Control-Allow-Origin", response.headers)


if __name__ == "__main__":
    unittest.main()
