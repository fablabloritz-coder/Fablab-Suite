"""Corrections de l'audit naif/chaos : dates, erreurs JSON et retour utilisateur.

Couvre la validation serveur des dates de saisie et d'echeance de mission,
les erreurs 400/415 propres sur JSON malforme, la timeline de cloture des
missions et les messages/verrous ajoutes dans les gabarits.
"""
import os
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta

import app as app_module
import models
from auth_support import access_headers, login_admin
from auth_support import annuaire_preparateurs_disponibles


class AuditDatesErreursTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._orig_data_dir = models.DATA_DIR
        cls._orig_db_path = models.DB_PATH
        cls._tmpdir = tempfile.mkdtemp(prefix="fabtrack-audit-dates-")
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

    def setUp(self):
        annuaire_preparateurs_disponibles(self)
        db = models.get_db()
        try:
            db.execute("DELETE FROM consommation_referents")
            db.execute("DELETE FROM consommations")
            db.execute("DELETE FROM mission_events")
            db.execute("DELETE FROM missions")
            db.execute("DELETE FROM preparateurs")
            db.execute("DELETE FROM types_activite")
            self.prep_id = db.execute(
                "INSERT INTO preparateurs (nom, actif) VALUES ('Prep Audit', 1)"
            ).lastrowid
            self.type_id = db.execute(
                "INSERT INTO types_activite (nom, actif, unite_defaut) "
                "VALUES ('Impression 3D', 1, 'g')"
            ).lastrowid
            db.commit()
        finally:
            db.close()

    def _count(self, table):
        db = models.get_db()
        try:
            return db.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()["n"]
        finally:
            db.close()

    def _batch(self, date_saisie, **extra):
        payload = {
            "date_saisie": date_saisie,
            "preparateur_id": self.prep_id,
            "projet_nom": "Projet audit",
            "actions": [{"type_activite_id": self.type_id, "quantite": 1}],
        }
        payload.update(extra)
        return self.client.post("/api/consommations/batch", json=payload)

    # ── Dates de saisie ───────────────────────────────────────
    def test_date_saisie_invalide_est_refusee_sans_ecriture(self):
        reponse = self._batch("pas-une-date")
        self.assertEqual(reponse.status_code, 400, reponse.data)
        corps = reponse.get_json()
        self.assertFalse(corps["success"])
        self.assertIn("date de saisie", corps["error"].lower())
        self.assertEqual(self._count("consommations"), 0)

    def test_date_saisie_future_lointaine_est_refusee(self):
        future = (datetime.now() + timedelta(days=2)).strftime("%Y-%m-%d %H:%M")
        reponse = self._batch(future)
        self.assertEqual(reponse.status_code, 400, reponse.data)
        self.assertIn("futur", reponse.get_json()["error"].lower())
        self.assertEqual(self._count("consommations"), 0)

    def test_date_saisie_proche_dans_la_tolerance_est_acceptee(self):
        proche = (datetime.now() + timedelta(seconds=30)).strftime(
            "%Y-%m-%d %H:%M"
        )
        reponse = self._batch(proche)
        self.assertEqual(reponse.status_code, 201, reponse.data)

    def test_date_saisie_datetime_local_est_normalisee(self):
        valide = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")
        reponse = self._batch(valide)
        self.assertEqual(reponse.status_code, 201, reponse.data)
        conso_id = reponse.get_json()["ids"][0]
        db = models.get_db()
        try:
            ligne = db.execute(
                "SELECT date_saisie FROM consommations WHERE id=?", (conso_id,)
            ).fetchone()
        finally:
            db.close()
        self.assertEqual(ligne["date_saisie"], valide.replace("T", " "))

    def test_creation_unitaire_refuse_date_invalide(self):
        payload = {
            "date_saisie": "2026-02-31 10:00",
            "preparateur_id": self.prep_id,
            "type_activite_id": self.type_id,
            "quantite": 1,
        }
        reponse = self.client.post("/api/consommations", json=payload)
        self.assertEqual(reponse.status_code, 400, reponse.data)
        self.assertFalse(reponse.get_json()["success"])
        self.assertEqual(self._count("consommations"), 0)

    def test_modification_refuse_date_invalide_et_conserve_l_ancienne(self):
        valide = (datetime.now() - timedelta(days=2)).strftime("%Y-%m-%d %H:%M")
        creation = self._batch(valide)
        self.assertEqual(creation.status_code, 201, creation.data)
        conso_id = creation.get_json()["ids"][0]

        reponse = self.client.put(
            f"/api/consommations/{conso_id}",
            json={
                "date_saisie": "2099-01-01 10:00",
                "preparateur_id": self.prep_id,
                "type_activite_id": self.type_id,
                "quantite": 1,
            },
            headers=access_headers(app_module.app, "fabtrack.consumption.edit"),
        )
        self.assertEqual(reponse.status_code, 400, reponse.data)
        self.assertIn("futur", reponse.get_json()["error"].lower())
        db = models.get_db()
        try:
            ligne = db.execute(
                "SELECT date_saisie FROM consommations WHERE id=?", (conso_id,)
            ).fetchone()
        finally:
            db.close()
        self.assertEqual(ligne["date_saisie"], valide)

    # ── Date d'echeance des missions ─────────────────────────
    def test_mission_date_echeance_invalide_refusee(self):
        reponse = self.client.post(
            "/missions/api/create",
            json={"titre": "Mission audit", "date_echeance": "2026-13-99"},
        )
        self.assertEqual(reponse.status_code, 400, reponse.data)
        self.assertIn("échéance", reponse.get_json()["error"].lower())
        self.assertEqual(self._count("missions"), 0)

    def test_mission_date_echeance_invalide_en_modification(self):
        creation = self.client.post(
            "/missions/api/create",
            json={"titre": "Mission audit", "date_echeance": "2026-12-31"},
        )
        self.assertEqual(creation.status_code, 201, creation.data)
        mission_id = creation.get_json()["data"]["id"]
        reponse = self.client.put(
            f"/missions/api/{mission_id}",
            json={"date_echeance": "2026-02-30"},
        )
        self.assertEqual(reponse.status_code, 400, reponse.data)
        mission = next(
            m for m in self.client.get("/missions/api/list").get_json()["data"]
            if m["id"] == mission_id
        )
        self.assertEqual(mission["date_echeance"], "2026-12-31")

    # ── Erreurs JSON / identifiants ──────────────────────────
    def test_json_malforme_donne_un_400_json_propre(self):
        for methode, url in (
            ("post", "/api/consommations/batch"),
            ("post", "/missions/api/create"),
            ("put", "/missions/api/1"),
        ):
            reponse = getattr(self.client, methode)(
                url,
                data="{bad",
                content_type="application/json",
            )
            self.assertEqual(reponse.status_code, 400, (url, reponse.data))
            self.assertEqual(reponse.content_type.split(";")[0], "application/json")
            corps = reponse.get_json()
            self.assertFalse(corps["success"])
            self.assertIn("invalide", corps["error"].lower())
            self.assertNotIn("Traceback", reponse.get_data(as_text=True))

    def test_mauvais_content_type_donne_un_415_json_propre(self):
        reponse = self.client.post(
            "/missions/api/create",
            data="{}",
            content_type="text/plain",
        )
        self.assertEqual(reponse.status_code, 415, reponse.data)
        self.assertEqual(reponse.content_type.split(";")[0], "application/json")
        self.assertFalse(reponse.get_json()["success"])

    def test_mission_identifiant_inexistant_et_payload_liste(self):
        reponse = self.client.put(
            "/missions/api/999999",
            json={"date_echeance": "pas-une-date"},
        )
        self.assertEqual(reponse.status_code, 404, reponse.data)
        self.assertIn("non trouvée", reponse.get_json()["error"].lower())

        reponse = self.client.post("/missions/api/create", json=["x"])
        self.assertEqual(reponse.status_code, 400, reponse.data)
        self.assertFalse(reponse.get_json()["success"])

    # ── Timeline de cloture ──────────────────────────────────
    def _mission_courante(self, mission_id):
        liste = self.client.get("/missions/api/list").get_json()["data"]
        return next(m for m in liste if m["id"] == mission_id)

    def test_completed_at_seulement_termine_et_derniere_cloture(self):
        creation = self.client.post(
            "/missions/api/create",
            json={"titre": "Mission timeline audit"},
        )
        self.assertEqual(creation.status_code, 201, creation.data)
        mission_id = creation.get_json()["data"]["id"]

        mission = self._mission_courante(mission_id)
        self.assertIsNone(mission["completed_at"])

        self.client.put(f"/missions/api/{mission_id}", json={"statut": "en_cours"})
        mission = self._mission_courante(mission_id)
        self.assertIsNone(mission["completed_at"])

        self.assertEqual(
            self.client.put(
                f"/missions/api/{mission_id}", json={"statut": "termine"}
            ).status_code,
            200,
        )
        mission = self._mission_courante(mission_id)
        self.assertTrue(mission["completed_at"])
        self.assertTrue(mission["timeline_finished_at"])

        # Premiere cloture ancienne, puis reouverture : completed_at redevient
        # vide mais la timeline garde la derniere date de cloture.
        db = models.get_db()
        try:
            db.execute(
                "UPDATE mission_events SET created_at='2025-01-01 10:00:00' "
                "WHERE mission_id=? AND to_statut='termine'",
                (mission_id,),
            )
            db.commit()
        finally:
            db.close()
        self.client.put(f"/missions/api/{mission_id}", json={"statut": "en_cours"})
        mission = self._mission_courante(mission_id)
        self.assertIsNone(mission["completed_at"])
        self.assertEqual(mission["timeline_finished_at"], "2025-01-01 10:00:00")

        self.client.put(f"/missions/api/{mission_id}", json={"statut": "termine"})
        mission = self._mission_courante(mission_id)
        self.assertTrue(mission["completed_at"])
        self.assertNotEqual(
            mission["timeline_finished_at"], "2025-01-01 10:00:00"
        )
        self.assertEqual(
            mission["timeline_finished_at"], mission["completed_at"]
        )

    # ── Gabarits : messages et verrous ───────────────────────
    def test_gabarits_contiennent_message_aucun_referent_et_verrous(self):
        accueil = self.client.get("/").get_data(as_text=True)
        self.assertIn("Aucun référent trouvé", accueil)
        self.assertIn("setSubmitBusy", accueil)
        self.assertIn("FabSuiteBrouillon.clear", accueil)
        self.assertIn("lookup-suggestion-empty", accueil)

        historique = self.client.get("/historique").get_data(as_text=True)
        self.assertIn("Aucun référent trouvé", historique)
        self.assertIn("editEntrySubmitBtn", historique)

        missions = self.client.get("/missions/").get_data(as_text=True)
        self.assertIn("FabSuiteBrouillon.clear", missions)
        self.assertIn("saveCategory(this)", missions)
        self.assertIn("onclick=\"addStep(this)\"", missions)


if __name__ == "__main__":
    unittest.main()
