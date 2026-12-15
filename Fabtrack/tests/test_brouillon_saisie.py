"""Brouillon de saisie partagé : une saisie ne se perd plus à l'expiration.

La page des missions sert le script commun (`fabsuite_core.auth`), qui garde
les champs remplis dans le stockage de l'onglet et les restaure au retour sur
la page. Ces tests vérifient le contrat côté serveur : le script est bien
livré, il ignore les mots de passe, et une écriture expirée reste refusée.
"""

import os
import shutil
import tempfile
import time
import unittest
from unittest.mock import patch

import app as app_module
import models
from auth_support import login_admin

IDLE_ENV = "FABSUITE_SESSION_IDLE_MINUTES"


class BrouillonSaisieTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._orig_data_dir = models.DATA_DIR
        cls._orig_db_path = models.DB_PATH
        cls._tmpdir = tempfile.mkdtemp(prefix="fabtrack-brouillon-")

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

    def test_la_page_des_missions_livre_le_brouillon(self):
        page = self.client.get("/missions/").get_data(as_text=True)
        self.assertIn("fabsuite:brouillon:", page)
        self.assertIn("Saisie restauree", page.replace("é", "e"))
        self.assertIn("FabSuiteBrouillon", page)

    def test_l_identifiant_de_mission_survit_au_brouillon(self):
        """Après reconnexion, le formulaire reste en modification."""
        page = self.client.get("/missions/").get_data(as_text=True)
        self.assertIn('id="missionId" data-draft-keep', page)
        self.assertIn('id="missionRequestToken" data-draft-keep', page)
        self.assertIn("fabsuite:brouillon-restaure", page)
        # Un seul envoi à la fois, et un jeton stable pour le serveur.
        self.assertIn('id="missionSaveBtn"', page)
        self.assertIn("btn.disabled", page)
        self.assertIn("request_token", page)

    def test_le_brouillon_ne_garde_pas_les_mots_de_passe(self):
        page = self.client.get("/missions/").get_data(as_text=True)
        # La liste d'exclusion du script couvre le champ mot de passe.
        self.assertIn("'password'", page)
        self.assertIn("sessionStorage", page)

    def test_le_brouillon_se_vide_a_la_deconnexion(self):
        page = self.client.get("/missions/").get_data(as_text=True)
        self.assertIn("deconnexion=1", page)
        self.assertIn("clearAll", page)

    def test_une_ecriture_reussie_ne_ressuscite_pas_le_brouillon(self):
        page = self.client.get("/missions/").get_data(as_text=True)
        self.assertIn("soumis", page)
        self.assertIn("FabSuiteBrouillon", page)

    def test_la_saisie_garde_referents_et_actions_dans_le_brouillon(self):
        """Le formulaire principal transmet tous ses champs au script commun."""
        page = self.client.get("/").get_data(as_text=True)
        self.assertIn('id="classe_id" value="" data-draft-keep', page)
        self.assertIn('id="referent_ids" value="" data-draft-keep', page)
        self.assertIn('id="actionCount" value="" data-draft-keep', page)
        self.assertIn('data-draft-key="action-${aid}-machine"', page)
        self.assertIn('data-draft-key="action-${aid}-poids"', page)
        self.assertIn('data-draft-key="action-${aid}-surface"', page)
        self.assertIn('data-draft-key="action-${aid}-unite"', page)
        self.assertIn('data-draft-key="action-${aid}-format-papier"', page)
        self.assertIn("restoreActionDraft", page)
        self.assertIn("syncReferentHidden", page)
        self.assertIn("FabSuiteBrouillon.appliquer", page)
        # Le script commun sait restaurer les champs créés après coup.
        self.assertIn("data-draft-key", page)
        self.assertIn("fabsuite:brouillon-applique", page)
        self.assertIn("data-fs-draft-done", page)
        # Avant de partir vers la connexion, la saisie est enregistrée.
        self.assertIn("FabSuiteBrouillon.save()", page)

    def test_ecriture_expiree_reste_refusee_et_renvoie_la_connexion(self):
        with patch.dict(os.environ, {IDLE_ENV: "30"}):
            client = self.app.test_client()
            login_admin(client)
            with client.session_transaction() as session:
                session["last_activity"] = time.time() - 31 * 60

            response = client.post(
                "/missions/api/create", json={"titre": "Saisie en cours"}
            )

        self.assertEqual(response.status_code, 401)
        payload = response.get_json()
        self.assertIn("Session expirée", payload["error"])
        self.assertIn("/admin/login", payload["login_url"])
        # Rien n'a été écrit : l'expiration protège toujours les données.
        db = models.get_db()
        try:
            row = db.execute(
                "SELECT COUNT(*) AS n FROM missions WHERE titre = ?",
                ("Saisie en cours",),
            ).fetchone()
        finally:
            db.close()
        self.assertEqual(row["n"], 0)


if __name__ == "__main__":
    unittest.main()
