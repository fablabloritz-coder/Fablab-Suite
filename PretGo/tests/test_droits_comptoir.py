"""Droits PretGo : comptoir ouvert pour créer et rendre, admin pour le reste.

La règle validée garde la création d'un prêt et l'enregistrement d'un retour
accessibles sans connexion. Modifier, prolonger ou supprimer un prêt reste une
action d'administration, comme les exports, les statistiques et la tournée.
"""
import os
import shutil
import sys
import tempfile
import time
import unittest

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

os.environ["TESTING"] = "1"

import database  # noqa: E402


class DroitsComptoirTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="pretgo-droits-")
        cls._orig_db = database.DATABASE_PATH
        cls._orig_data = database.DATA_DIR
        database.DATA_DIR = cls._tmpdir
        database.DATABASE_PATH = os.path.join(cls._tmpdir, "test.db")
        database.init_db()

        import app as app_module
        app_module.app.config.update(TESTING=True)
        cls.app = app_module.app

    @classmethod
    def tearDownClass(cls):
        database.DATA_DIR = cls._orig_data
        database.DATABASE_PATH = cls._orig_db
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        from access_support import client_sans_jeton

        self.client = client_sans_jeton(self.app)

    def _assert_connexion_requise(self, method, path):
        reponse = getattr(self.client, method)(path)
        self.assertEqual(reponse.status_code, 302, path)
        self.assertIn("/admin/login", reponse.headers.get("Location", ""), path)

    def test_creation_et_retour_restent_ouverts(self):
        for path in ("/nouveau-pret", "/retour"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 200)

        reponse = self.client.post("/nouveau-pret", data={})
        self.assertEqual(reponse.status_code, 200)
        self.assertNotIn("/admin/login", reponse.headers.get("Location", ""))

        for path in ("/retour/1", "/retour/masse"):
            with self.subTest(path=path):
                reponse = self.client.post(path, data={})
                self.assertNotIn(
                    "/admin/login", reponse.headers.get("Location", "")
                )

    def test_modifier_prolonger_supprimer_restent_admin(self):
        for method, path in (
            ("get", "/pret/modifier/1"),
            ("post", "/pret/modifier/1"),
            ("post", "/pret/1/prolonger"),
            ("post", "/pret/supprimer/1"),
        ):
            with self.subTest(path=path):
                self._assert_connexion_requise(method, path)

    def test_exports_statistiques_et_tournee_restent_admin(self):
        # Pages et export JSON : redirection vers la connexion comme avant.
        for path in (
            "/export",
            "/statistiques",
            "/tournee",
            "/tournee/etablissement/export",
        ):
            with self.subTest(path=path):
                self._assert_connexion_requise("get", path)
        # Routes d'export CSV branchées : refus 403 sans jeton, même anonyme.
        for path in (
            "/export-prets",
            "/export-prets-en-cours",
            "/export-alertes",
            "/export-personnes",
            "/export-inventaire",
            "/export-reservations",
            "/statistiques/export",
            "/api/admin/rappels-export",
        ):
            with self.subTest(path=path):
                reponse = self.client.get(
                    path, headers={"Accept": "application/json"}
                )
                self.assertEqual(reponse.status_code, 403, path)
                self.assertEqual(
                    reponse.get_json()["code"], "access_password_required"
                )

    def test_un_admin_ouvre_les_exports(self):
        with self.client.session_transaction() as session:
            session["admin_logged_in"] = True
            session["must_change_password"] = False
        self.assertEqual(self.client.get("/export").status_code, 200)

    def test_le_verrou_des_reglages_ne_bloque_pas_un_pret(self):
        conn = database.get_db()
        try:
            personne_id = conn.execute(
                "INSERT INTO personnes (nom, prenom, categorie) "
                "VALUES ('Verrou', 'Paul', 'eleve')"
            ).lastrowid
            conn.commit()
        finally:
            conn.close()

        with self.client.session_transaction() as session:
            session["admin_logged_in"] = True
            session["admin_username"] = "admin"
            session["session_version"] = 0
            session["must_change_password"] = False
            session["last_activity"] = time.time()
            session["admin_unlocked_at"] = time.time() - 31 * 60

        reglages = self.client.get("/admin/reglages")
        self.assertEqual(reglages.status_code, 302)
        self.assertIn("/admin/unlock", reglages.headers["Location"])

        reponse = self.client.post(
            "/nouveau-pret",
            data={
                "personne_id": str(personne_id),
                "free_text_items[]": "Objet apres verrou",
                "duree_type": "jours",
                "duree_jours": "7",
            },
        )
        self.assertNotIn("/admin/unlock", reponse.headers.get("Location", ""))
        self.assertIn(reponse.status_code, (200, 302), reponse.data[:300])

        conn = database.get_db()
        try:
            pret = conn.execute(
                "SELECT descriptif_objets FROM prets WHERE personne_id = ? "
                "ORDER BY id DESC LIMIT 1",
                (personne_id,),
            ).fetchone()
        finally:
            conn.close()
        self.assertIsNotNone(pret)
        self.assertIn("Objet apres verrou", pret["descriptif_objets"])

    def test_le_verrou_des_reglages_ne_bloque_pas_retour_ni_reservation(self):
        from datetime import datetime, timedelta

        conn = database.get_db()
        try:
            personne_id = conn.execute(
                "INSERT INTO personnes (nom, prenom, categorie) "
                "VALUES ('Verrou', 'Claire', 'eleve')"
            ).lastrowid
            conn.commit()
        finally:
            conn.close()

        with self.client.session_transaction() as session:
            session["admin_logged_in"] = True
            session["admin_username"] = "admin"
            session["session_version"] = 0
            session["must_change_password"] = False
            session["last_activity"] = time.time()
            session["admin_unlocked_at"] = time.time() - 31 * 60

        # Prêt puis retour avec le verrou des réglages expiré.
        creation = self.client.post(
            "/nouveau-pret",
            data={
                "personne_id": str(personne_id),
                "free_text_items[]": "Objet retour apres verrou",
                "duree_type": "jours",
                "duree_jours": "7",
            },
        )
        self.assertNotIn("/admin/unlock", creation.headers.get("Location", ""))
        conn = database.get_db()
        try:
            pret_id = conn.execute(
                "SELECT id FROM prets WHERE personne_id = ? ORDER BY id DESC LIMIT 1",
                (personne_id,),
            ).fetchone()["id"]
        finally:
            conn.close()

        retour = self.client.post(f"/retour/{pret_id}", data={})
        self.assertEqual(retour.status_code, 302)
        self.assertNotIn("/admin/unlock", retour.headers.get("Location", ""))
        self.assertIn("/retour", retour.headers.get("Location", ""))
        conn = database.get_db()
        try:
            pret = conn.execute(
                "SELECT retour_confirme FROM prets WHERE id = ?", (pret_id,)
            ).fetchone()
        finally:
            conn.close()
        self.assertEqual(pret["retour_confirme"], 1)

        # Réservation créée avec le même verrou expiré.
        debut = (datetime.now() + timedelta(days=3)).strftime("%Y-%m-%dT%H:%M")
        reservation = self.client.post(
            "/reservations",
            data={
                "personne_id": str(personne_id),
                "date_reservation": debut,
                "res_items_description[]": "Objet reserve apres verrou",
                "res_items_materiel_id[]": "",
            },
        )
        self.assertEqual(reservation.status_code, 302, reservation.data[:300])
        self.assertNotIn(
            "/admin/unlock", reservation.headers.get("Location", "")
        )
        self.assertIn("/reservations", reservation.headers.get("Location", ""))
        conn = database.get_db()
        try:
            ligne = conn.execute(
                "SELECT items_json FROM reservations WHERE personne_id = ? "
                "ORDER BY id DESC LIMIT 1",
                (personne_id,),
            ).fetchone()
        finally:
            conn.close()
        self.assertIsNotNone(ligne)
        self.assertIn("Objet reserve apres verrou", ligne["items_json"])


if __name__ == "__main__":
    unittest.main()
