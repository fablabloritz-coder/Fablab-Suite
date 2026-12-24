"""Tests FabTrack des finitions de l'audit global (FT-3, FT-4, FT-6, FT-7)."""

import io
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_ROOT = os.path.dirname(_APP_DIR)
_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
for _chemin in (_APP_DIR, _ROOT, _TESTS_DIR):
    if _chemin not in sys.path:
        sys.path.insert(0, _chemin)

import app as app_module  # noqa: E402
import annuaire_personnes  # noqa: E402
import correspondance_annuaire as corr  # noqa: E402
import models  # noqa: E402
import referents_annuaire  # noqa: E402
import utilisateur_actif  # noqa: E402
from auth_support import access_headers, login_admin  # noqa: E402
from fabsuite_core import annuaire_champs as champs_lies  # noqa: E402
from routes import api_admin  # noqa: E402


HUMAINS = [
    {
        "id": "h-4101", "nom": "DURAND", "prenom": "Paul",
        "type_code": "enseignant", "type_libelle": "Enseignant",
        "statut": "actif",
    },
]


class _BaseTemporaire(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._orig_data_dir = models.DATA_DIR
        cls._orig_db_path = models.DB_PATH
        cls._tmpdir = tempfile.mkdtemp(prefix="fabtrack-finitions-")
        models.DATA_DIR = cls._tmpdir
        models.DB_PATH = os.path.join(cls._tmpdir, "fabtrack_test.db")
        models.init_db()
        app_module.app.config.update(TESTING=True)
        cls._orig_db_flag = app_module._db_initialized
        app_module._db_initialized = True
        cls.app = app_module.app

    @classmethod
    def tearDownClass(cls):
        app_module._db_initialized = cls._orig_db_flag
        models.DATA_DIR = cls._orig_data_dir
        models.DB_PATH = cls._orig_db_path
        shutil.rmtree(cls._tmpdir, ignore_errors=True)


class DemoEtArchiveTests(_BaseTemporaire):
    def setUp(self):
        self.client = self.app.test_client()
        login_admin(self.client)
        corr.vider_cache()

    def _compte(self, table):
        db = models.get_db()
        try:
            return db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        finally:
            db.close()

    def test_demo_nutile_pas_de_personnes_ni_de_classes_locales(self):
        avant = {t: self._compte(t) for t in ("preparateurs", "referents", "classes")}
        models.generate_demo_data()
        apres = {t: self._compte(t) for t in ("preparateurs", "referents", "classes")}
        self.assertEqual(avant, apres)

    def _ecrire_correspondance(self, marque):
        table = {
            "schema": 1,
            "type": corr.TABLE_TYPE,
            "validee": True,
            "entrees": [{"marque": marque}],
        }
        corr.ecrire_table(corr.chemin_table(models.DATA_DIR), table)
        corr.ecrire_snapshot(corr.chemin_snapshot(models.DATA_DIR), [{
            "id": "h-4101", "nom": marque, "prenom": "Paul",
            "statut": "actif", "type_code": "enseignant",
        }])

    def test_archive_contient_base_et_correspondance(self):
        self._ecrire_correspondance("archive")
        filename = api_admin._create_backup("test_archive")
        self.assertTrue(filename)
        chemin = os.path.join(api_admin._get_backup_folder(), filename)
        with zipfile.ZipFile(chemin) as zf:
            noms = set(zf.namelist())
            self.assertIn("fabtrack.db", noms)
            self.assertIn(f"correspondance/{corr.TABLE_FILENAME}", noms)
            self.assertIn(f"correspondance/{corr.SNAPSHOT_FILENAME}", noms)

    def test_import_archive_restaure_correspondance(self):
        self._ecrire_correspondance("a_restaurer")
        filename = api_admin._create_backup("test_import")
        chemin = os.path.join(api_admin._get_backup_folder(), filename)
        with open(chemin, "rb") as fichier:
            contenu = fichier.read()
        self._ecrire_correspondance("modifie")
        reponse = self.client.post(
            "/api/backup/import",
            data={"file": (io.BytesIO(contenu), filename)},
            content_type="multipart/form-data",
            headers=access_headers(self.app, "fabtrack.restore"),
        )
        self.assertEqual(reponse.status_code, 200, reponse.get_data(as_text=True))
        self.assertTrue(reponse.get_json().get("success"))
        table = corr.lire_table_chemin(corr.chemin_table(models.DATA_DIR))
        self.assertEqual(table["entrees"][0]["marque"], "a_restaurer")
        fiches = corr.charger_snapshot_chemin(corr.chemin_snapshot(models.DATA_DIR))
        self.assertIn("a_restaurer", fiches[0]["nom"].lower())

    def test_import_ancien_fichier_sqlite_brut(self):
        fd, chemin = tempfile.mkstemp(suffix=".fabtrack")
        os.close(fd)
        source = sqlite3.connect(models.DB_PATH)
        destination = sqlite3.connect(chemin)
        try:
            source.backup(destination)
        finally:
            destination.close()
            source.close()
        try:
            with open(chemin, "rb") as fichier:
                contenu = fichier.read()
            reponse = self.client.post(
                "/api/backup/import",
                data={"file": (io.BytesIO(contenu), "ancien.fabtrack")},
                content_type="multipart/form-data",
                headers=access_headers(self.app, "fabtrack.restore"),
            )
            self.assertEqual(reponse.status_code, 200, reponse.get_data(as_text=True))
            self.assertTrue(reponse.get_json().get("success"))
        finally:
            os.remove(chemin)


class ReferentsAffichageEtSaisieTests(_BaseTemporaire):
    def setUp(self):
        patcher_preps = mock.patch.object(
            annuaire_personnes, "fiches_preparateurs", return_value=[]
        )
        patcher_preps.start()
        self.addCleanup(patcher_preps.stop)
        annuaire_personnes.reinitialiser_cache()
        utilisateur_actif.reinitialiser_cache()
        referents_annuaire.reinitialiser_cache()
        champs_lies.reinitialiser_cache()
        for cle in ("FABHOME_URL", "PRETGO_API_TOKEN"):
            self.addCleanup(os.environ.pop, cle, None)
            os.environ.pop(cle, None)
        for chemin in (
            corr.chemin_table(models.DATA_DIR),
            corr.chemin_snapshot(models.DATA_DIR),
        ):
            try:
                os.remove(chemin)
            except FileNotFoundError:
                pass
        db = models.get_db()
        try:
            for table in (
                "consommation_referents", "consommation_preparateurs",
                "consommations", "referents", "preparateurs", "types_activite",
            ):
                db.execute(f"DELETE FROM {table}")
            db.execute("INSERT INTO preparateurs (nom, actif) VALUES ('Prep Audit', 1)")
            db.execute(
                "INSERT INTO types_activite (nom, actif, unite_defaut) "
                "VALUES ('Type Audit', 1, '')"
            )
            self.prep_id = db.execute(
                "SELECT id FROM preparateurs WHERE nom='Prep Audit'"
            ).fetchone()["id"]
            self.type_id = db.execute(
                "SELECT id FROM types_activite WHERE nom='Type Audit'"
            ).fetchone()["id"]
            db.commit()
        finally:
            db.close()
        self.client = self.app.test_client()
        login_admin(self.client)
        lecture = mock.patch.object(
            utilisateur_actif, "lire_humains_fabhome", return_value=HUMAINS
        )
        self.addCleanup(lecture.stop)
        lecture.start()
        regle = mock.patch.object(
            annuaire_personnes.champs_lies, "regle_champ", return_value={
                "cle": "fabtrack.referents", "app": "fabtrack",
                "libelle": "Référents d'une saisie",
                "source": {"mode": "types", "valeurs": ["enseignant"]},
                "choix_multiple": True,
                "texte_libre": False,
                "modifiable": True,
            },
        )
        self.addCleanup(regle.stop)
        regle.start()

    def _referent(self, nom, annuaire_id=""):
        db = models.get_db()
        try:
            cur = db.execute(
                "INSERT INTO referents (nom, categorie, annuaire_id, actif) "
                "VALUES (?, 'Professeur', ?, 1)",
                (nom, annuaire_id),
            )
            db.commit()
            return cur.lastrowid
        finally:
            db.close()

    def _snapshot(self, nom, prenom):
        corr.ecrire_snapshot(corr.chemin_snapshot(models.DATA_DIR), [{
            "id": "h-4101", "nom": nom, "prenom": prenom,
            "statut": "actif", "type_code": "enseignant",
        }])

    def test_api_reference_expose_le_nom_annuaire_courant(self):
        ref_id = self._referent("Ancien Nom", "h-4101")
        self._snapshot("NOUVEAU", "Paul")
        data = self.client.get("/api/reference").get_json()
        referent = next(r for r in data["referents"] if r["id"] == ref_id)
        self.assertEqual(referent["nom"], "Ancien Nom")
        self.assertEqual(referent["nom_annuaire"], "Paul NOUVEAU")

    def test_parametres_echappe_les_noms_et_affiche_le_nom_courant(self):
        html = self.client.get("/parametres").get_data(as_text=True)
        self.assertIn("esc(nomAffiche)", html)
        self.assertIn("r.nom_annuaire || r.nom", html)

    def test_nouvelle_saisie_refuse_referent_local_non_relie(self):
        ref_id = self._referent("Local non relie", "")
        reponse = self.client.post("/api/consommations", json={
            "date_saisie": "2026-12-23 10:00",
            "preparateur_id": self.prep_id,
            "type_activite_id": self.type_id,
            "quantite": 1,
            "projet_nom": "Projet audit",
            "referent_choix": f"referent:{ref_id}",
        })
        self.assertEqual(reponse.status_code, 400)
        self.assertIn("n'est plus acceptée", reponse.get_json()["error"])

    def test_saisie_refuse_referent_local_meme_relie(self):
        ref_id = self._referent("Local relie", "h-4101")
        reponse = self.client.post("/api/consommations", json={
            "date_saisie": "2026-12-23 10:00",
            "preparateur_id": self.prep_id,
            "type_activite_id": self.type_id,
            "quantite": 1,
            "projet_nom": "Projet audit lie",
            "referent_choix": f"referent:{ref_id}",
        })
        self.assertEqual(reponse.status_code, 400)
        self.assertIn("n'est plus acceptée", reponse.get_json()["error"])
        db = models.get_db()
        try:
            nb = db.execute(
                "SELECT COUNT(*) FROM consommations "
                "WHERE projet_nom='Projet audit lie'"
            ).fetchone()[0]
        finally:
            db.close()
        self.assertEqual(nb, 0)


if __name__ == "__main__":
    unittest.main()
