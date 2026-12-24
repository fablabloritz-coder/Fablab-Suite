"""Matrice d'accès Fabtrack : aucune écriture anonyme.

Chaque règle de routage qui accepte POST, PUT, PATCH ou DELETE doit refuser un
client sans session administrateur. Les lectures publiques et la page de
saisie restent ouvertes.
"""
import os
import re
import shutil
import tempfile
import time
import unittest

import app as app_module
import models
from auth_support import access_headers, login_admin

WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
# ``fabsuite_poste.`` déclare la personne sur un poste de comptoir : cette
# écriture ne pose qu'un cookie, jamais une session, et refuse (403) sans
# poste déclaré. Elle est publique par construction, comme la connexion.
EXEMPT_ENDPOINTS = ("fabsuite.", "fabsuite_poste.", "fabsuite_admin.", "static")
# Formulaire de réinitialisation de la politique d'accès : page protégée par
# admin_required, qui redirige un anonyme vers la connexion (302), pas une API.
REDIRECT_WRITE_ENDPOINTS = frozenset({"fabsuite_acces.reinitialiser_page"})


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
                    if rule.endpoint in REDIRECT_WRITE_ENDPOINTS:
                        self.assertEqual(
                            response.status_code,
                            302,
                            f"{method} {rule.rule} doit renvoyer vers la connexion",
                        )
                        self.assertIn("/admin/login", response.headers.get("Location", ""))
                        continue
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
            "/api/types_activite",
            json={"nom": "Type admin matrice", "icone": "x"},
            headers=access_headers(self.app, "fabtrack.ref.manage"),
        )
        self.assertIn(response.status_code, (200, 201), response.data)
        reference = self.client.get("/api/reference").get_json()
        noms = [item["nom"] for item in reference["types_activite"]]
        self.assertIn("Type admin matrice", noms)

    def test_classes_en_lecture_seule_meme_pour_admin(self):
        login_admin(self.client)
        headers = access_headers(self.app, "fabtrack.ref.manage")
        db = models.get_db()
        try:
            classe_id = db.execute(
                "INSERT INTO classes (nom, actif) VALUES ('Classe Existante', 1)"
            ).lastrowid
            db.commit()
        finally:
            db.close()
        for methode, chemin, payload in (
            ("post", "/api/classes", {"nom": "Nouvelle classe"}),
            ("put", f"/api/classes/{classe_id}", {"nom": "Renommée"}),
            ("delete", f"/api/classes/{classe_id}", None),
            ("post", "/api/classes/mass-delete", {"ids": [classe_id]}),
            ("post", f"/api/classes/{classe_id}/replace-and-delete",
             {"replacement_id": None}),
        ):
            with self.subTest(methode=methode, chemin=chemin):
                kwargs = {"headers": headers}
                if payload is not None:
                    kwargs["json"] = payload
                response = getattr(self.client, methode)(chemin, **kwargs)
                self.assertEqual(response.status_code, 403, response.data)
                corps = response.get_json()
                self.assertFalse(corps.get("success"))
                self.assertIn("lecture seule", corps.get("error", ""))
        reference = self.client.get("/api/reference").get_json()
        self.assertIn(
            "Classe Existante",
            [item["nom"] for item in reference["classes"]],
        )

    def test_le_verrou_des_reglages_ne_bloque_pas_une_mission(self):
        login_admin(self.client)
        with self.client.session_transaction() as session:
            session["admin_unlocked_at"] = time.time() - 31 * 60
            session["must_change_password"] = False

        response = self.client.post(
            "/missions/api/create",
            json={"titre": "Mission apres verrou"},
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertTrue(response.get_json().get("success"))

    def test_le_verrou_des_reglages_ne_bloque_pas_un_mouvement_de_stock(self):
        db = models.get_db()
        try:
            article_id = db.execute(
                "INSERT INTO stock_articles (nom, quantite_actuelle, actif) "
                "VALUES ('Article apres verrou', 10, 1)"
            ).lastrowid
            db.commit()
        finally:
            db.close()

        login_admin(self.client)
        with self.client.session_transaction() as session:
            session["admin_unlocked_at"] = time.time() - 31 * 60
            session["must_change_password"] = False

        response = self.client.post(
            "/stock/api/mouvements",
            json={
                "article_id": article_id,
                "type": "sortie",
                "quantite": 2,
                "notes": "Mouvement apres verrou",
            },
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(response.get_json().get("success"))
        db = models.get_db()
        try:
            quantite = db.execute(
                "SELECT quantite_actuelle FROM stock_articles WHERE id = ?",
                (article_id,),
            ).fetchone()["quantite_actuelle"]
        finally:
            db.close()
        self.assertEqual(quantite, 8)


if __name__ == "__main__":
    unittest.main()
