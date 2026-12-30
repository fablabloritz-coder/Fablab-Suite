"""Non-régression du socle fabsuite_core : limites, erreurs et reprises.

Couvre le client HTTP mutualisé (réponses JSON non-objet, JSON invalide,
nouvel essai après erreur HTTP), la copie SQLite cohérente (WAL, source
absente), le suivi de schéma idempotent et la priorité des paramètres.
Aucun accès réseau réel : urlopen et fetch_json sont simulés.
"""

from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "FabHome"))

# Les cinq copies identiques de fabsuite_core sont contrôlées par contract_fabsuite.
from fabsuite_core import config, http_client, schema, sqlite_backup  # noqa: E402


class _FakeResponse:
    def __init__(self, body: bytes):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.body


class HttpClientLimitesTests(unittest.TestCase):
    def test_check_health_refuse_toute_reponse_json_non_objet(self):
        for valeur in (["ok"], "ok", 1, True, {"status": "ko"}, None):
            with self.subTest(valeur=valeur), mock.patch.object(
                http_client, "fetch_json", return_value=valeur
            ):
                self.assertFalse(http_client.check_health("http://app.test"))

        with mock.patch.object(
            http_client, "fetch_json", return_value={"status": "ok"}
        ):
            self.assertTrue(http_client.check_health("http://app.test"))

    def test_fetch_notifications_ignore_une_reponse_non_objet(self):
        for valeur in (
            42, ["a"], "texte", {"notifications": []},
            {"notifications": "texte"}, {"notifications": {"a": 1}}, None,
        ):
            with self.subTest(valeur=valeur), mock.patch.object(
                http_client, "fetch_json", return_value=valeur
            ):
                self.assertEqual(
                    http_client.fetch_notifications("http://app.test"), []
                )

        with mock.patch.object(
            http_client, "fetch_json",
            return_value={"notifications": [{"message": "ok"}]},
        ):
            self.assertEqual(
                http_client.fetch_notifications("http://app.test"),
                [{"message": "ok"}],
            )

    def test_fetch_json_json_invalide_sans_nouvel_essai(self):
        with mock.patch.object(
            http_client, "urlopen", return_value=_FakeResponse(b"{tronque")
        ) as urlopen:
            self.assertIsNone(http_client.fetch_json("http://app.test", retries=2))
        self.assertEqual(urlopen.call_count, 1)

    def test_fetch_json_reessaie_apres_erreur_http(self):
        erreur = HTTPError("http://app.test", 503, "Indisponible", {}, None)
        with mock.patch.object(
            http_client, "urlopen", side_effect=erreur
        ) as urlopen:
            self.assertIsNone(http_client.fetch_json("http://app.test", retries=2))
        self.assertEqual(urlopen.call_count, 3)

    def test_fetch_json_reussit_au_retour(self):
        with mock.patch.object(
            http_client, "urlopen",
            return_value=_FakeResponse(b'{"status": "ok"}'),
        ):
            self.assertEqual(
                http_client.fetch_json("http://app.test"),
                {"status": "ok"},
            )


class SqliteBackupLimitesTests(unittest.TestCase):
    def test_copie_coherente_emporte_les_lignes_wal(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source.db"
            destination = Path(tmp) / "copie.db"
            conn = sqlite3.connect(source)
            try:
                conn.execute("PRAGMA journal_mode=WAL")
                conn.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, texte TEXT)")
                conn.execute("INSERT INTO notes (texte) VALUES ('ligne wal accentuée')")
                conn.commit()
                sqlite_backup.copie_coherente(source, destination)
            finally:
                conn.close()

            copie = sqlite3.connect(destination)
            try:
                self.assertEqual(
                    copie.execute("SELECT texte FROM notes").fetchall(),
                    [("ligne wal accentuée",)],
                )
                self.assertEqual(
                    copie.execute("PRAGMA integrity_check").fetchone()[0], "ok"
                )
            finally:
                copie.close()

    def test_copie_coherente_source_absente_leve_file_not_found(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(FileNotFoundError):
                sqlite_backup.copie_coherente(
                    Path(tmp) / "absente.db", Path(tmp) / "copie.db"
                )


class SchemaConfigLimitesTests(unittest.TestCase):
    def test_stamp_schema_version_est_idempotent(self):
        db = sqlite3.connect(":memory:")
        try:
            self.assertEqual(
                schema.stamp_schema_version(db, "Test", 3, "init"),
                (0, 3, True),
            )
            self.assertEqual(
                schema.stamp_schema_version(db, "Test", 3, "init"),
                (3, 3, False),
            )
            lignes = db.execute(
                "SELECT app_name, version, label FROM schema_migrations"
            ).fetchall()
            self.assertEqual(lignes, [("Test", 3, "init")])
            self.assertEqual(schema.assert_min_schema_version(db, 3, "Test"), 3)
            with self.assertRaises(RuntimeError):
                schema.assert_min_schema_version(db, 4, "Test")
        finally:
            db.close()

    def test_get_param_priorite_env_puis_base_puis_defaut(self):
        env_key = "FABSUITE_TEST_PARAM_9COULEUR"
        db = sqlite3.connect(":memory:")
        try:
            config.ensure_parametres_table(db)
            config.set_param(db, "couleur", "#111111")
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop(env_key, None)
                self.assertEqual(
                    config.get_param(db, "couleur", default="#000000"),
                    "#111111",
                )
                self.assertEqual(
                    config.get_param(db, "absente", default="defaut"),
                    "defaut",
                )
                os.environ[env_key] = "env"
                self.assertEqual(
                    config.get_param(
                        db, "couleur", default="#000000", env_prefix="FABSUITE_TEST_PARAM_9"
                    ),
                    "env",
                )
                config.set_param(db, "vide", None)
                self.assertIsNone(config.get_param(db, "vide"))
        finally:
            db.close()

    def test_debug_enabled_seulement_avec_valeur_un(self):
        self.assertTrue(config.debug_enabled({"FLASK_DEBUG": "1"}))
        for valeur in ("true", "oui", "0", "", "1 "):
            with self.subTest(valeur=valeur):
                self.assertFalse(config.debug_enabled({"FLASK_DEBUG": valeur}))
        self.assertFalse(config.debug_enabled({}))


if __name__ == "__main__":
    unittest.main()
