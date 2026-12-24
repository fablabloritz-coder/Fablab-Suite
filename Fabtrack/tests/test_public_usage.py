"""Contrat d'accès Fabtrack : lecture publique, écriture administrateur.

La page de saisie et les lectures restent accessibles sans connexion ; toute
écriture (consommation, référentiel, stock, missions, configuration) exige une
session administrateur. Ce test verrouille la frontière côté public.
"""
import os
import shutil
import tempfile
import unittest

import app as app_module
import models
from auth_support import login_admin
from auth_support import annuaire_preparateurs_disponibles


class PublicUsageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._orig_data_dir = models.DATA_DIR
        cls._orig_db_path = models.DB_PATH
        cls._tmpdir = tempfile.mkdtemp(prefix="fabtrack-public-usage-")

        models.DATA_DIR = cls._tmpdir
        models.DB_PATH = os.path.join(cls._tmpdir, "fabtrack_test.db")
        models.init_db()
        # Éviter la redirection vers /setup : on teste la saisie, pas le
        # premier démarrage.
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
        annuaire_preparateurs_disponibles(self)
        db = models.get_db()
        try:
            db.execute("DELETE FROM consommation_referents")
            db.execute("DELETE FROM consommations")
            db.execute("DELETE FROM materiaux")
            db.execute("DELETE FROM machines")
            db.execute("DELETE FROM preparateurs")
            db.execute("DELETE FROM types_activite")
            db.execute(
                "INSERT INTO preparateurs (nom, actif) VALUES ('Prep Public', 1)"
            )
            db.execute(
                "INSERT INTO types_activite (nom, actif) VALUES ('Type Public', 1)"
            )
            db.commit()
            self.prep_id = db.execute(
                "SELECT id FROM preparateurs WHERE nom='Prep Public'"
            ).fetchone()["id"]
            self.type_id = db.execute(
                "SELECT id FROM types_activite WHERE nom='Type Public'"
            ).fetchone()["id"]
        finally:
            db.close()
        self.client = self.app.test_client()

    def _payload(self):
        return {
            "date_saisie": "2026-11-14 09:15",
            "preparateur_id": self.prep_id,
            "type_activite_id": self.type_id,
            "quantite": 1,
            "projet_nom": "Projet public",
        }

    def _count_consommations(self):
        db = models.get_db()
        try:
            return db.execute(
                "SELECT COUNT(*) AS total FROM consommations"
            ).fetchone()["total"]
        finally:
            db.close()

    def test_page_de_saisie_accessible_sans_connexion(self):
        reponse = self.client.get("/")
        self.assertEqual(reponse.status_code, 200)
        self.assertIn("Saisie", reponse.get_data(as_text=True))

    def test_entete_utilise_le_logo_combo(self):
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn("/static/img/combo_track.png", html)
        self.assertIn('class="ft-logo"', html)
        self.assertNotIn("navLogoLight", html)
        self.assertNotIn("navLogoDark", html)

    def test_connexion_utilise_le_logo_combo(self):
        html = self.client.get("/admin/login").get_data(as_text=True)
        self.assertIn('src="/static/img/combo_track.png"', html)
        self.assertNotIn("icon-192.png", html)
        self.assertNotIn(">FL<", html)

    def test_lecture_consommations_sans_connexion(self):
        reponse = self.client.get("/api/consommations?per_page=1&page=1")
        self.assertEqual(reponse.status_code, 200)
        body = reponse.get_json()
        self.assertEqual(body["total"], 0)
        self.assertEqual(body["data"], [])

    def test_ecriture_refusee_sans_connexion(self):
        reponse = self.client.post("/api/consommations", json=self._payload())
        self.assertEqual(reponse.status_code, 401, reponse.data)
        self.assertEqual(self._count_consommations(), 0)

    def test_ecriture_autorisee_apres_connexion_admin(self):
        login_admin(self.client)
        reponse = self.client.post("/api/consommations", json=self._payload())
        self.assertEqual(reponse.status_code, 201, reponse.data)
        self.assertTrue(reponse.get_json()["success"])
        self.assertEqual(self._count_consommations(), 1)

    def test_parametres_proteges_sans_connexion(self):
        reponse = self.client.get("/parametres")
        self.assertEqual(reponse.status_code, 302)
        self.assertIn("/admin/login", reponse.headers["Location"])

    def test_setup_protege_sans_connexion(self):
        reponse = self.client.get("/setup")
        self.assertEqual(reponse.status_code, 302)
        self.assertIn("/admin/login", reponse.headers["Location"])


if __name__ == "__main__":
    unittest.main()
