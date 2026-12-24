"""Import CSV FabTrack : personnes refusées, machines et matériaux inchangés.

L'Annuaire FabHome est la seule source des personnes. Les gabarits et imports
``classes``, ``referents`` et ``preparateurs`` ne sont plus proposés et les
routes répondent par une erreur JSON propre, sans jamais écrire de fiche
locale. Les imports machines et matériaux restent strictement identiques.
"""

import io
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_ROOT = os.path.dirname(_APP_DIR)
_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
for _chemin in (_APP_DIR, _ROOT, _TESTS_DIR):
    if _chemin not in sys.path:
        sys.path.insert(0, _chemin)

import app as app_module  # noqa: E402
import models  # noqa: E402
from auth_support import access_headers, login_admin  # noqa: E402

URL_AJOUT = "http://fabhome.exemple:3101/annuaire/ajouter"


class ImportPersonnesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._orig_data_dir = models.DATA_DIR
        cls._orig_db_path = models.DB_PATH
        cls._tmpdir = tempfile.mkdtemp(prefix="fabtrack-import-personnes-")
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
        login_admin(self.client)
        db = models.get_db()
        try:
            for table in (
                "consommation_referents",
                "consommations",
                "materiaux",
                "machines",
                "referents",
                "preparateurs",
                "classes",
            ):
                db.execute(f"DELETE FROM {table}")
            db.commit()
        finally:
            db.close()

    def _count(self, table):
        db = models.get_db()
        try:
            return db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        finally:
            db.close()

    def _post_import(self, entity, csv_text, filename="import.csv"):
        return self.client.post(
            f"/api/import/{entity}",
            data={"file": (io.BytesIO(csv_text.encode("utf-8")), filename)},
            content_type="multipart/form-data",
            headers=access_headers(self.app, "fabtrack.import.csv"),
        )

    def test_gabarits_personnes_refuses_proprement(self):
        for entity in ("classes", "referents", "preparateurs"):
            with self.subTest(entity=entity):
                reponse = self.client.get(f"/api/template/{entity}")
                self.assertEqual(reponse.status_code, 404)
                data = reponse.get_json()
                self.assertFalse(data["success"])
                self.assertIn("Annuaire", data["error"])
                self.assertIn("annuaire_url", data)

    def test_import_personnes_refuse_sans_creation_locale(self):
        cas = {
            "classes": "nom\n501\n502\n",
            "referents": "nom;categorie\nM. Dupont;Professeur\n",
            "preparateurs": "nom\nJean Martin\n",
        }
        for entity, contenu in cas.items():
            with self.subTest(entity=entity):
                avant = self._count(entity)
                reponse = self._post_import(entity, contenu)
                self.assertEqual(reponse.status_code, 404)
                data = reponse.get_json()
                self.assertFalse(data["success"])
                self.assertIn("Annuaire", data["error"])
                self.assertIn("annuaire_url", data)
                self.assertEqual(self._count(entity), avant)
                self.assertNotIn("Traceback", reponse.get_data(as_text=True))

    def test_import_entite_inconnue_refuse_proprement(self):
        reponse = self._post_import("inconnue", "nom\nx\n")
        self.assertEqual(reponse.status_code, 404)
        data = reponse.get_json()
        self.assertFalse(data["success"])
        self.assertIn("inconnue", data["error"].lower())

    def test_import_machines_reste_inchange(self):
        db = models.get_db()
        try:
            db.execute(
                "INSERT INTO types_activite (nom, icone, couleur, badge_class, unite_defaut) "
                "VALUES ('Impression 3D', '', '', '', '')"
            )
            db.commit()
        finally:
            db.close()
        contenu = (
            "nom;type_activite;quantite;marque;zone_travail;puissance;description;principes_conception\n"
            "Creality K1;Impression 3D;2;Creality;300x300;100W;Test;ajout\n"
        )
        reponse = self._post_import("machines", contenu)
        self.assertEqual(reponse.status_code, 200)
        data = reponse.get_json()
        self.assertTrue(data["success"])
        self.assertEqual(data["imported"], 1)
        db = models.get_db()
        try:
            machine = db.execute("SELECT * FROM machines WHERE nom = 'Creality K1'").fetchone()
        finally:
            db.close()
        self.assertIsNotNone(machine)
        self.assertEqual(machine["quantite"], 2)

    def test_import_materiaux_reste_inchange(self):
        reponse = self._post_import("materiaux", "nom;unite\nPLA;g\n")
        self.assertEqual(reponse.status_code, 200)
        data = reponse.get_json()
        self.assertTrue(data["success"])
        self.assertEqual(data["imported"], 1)
        db = models.get_db()
        try:
            materiau = db.execute("SELECT * FROM materiaux WHERE nom = 'PLA'").fetchone()
        finally:
            db.close()
        self.assertIsNotNone(materiau)
        self.assertEqual(materiau["unite"], "g")

    def test_gabarits_machines_et_materiaux_inchanges(self):
        machines = self.client.get("/api/template/machines")
        self.assertEqual(machines.status_code, 200)
        self.assertIn("Exemple Machine", machines.get_data(as_text=True))
        materiaux = self.client.get("/api/template/materiaux")
        self.assertEqual(materiaux.status_code, 200)
        self.assertIn("Exemple Matériau", materiaux.get_data(as_text=True))

    def test_page_export_ne_propose_plus_les_imports_personnes(self):
        with mock.patch.dict(os.environ, {"FABHOME_URL": "http://fabhome.exemple:3101"}):
            page = self.client.get("/export").get_data(as_text=True)
        self.assertIn("Les personnes viennent uniquement de l'Annuaire FabHome", page)
        self.assertIn(URL_AJOUT, page)
        for entity in ("classes", "referents", "preparateurs"):
            self.assertNotIn(f"/api/template/{entity}", page)
            self.assertNotIn(f'value="{entity}"', page)
        self.assertIn("/api/template/machines", page)
        self.assertIn("/api/template/materiaux", page)


if __name__ == "__main__":
    unittest.main()
