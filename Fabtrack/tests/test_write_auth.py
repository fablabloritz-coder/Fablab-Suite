"""Matrice d'accès Fabtrack : aucune écriture anonyme.

Chaque règle de routage qui accepte POST, PUT, PATCH ou DELETE doit refuser un
client sans session administrateur. Les lectures publiques et la page de
saisie restent ouvertes.
"""
import os
import re
import shutil
import tempfile
import unittest

import app as app_module
import models
from auth_support import login_admin

WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
# ``fabsuite_poste.`` déclare la personne sur un poste de comptoir : cette
# écriture ne pose qu'un cookie, jamais une session, et refuse (403) sans
# poste déclaré. Elle est publique par construction, comme la connexion.
EXEMPT_ENDPOINTS = ("fabsuite.", "fabsuite_poste.", "fabsuite_admin.", "static")


class WriteAuthMatrixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._orig_data_dir = models.DATA_DIR
        cls._orig_db_path = models.DB_PATH
        cls._tmpdir = tempfile.mkdtemp(prefix="fabtrack-write-auth-")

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

    def _write_rules(self):
        for rule in self.app.url_map.iter_rules():
            if rule.endpoint.startswith(EXEMPT_ENDPOINTS):
                continue
            methods = rule.methods & WRITE_METHODS
            if methods:
                yield rule, methods

    @staticmethod
    def _url(rule):
        return re.sub(r"<[^>]+>", "1", rule.rule)

    def test_toutes_les_ecritures_refusent_un_anonyme(self):
        rules = list(self._write_rules())
        self.assertGreaterEqual(
            len(rules), 40, "la matrice doit couvrir toutes les écritures"
        )
        for rule, methods in rules:
            for method in methods:
                with self.subTest(endpoint=rule.endpoint, method=method):
                    response = self.client.open(
                        self._url(rule), method=method, json={}
                    )
                    self.assertEqual(
                        response.status_code,
                        401,
                        f"{method} {rule.rule} ne doit pas être anonyme",
                    )

    def test_lectures_publiques_conservees(self):
        for path in (
            "/",
            "/api/reference",
            "/api/consommations?per_page=1&page=1",
            "/api/stats/summary",
            "/api/setup/status",
            "/missions/api/list",
            "/stock/api/articles",
        ):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 200)

    def test_ecriture_autorisee_apres_connexion_admin(self):
        login_admin(self.client)
        response = self.client.post(
            "/api/preparateurs", json={"nom": "Admin matrice"}
        )
        self.assertIn(response.status_code, (200, 201), response.data)
        reference = self.client.get("/api/reference").get_json()
        noms = [item["nom"] for item in reference["preparateurs"]]
        self.assertIn("Admin matrice", noms)


if __name__ == "__main__":
    unittest.main()
