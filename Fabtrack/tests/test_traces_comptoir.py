"""Postes de comptoir : accès des écritures réversibles et traces d'identité.

Un poste déclaré ouvre la saisie, le stock et les missions sans mot de passe.
Il ne crée jamais de session administrateur, et sa révocation coupe l'accès à
la requête suivante. Toute trace garde la clé stable, le nom figé et le poste.
"""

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
import comptoir_admin  # noqa: E402
import utilisateur_actif  # noqa: E402
from auth_support import access_headers, login_admin  # noqa: E402

HUMAINS = [
    {
        "id": "h-7001", "nom": "Fabtrack", "prenom": "Alice",
        "type_code": "preparateur", "type_libelle": "Préparateur",
        "statut": "actif",
    },
    {
        "id": "h-7002", "nom": "Atelier", "prenom": "Bob",
        "type_code": "preparateur", "type_libelle": "Préparateur",
        "statut": "actif",
    },
]


class ComptoirTraceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._orig_data_dir = models.DATA_DIR
        cls._orig_db_path = models.DB_PATH
        cls._tmpdir = tempfile.mkdtemp(prefix="fabtrack-comptoir-")
        models.DATA_DIR = cls._tmpdir
        models.DB_PATH = os.path.join(cls._tmpdir, "fabtrack_test.db")
        models.init_db()
        app_module.app.config.update(TESTING=True)
        app_module._db_initialized = True
        cls.app = app_module.app

    @classmethod
    def tearDownClass(cls):
        models.DATA_DIR = cls._orig_data_dir
        models.DB_PATH = cls._orig_db_path
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        lecture = mock.patch.object(
            utilisateur_actif, "lire_humains_fabhome", return_value=HUMAINS
        )
        self.addCleanup(lecture.stop)
        lecture.start()
        self.registre = tempfile.mkdtemp(prefix="comptoir-", dir=self._tmpdir)
        self.app.config["FABSUITE_COMPTOIR_DIR"] = self.registre
        self.poste = comptoir_admin.ajouter(self.registre, "Comptoir prêts", cree_par="test")

        db = models.get_db()
        try:
            db.execute("DELETE FROM consommation_referents")
            db.execute("DELETE FROM consommations")
            db.execute("DELETE FROM mission_steps")
            db.execute("DELETE FROM missions")
            db.execute("DELETE FROM preparateurs")
            db.execute("DELETE FROM types_activite")
            db.execute("INSERT INTO preparateurs (nom, actif) VALUES ('Alice Fabtrack', 1)")
            db.execute("INSERT INTO types_activite (nom, actif) VALUES ('Découpe', 1)")
            db.commit()
            self.prep_id = db.execute(
                "SELECT id FROM preparateurs WHERE nom='Alice Fabtrack'"
            ).fetchone()["id"]
            self.type_id = db.execute(
                "SELECT id FROM types_activite WHERE nom='Découpe'"
            ).fetchone()["id"]
        finally:
            db.close()

        self.client = self.app.test_client()
        self._activer()

    def tearDown(self):
        shutil.rmtree(self.registre, ignore_errors=True)

    # ── Aides ──

    def _activer(self, client=None, poste=None):
        poste = poste or self.poste
        return (client or self.client).get(
            "/fabsuite/poste/activer",
            query_string={"poste": poste["id"], "code": poste["secret"]},
        )

    def _declarer(self, cle=None):
        return self.client.post(
            "/fabsuite/poste/personne",
            data={"cle": cle or "fiche:h-7001"},
        )

    def _saisie(self):
        return self.client.post("/api/consommations", json={
            "date_saisie": "2026-12-13 10:00",
            "preparateur_id": self.prep_id,
            "type_activite_id": self.type_id,
            "quantite": 1,
            "projet_nom": "Projet comptoir",
        })

    def _mission(self):
        reponse = self.client.post(
            "/missions/api/create", json={"titre": "Mission comptoir"}
        )
        self.assertEqual(reponse.status_code, 201, reponse.data)
        return int(reponse.get_json()["data"]["id"])

    def _compter(self, table, condition="1=1", params=()):
        db = models.get_db()
        try:
            return db.execute(
                f"SELECT COUNT(*) AS n FROM {table} WHERE {condition}", params
            ).fetchone()["n"]
        finally:
            db.close()

    # ── Accès ──

    def test_un_poste_revoque_perd_l_acces_a_la_requete_suivante(self):
        self.assertEqual(self._saisie().status_code, 201)
        comptoir_admin.revoquer(self.registre, self.poste["id"])

        reponse = self.client.post(
            "/missions/api/create", json={"titre": "Après révocation"}
        )
        self.assertEqual(reponse.status_code, 401, reponse.data)
        self.assertEqual(self._compter("missions"), 0)

    def test_declaration_sans_poste_refusee(self):
        anonyme = self.app.test_client()
        reponse = anonyme.post(
            "/fabsuite/poste/personne", data={"cle": f"preparateur:{self.prep_id}"}
        )
        self.assertEqual(reponse.status_code, 403)
        with anonyme.session_transaction() as donnees:
            self.assertNotIn("admin_logged_in", donnees)

    def test_un_poste_n_ouvre_jamais_de_session_admin(self):
        self.assertEqual(self._saisie().status_code, 201)
        self._mission()
        with self.client.session_transaction() as donnees:
            self.assertNotIn("admin_logged_in", donnees)
            self.assertNotIn("last_activity", donnees)

    def test_une_action_irreversible_reste_reservee_a_l_admin(self):
        mission_id = self._mission()
        etape = self.client.post(
            f"/missions/api/{mission_id}/steps", json={"texte": "Pièce commandée"}
        )
        self.assertEqual(etape.status_code, 201, etape.data)
        step_id = etape.get_json()["data"]["id"]

        reponse = self.client.delete(f"/missions/api/steps/{step_id}")
        self.assertEqual(reponse.status_code, 401, reponse.data)
        self.assertEqual(self._compter("mission_steps"), 1)

    # ── Traces ──

    def test_une_saisie_porte_cle_nom_et_poste(self):
        self._declarer()
        reponse = self._saisie()
        self.assertEqual(reponse.status_code, 201, reponse.data)

        db = models.get_db()
        try:
            ligne = db.execute(
                "SELECT identite_cle, identite_nom, poste_id, poste_nom "
                "FROM consommations WHERE id=?",
                (reponse.get_json()["id"],),
            ).fetchone()
        finally:
            db.close()
        self.assertEqual(ligne["identite_cle"], "fiche:h-7001")
        self.assertEqual(ligne["identite_nom"], "Alice Fabtrack")
        self.assertEqual(ligne["poste_id"], self.poste["id"])
        self.assertEqual(ligne["poste_nom"], "Comptoir prêts")

    def test_une_etape_de_mission_porte_cle_nom_et_poste(self):
        self._declarer()
        mission_id = self._mission()
        reponse = self.client.post(
            f"/missions/api/{mission_id}/steps", json={"texte": "Pièce commandée"}
        )
        self.assertEqual(reponse.status_code, 201, reponse.data)
        step_id = reponse.get_json()["data"]["id"]

        db = models.get_db()
        try:
            ligne = db.execute(
                "SELECT identite_cle, identite_nom, poste_id, poste_nom "
                "FROM mission_steps WHERE id=?",
                (step_id,),
            ).fetchone()
        finally:
            db.close()
        self.assertEqual(ligne["identite_cle"], "fiche:h-7001")
        self.assertEqual(ligne["identite_nom"], "Alice Fabtrack")
        self.assertEqual(ligne["poste_nom"], "Comptoir prêts")

    def test_la_trace_garde_la_cle_apres_renommage(self):
        self._declarer()
        mission_id = self._mission()
        etape = self.client.post(
            f"/missions/api/{mission_id}/steps", json={"texte": "Pièce commandée"}
        ).get_json()["data"]

        db = models.get_db()
        try:
            db.execute(
                "UPDATE preparateurs SET nom='Alice Renommée' WHERE id=?",
                (self.prep_id,),
            )
            db.commit()
            ligne = db.execute(
                "SELECT identite_cle, identite_nom FROM mission_steps WHERE id=?",
                (etape["id"],),
            ).fetchone()
        finally:
            db.close()

        self.assertEqual(ligne["identite_cle"], "fiche:h-7001")
        self.assertEqual(ligne["identite_nom"], "Alice Fabtrack")

    def test_une_modification_de_saisie_remplace_la_trace(self):
        self._declarer()
        creation = self._saisie()
        conso_id = creation.get_json()["id"]

        # Une autre personne déclarée sur le même poste reprend la saisie.
        db = models.get_db()
        try:
            db.execute("INSERT INTO preparateurs (nom, actif) VALUES ('Bob Atelier', 1)")
            db.commit()
            bob_id = db.execute(
                "SELECT id FROM preparateurs WHERE nom='Bob Atelier'"
            ).fetchone()["id"]
        finally:
            db.close()
        self._declarer("fiche:h-7002")

        reponse = self.client.put(
            f"/api/consommations/{conso_id}",
            json={
                "date_saisie": "2026-12-13 10:00",
                "preparateur_id": self.prep_id,
                "type_activite_id": self.type_id,
                "quantite": 2,
                "projet_nom": "Projet comptoir",
            },
            headers=access_headers(
                self.app, "fabtrack.consumption.edit"
            ),
        )
        self.assertEqual(reponse.status_code, 200, reponse.data)

        db = models.get_db()
        try:
            ligne = db.execute(
                "SELECT identite_cle, identite_nom FROM consommations WHERE id=?",
                (conso_id,),
            ).fetchone()
        finally:
            db.close()
        self.assertEqual(ligne["identite_cle"], "fiche:h-7002")
        self.assertEqual(ligne["identite_nom"], "Bob Atelier")

    def test_une_session_admin_garde_la_cle_admin(self):
        admin = self.app.test_client()
        login_admin(admin)
        reponse = admin.post("/api/consommations", json={
            "date_saisie": "2026-12-13 10:00",
            "preparateur_id": self.prep_id,
            "type_activite_id": self.type_id,
            "quantite": 1,
        })
        self.assertEqual(reponse.status_code, 201, reponse.data)

        db = models.get_db()
        try:
            ligne = db.execute(
                "SELECT identite_cle, identite_nom, poste_id, poste_nom "
                "FROM consommations WHERE id=?",
                (reponse.get_json()["id"],),
            ).fetchone()
        finally:
            db.close()
        self.assertEqual(ligne["identite_cle"], "admin")
        self.assertEqual(ligne["identite_nom"], "admin")
        self.assertEqual(ligne["poste_id"], "")
        self.assertEqual(ligne["poste_nom"], "")

    def test_les_anciennes_traces_restent_vides(self):
        db = models.get_db()
        try:
            db.execute(
                "INSERT INTO consommations (date_saisie) VALUES ('2026-01-01 00:00')"
            )
            db.commit()
            ligne = db.execute(
                "SELECT identite_cle, identite_nom, poste_id, poste_nom "
                "FROM consommations ORDER BY id DESC LIMIT 1"
            ).fetchone()
        finally:
            db.close()
        self.assertEqual(
            (ligne["identite_cle"], ligne["identite_nom"], ligne["poste_id"], ligne["poste_nom"]),
            ("", "", "", ""),
        )


if __name__ == "__main__":
    unittest.main()
