"""Sauvegardes Fabtrack : les lignes encore dans le WAL sont incluses."""
import os
import shutil
import sqlite3
import tempfile
import unittest
import zipfile

import app as app_module
import models
from routes import api_admin


class BackupWalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._orig_data_dir = models.DATA_DIR
        cls._orig_db_path = models.DB_PATH
        cls._tmpdir = tempfile.mkdtemp(prefix="fabtrack-backup-wal-")

        models.DATA_DIR = cls._tmpdir
        models.DB_PATH = os.path.join(cls._tmpdir, "fabtrack_test.db")
        models.init_db()
        models.apply_starter_pack("empty")

        app_module.app.config.update(TESTING=True)
        app_module._db_initialized = True
        cls.app = app_module.app

    @classmethod
    def tearDownClass(cls):
        models.DATA_DIR = cls._orig_data_dir
        models.DB_PATH = cls._orig_db_path
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        self.client = self.app.test_client()
        with self.client.session_transaction() as session:
            session["admin_logged_in"] = True

    def _ouvrir_wal(self, nom):
        conn = sqlite3.connect(models.DB_PATH)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA wal_autocheckpoint=0")
        conn.execute(
            "INSERT INTO preparateurs (nom, actif) VALUES (?, 1)", (nom,)
        )
        conn.commit()
        self.assertTrue(os.path.exists(models.DB_PATH + "-wal"))
        return conn

    @staticmethod
    def _noms_backup(path):
        if zipfile.is_zipfile(path):
            with zipfile.ZipFile(path) as zf:
                fd, tmp_db = tempfile.mkstemp(suffix=".db")
                os.close(fd)
                try:
                    with open(tmp_db, "wb") as dst:
                        dst.write(zf.read("fabtrack.db"))
                    conn = sqlite3.connect(tmp_db)
                    try:
                        return [ligne[0] for ligne in conn.execute("SELECT nom FROM preparateurs")]
                    finally:
                        conn.close()
                finally:
                    os.remove(tmp_db)
        conn = sqlite3.connect(path)
        try:
            return [ligne[0] for ligne in conn.execute("SELECT nom FROM preparateurs")]
        finally:
            conn.close()

    def test_sauvegarde_manuelle_contient_la_ligne_wal(self):
        conn = self._ouvrir_wal("WAL Back manuel")
        try:
            filename = api_admin._create_backup("test_wal")
            self.assertTrue(filename)
            path = os.path.join(api_admin._get_backup_folder(), filename)
            self.assertIn("WAL Back manuel", self._noms_backup(path))
        finally:
            conn.close()

    def test_export_courant_contient_la_ligne_wal(self):
        conn = self._ouvrir_wal("WAL Back export")
        try:
            response = self.client.get("/api/backup/export-current")
            self.assertEqual(response.status_code, 200)
            path = os.path.join(self._tmpdir, "export.fabtrack")
            with open(path, "wb") as fichier:
                fichier.write(response.data)
            response.close()
            self.assertIn("WAL Back export", self._noms_backup(path))
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
