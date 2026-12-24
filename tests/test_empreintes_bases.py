"""Tests du script d'empreintes avant/apres bascule (scripts/empreintes_bases.py)."""

import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "empreintes_bases.py"


def _base(chemin, lignes):
    chemin.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(chemin)
    try:
        conn.execute("CREATE TABLE IF NOT EXISTS fiches (id INTEGER PRIMARY KEY, nom TEXT)")
        conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER)")
        conn.executemany("INSERT INTO fiches (nom) VALUES (?)", [(n,) for n in lignes])
        conn.execute("INSERT INTO schema_migrations (version) VALUES (1)")
        conn.commit()
    finally:
        conn.close()


def _relever(env_file, dossier, sortie):
    proc = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "relever",
            "--install-dir",
            str(dossier),
            "--env-file",
            str(env_file),
            "--sortie",
            str(sortie),
        ],
        capture_output=True,
        text=True,
    )
    return proc


class EmpreintesBasesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.avant = self.root / "avant.json"
        self.apres = self.root / "apres.json"

    def tearDown(self):
        self.tmp.cleanup()

    def _ecrire_env(self, base):
        env = self.root / "suite.env"
        env.write_text(
            "\n".join(
                [
                    f"FABHOME_DATA_PATH={base / 'FabHome' / 'data'}",
                    f"FABHOME_ICONS_PATH={base / 'FabHome' / 'icons'}",
                    f"FABTRACK_DATA_PATH={base / 'Fabtrack' / 'docker-data' / 'data'}",
                    f"FABTRACK_UPLOADS_PATH={base / 'Fabtrack' / 'docker-data' / 'uploads'}",
                    f"PRETGO_DATA_PATH={base / 'PretGo' / 'docker-data' / 'data'}",
                    f"PRETGO_UPLOADS_PATH={base / 'PretGo' / 'docker-data' / 'uploads' / 'materiel'}",
                    f"FABBOARD_DATA_PATH={base / 'FabBoard' / 'docker-data' / 'data'}",
                    f"FABBOARD_UPLOADS_PATH={base / 'FabBoard' / 'docker-data' / 'uploads'}",
                    f"FABINVENTORY_DATA_PATH={base / 'FabInventory' / 'docker-data' / 'data'}",
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        self.env = env
        return env

    def _comparer(self):
        return subprocess.run(
            [sys.executable, str(SCRIPT), "comparer", str(self.avant), str(self.apres)],
            capture_output=True,
            text=True,
        )

    def test_contenu_identique_et_migration_ajout_acceptee(self):
        base = self.root / "suite"
        self._ecrire_env(base)
        _base(base / "FabHome" / "data" / "fabhome.db", ["Alice", "Bob"])
        self.assertEqual(_relever(self._ecrire_env(base), base, self.avant).returncode, 0)
        # La cible migre : nouvelle table et nouvelle colonne, lignes intactes.
        conn = sqlite3.connect(base / "FabHome" / "data" / "fabhome.db")
        try:
            conn.execute("ALTER TABLE fiches ADD COLUMN note TEXT")
            conn.execute("CREATE TABLE nouvelle (id INTEGER PRIMARY KEY)")
            conn.commit()
        finally:
            conn.close()
        self.assertEqual(_relever(self.env, base, self.apres).returncode, 0)
        proc = self._comparer()
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("AJOUT", proc.stdout)
        self.assertIn("aucune perte", proc.stdout)

    def test_ligne_modifiee_ou_perdue_refusee(self):
        base = self.root / "suite"
        self._ecrire_env(base)
        db = base / "FabHome" / "data" / "fabhome.db"
        _base(db, ["Alice", "Bob"])
        _relever(self._ecrire_env(base), base, self.avant)
        conn = sqlite3.connect(db)
        try:
            conn.execute("UPDATE fiches SET nom='Zoe' WHERE nom='Bob'")
            conn.commit()
        finally:
            conn.close()
        _relever(self.env, base, self.apres)
        proc = self._comparer()
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn("ECART", proc.stdout)
        self.assertIn("fiches.nom", proc.stdout)

        conn = sqlite3.connect(db)
        try:
            conn.execute("DELETE FROM fiches")
            conn.commit()
        finally:
            conn.close()
        _relever(self.env, base, self.apres)
        proc = self._comparer()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("lignes", proc.stdout)

    def test_fichier_upload_manquant_refuse(self):
        base = self.root / "suite"
        self._ecrire_env(base)
        _base(base / "FabHome" / "data" / "fabhome.db", ["Alice"])
        upload = base / "Fabtrack" / "docker-data" / "uploads" / "photo.jpg"
        upload.parent.mkdir(parents=True, exist_ok=True)
        upload.write_bytes(b"image")
        _relever(self._ecrire_env(base), base, self.avant)
        upload.unlink()
        _relever(self.env, base, self.apres)
        proc = self._comparer()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("photo.jpg", proc.stdout)

    def test_releve_contient_integrite_et_empreintes(self):
        base = self.root / "suite"
        self._ecrire_env(base)
        _base(base / "FabHome" / "data" / "fabhome.db", ["Alice"])
        self.assertEqual(_relever(self._ecrire_env(base), base, self.avant).returncode, 0)
        donnees = json.loads(self.avant.read_text(encoding="utf-8"))
        details = donnees["bases"]["FabHome/fabhome.db"]
        self.assertEqual(details["integrite"], "ok")
        self.assertEqual(details["tables"]["fiches"]["lignes"], 1)
        self.assertIn("nom", details["tables"]["fiches"]["colonnes"])


if __name__ == "__main__":
    unittest.main()
