"""Sauvegarde PretGo : les lignes encore dans le WAL sont incluses."""
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
import zipfile

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

import database  # noqa: E402
import utils  # noqa: E402


class BackupWalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="pretgo-backup-wal-")
        cls._orig = {
            "db": database.DATABASE_PATH,
            "data": database.DATA_DIR,
            "utils_db": utils.DATABASE_PATH,
            "backup": utils.BACKUP_DIR,
            "uploads": utils.UPLOAD_FOLDER,
            "documents": utils.DOCUMENTS_DIR,
        }

        database.DATA_DIR = cls._tmpdir
        database.DATABASE_PATH = os.path.join(cls._tmpdir, "test.db")
        database.init_db()

        utils.DATABASE_PATH = database.DATABASE_PATH
        utils.BACKUP_DIR = os.path.join(cls._tmpdir, "backups")
        utils.UPLOAD_FOLDER = os.path.join(cls._tmpdir, "uploads")
        utils.DOCUMENTS_DIR = os.path.join(cls._tmpdir, "documents")
        for dossier in (utils.BACKUP_DIR, utils.UPLOAD_FOLDER, utils.DOCUMENTS_DIR):
            os.makedirs(dossier, exist_ok=True)

    @classmethod
    def tearDownClass(cls):
        database.DATABASE_PATH = cls._orig["db"]
        database.DATA_DIR = cls._orig["data"]
        utils.DATABASE_PATH = cls._orig["utils_db"]
        utils.BACKUP_DIR = cls._orig["backup"]
        utils.UPLOAD_FOLDER = cls._orig["uploads"]
        utils.DOCUMENTS_DIR = cls._orig["documents"]
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def test_sauvegarde_contient_la_ligne_wal(self):
        conn = sqlite3.connect(utils.DATABASE_PATH)
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA wal_autocheckpoint=0")
            conn.execute("CREATE TABLE wal_probe (valeur TEXT)")
            conn.execute("INSERT INTO wal_probe (valeur) VALUES ('wal-only')")
            conn.commit()
            self.assertTrue(os.path.exists(utils.DATABASE_PATH + "-wal"))

            ok, message, path = utils.effectuer_backup(utils.BACKUP_DIR)
            self.assertTrue(ok, message)
            self.assertTrue(path and os.path.isfile(path))

            with zipfile.ZipFile(path) as archive:
                base_bytes = archive.read("gestion_prets.db")
            copie = os.path.join(self._tmpdir, "copie.db")
            with open(copie, "wb") as fichier:
                fichier.write(base_bytes)

            base = sqlite3.connect(copie)
            try:
                valeurs = [
                    ligne[0]
                    for ligne in base.execute("SELECT valeur FROM wal_probe")
                ]
            finally:
                base.close()
            self.assertEqual(valeurs, ["wal-only"])
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
