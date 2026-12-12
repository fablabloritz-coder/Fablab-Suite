"""Création de mission idempotente : une soumission ne crée qu'une mission.

Régression bêta : après une reconnexion, un second clic sur « Enregistrer »
créait une mission de plus. Le client envoie un jeton de soumission stable ;
le serveur doit renvoyer la mission déjà créée au lieu d'insérer un doublon.
"""
import os
import shutil
import sqlite3
import tempfile
import unittest

import app as app_module
import models
from auth_support import login_admin


class MissionIdempotenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._orig_data_dir = models.DATA_DIR
        cls._orig_db_path = models.DB_PATH
        cls._tmpdir = tempfile.mkdtemp(prefix="fabtrack-idempotence-")
        models.DATA_DIR = cls._tmpdir
        models.DB_PATH = os.path.join(cls._tmpdir, "fabtrack_test.db")
        models.init_db()
        app_module.app.config.update(TESTING=True)
        app_module._db_initialized = True
        cls.client = app_module.app.test_client()
        login_admin(cls.client)

    @classmethod
    def tearDownClass(cls):
        models.DATA_DIR = cls._orig_data_dir
        models.DB_PATH = cls._orig_db_path
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def _count(self):
        db = models.get_db()
        try:
            return db.execute("SELECT COUNT(*) AS n FROM missions").fetchone()["n"]
        finally:
            db.close()

    def test_meme_soumission_ne_cree_qu_une_mission(self):
        payload = {
            "titre": "Réparer la découpeuse",
            "description": "Courroie à remplacer",
            "request_token": "soumission-test-0001",
        }
        avant = self._count()

        premier = self.client.post("/missions/api/create", json=payload)
        self.assertEqual(premier.status_code, 201, premier.data)
        mission_id = premier.get_json()["data"]["id"]
        self.assertEqual(self._count(), avant + 1)

        second = self.client.post("/missions/api/create", json=payload)
        self.assertEqual(second.status_code, 200, second.data)
        self.assertEqual(second.get_json()["data"]["id"], mission_id)
        self.assertEqual(self._count(), avant + 1)
        # Le jeton interne ne sort pas dans l'API publique.
        self.assertNotIn("request_token", premier.get_json()["data"])
        liste = self.client.get("/missions/api/list").get_json()["data"]
        self.assertTrue(all("request_token" not in m for m in liste))

    def test_migration_ajoute_le_jeton_et_l_index_unique(self):
        conn = sqlite3.connect(":memory:")
        try:
            conn.execute(
                "CREATE TABLE missions (id INTEGER PRIMARY KEY, titre TEXT NOT NULL)"
            )
            models._ensure_missions_idempotence_schema(conn)
            colonnes = [r[1] for r in conn.execute("PRAGMA table_info(missions)")]
            self.assertIn("request_token", colonnes)
            index = conn.execute(
                "SELECT sql FROM sqlite_master WHERE type='index' "
                "AND name='idx_missions_request_token'"
            ).fetchone()
            self.assertIsNotNone(index)
            self.assertIn("UNIQUE", index[0].upper())

            conn.execute(
                "INSERT INTO missions (titre, request_token) VALUES ('A', 'jeton')"
            )
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO missions (titre, request_token) VALUES ('B', 'jeton')"
                )
        finally:
            conn.close()

    def test_jetons_differents_creent_deux_missions(self):
        avant = self._count()
        for jeton in ("soumission-test-0002", "soumission-test-0003"):
            response = self.client.post(
                "/missions/api/create",
                json={"titre": "Mission distincte", "request_token": jeton},
            )
            self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(self._count(), avant + 2)


if __name__ == "__main__":
    unittest.main()
