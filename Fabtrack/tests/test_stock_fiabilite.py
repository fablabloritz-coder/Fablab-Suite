"""Fiabilisation du module Stock FabTrack.

Couvre : statuts/alertes, unités harmonisées, saisie explicite planches /
bobines, stock négatif en déficit non bloquant, déductions avec avertissement,
validations, dates locales, auteur des mouvements, erreur JSON, fournisseurs
en PUT partiel, inventaire, migration des doublons et icônes.
"""

import json
import os
import shutil
import sqlite3
import tempfile
import unittest
from datetime import datetime
from unittest.mock import patch

import app as app_module
import annuaire_personnes
import models
from auth_support import access_headers, login_admin
from stock_logic import (
    classify_stock_status,
    consumed_quantity_for_unit,
    is_stock_alert,
)


class StockFiabiliteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._orig_data_dir = models.DATA_DIR
        cls._orig_db_path = models.DB_PATH
        cls._tmpdir = tempfile.mkdtemp(prefix="fabtrack-stock-fiab-")
        models.DATA_DIR = cls._tmpdir
        models.DB_PATH = os.path.join(cls._tmpdir, "fabtrack_test.db")
        models.init_db()
        app_module.app.config.update(TESTING=True)
        app_module._db_initialized = True
        cls.client = app_module.app.test_client()
        login_admin(cls.client)
        with cls.client.session_transaction() as session:
            session["admin_username"] = "admin"

    @classmethod
    def tearDownClass(cls):
        models.DATA_DIR = cls._orig_data_dir
        models.DB_PATH = cls._orig_db_path
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        # Ces tests portent sur le stock avec un compte local historique :
        # l'Annuaire est simulé disponible (liste de fiches vide).
        patcher = patch.object(
            annuaire_personnes, "fiches_preparateurs", return_value=[]
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        db = models.get_db()
        try:
            db.execute("DELETE FROM consommation_referents")
            db.execute("DELETE FROM consommations")
            db.execute("DELETE FROM stock_mouvements")
            db.execute("DELETE FROM stock_articles")
            db.execute("DELETE FROM stock_fournisseur_materiaux")
            db.execute("DELETE FROM stock_fournisseurs")
            db.execute("DELETE FROM machine_type_materiau")
            db.execute("DELETE FROM machine_type_activite")
            db.execute("DELETE FROM materiau_machine")
            db.execute("DELETE FROM materiaux")
            db.execute("DELETE FROM machines")
            db.execute("DELETE FROM preparateurs")
            db.execute("DELETE FROM types_activite")
            db.commit()
        finally:
            db.close()
        login_admin(self.client)
        with self.client.session_transaction() as session:
            session["admin_username"] = "admin"

    # ── outils ──
    def _headers(self, action="fabtrack.stock.manage"):
        return access_headers(app_module.app, action)

    def _add_article(self, payload, expected=200):
        response = self.client.post(
            "/stock/api/articles", json=payload, headers=self._headers()
        )
        self.assertEqual(response.status_code, expected, response.data)
        body = response.get_json()
        if expected == 200:
            self.assertTrue(body.get("success"), body)
            return body
        return body

    def _add_material(self, nom, unite):
        db = models.get_db()
        try:
            mid = db.execute(
                "INSERT INTO materiaux (nom, unite, actif) VALUES (?,?,1)",
                (nom, unite),
            ).lastrowid
            db.commit()
            return mid
        finally:
            db.close()

    def _activity_setup(self, unite="g"):
        db = models.get_db()
        try:
            prep = db.execute(
                "INSERT INTO preparateurs (nom, actif) VALUES ('Prep',1)"
            ).lastrowid
            type_name = "Impression 3D" if unite == "g" else "Découpe Laser"
            typ = db.execute(
                "INSERT INTO types_activite (nom, actif, unite_defaut) VALUES (?,1,?)",
                (type_name, unite),
            ).lastrowid
            machine = db.execute(
                "INSERT INTO machines (nom, type_activite_id, actif) VALUES ('M1',?,1)",
                (typ,),
            ).lastrowid
            db.execute(
                "INSERT INTO machine_type_activite (machine_id, type_activite_id) VALUES (?,?)",
                (machine, typ),
            )
            db.commit()
            return prep, typ, machine
        finally:
            db.close()

    def _link_material(self, machine, typ, mid):
        db = models.get_db()
        try:
            db.execute(
                "INSERT INTO machine_type_materiau (machine_id, type_activite_id, materiau_id) "
                "VALUES (?,?,?)",
                (machine, typ, mid),
            )
            db.commit()
        finally:
            db.close()

    def _movement(self, payload, expected=200):
        response = self.client.post(
            "/stock/api/mouvements", json=payload,
            headers=self._headers("fabtrack.stock.movement"),
        )
        self.assertEqual(response.status_code, expected, response.data)
        return response.get_json()

    # ── 1. Statuts et règle d'alerte ──
    def test_statuts_et_alertes(self):
        self.assertEqual(classify_stock_status(-0.001), "deficit")
        self.assertEqual(classify_stock_status(0), "vide")
        self.assertEqual(classify_stock_status(0, 5), "vide")
        self.assertEqual(classify_stock_status(5, 5), "faible")
        self.assertEqual(classify_stock_status(4.9, 5), "faible")
        self.assertEqual(classify_stock_status(5.1, 5), "ok")
        self.assertEqual(classify_stock_status(1, None), "ok")
        self.assertEqual(classify_stock_status(0, None), "vide")
        self.assertEqual(classify_stock_status(-1, None), "deficit")
        # Le déficit et le vide comptent comme alertes, exactement au seuil aussi.
        for qte, mini in ((-1, None), (0, None), (5, 5), (4, 5)):
            self.assertTrue(is_stock_alert(qte, mini))
        self.assertFalse(is_stock_alert(6, 5))
        self.assertFalse(is_stock_alert(1, None))

    # ── 2. Un seul article par matériau et harmonisation d'unité ──
    def test_un_seul_article_par_materiau(self):
        mid = self._add_material("MDF 3mm", "m²")
        first = self._add_article({
            "nom": "MDF 3mm", "materiau_id": mid, "unite": "m²",
            "quantite_actuelle": 4,
        })
        self.assertEqual(first["unite"], "m²")

        duplicate = self._add_article({
            "nom": "MDF bis", "materiau_id": mid, "unite": "m²",
            "quantite_actuelle": 1,
        }, expected=409)
        self.assertIn("existe déjà", duplicate["error"])

        # Unité incompatible avec le matériau refusée explicitement.
        bad_unit = self._add_article({
            "nom": "MDF grammes", "materiau_id": mid, "unite": "g",
        }, expected=400)
        self.assertIn("unité du matériau", bad_unit["error"].lower())

        # Changer l'unité ou le matériau d'un article qui a déjà du stock
        # réinterpréterait les valeurs : refusé explicitement.
        aid = first["id"]
        change_unit = self.client.put(
            f"/stock/api/articles/{aid}", json={"unite": "g"},
            headers=self._headers(),
        )
        self.assertEqual(change_unit.status_code, 400, change_unit.data)
        libre = self._add_article({
            "nom": "Article libre", "unite": "pièces", "quantite_actuelle": 3,
        })
        change_libre = self.client.put(
            f"/stock/api/articles/{libre['id']}", json={"unite": "g"},
            headers=self._headers(),
        )
        self.assertEqual(change_libre.status_code, 400, change_libre.data)
        self.assertIn("réinterpréterait", change_libre.get_json()["error"])
        other_mid = self._add_material("MDF 5mm", "m²")
        change_mat = self.client.put(
            f"/stock/api/articles/{aid}", json={"materiau_id": other_mid},
            headers=self._headers(),
        )
        self.assertEqual(change_mat.status_code, 400, change_mat.data)
        self.assertIn("Changer le matériau", change_mat.get_json()["error"])

        # Matériaux : unités limitées au référentiel des consommations.
        mat_headers = self._headers("fabtrack.machine.material.manage")
        bad_material = self.client.post(
            "/api/materiaux", json={"nom": "Liquide", "unite": "litre"},
            headers=mat_headers,
        )
        self.assertEqual(bad_material.status_code, 400, bad_material.data)
        good_material = self.client.post(
            "/api/materiaux", json={"nom": "PLA kg", "unite": "kg"},
            headers=mat_headers,
        )
        self.assertEqual(good_material.status_code, 200, good_material.data)
        db = models.get_db()
        try:
            stored = db.execute(
                "SELECT unite FROM materiaux WHERE id=?",
                (good_material.get_json()["id"],),
            ).fetchone()[0]
        finally:
            db.close()
        self.assertEqual(stored, "g")
        # Changer l'unité d'un matériau lié à un article avec du stock : refusé.
        change_material_unit = self.client.put(
            f"/api/materiaux/{mid}", json={"nom": "MDF 3mm", "unite": "g"},
            headers=mat_headers,
        )
        self.assertEqual(change_material_unit.status_code, 400, change_material_unit.data)

    # ── 3. Mouvement explicite planches/bobines, négatif en déficit ──
    def test_mouvement_planches_negatif_en_deficit(self):
        mid = self._add_material("Plexi 3mm", "m²")
        article = self._add_article({
            "nom": "Plexi 3mm", "materiau_id": mid, "unite": "m²",
            "longueur_cm": 200, "largeur_cm": 100,
            "quantite_actuelle": 2, "quantite_minimum": 1,
        })
        aid = article["id"]
        body = self._movement({
            "article_id": aid, "type": "sortie",
            "saisie_mode": "planches", "nombre_planches": 3,
            "longueur_cm": 200, "largeur_cm": 100,
        })
        self.assertTrue(body["success"])
        self.assertAlmostEqual(body["quantite"], 6.0, places=6)
        self.assertAlmostEqual(body["quantite_apres"], -4.0, places=6)
        self.assertEqual(body["statut"], "deficit")
        self.assertIn("négatif", body["avertissement"].lower())

        detail = self.client.get(f"/stock/api/articles/{aid}").get_json()
        self.assertEqual(detail["statut"], "deficit")
        self.assertTrue(detail["alerte"])

        db = models.get_db()
        try:
            mvt = db.execute(
                "SELECT * FROM stock_mouvements WHERE article_id=? ORDER BY id DESC",
                (aid,),
            ).fetchone()
        finally:
            db.close()
        self.assertEqual(mvt["utilisateur"], "admin")
        self.assertTrue(mvt["date"].startswith(datetime.now().strftime("%Y-%m-%d")))

    def test_mouvement_bobines_et_validations(self):
        mid = self._add_material("PLA", "g")
        article = self._add_article({
            "nom": "PLA", "materiau_id": mid, "unite": "g",
            "poids_bobine_g": 1000, "quantite_actuelle": 2000,
        })
        aid = article["id"]
        body = self._movement({
            "article_id": aid, "type": "sortie",
            "saisie_mode": "bobines", "nombre_bobines": 0.5,
        })
        self.assertAlmostEqual(body["quantite"], 500.0, places=6)
        self.assertAlmostEqual(body["quantite_apres"], 1500.0, places=6)

        # Validations sans exception 500.
        for payload, expected in (
            ({"article_id": 99999, "type": "sortie", "quantite": 1}, 404),
            ({"article_id": aid, "type": "sortie", "quantite": "abc"}, 400),
            ({"article_id": aid, "type": "sortie", "quantite": -3}, 400),
            ({"article_id": aid, "type": "autre", "quantite": 1}, 400),
            ({"article_id": aid, "type": "sortie", "saisie_mode": "planches"}, 400),
            ({"article_id": aid, "type": "sortie", "quantite": 0}, 400),
            ({"type": "sortie", "quantite": 1}, 400),
        ):
            with self.subTest(payload=payload):
                response = self.client.post(
                    "/stock/api/mouvements", json=payload,
                    headers=self._headers("fabtrack.stock.movement"),
                )
                self.assertEqual(response.status_code, expected, response.data)
                self.assertIn("error", response.get_json())

    def test_deduction_surface_depuis_dimensions(self):
        prep, typ, machine = self._activity_setup("m²")
        mid = self._add_material("Plexi dims", "m²")
        self._link_material(machine, typ, mid)
        aid = self._add_article({
            "nom": "Plexi dims", "materiau_id": mid, "unite": "m²",
            "quantite_actuelle": 10,
        })["id"]
        response = self.client.post("/api/consommations/batch", json={
            "date_saisie": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "preparateur_id": prep,
            "confirmer_alertes": 1, "confirmer_doublon": 1,
            "actions": [{
                "type_activite_id": typ, "machine_id": machine,
                "materiau_id": mid, "unite": "m²",
                "longueur_mm": 1000, "largeur_mm": 1000,
            }],
        })
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.get_json()["avertissements_stock"], [])
        db = models.get_db()
        try:
            qte = db.execute(
                "SELECT quantite_actuelle FROM stock_articles WHERE id=?", (aid,)
            ).fetchone()[0]
            surface = db.execute(
                "SELECT surface_m2 FROM consommations ORDER BY id DESC LIMIT 1"
            ).fetchone()[0]
        finally:
            db.close()
        self.assertAlmostEqual(surface, 1.0, places=6)
        self.assertAlmostEqual(qte, 9.0, places=6)

    # ── 4. Déduction stock : stricte et jamais silencieuse ──
    def test_deduction_unites_et_avertissements(self):
        prep, typ, machine = self._activity_setup("g")
        mid = self._add_material("PLA", "g")
        self._link_material(machine, typ, mid)
        aid = self._add_article({
            "nom": "PLA", "materiau_id": mid, "unite": "g",
            "quantite_actuelle": 1000,
        })["id"]

        # Déduction correcte en g.
        response = self.client.post("/api/consommations/batch", json={
            "date_saisie": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "preparateur_id": prep,
            "confirmer_alertes": 1, "confirmer_doublon": 1,
            "actions": [{
                "type_activite_id": typ, "machine_id": machine,
                "materiau_id": mid, "poids_grammes": 25,
                "unite": "g", "quantite": 25,
            }],
        })
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.get_json()["avertissements_stock"], [])
        db = models.get_db()
        try:
            qte = db.execute(
                "SELECT quantite_actuelle FROM stock_articles WHERE id=?", (aid,)
            ).fetchone()[0]
            mvt = db.execute(
                "SELECT * FROM stock_mouvements WHERE article_id=? ORDER BY id DESC",
                (aid,),
            ).fetchone()
        finally:
            db.close()
        self.assertEqual(qte, 975.0)
        self.assertEqual(mvt["utilisateur"], "admin")
        self.assertTrue(mvt["date"].startswith(datetime.now().strftime("%Y-%m-%d")))

        # Matériau sans article de stock : avertissement clair, saisie acceptée.
        mid2 = self._add_material("PETG", "g")
        self._link_material(machine, typ, mid2)
        response = self.client.post("/api/consommations/batch", json={
            "date_saisie": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "preparateur_id": prep,
            "confirmer_alertes": 1, "confirmer_doublon": 1,
            "actions": [{
                "type_activite_id": typ, "machine_id": machine,
                "materiau_id": mid2, "poids_grammes": 10,
                "unite": "g", "quantite": 10,
            }],
        })
        self.assertEqual(response.status_code, 201, response.data)
        warnings = response.get_json()["avertissements_stock"]
        self.assertTrue(warnings)
        self.assertIn("aucun article de stock", warnings[0])
        self.assertIn("PETG", warnings[0])

        # Unité non convertible : on ne déduit rien et on le signale.
        mid3 = self._add_material("Liquide", "litre")
        self._link_material(machine, typ, mid3)
        db = models.get_db()
        try:
            aid3 = db.execute(
                "INSERT INTO stock_articles (nom, materiau_id, unite, quantite_actuelle, actif) "
                "VALUES ('Liquide', ?, 'litre', 50, 1)", (mid3,)
            ).lastrowid
            db.commit()
        finally:
            db.close()
        response = self.client.post("/api/consommations/batch", json={
            "date_saisie": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "preparateur_id": prep,
            "confirmer_alertes": 1, "confirmer_doublon": 1,
            "actions": [{
                "type_activite_id": typ, "machine_id": machine,
                "materiau_id": mid3, "poids_grammes": 5,
                "unite": "g", "quantite": 5,
            }],
        })
        self.assertEqual(response.status_code, 201, response.data)
        warnings = response.get_json()["avertissements_stock"]
        self.assertTrue(warnings)
        self.assertIn("non convertible", warnings[0])
        db = models.get_db()
        try:
            qte3 = db.execute(
                "SELECT quantite_actuelle FROM stock_articles WHERE id=?", (aid3,)
            ).fetchone()[0]
        finally:
            db.close()
        self.assertEqual(qte3, 50.0)

        # Une erreur d'écriture stock n'est plus avalée en silence.
        mid4 = self._add_material("ABS", "g")
        self._link_material(machine, typ, mid4)
        self._add_article({
            "nom": "ABS", "materiau_id": mid4, "unite": "g",
            "quantite_actuelle": 500,
        })
        with patch("routes.api_consommations._write_stock_movement",
                   side_effect=RuntimeError("panne simulée")):
            response = self.client.post("/api/consommations/batch", json={
                "date_saisie": datetime.now().strftime("%Y-%m-%d %H:%M"),
                "preparateur_id": prep,
                "confirmer_alertes": 1, "confirmer_doublon": 1,
                "actions": [{
                    "type_activite_id": typ, "machine_id": machine,
                    "materiau_id": mid4, "poids_grammes": 10,
                    "unite": "g", "quantite": 10,
                }],
            })
        self.assertEqual(response.status_code, 201, response.data)
        warnings = response.get_json()["avertissements_stock"]
        self.assertTrue(warnings)
        self.assertIn("n'a pas pu être enregistrée", warnings[0])

        # Occurrences (multiplicateur) ne sont pas des pièces : pas de déduction.
        qty, raison = consumed_quantity_for_unit(
            {"quantite": 3, "unite": "occurrences"}, "pièces"
        )
        self.assertIsNone(qty)
        self.assertIn("occurrences", raison)

    # ── 5. Fournisseurs : PUT partiel, nom vide, id inexistant ──
    def test_fournisseur_put_partiel_et_validations(self):
        mid = self._add_material("MDF", "m²")
        created = self.client.post("/stock/api/fournisseurs", json={
            "nom": "Fournisseur A", "contact": "Jean", "email": "a@example.org",
            "telephone": "0102030405", "notes": "note initiale",
            "materiau_ids": [mid],
        }, headers=self._headers())
        self.assertEqual(created.status_code, 200, created.data)
        fid = created.get_json()["id"]

        # PUT partiel : seul le nom change, le reste est conservé.
        updated = self.client.put(
            f"/stock/api/fournisseurs/{fid}", json={"nom": "Fournisseur B"},
            headers=self._headers(),
        )
        self.assertEqual(updated.status_code, 200, updated.data)
        detail = self.client.get(f"/stock/api/fournisseurs/{fid}").get_json()
        self.assertEqual(detail["nom"], "Fournisseur B")
        self.assertEqual(detail["contact"], "Jean")
        self.assertEqual(detail["email"], "a@example.org")
        self.assertEqual(detail["telephone"], "0102030405")
        self.assertEqual(detail["notes"], "note initiale")
        self.assertEqual(detail["materiau_ids"], [mid])

        # Un champ explicitement vide peut être effacé.
        cleared = self.client.put(
            f"/stock/api/fournisseurs/{fid}", json={"notes": "", "materiau_ids": []},
            headers=self._headers(),
        )
        self.assertEqual(cleared.status_code, 200, cleared.data)
        detail = self.client.get(f"/stock/api/fournisseurs/{fid}").get_json()
        self.assertEqual(detail["notes"], "")
        self.assertEqual(detail["materiau_ids"], [])
        self.assertEqual(detail["contact"], "Jean")

        # Nom vide refusé, id inexistant -> 404 (PUT, POST, archive).
        for response in (
            self.client.put(
                f"/stock/api/fournisseurs/{fid}", json={"nom": "   "},
                headers=self._headers(),
            ),
            self.client.put(
                "/stock/api/fournisseurs/99999", json={"nom": "X"},
                headers=self._headers(),
            ),
            self.client.post(
                "/stock/api/fournisseurs/99999", json={"nom": "X"},
                headers=self._headers(),
            ),
            self.client.post(
                "/stock/api/fournisseurs/99999/archiver", json={},
                headers=self._headers(),
            ),
        ):
            self.assertIn(response.status_code, (400, 404), response.data)
            self.assertFalse(response.get_json().get("success", True))
        self.assertEqual(
            self.client.put(
                f"/stock/api/fournisseurs/{fid}", json={"nom": " "},
                headers=self._headers(),
            ).status_code, 400,
        )
        self.assertEqual(
            self.client.put(
                "/stock/api/fournisseurs/99999", json={"nom": "X"},
                headers=self._headers(),
            ).status_code, 404,
        )

    # ── 6. Inventaire validé et erreurs JSON ──
    def test_inventaire_et_erreurs_json(self):
        aid = self._add_article({
            "nom": "Article inventaire", "unite": "pièces",
            "quantite_actuelle": 10,
        })["id"]
        inventaire_headers = self._headers("fabtrack.stock.inventory.validate")
        bad = self.client.post(
            "/stock/api/inventaire/valider",
            json={f"compte_{aid}": "abc"}, headers=inventaire_headers,
        )
        self.assertEqual(bad.status_code, 400, bad.data)
        negative = self.client.post(
            "/stock/api/inventaire/valider",
            json={f"compte_{aid}": -2}, headers=inventaire_headers,
        )
        self.assertEqual(negative.status_code, 400, negative.data)

        ok = self.client.post(
            "/stock/api/inventaire/valider",
            json={f"compte_{aid}": 7}, headers=self._headers("fabtrack.stock.inventory.validate"),
        )
        self.assertEqual(ok.status_code, 200, ok.data)
        self.assertEqual(ok.get_json()["ajustements"], 1)
        db = models.get_db()
        try:
            qte = db.execute(
                "SELECT quantite_actuelle FROM stock_articles WHERE id=?", (aid,)
            ).fetchone()[0]
            mvt = db.execute(
                "SELECT * FROM stock_mouvements WHERE article_id=? ORDER BY id DESC",
                (aid,),
            ).fetchone()
        finally:
            db.close()
        self.assertEqual(qte, 7.0)
        self.assertEqual(mvt["source"], "inventaire")
        self.assertEqual(mvt["utilisateur"], "admin")
        self.assertEqual(mvt["auteur_cle"], "admin")
        self.assertTrue(mvt["date"].startswith(datetime.now().strftime("%Y-%m-%d")))

        # 404 JSON sous /stock/api/...
        not_found = self.client.get("/stock/api/route-inconnue")
        self.assertEqual(not_found.status_code, 404)
        self.assertTrue(not_found.is_json)

        # 500 JSON sous /stock/api/... même hors JSON.
        old_propagate = app_module.app.config.get("PROPAGATE_EXCEPTIONS")
        app_module.app.config["PROPAGATE_EXCEPTIONS"] = False
        try:
            with patch("routes.api_stock.get_db", side_effect=RuntimeError("boom")):
                boom = self.client.get("/stock/api/articles")
        finally:
            app_module.app.config["PROPAGATE_EXCEPTIONS"] = old_propagate
        self.assertEqual(boom.status_code, 500)
        self.assertTrue(boom.is_json)
        self.assertIn("error", boom.get_json())

        # Validations article : 404, valeurs invalides -> 400 JSON.
        self.assertEqual(
            self.client.put(
                "/stock/api/articles/99999", json={"nom": "X"},
                headers=self._headers(),
            ).status_code, 404,
        )
        self.assertEqual(
            self.client.post(
                "/stock/api/articles", json={"nom": "Mauvais", "quantite_actuelle": "abc"},
                headers=self._headers(),
            ).status_code, 400,
        )

    # ── 7. Tableau de bord, filtres, widget et notifications ──
    def test_dashboard_filtres_widget_et_notifications(self):
        db = models.get_db()
        try:
            active_cat = db.execute(
                "INSERT INTO types_activite (nom, icone, couleur, actif) VALUES ('Cat Active','🔧','#111',1)"
            ).lastrowid
            disabled_cat = db.execute(
                "INSERT INTO types_activite (nom, icone, couleur, actif) VALUES ('Cat Off','🔧','#222',0)"
            ).lastrowid
            rows = [
                ("Deficit", None, -2, 5, 1),
                ("Zero", None, 0, 5, 1),
                ("ExactSeuil", None, 5, 5, 1),
                ("AuDessus", None, 6, 5, 1),
                ("SansSeuilBas", None, 0, None, 1),
                ("SansCategorie", None, 3, None, 1),
                ("CategorieOff", disabled_cat, 3, None, 1),
            ]
            for nom, cat, qte, mini, actif in rows:
                db.execute(
                    "INSERT INTO stock_articles (nom, categorie_id, unite, quantite_actuelle, quantite_minimum, actif) "
                    "VALUES (?,?,?,?,?,?)",
                    (nom, cat, "pièces", qte, mini, actif),
                )
            db.commit()
        finally:
            db.close()

        dashboard = self.client.get("/stock/")
        self.assertEqual(dashboard.status_code, 200, dashboard.data)
        html = dashboard.get_data(as_text=True)
        self.assertIn("Déficit", html)
        self.assertIn("Sans catégorie", html)
        self.assertIn("Désactivée", html)
        self.assertIn("SansCategorie", html)
        self.assertIn("CategorieOff", html)
        self.assertIn("Cat Off", html)

        def names_for(query):
            response = self.client.get("/stock/articles?" + query)
            self.assertEqual(response.status_code, 200, response.data)
            text = response.get_data(as_text=True)
            return text

        self.assertIn("Deficit", names_for("statut=deficit"))
        self.assertNotIn("ExactSeuil", names_for("statut=deficit"))
        self.assertIn("ExactSeuil", names_for("statut=faible"))
        self.assertNotIn("AuDessus", names_for("statut=faible"))
        self.assertIn("Zero", names_for("statut=vide"))
        self.assertIn("AuDessus", names_for("statut=ok"))
        self.assertNotIn("ExactSeuil", names_for("statut=ok"))
        self.assertNotIn("Deficit", names_for("statut=ok"))

        widget = self.client.get("/api/fabsuite/widget/stock-low")
        self.assertEqual(widget.status_code, 200, widget.data)
        items = widget.get_json()["items"]
        labels = {item["label"]: item for item in items}
        self.assertTrue(any("Déficit" in k and k.startswith("Deficit") for k in labels))
        self.assertTrue(any("Vide" in k and k.startswith("Zero") for k in labels))
        self.assertTrue(any("Faible" in k and k.startswith("ExactSeuil") for k in labels))
        self.assertFalse(any(k.startswith("AuDessus") for k in labels))
        self.assertFalse(any("OK" in item["value"] for item in items))

        notifs = self.client.get("/api/fabsuite/notifications")
        self.assertEqual(notifs.status_code, 200, notifs.data)
        payload = notifs.get_json()["notifications"]
        stock_notifs = [n for n in payload if n["id"].startswith("stock-low-")]
        titles = " | ".join(n["title"] for n in stock_notifs)
        self.assertIn("Stock en déficit — Deficit", titles)
        self.assertIn("Stock vide — Zero", titles)
        self.assertIn("Stock faible — ExactSeuil", titles)
        self.assertNotIn("AuDessus", titles)


class StockMigrationEtInstallationTests(unittest.TestCase):
    def setUp(self):
        self._orig_data_dir = models.DATA_DIR
        self._orig_db_path = models.DB_PATH
        self._tmpdir = tempfile.mkdtemp(prefix="fabtrack-stock-mig-")
        models.DATA_DIR = self._tmpdir
        models.DB_PATH = os.path.join(self._tmpdir, "fabtrack_test.db")
        app_module.app.config.update(TESTING=True)
        app_module._db_initialized = True
        self.client = app_module.app.test_client()
        login_admin(self.client)

    def tearDown(self):
        models.DATA_DIR = self._orig_data_dir
        models.DB_PATH = self._orig_db_path
        shutil.rmtree(self._tmpdir, ignore_errors=True)

    def test_migration_auteur_cle_des_mouvements_admin_sans_perte(self):
        models.init_db()
        db = models.get_db()
        try:
            article = db.execute(
                "INSERT INTO stock_articles (nom, unite, quantite_actuelle, actif) "
                "VALUES ('Article migration auteur', 'g', 10, 1)"
            ).lastrowid
            for index in range(4):
                db.execute(
                    "INSERT INTO stock_mouvements (article_id, type, quantite, "
                    "quantite_avant, quantite_apres, source, utilisateur, "
                    "auteur_cle, notes, date) VALUES (?, 'entree', 1, 0, 1, "
                    "'manuel', 'admin', '', ?, '2026-12-01 10:00:00')",
                    (article, f"ancien {index}"),
                )
            db.commit()
        finally:
            db.close()
        models.init_db()
        db = models.get_db()
        try:
            lignes = db.execute(
                "SELECT utilisateur, auteur_cle, notes FROM stock_mouvements "
                "WHERE article_id=? ORDER BY id", (article,)
            ).fetchall()
        finally:
            db.close()
        self.assertEqual(len(lignes), 4)
        self.assertTrue(all(r["auteur_cle"] == "admin" for r in lignes))
        self.assertTrue(all(r["utilisateur"] == "admin" for r in lignes))
        self.assertEqual([r["notes"] for r in lignes], [f"ancien {i}" for i in range(4)])

    def test_migration_doublons_unites_et_mouvements_sans_perte(self):
        models.init_db()
        db = models.get_db()
        try:
            # Base historique : avant la migration, l'index unique n'existe pas
            # encore et des doublons actifs par matériau sont possibles.
            db.execute("DROP INDEX IF EXISTS idx_stock_articles_materiau_unique")
            pla = db.execute(
                "INSERT INTO materiaux (nom, unite, actif) VALUES ('PLA','g',1)"
            ).lastrowid
            # Article en kg, doublon en g avec seuil et mouvements.
            a1 = db.execute(
                "INSERT INTO stock_articles (nom, materiau_id, unite, quantite_actuelle, prix_unitaire, actif) "
                "VALUES ('PLA bobine', ?, 'kg', 2, 20, 1)", (pla,)
            ).lastrowid
            a2 = db.execute(
                "INSERT INTO stock_articles (nom, materiau_id, unite, quantite_actuelle, quantite_minimum, actif) "
                "VALUES ('PLA doublon', ?, 'g', 500, 100, 1)", (pla,)
            ).lastrowid
            db.execute(
                "INSERT INTO stock_mouvements (article_id, type, quantite, quantite_avant, quantite_apres, notes) "
                "VALUES (?, 'entree', 500, 0, 500, 'ancien')", (a2,)
            )
            # cm² -> m², planche avec dimensions -> m², planche sans dims -> pièces.
            acm = db.execute(
                "INSERT INTO stock_articles (nom, unite, quantite_actuelle, prix_unitaire, actif) "
                "VALUES ('CP', 'cm²', 100000, 0.01, 1)"
            ).lastrowid
            apl = db.execute(
                "INSERT INTO stock_articles (nom, unite, longueur_cm, largeur_cm, quantite_actuelle, quantite_minimum, actif) "
                "VALUES ('Planche', 'planche', 200, 100, 3, 1, 1)"
            ).lastrowid
            apls = db.execute(
                "INSERT INTO stock_articles (nom, unite, quantite_actuelle, actif) "
                "VALUES ('Planche sans dims', 'planche', 4, 1)"
            ).lastrowid
            aincompat = db.execute(
                "INSERT INTO stock_articles (nom, materiau_id, unite, quantite_actuelle, actif) "
                "VALUES ('PLA en m²', ?, 'm²', 5, 1)", (pla,)
            ).lastrowid
            db.commit()
        finally:
            db.close()

        models.init_db()  # migration au démarrage

        db = models.get_db()
        try:
            active = db.execute(
                "SELECT * FROM stock_articles WHERE materiau_id=? AND actif=1", (pla,)
            ).fetchall()
            self.assertEqual(len(active), 1)
            primary = active[0]
            self.assertEqual(primary["unite"], "g")
            self.assertAlmostEqual(primary["quantite_actuelle"], 2500.0, places=6)
            self.assertAlmostEqual(primary["quantite_minimum"], 100.0, places=6)
            self.assertAlmostEqual(primary["prix_unitaire"], 0.02, places=6)
            dup = db.execute(
                "SELECT * FROM stock_articles WHERE id=?", (a2,)
            ).fetchone()
            self.assertEqual(dup["actif"], 0)
            self.assertIn("Doublon fusionné", dup["description"])
            moved = db.execute(
                "SELECT COUNT(*) FROM stock_mouvements WHERE article_id=? AND notes='ancien'",
                (primary["id"],),
            ).fetchone()[0]
            self.assertEqual(moved, 1)

            cp = db.execute("SELECT * FROM stock_articles WHERE id=?", (acm,)).fetchone()
            self.assertEqual(cp["unite"], "m²")
            self.assertAlmostEqual(cp["quantite_actuelle"], 10.0, places=6)
            self.assertAlmostEqual(cp["prix_unitaire"], 100.0, places=6)

            pl = db.execute("SELECT * FROM stock_articles WHERE id=?", (apl,)).fetchone()
            self.assertEqual(pl["unite"], "m²")
            self.assertAlmostEqual(pl["quantite_actuelle"], 6.0, places=6)
            self.assertAlmostEqual(pl["quantite_minimum"], 2.0, places=6)

            pls = db.execute("SELECT * FROM stock_articles WHERE id=?", (apls,)).fetchone()
            self.assertEqual(pls["unite"], "pièces")
            self.assertAlmostEqual(pls["quantite_actuelle"], 4.0, places=6)

            incompat = db.execute(
                "SELECT * FROM stock_articles WHERE id=?", (aincompat,)
            ).fetchone()
            self.assertEqual(incompat["actif"], 0)
            self.assertIn("Unité incompatible", incompat["description"])

            # Unités stock limitées au référentiel des consommations.
            noms = {r["nom"] for r in db.execute(
                "SELECT nom FROM stock_unites"
            ).fetchall()}
            self.assertEqual(noms, {"g", "m²", "feuilles", "pièces"})

            # Index unique partiel : impossible de recréer un doublon actif.
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute(
                    "INSERT INTO stock_articles (nom, materiau_id, unite, quantite_actuelle, actif) "
                    "VALUES ('Autre doublon', ?, 'g', 1, 1)", (pla,)
                )
        finally:
            db.close()

        # Idempotence : un second démarrage ne double pas les quantités.
        models.init_db()
        db = models.get_db()
        try:
            qte = db.execute(
                "SELECT quantite_actuelle FROM stock_articles WHERE materiau_id=? AND actif=1",
                (pla,),
            ).fetchone()[0]
        finally:
            db.close()
        self.assertAlmostEqual(qte, 2500.0, places=6)

    def test_migration_icones_anciennes_vers_base_pack(self):
        models.init_db()
        db = models.get_db()
        try:
            mid = db.execute(
                "INSERT INTO materiaux (nom, unite, actif, image_path) "
                "VALUES ('PLA ancien', 'g', 1, '/static/img/pla.png')"
            ).lastrowid
            # Ancienne entrée du sélecteur pointant vers /static/img.
            db.execute(
                "INSERT INTO image_library (label, path, entity_hint, actif) "
                "VALUES ('pla', '/static/img/pla.png', 'materiaux', 1)"
            )
            db.commit()
        finally:
            db.close()

        models.init_db()
        db = models.get_db()
        try:
            path = db.execute(
                "SELECT image_path FROM materiaux WHERE id=?", (mid,)
            ).fetchone()[0]
            self.assertEqual(path, "/api/image-library/base-pack/pla.png")
            active = db.execute(
                "SELECT path FROM image_library WHERE actif=1"
            ).fetchall()
            paths = [r["path"] for r in active]
            self.assertEqual(len(paths), len(set(paths)))
            self.assertNotIn("/static/img/pla.png", paths)
            self.assertIn("/api/image-library/base-pack/pla.png", paths)
        finally:
            db.close()

    def test_installation_neuve_icones_sans_doublon(self):
        models.init_db()
        models.apply_starter_pack("loritz")
        db = models.get_db()
        try:
            mats = db.execute(
                "SELECT nom, image_path FROM materiaux WHERE actif=1"
            ).fetchall()
            self.assertGreaterEqual(len(mats), 20)
            for m in mats:
                path = (m["image_path"] or "").strip()
                if path:
                    self.assertTrue(
                        path.startswith("/api/image-library/base-pack/"), path
                    )
                    self.assertNotIn("/static/img/", path)
            images = db.execute(
                "SELECT label, path, entity_hint FROM image_library WHERE actif=1"
            ).fetchall()
            paths = [r["path"] for r in images]
            self.assertEqual(len(paths), len(set(paths)), "chemins d'images en double")
            base_labels = [r["label"] for r in images if r["path"].startswith("/api/image-library/base-pack/")]
            self.assertEqual(
                len(base_labels), len(set(base_labels)),
                "icônes du pack en double dans le sélecteur",
            )
            legacy = [p for p in paths if p.startswith("/static/img/")]
            self.assertEqual(legacy, [])
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
