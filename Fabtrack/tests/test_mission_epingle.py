"""Épingle des missions : migration, API et permissions.

La colonne `epingle` (0/1, défaut 0) pilote le bandeau « Missions chaudes » du
widget Missions de FabBoard. Ces tests couvrent la migration idempotente d'une
base antérieure, l'API de bascule (POST `/missions/api/<id>/epingle`), le PUT
partiel qui ne doit jamais effacer l'épingle, et les règles d'accès : poste de
comptoir ou admin uniquement, jamais un visiteur anonyme.
"""

import os
import shutil
import sqlite3
import sys
import tempfile
import unittest

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_ROOT = os.path.dirname(_APP_DIR)
_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
for _chemin in (_APP_DIR, _ROOT, _TESTS_DIR):
    if _chemin not in sys.path:
        sys.path.insert(0, _chemin)

import app as app_module  # noqa: E402
import models  # noqa: E402
import comptoir_admin  # noqa: E402
from auth_support import login_admin  # noqa: E402


class MissionEpingleApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._orig_data_dir = models.DATA_DIR
        cls._orig_db_path = models.DB_PATH
        cls._orig_comptoir = app_module.app.config.get("FABSUITE_COMPTOIR_DIR")
        cls._tmpdir = tempfile.mkdtemp(prefix="fabtrack-epingle-")
        models.DATA_DIR = cls._tmpdir
        models.DB_PATH = os.path.join(cls._tmpdir, "fabtrack_test.db")
        models.init_db()
        app_module.app.config.update(TESTING=True)
        app_module._db_initialized = True
        cls.app = app_module.app

    @classmethod
    def tearDownClass(cls):
        app_module.app.config["FABSUITE_COMPTOIR_DIR"] = cls._orig_comptoir
        models.DATA_DIR = cls._orig_data_dir
        models.DB_PATH = cls._orig_db_path
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        self.client = self.app.test_client()
        login_admin(self.client)

    def _creer(self, titre, client=None, **payload):
        body = {"titre": titre}
        body.update(payload)
        reponse = (client or self.client).post("/missions/api/create", json=body)
        self.assertEqual(reponse.status_code, 201, reponse.data)
        return reponse.get_json()["data"]

    def _relire(self, mission_id):
        rows = self.client.get("/missions/api/list").get_json()["data"]
        return next(m for m in rows if m["id"] == mission_id)

    # ── État par défaut et bascule ────────────────────────────

    def test_creation_epingle_a_zero_et_liste_expose_le_champ(self):
        mission = self._creer("Mission non épinglée")
        self.assertEqual(mission["epingle"], 0)
        self.assertEqual(self._relire(mission["id"])["epingle"], 0)

    def test_toggle_epingle_par_defaut_et_valeur_explicite(self):
        mission = self._creer("Mission à épingler")

        r = self.client.post(f"/missions/api/{mission['id']}/epingle", json={})
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.get_json()["data"]["epingle"], 1)
        self.assertEqual(self._relire(mission["id"])["epingle"], 1)

        # Sans corps : l'état courant est inversé.
        r = self.client.post(f"/missions/api/{mission['id']}/epingle")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.get_json()["data"]["epingle"], 0)

        # Avec une valeur explicite : l'état demandé est appliqué.
        r = self.client.post(
            f"/missions/api/{mission['id']}/epingle", json={"epingle": True}
        )
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.get_json()["data"]["epingle"], 1)
        self.assertEqual(self._relire(mission["id"])["epingle"], 1)

        # Idempotent : redemander 1 laisse la mission épinglée.
        r = self.client.post(
            f"/missions/api/{mission['id']}/epingle", json={"epingle": 1}
        )
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.get_json()["data"]["epingle"], 1)

    def test_creation_avec_epingle(self):
        mission = self._creer("Mission créée épinglée", epingle=1)
        self.assertEqual(mission["epingle"], 1)

    def test_put_partiel_preserve_epingle_et_put_epingle(self):
        mission = self._creer("Mission conservée")
        self.client.post(
            f"/missions/api/{mission['id']}/epingle", json={"epingle": 1}
        )

        # Cas du bouton « avancer » du kanban : PUT partiel du statut seul.
        r = self.client.put(
            f"/missions/api/{mission['id']}", json={"statut": "en_cours"}
        )
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.get_json()["data"]["epingle"], 1)
        self.assertEqual(self._relire(mission["id"])["epingle"], 1)

        r = self.client.put(
            f"/missions/api/{mission['id']}", json={"epingle": 0}
        )
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.get_json()["data"]["epingle"], 0)

    def test_valeur_epingle_invalide_refusee(self):
        mission = self._creer("Mission validation")
        for valeur in ("peut-être", 2, -1):
            r = self.client.post(
                f"/missions/api/{mission['id']}/epingle", json={"epingle": valeur}
            )
            self.assertEqual(r.status_code, 400, (valeur, r.data))
            self.assertFalse(r.get_json()["success"])
            r2 = self.client.put(
                f"/missions/api/{mission['id']}", json={"epingle": valeur}
            )
            self.assertEqual(r2.status_code, 400, (valeur, r2.data))
        self.assertEqual(self._relire(mission["id"])["epingle"], 0)

    def test_epingle_mission_inconnue_404(self):
        r = self.client.post("/missions/api/999999/epingle", json={"epingle": 1})
        self.assertEqual(r.status_code, 404)
        self.assertFalse(r.get_json()["success"])

    # ── Permissions ────────────────────────────────────────────

    def test_anonyme_refuse_sur_epingle_mais_liste_publique(self):
        mission = self._creer("Mission protégée")
        anonyme = self.app.test_client()
        r = anonyme.post(
            f"/missions/api/{mission['id']}/epingle", json={"epingle": 1}
        )
        self.assertEqual(r.status_code, 401, r.data)
        r = anonyme.put(
            f"/missions/api/{mission['id']}", json={"epingle": 1}
        )
        self.assertEqual(r.status_code, 401, r.data)
        self.assertEqual(
            anonyme.get("/missions/api/list").status_code, 200
        )
        self.assertEqual(self._relire(mission["id"])["epingle"], 0)

    def test_poste_de_comptoir_autorise_puis_revocation(self):
        registre = tempfile.mkdtemp(prefix="comptoir-", dir=self._tmpdir)
        try:
            self.app.config["FABSUITE_COMPTOIR_DIR"] = registre
            poste = comptoir_admin.ajouter(registre, "Comptoir prêts", cree_par="test")
            client = self.app.test_client()
            activation = client.get(
                "/fabsuite/poste/activer",
                query_string={"poste": poste["id"], "code": poste["secret"]},
            )
            self.assertEqual(activation.status_code, 302, activation.data)

            mission = self._creer("Mission comptoir", client=client)
            r = client.post(
                f"/missions/api/{mission['id']}/epingle", json={"epingle": 1}
            )
            self.assertEqual(r.status_code, 200, r.data)
            self.assertEqual(r.get_json()["data"]["epingle"], 1)

            comptoir_admin.revoquer(registre, poste["id"])
            r = client.post(
                f"/missions/api/{mission['id']}/epingle", json={"epingle": 0}
            )
            self.assertEqual(r.status_code, 401, r.data)
            self.assertEqual(self._relire(mission["id"])["epingle"], 1)
        finally:
            shutil.rmtree(registre, ignore_errors=True)


class MissionEpingleExistingDbMigrationTests(unittest.TestCase):
    """Migration d'une base antérieure à l'ajout de `epingle` (idempotente)."""

    def setUp(self):
        self._orig_data_dir = models.DATA_DIR
        self._orig_db_path = models.DB_PATH
        self._tmpdir = tempfile.mkdtemp(prefix="fabtrack-old-epingle-")
        models.DATA_DIR = self._tmpdir
        models.DB_PATH = os.path.join(self._tmpdir, "fabtrack_old.db")

        conn = sqlite3.connect(models.DB_PATH)
        conn.execute(
            '''CREATE TABLE missions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                titre TEXT NOT NULL,
                description TEXT DEFAULT '',
                category_id INTEGER,
                statut TEXT NOT NULL DEFAULT 'a_faire',
                priorite INTEGER DEFAULT 0,
                ordre INTEGER DEFAULT 0,
                date_echeance TEXT DEFAULT NULL,
                date_creation TEXT DEFAULT NULL,
                created_at TEXT DEFAULT (datetime('now','localtime')),
                updated_at TEXT DEFAULT (datetime('now','localtime'))
            )'''
        )
        conn.execute(
            "INSERT INTO missions (titre, priorite, statut) VALUES ('Ancienne mission', 2, 'en_cours')"
        )
        conn.commit()
        conn.close()

    def tearDown(self):
        models.DATA_DIR = self._orig_data_dir
        models.DB_PATH = self._orig_db_path
        shutil.rmtree(self._tmpdir, ignore_errors=True)

    def test_init_db_ajoute_epingle_sans_casser_les_donnees(self):
        models.init_db()  # ne doit pas lever
        models.init_db()  # idempotent : deuxième passage sans erreur

        db = models.get_db()
        try:
            colonnes = {
                r[1]: r for r in db.execute("PRAGMA table_info(missions)").fetchall()
            }
            self.assertIn("epingle", colonnes)
            self.assertEqual(colonnes["epingle"][3], 1)  # NOT NULL
            self.assertEqual(str(colonnes["epingle"][4]), "0")

            ligne = db.execute(
                "SELECT titre, priorite, statut, epingle FROM missions "
                "WHERE titre = 'Ancienne mission'"
            ).fetchone()
            self.assertIsNotNone(ligne)
            self.assertEqual(ligne["titre"], "Ancienne mission")
            self.assertEqual(ligne["priorite"], 2)
            self.assertEqual(ligne["statut"], "en_cours")
            self.assertEqual(ligne["epingle"], 0)
        finally:
            db.close()

    def test_nouvelle_base_cree_epingle_avec_contrainte(self):
        os.remove(models.DB_PATH)
        models.init_db()
        db = models.get_db()
        try:
            colonnes = {
                r[1]: r for r in db.execute("PRAGMA table_info(missions)").fetchall()
            }
            self.assertIn("epingle", colonnes)
            self.assertEqual(colonnes["epingle"][3], 1)
            self.assertEqual(str(colonnes["epingle"][4]), "0")
            sql = db.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' AND name='missions'"
            ).fetchone()["sql"]
            self.assertIn("CHECK(epingle IN (0,1))", sql)
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
