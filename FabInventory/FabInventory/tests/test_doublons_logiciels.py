"""Tests de l'outil de nettoyage des doublons de logiciels.

L'outil est manuel (jamais lance au demarrage) et idempotent : sans
``--apply`` il ne touche a rien ; avec ``--apply`` il fusionne les fiches
``logiciels`` en double (nom normalise ou alias commun), les logiciels ajoutes
a la main en double sur un meme master et les ajouts manuels qui recoupent le
dernier scan.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import contextmanager

_MODULE_TMP = tempfile.mkdtemp(prefix="fabinventory-doublons-")
os.environ["DB_PATH"] = os.path.join(_MODULE_TMP, "test.db")
os.environ["UPLOAD_FOLDER"] = os.path.join(_MODULE_TMP, "uploads")
os.environ["SECRET_KEY"] = "doublons-logiciels-tests"

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

from tests.support import reset_temp_db  # noqa: E402
from app import (  # noqa: E402
    _upsert_snapshot_software_index,
    app,
    get_db,
    init_db,
)

SCRIPT = os.path.join(_APP_DIR, "tools", "nettoyer_doublons_logiciels.py")


@contextmanager
def _db():
    with app.app_context():
        yield get_db()


class DoublonsLogicielsTests(unittest.TestCase):
    def setUp(self):
        with _db() as db:
            reset_temp_db(init_db)
            self._seed(db)

    @staticmethod
    def _seed(db):
        # Base vierge de logiciels : on ne garde que les trois fiches VLC.
        db.execute("DELETE FROM logiciels")
        # Trois fiches qui designent VLC : "VLC" porte l'alias du nom de la
        # premiere, la troisieme a la meme cle normalisee que la premiere.
        vlc = db.execute(
            "INSERT INTO logiciels (nom) VALUES ('VLC media player')"
        ).lastrowid
        doublon = db.execute(
            "INSERT INTO logiciels (nom) VALUES ('VLC')"
        ).lastrowid
        variante = db.execute(
            "INSERT INTO logiciels (nom) VALUES ('VLC Media Player')"
        ).lastrowid
        db.execute(
            "INSERT INTO logiciel_aliases (logiciel_id, alias_nom, alias_norm) "
            "VALUES (?, 'VLC media player', 'vlc media player')",
            (doublon,),
        )
        version_vlc = db.execute(
            "INSERT INTO logiciel_versions (logiciel_id, numero_version) "
            "VALUES (?, '3.0')",
            (vlc,),
        ).lastrowid
        version_doublon = db.execute(
            "INSERT INTO logiciel_versions (logiciel_id, numero_version) "
            "VALUES (?, '3.0')",
            (doublon,),
        ).lastrowid
        version_unique = db.execute(
            "INSERT INTO logiciel_versions (logiciel_id, numero_version) "
            "VALUES (?, '3.1')",
            (doublon,),
        ).lastrowid
        db.execute(
            "INSERT INTO logiciel_versions "
            "(logiciel_id, numero_version) VALUES (?, '4.0')",
            (variante,),
        )
        plugin_vlc = db.execute(
            "INSERT INTO logiciel_plugins (logiciel_id, nom) VALUES (?, 'Plugin A')",
            (vlc,),
        ).lastrowid
        plugin_doublon = db.execute(
            "INSERT INTO logiciel_plugins (logiciel_id, nom) VALUES (?, 'plugin a')",
            (doublon,),
        ).lastrowid
        plugin_unique = db.execute(
            "INSERT INTO logiciel_plugins (logiciel_id, nom) VALUES (?, 'Plugin B')",
            (doublon,),
        ).lastrowid
        db.execute(
            "INSERT INTO logiciel_guides (logiciel_id, guide_markdown) "
            "VALUES (?, '# Guide VLC')",
            (vlc,),
        )
        db.execute(
            "INSERT INTO logiciel_guides "
            "(logiciel_id, guide_markdown, comptes_info) "
            "VALUES (?, '# Notes de la variante', 'compte-demo')",
            (variante,),
        )
        prof = db.execute(
            "INSERT INTO prof_tokens (email, nom, token) "
            "VALUES ('prof@example.test', 'Prof', 'jeton-prof')"
        ).lastrowid
        demande_same = db.execute(
            "INSERT INTO demandes (prof_token_id, logiciel_id, version_id) "
            "VALUES (?, ?, ?)",
            (prof, doublon, version_doublon),
        ).lastrowid
        demande_unique = db.execute(
            "INSERT INTO demandes (prof_token_id, logiciel_id, version_id) "
            "VALUES (?, ?, ?)",
            (prof, doublon, version_unique),
        ).lastrowid
        db.execute(
            "INSERT INTO demande_plugins (demande_id, plugin_id) VALUES (?, ?)",
            (demande_same, plugin_doublon),
        )
        db.execute(
            "INSERT INTO demande_plugins (demande_id, plugin_id) VALUES (?, ?)",
            (demande_unique, plugin_unique),
        )
        master = db.execute(
            "INSERT INTO masters (pc_name, pc_name_key, workflow_type) "
            "VALUES ('PC-DOUBLONS', 'pc-doublons', 'inventory')"
        ).lastrowid
        db.execute(
            "INSERT INTO software_manual "
            "(master_id, software_name, software_version, note) "
            "VALUES (?, 'Mozilla Firefox', '', 'note gardee')",
            (master,),
        )
        db.execute(
            "INSERT INTO software_manual "
            "(master_id, software_name, software_version, note) "
            "VALUES (?, 'Firefox', '128.0', 'note reprise')",
            (master,),
        )
        master_scan = db.execute(
            "INSERT INTO masters (pc_name, pc_name_key, workflow_type) "
            "VALUES ('PC-SCAN', 'pc-scan', 'inventory')"
        ).lastrowid
        logiciels = [{"n": "7-Zip", "v": "24.0", "e": "Igor Pavlov", "src": "Registre"}]
        snapshot_id = db.execute(
            "INSERT INTO snapshots (master_id, scan_date, software_json, total_software) "
            "VALUES (?, '01/12/2026 09:00', ?, 1)",
            (master_scan, json.dumps(logiciels)),
        ).lastrowid
        _upsert_snapshot_software_index(db, snapshot_id, master_scan, logiciels)
        db.execute(
            "INSERT INTO software_manual (master_id, software_name, software_version) "
            "VALUES (?, '7 zip', '24.0')",
            (master_scan,),
        )
        db.commit()

    def _lancer(self, *options):
        return subprocess.run(
            [sys.executable, SCRIPT, "--db", os.environ["DB_PATH"], *options],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_simulation_ne_touche_a_rien_puis_fusion_idempotente(self):
        sortie = self._lancer()
        self.assertEqual(sortie.returncode, 0, sortie.stderr)
        self.assertIn("Simulation", sortie.stdout)
        self.assertIn("recouvrant le dernier scan", sortie.stdout)
        with _db() as db:
            self.assertEqual(
                db.execute("SELECT COUNT(*) AS c FROM logiciels").fetchone()["c"], 3
            )
            self.assertEqual(
                db.execute(
                    "SELECT COUNT(*) AS c FROM software_manual"
                ).fetchone()["c"],
                3,
            )

        sortie = self._lancer("--apply")
        self.assertEqual(sortie.returncode, 0, sortie.stderr)
        self.assertIn("Fusion appliquee", sortie.stdout)
        with _db() as db:
            self.assertEqual(
                [row["nom"] for row in db.execute("SELECT nom FROM logiciels")],
                ["VLC media player"],
            )
            vlc = db.execute(
                "SELECT id FROM logiciels WHERE nom = 'VLC media player'"
            ).fetchone()["id"]
            versions = db.execute(
                "SELECT id, numero_version FROM logiciel_versions "
                "WHERE logiciel_id = ? ORDER BY numero_version",
                (vlc,),
            ).fetchall()
            self.assertEqual(
                [row["numero_version"] for row in versions], ["3.0", "3.1", "4.0"]
            )
            plugins = db.execute(
                "SELECT nom FROM logiciel_plugins WHERE logiciel_id = ? ORDER BY nom",
                (vlc,),
            ).fetchall()
            self.assertEqual([row["nom"] for row in plugins], ["Plugin A", "Plugin B"])
            guide = db.execute(
                "SELECT guide_markdown, comptes_info FROM logiciel_guides "
                "WHERE logiciel_id = ?",
                (vlc,),
            ).fetchall()
            self.assertEqual(len(guide), 1)
            self.assertIn("# Guide VLC", guide[0]["guide_markdown"])
            self.assertIn("# Notes de la variante", guide[0]["guide_markdown"])
            self.assertEqual(guide[0]["comptes_info"], "compte-demo")
            self.assertEqual(
                db.execute(
                    "SELECT COUNT(*) AS c FROM logiciel_aliases WHERE logiciel_id = ?",
                    (vlc,),
                ).fetchone()["c"],
                1,
            )
            demandes = db.execute(
                "SELECT id, logiciel_id, version_id FROM demandes ORDER BY id"
            ).fetchall()
            self.assertEqual(len(demandes), 2)
            for demande in demandes:
                self.assertEqual(demande["logiciel_id"], vlc)
            self.assertEqual(
                demandes[0]["version_id"], versions[0]["id"]
            )  # version 3.0 commune
            self.assertEqual(demandes[1]["version_id"], versions[1]["id"])
            liens = db.execute(
                "SELECT dp.demande_id, p.nom FROM demande_plugins dp "
                "JOIN logiciel_plugins p ON p.id = dp.plugin_id "
                "ORDER BY dp.demande_id"
            ).fetchall()
            self.assertEqual(
                [(row["demande_id"], row["nom"]) for row in liens],
                [(demandes[0]["id"], "Plugin A"), (demandes[1]["id"], "Plugin B")],
            )
            manuels = db.execute(
                "SELECT software_name, software_version, note "
                "FROM software_manual ORDER BY id"
            ).fetchall()
            self.assertEqual(len(manuels), 1)
            self.assertEqual(manuels[0]["software_name"], "Mozilla Firefox")
            self.assertEqual(manuels[0]["software_version"], "128.0")
            self.assertEqual(
                manuels[0]["note"], "note gardee ; note reprise"
            )

        # Rejouer l'outil sur la base nettoyee ne change plus rien.
        sortie = self._lancer("--apply")
        self.assertEqual(sortie.returncode, 0, sortie.stderr)
        self.assertIn("Aucun doublon", sortie.stdout)
        with _db() as db:
            self.assertEqual(
                db.execute("SELECT COUNT(*) AS c FROM logiciels").fetchone()["c"], 1
            )
            self.assertEqual(
                db.execute(
                    "SELECT COUNT(*) AS c FROM software_manual"
                ).fetchone()["c"],
                1,
            )
            self.assertEqual(
                db.execute("SELECT COUNT(*) AS c FROM logiciel_versions").fetchone()["c"],
                3,
            )

    def test_base_absente_ou_illisible_renvoie_une_erreur_claire(self):
        sortie = subprocess.run(
            [
                sys.executable,
                SCRIPT,
                "--db",
                os.path.join(_MODULE_TMP, "absente.db"),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(sortie.returncode, 1)
        self.assertIn("Base introuvable", sortie.stderr)

        vide = os.path.join(_MODULE_TMP, "vide.db")
        with open(vide, "wb"):
            pass
        sortie = subprocess.run(
            [sys.executable, SCRIPT, "--db", vide],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(sortie.returncode, 1)
        self.assertIn("Base illisible", sortie.stderr)
        self.assertNotIn("Traceback", sortie.stderr)


if __name__ == "__main__":
    unittest.main()
