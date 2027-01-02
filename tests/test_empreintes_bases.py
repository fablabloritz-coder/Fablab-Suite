"""Tests du script d'empreintes avant/apres bascule (scripts/empreintes_bases.py)."""

import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "empreintes_bases.py"

FAUX_DOCKER = '''#!/usr/bin/env python3
import os
import subprocess
import sys
import tempfile

args = sys.argv[1:]
if "ps" in args:
    print("fabhome")
    sys.exit(0)
if "images" in args:
    print(os.environ.get("FAKE_DOCKER_IMAGES", "fablabsuite-fabhome:latest\\nfablabsuite-fabtrack:latest"))
    sys.exit(0)
if "run" in args:
    script = sys.stdin.read()
    montages = {}
    for i, arg in enumerate(args):
        if arg == "-v" and i + 1 < len(args):
            morceaux = args[i + 1].split(":")
            if len(morceaux) >= 2:
                montages[morceaux[1].rstrip("/")] = morceaux[0]
    src = montages.get("/empreintes/src")
    dst = montages.get("/empreintes/copie")
    if not src or not dst:
        sys.stderr.write("montages manquants\\n")
        sys.exit(2)
    source = os.environ.get("FAKE_DOCKER_SOURCE") or src
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as flux:
        flux.write(script)
        chemin = flux.name
    try:
        resultat = subprocess.run([sys.executable, chemin, source, dst])
        sys.exit(resultat.returncode)
    finally:
        os.unlink(chemin)
sys.exit(0)
'''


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

    def _faux_docker(self, shadow=None, images=None):
        dossier = self.root / "bin"
        dossier.mkdir(exist_ok=True)
        script = dossier / "docker"
        script.write_text(FAUX_DOCKER, encoding="utf-8")
        script.chmod(0o755)
        env = dict(os.environ)
        env["PATH"] = str(dossier) + os.pathsep + env.get("PATH", "")
        if shadow is not None:
            env["FAKE_DOCKER_SOURCE"] = str(shadow)
        if images is not None:
            env["FAKE_DOCKER_IMAGES"] = images
        return env

    def _relever_env(self, env_vars, base):
        return subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "relever",
                "--install-dir",
                str(base),
                "--env-file",
                str(self.env),
                "--sortie",
                str(self.avant),
            ],
            capture_output=True,
            text=True,
            env=env_vars,
            cwd=str(self.root),
        )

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

    @unittest.skipIf(os.name != "posix", "droits POSIX seulement")
    def test_base_illisible_autre_uid_lue_par_conteneur(self):
        base = self.root / "suite"
        self._ecrire_env(base)
        db = base / "FabHome" / "data" / "fabhome.db"
        _base(db, ["Alice", "Bob"])
        shadow = self.root / "shadow"
        _base(shadow / "fabhome.db", ["Alice", "Bob"])
        avant = sorted(os.listdir(db.parent))
        db.chmod(0o000)
        try:
            proc = self._relever_env(self._faux_docker(shadow=shadow), base)
            # Le dossier de donnees n'est jamais modifie : aucun sidecar,
            # aucun changement de droits ni de proprietaire.
            self.assertEqual(sorted(os.listdir(db.parent)), avant)
            self.assertEqual(db.stat().st_mode & 0o777, 0o000)
        finally:
            db.chmod(0o600)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        donnees = json.loads(self.avant.read_text(encoding="utf-8"))
        details = donnees["bases"]["FabHome/fabhome.db"]
        self.assertEqual(details["integrite"], "ok")
        self.assertEqual(details["tables"]["fiches"]["lignes"], 2)
        restes = [p.name for p in self.root.iterdir() if p.name.startswith("fabsuite-empreintes-")]
        self.assertEqual(restes, [])

    @unittest.skipIf(os.name != "posix", "droits POSIX seulement")
    def test_copie_conteneur_vide_message_clair_quelle_base_pourquoi_quoi_faire(self):
        base = self.root / "suite"
        self._ecrire_env(base)
        db = base / "FabHome" / "data" / "fabhome.db"
        _base(db, ["Alice", "Bob"])
        dossier = self.root / "bin-vide"
        dossier.mkdir()
        script = dossier / "docker"
        script.write_text(
            FAUX_DOCKER.replace(
                'if "run" in args:',
                'if "run" in args:\n    sys.exit(0)',
            ),
            encoding="utf-8",
        )
        script.chmod(0o755)
        env = dict(os.environ)
        env["PATH"] = str(dossier) + os.pathsep + env.get("PATH", "")
        db.chmod(0o000)
        try:
            proc = self._relever_env(env, base)
        finally:
            db.chmod(0o600)
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        self.assertIn("fabhome.db", proc.stderr)
        self.assertIn(str(db), proc.stderr)
        self.assertIn("copie par conteneur", proc.stderr)
        self.assertIn("Docker", proc.stderr)
        self.assertIn("relance la bascule", proc.stderr)

    @unittest.skipIf(os.name != "posix", "droits POSIX seulement")
    def test_upload_illisible_autre_uid_hashe_par_conteneur(self):
        base = self.root / "suite"
        self._ecrire_env(base)
        uploads = base / "Fabtrack" / "docker-data" / "uploads"
        uploads.mkdir(parents=True)
        (uploads / "ok.jpg").write_bytes(b"ok")
        secret = uploads / "secret.jpg"
        secret.write_bytes(b"secret")
        shadow = self.root / "shadow"
        shadow.mkdir()
        (shadow / "ok.jpg").write_bytes(b"ok")
        (shadow / "secret.jpg").write_bytes(b"secret")
        avant = sorted(os.listdir(uploads))
        secret.chmod(0o000)
        try:
            proc = self._relever_env(self._faux_docker(shadow=shadow), base)
        finally:
            secret.chmod(0o600)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        donnees = json.loads(self.avant.read_text(encoding="utf-8"))
        source = next(
            s for s in donnees["sources"]
            if s["app"] == "Fabtrack" and s["role"] == "uploads"
        )
        self.assertEqual(
            source["empreintes"]["secret.jpg"],
            hashlib.sha256(b"secret").hexdigest(),
        )
        self.assertEqual(sorted(os.listdir(uploads)), avant)

    @unittest.skipIf(os.name != "posix", "droits POSIX seulement")
    def test_sans_docker_message_clair_et_copie_nettoyee(self):
        base = self.root / "suite"
        self._ecrire_env(base)
        db = base / "FabHome" / "data" / "fabhome.db"
        _base(db, ["Alice"])
        vide = self.root / "sans-docker"
        vide.mkdir()
        env = dict(os.environ, PATH=str(vide))
        db.chmod(0o000)
        try:
            proc = self._relever_env(env, base)
        finally:
            db.chmod(0o600)
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        self.assertIn("Docker", proc.stderr)
        self.assertIn("introuvable", proc.stderr)
        restes = [p.name for p in self.root.iterdir() if p.name.startswith("fabsuite-empreintes-")]
        self.assertEqual(restes, [])

    @unittest.skipIf(os.name != "posix", "droits POSIX seulement")
    def test_image_absente_message_clair(self):
        base = self.root / "suite"
        self._ecrire_env(base)
        db = base / "FabHome" / "data" / "fabhome.db"
        _base(db, ["Alice"])
        shadow = self.root / "shadow"
        _base(shadow / "fabhome.db", ["Alice"])
        db.chmod(0o000)
        try:
            proc = self._relever_env(
                self._faux_docker(shadow=shadow, images="autre:1"), base
            )
        finally:
            db.chmod(0o600)
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        self.assertIn("image", proc.stderr)

    def test_sortie_tiret_ecrit_le_json_sur_stdout(self):
        base = self.root / "suite"
        env = self._ecrire_env(base)
        db = base / "FabHome" / "data" / "fabhome.db"
        _base(db, ["Alice"])
        proc = _relever(env, base, "-")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        donnees = json.loads(proc.stdout)
        self.assertEqual(
            donnees["bases"]["FabHome/fabhome.db"]["tables"]["fiches"]["lignes"], 1
        )
        self.assertGreater(donnees["bases"]["FabHome/fabhome.db"]["octets"], 0)

    @unittest.skipIf(os.name != "posix", "droits POSIX seulement")
    def test_lecture_wal_sans_sidecar_dans_le_dossier_donnees(self):
        base = self.root / "suite"
        self._ecrire_env(base)
        data = base / "FabHome" / "data"
        data.mkdir(parents=True)
        source = self.root / "source.db"
        _base(source, ["a", "b"])
        conn = sqlite3.connect(source)
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA wal_autocheckpoint=0")
            conn.execute("INSERT INTO fiches (nom) VALUES ('wal')")
            conn.commit()
            db = data / "fabhome.db"
            db.write_bytes(source.read_bytes())
            (data / "fabhome.db-wal").write_bytes(
                Path(str(source) + "-wal").read_bytes()
            )
        finally:
            conn.close()
        avant = sorted(os.listdir(data))
        self.assertEqual(avant, ["fabhome.db", "fabhome.db-wal"])
        proc = _relever(self._ecrire_env(base), base, self.avant)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        donnees = json.loads(self.avant.read_text(encoding="utf-8"))
        self.assertEqual(donnees["bases"]["FabHome/fabhome.db"]["tables"]["fiches"]["lignes"], 3)
        self.assertEqual(sorted(os.listdir(data)), avant)


if __name__ == "__main__":
    unittest.main()
