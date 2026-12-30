"""Tests de la sauvegarde et de la restauration complete.

L'archive doit etre autonome (base + uploads + manifeste + SHA256), la
restauration doit remettre la base et les scans, et refuser une archive
corrompue ou provenant d'un schema plus recent sans toucher aux donnees.
"""
import hashlib
import io
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

_MODULE_TMP = tempfile.mkdtemp(prefix="fabinventory-backup-")
os.environ["DB_PATH"] = os.path.join(_MODULE_TMP, "test.db")
os.environ["UPLOAD_FOLDER"] = os.path.join(_MODULE_TMP, "uploads")
os.environ["SECRET_KEY"] = "tests"

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

from tests.support import login_admin, reset_temp_db  # noqa: E402
from app import (  # noqa: E402
    APP_VERSION,
    BACKUP_FORMAT,
    SCHEMA_VERSION,
    app,
    get_db,
    init_db,
)

from tests.access_support import enable_auto_access  # noqa: E402
enable_auto_access(
    app, {"admin_settings": "fabinventory.admin.space"}
)


def _inventory_html(pc_name="PC-BACKUP", scan_date="28/11/2026 10:00"):
    payload = {
        "pcName": pc_name,
        "date": scan_date,
        "software": [
            {
                "n": "Firefox",
                "v": "128",
                "e": "Mozilla",
                "d": scan_date,
                "s": 1,
                "src": "Registre",
            }
        ],
    }
    return (
        '<html><body><span class="label">OS</span><span>Windows 11</span>'
        '<script id="inventoryData" type="application/json">'
        f"{json.dumps(payload)}"
        "</script></body></html>"
    )


class BackupRestoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config.update(TESTING=True)

    def setUp(self):
        self.client = app.test_client()
        upload_dir = os.environ["UPLOAD_FOLDER"]
        if os.path.isdir(upload_dir):
            shutil.rmtree(upload_dir)
        os.makedirs(upload_dir, exist_ok=True)
        with app.app_context():
            reset_temp_db(init_db)
        login_admin(self.client)

    def _upload(self):
        response = self.client.post(
            "/upload",
            data={
                "file": (
                    io.BytesIO(_inventory_html().encode("utf-8")),
                    "scan.html",
                )
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 302)

    def _download(self):
        response = self.client.get("/admin/backup/download")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "application/zip")
        return response

    def _archive_parts(self, response):
        with zipfile.ZipFile(io.BytesIO(response.data)) as archive:
            manifest = json.loads(archive.read("manifest.json"))
            db_bytes = archive.read("fabinventory.db")
        return manifest, db_bytes

    def test_download_includes_wal_rows(self):
        conn = sqlite3.connect(os.environ["DB_PATH"])
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA wal_autocheckpoint=0")
            conn.execute("CREATE TABLE wal_probe (valeur TEXT)")
            conn.execute("INSERT INTO wal_probe (valeur) VALUES ('wal-only')")
            conn.commit()
            self.assertTrue(os.path.exists(os.environ["DB_PATH"] + "-wal"))

            response = self._download()
            with zipfile.ZipFile(io.BytesIO(response.data)) as archive:
                db_bytes = archive.read("fabinventory.db")

            copie = os.path.join(_MODULE_TMP, "wal-copy.db")
            with open(copie, "wb") as fichier:
                fichier.write(db_bytes)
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

    def _rebuild(self, manifest, db_bytes):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("manifest.json", json.dumps(manifest))
            archive.writestr("fabinventory.db", db_bytes)
        return buffer.getvalue()

    def _restore(self, content, follow_redirects=True):
        return self.client.post(
            "/admin/backup/restore",
            data={
                "archive": (io.BytesIO(content), "sauvegarde.zip"),
                "confirm_restore": "1",
            },
            content_type="multipart/form-data",
            follow_redirects=follow_redirects,
        )

    def _counts(self):
        with app.app_context():
            db = get_db()
            return (
                db.execute("SELECT COUNT(*) AS c FROM masters").fetchone()["c"],
                db.execute("SELECT COUNT(*) AS c FROM snapshots").fetchone()["c"],
            )

    # ── archive ──────────────────────────────────────────────────────────────

    def test_page_et_archive_contiennent_manifeste_et_sha256(self):
        self._upload()

        page = self.client.get("/admin/backup").get_data(as_text=True)
        self.assertIn("Sauvegarde et restauration", page)
        self.assertIn("Télécharger la sauvegarde", page)

        response = self._download()
        self.assertIn(
            "FabInventory-backup-", response.headers["Content-Disposition"]
        )
        manifest, db_bytes = self._archive_parts(response)
        self.assertEqual(manifest["format"], BACKUP_FORMAT)
        self.assertEqual(manifest["app_version"], APP_VERSION)
        self.assertEqual(manifest["schema_version"], SCHEMA_VERSION)
        self.assertEqual(
            manifest["db_sha256"], hashlib.sha256(db_bytes).hexdigest()
        )
        self.assertEqual(manifest["counts"]["masters"], 1)
        self.assertEqual(manifest["counts"]["snapshots"], 1)

        with app.app_context():
            db = get_db()
            last = db.execute(
                "SELECT value FROM app_meta WHERE key = 'last_backup_at'"
            ).fetchone()
            self.assertIsNotNone(last)
            self.assertTrue(last["value"])

        body = self.client.get("/sante").get_data(as_text=True)
        self.assertNotIn("Aucune sauvegarde complète enregistrée", body)

    # ── restauration ─────────────────────────────────────────────────────────

    def test_restauration_accepte_une_archive_plus_grosse_que_la_limite_globale(self):
        self.assertEqual(app.config["MAX_CONTENT_LENGTH"], 32 * 1024 * 1024)
        self._upload()
        response = self._download()
        with zipfile.ZipFile(io.BytesIO(response.data)) as archive:
            manifest = json.loads(archive.read("manifest.json"))
            db_bytes = archive.read("fabinventory.db")

        # 33 Mio de contenu deja compresse : le ZIP depasse la limite globale
        # de 32 Mo des imports de scans. La route de restauration doit accepter
        # cette taille et restaurer le fichier d'upload.
        big_payload = os.urandom(33 * 1024 * 1024)
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as archive:
            archive.writestr("manifest.json", json.dumps(manifest))
            archive.writestr("fabinventory.db", db_bytes)
            archive.writestr("uploads/gros-test.bin", big_payload)
        content = buffer.getvalue()
        self.assertGreater(len(content), 32 * 1024 * 1024)

        restored = self._restore(content)
        self.assertEqual(restored.status_code, 200)
        self.assertIn("Sauvegarde restauree", restored.get_data(as_text=True))

        restored_file = os.path.join(
            os.environ["UPLOAD_FOLDER"], "gros-test.bin"
        )
        self.assertTrue(os.path.exists(restored_file))
        self.assertEqual(os.path.getsize(restored_file), len(big_payload))

    def test_echec_des_uploads_laisse_la_base_restauree(self):
        self._upload()
        response = self._download()

        with mock.patch("app._swap_uploads", side_effect=OSError("disque plein")):
            restored = self._restore(response.data)

        self.assertEqual(restored.status_code, 200)
        body = restored.get_data(as_text=True)
        self.assertIn("Base restauree", body)
        self.assertIn("uploads", body)
        self.assertIn("disque plein", body)
        self.assertEqual(self._counts(), (1, 1))

    def test_restauration_reinstalle_la_base_et_les_scans(self):
        self._upload()
        os.makedirs(os.environ["UPLOAD_FOLDER"], exist_ok=True)
        upload_proof = os.path.join(
            os.environ["UPLOAD_FOLDER"], "preuve-upload.txt"
        )
        with open(upload_proof, "w", encoding="utf-8") as handle:
            handle.write("contenu du fichier d'upload")

        response = self._download()
        with zipfile.ZipFile(io.BytesIO(response.data)) as archive:
            self.assertIn("uploads/preuve-upload.txt", archive.namelist())
        os.remove(upload_proof)

        with app.app_context():
            db = get_db()
            master_id = db.execute("SELECT id FROM masters").fetchone()["id"]
            db.execute("DELETE FROM masters WHERE id = ?", (master_id,))
            db.commit()
        self.assertEqual(self._counts(), (0, 0))

        restored = self._restore(response.data)
        self.assertEqual(restored.status_code, 200)
        self.assertIn("Sauvegarde restauree", restored.get_data(as_text=True))
        self.assertEqual(self._counts(), (1, 1))

        with app.app_context():
            db = get_db()
            master = db.execute("SELECT pc_name FROM masters").fetchone()
            self.assertEqual(master["pc_name"], "PC-BACKUP")

        self.assertTrue(os.path.exists(upload_proof))
        with open(upload_proof, "r", encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "contenu du fichier d'upload")

        safety_files = [
            name
            for name in os.listdir(os.path.dirname(os.environ["DB_PATH"]))
            if name.startswith("fabinventory-before-restore-")
        ]
        self.assertTrue(safety_files)

    # ── refus sans ecriture ──────────────────────────────────────────────────

    def test_archive_vide_refusee_sans_toucher_la_base(self):
        self._upload()
        restored = self._restore(b"")
        self.assertEqual(restored.status_code, 200)
        self.assertIn("pas une archive ZIP valide", restored.get_data(as_text=True))
        self.assertEqual(self._counts(), (1, 1))

    def test_archive_corrompue_refusee_sans_toucher_la_base(self):
        self._upload()
        response = self._download()
        manifest, db_bytes = self._archive_parts(response)
        corrupted = bytearray(db_bytes)
        corrupted[100] ^= 0xFF
        # Le manifeste garde l'empreinte d'origine : la verification doit refuser.
        archive = self._rebuild(manifest, bytes(corrupted))

        restored = self._restore(archive)
        self.assertEqual(restored.status_code, 200)
        self.assertIn("SHA256", restored.get_data(as_text=True))
        self.assertEqual(self._counts(), (1, 1))

    def test_archive_avec_chemin_traversant_est_refusee(self):
        self._upload()
        response = self._download()
        manifest, db_bytes = self._archive_parts(response)
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("manifest.json", json.dumps(manifest))
            archive.writestr("fabinventory.db", db_bytes)
            archive.writestr("uploads/../evasion.txt", b"x")

        restored = self._restore(buffer.getvalue())
        self.assertEqual(restored.status_code, 200)
        self.assertIn("chemin non autorise", restored.get_data(as_text=True))
        escaped = os.path.join(
            os.path.dirname(os.environ["UPLOAD_FOLDER"]), "evasion.txt"
        )
        self.assertFalse(os.path.exists(escaped))
        self.assertEqual(self._counts(), (1, 1))

    def test_archive_v1_avec_manifest_uploads_reste_compatible(self):
        self._upload()
        response = self._download()
        manifest, db_bytes = self._archive_parts(response)

        # Ancien manifeste v1 : la liste uploads existait mais n'etait jamais
        # utilisee par la restauration. Le nouveau chemin doit l'ignorer et
        # restaurer les fichiers presents sous uploads/.
        manifest["uploads"] = ["ancien-fichier.txt"]
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("manifest.json", json.dumps(manifest))
            archive.writestr("fabinventory.db", db_bytes)
            archive.writestr("uploads/ancien-fichier.txt", b"archive v1")

        restored = self._restore(buffer.getvalue())
        self.assertEqual(restored.status_code, 200)
        self.assertIn("Sauvegarde restauree", restored.get_data(as_text=True))
        old_file = os.path.join(
            os.environ["UPLOAD_FOLDER"], "ancien-fichier.txt"
        )
        self.assertTrue(os.path.exists(old_file))
        with open(old_file, "rb") as handle:
            self.assertEqual(handle.read(), b"archive v1")
        self.assertEqual(self._counts(), (1, 1))

    def test_schema_plus_recent_refuse_sans_toucher_la_base(self):
        self._upload()
        response = self._download()
        manifest, db_bytes = self._archive_parts(response)
        manifest["schema_version"] = SCHEMA_VERSION + 1
        archive = self._rebuild(manifest, db_bytes)

        restored = self._restore(archive)
        self.assertEqual(restored.status_code, 200)
        self.assertIn("plus recente", restored.get_data(as_text=True))
        self.assertEqual(self._counts(), (1, 1))

    def test_role_inconnu_ne_peut_pas_sauvegarder_ni_restaurer(self):
        with self.client.session_transaction() as session:
            session["admin_role"] = "inconnu"

        self.assertEqual(self.client.get("/admin/backup").status_code, 403)
        self.assertEqual(
            self.client.get("/admin/backup/download").status_code, 403
        )

    # ── sante ────────────────────────────────────────────────────────────────

    def test_sante_signale_l_absence_de_sauvegarde(self):
        body = self.client.get("/sante").get_data(as_text=True)
        self.assertIn("Aucune sauvegarde complète enregistrée", body)
        self.assertIn("/admin/backup", body)


if __name__ == "__main__":
    unittest.main()
