"""Saisie explicite des articles en surface : aucune conversion implicite.

Un article suivi en m² peut être créé à partir d'un nombre de planches
(`saisie_mode: planches`) avec un aperçu côté client. Les seuils sont toujours
dans l'unité de l'article et ne sont jamais reconvertis à l'enregistrement.
"""

import os
import shutil
import tempfile
import unittest

import app as app_module
import models
from auth_support import access_headers, login_admin


class StockSurfaceConversionApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._orig_data_dir = models.DATA_DIR
        cls._orig_db_path = models.DB_PATH
        cls._tmpdir = tempfile.mkdtemp(prefix="fabtrack-stock-tests-")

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

    def _create_article(self, payload, expected_status=200):
        response = self.client.post(
            "/stock/api/articles",
            json=payload,
            headers=access_headers(app_module.app, "fabtrack.stock.manage"),
        )
        self.assertEqual(response.status_code, expected_status, response.data)
        body = response.get_json()
        if expected_status == 200:
            self.assertTrue(body.get("success"), body)
            return int(body["id"])
        return body

    def _get_article(self, article_id):
        response = self.client.get(f"/stock/api/articles/{article_id}")
        self.assertEqual(response.status_code, 200, response.data)
        return response.get_json()

    def test_create_article_planches_explicite_calcule_la_quantite(self):
        article_id = self._create_article({
            "nom": "Test Planche Explicite",
            "unite": "m²",
            "saisie_mode": "planches",
            "longueur_cm": 200,
            "largeur_cm": 100,
            "nombre_planches": 2,
            "quantite_minimum": 1,
            "quantite_maximum": 10,
        })

        article = self._get_article(article_id)
        self.assertEqual(article["unite"], "m²")
        self.assertAlmostEqual(float(article["quantite_actuelle"]), 4.0, places=6)
        # Les seuils sont restés dans l'unité de l'article (m²), sans conversion.
        self.assertAlmostEqual(float(article["quantite_minimum"]), 1.0, places=6)
        self.assertAlmostEqual(float(article["quantite_maximum"]), 10.0, places=6)

    def test_update_refuse_la_conversion_implicite_des_seuils(self):
        article_id = self._create_article({
            "nom": "Test Seuils M2",
            "unite": "m²",
            "longueur_cm": 150,
            "largeur_cm": 100,
            "quantite_actuelle": 12,
            "quantite_minimum": 3,
            "quantite_maximum": 9,
        })

        response = self.client.put(
            f"/stock/api/articles/{article_id}",
            json={
                "nom": "Test Seuils M2",
                "unite": "m²",
                "longueur_cm": 150,
                "largeur_cm": 100,
                "quantite_minimum": 2,
                "quantite_maximum": 4,
                "threshold_unit_mode": "planches",
            },
            headers=access_headers(
                app_module.app, "fabtrack.stock.manage"
            ),
        )
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn("conversion implicite", response.get_json()["error"])

        # Rien n'a été modifié dans l'article.
        article = self._get_article(article_id)
        self.assertAlmostEqual(float(article["quantite_minimum"]), 3.0, places=6)
        self.assertAlmostEqual(float(article["quantite_maximum"]), 9.0, places=6)

        # Un enregistrement explicite en m² conserve exactement les valeurs.
        update_response = self.client.put(
            f"/stock/api/articles/{article_id}",
            json={
                "nom": "Test Seuils M2",
                "unite": "m²",
                "longueur_cm": 150,
                "largeur_cm": 100,
                "quantite_minimum": 2,
                "quantite_maximum": 4,
            },
            headers=access_headers(
                app_module.app, "fabtrack.stock.manage"
            ),
        )
        self.assertEqual(update_response.status_code, 200, update_response.data)
        article = self._get_article(article_id)
        self.assertEqual(article["unite"], "m²")
        self.assertAlmostEqual(float(article["quantite_minimum"]), 2.0, places=6)
        self.assertAlmostEqual(float(article["quantite_maximum"]), 4.0, places=6)

    def test_planche_sans_unite_canonique_refusee(self):
        body = self._create_article({
            "nom": "Test Planche Sans Dimensions",
            "unite": "planche",
            "quantite_actuelle": 5,
            "quantite_minimum": 2,
            "quantite_maximum": 8,
        }, expected_status=400)
        self.assertIn("Unité invalide", body["error"])

    def test_planches_sans_dimensions_refuse(self):
        body = self._create_article({
            "nom": "Test Planche Sans Dimensions",
            "unite": "m²",
            "saisie_mode": "planches",
            "nombre_planches": 2,
        }, expected_status=400)
        self.assertIn("Dimensions", body["error"])


if __name__ == "__main__":
    unittest.main()
