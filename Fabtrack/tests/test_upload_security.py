"""Fabtrack — les uploads sont vérifiés par leur contenu réel.

Un fichier HTML renommé ``.png`` doit être refusé et ne rien écrire sur le
disque, alors qu'une vraie image PNG reste acceptée.
"""

import io
import os
import shutil
import sys
import tempfile
import unittest

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

import app as app_module  # noqa: E402
import models  # noqa: E402
from routes import api_admin  # noqa: E402
from auth_support import access_headers  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


class UploadSecurityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._orig_data_dir = models.DATA_DIR
        cls._orig_db_path = models.DB_PATH
        cls._orig_upload = api_admin.UPLOAD_FOLDER
        cls._tmpdir = tempfile.mkdtemp(prefix="fabtrack-upload-security-")
        models.DATA_DIR = cls._tmpdir
        models.DB_PATH = os.path.join(cls._tmpdir, "fabtrack_test.db")
        api_admin.UPLOAD_FOLDER = os.path.join(cls._tmpdir, "uploads")
        os.makedirs(api_admin.UPLOAD_FOLDER, exist_ok=True)

        app_module.app.config.update(TESTING=True)
        app_module._db_initialized = True
        cls.client = app_module.app.test_client()
        with cls.client.session_transaction() as session:
            session["admin_logged_in"] = True
            session["admin_username"] = "admin"
            session["admin_role"] = "admin"

    @classmethod
    def tearDownClass(cls):
        models.DATA_DIR = cls._orig_data_dir
        models.DB_PATH = cls._orig_db_path
        api_admin.UPLOAD_FOLDER = cls._orig_upload
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        if os.path.exists(models.DB_PATH):
            os.remove(models.DB_PATH)
        models.init_db()

    def _post(self, path, content, filename):
        return self.client.post(
            path,
            data={"file": (io.BytesIO(content), filename), "entity": "general"},
            content_type="multipart/form-data",
            headers=access_headers(
                app_module.app, "fabtrack.image.library"
            ),
        )

    def test_html_renamed_as_png_is_refused(self):
        before = set(os.listdir(api_admin.UPLOAD_FOLDER))
        response = self._post(
            "/api/upload-image", b"<html><script>alert(1)</script>", "photo.png"
        )
        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(set(os.listdir(api_admin.UPLOAD_FOLDER)), before)

    def test_image_library_also_refuses_fake_content(self):
        response = self._post(
            "/api/image-library/upload", b"<?php echo 1;", "photo.jpg"
        )
        self.assertEqual(response.status_code, 400, response.data)

    def test_real_png_is_accepted(self):
        response = self._post("/api/upload-image", PNG, "photo.png")
        self.assertEqual(response.status_code, 200, response.data)
        body = response.get_json()
        self.assertTrue(body.get("success"), body)
        self.assertTrue(body.get("path", "").startswith("/static/uploads/"))


if __name__ == "__main__":
    unittest.main()
