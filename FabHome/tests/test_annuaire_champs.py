"""Tests FabHome — écran « Champs liés aux apps » et règles de l'Annuaire.

Couvre : valeurs par défaut semées à la migration, écran admin lisible,
enregistrement d'une règle (type, profil, choix multiple, texte libre),
refus en lecture seule, API inter-apps avec jeton, et non-écrasement d'un
choix lors d'une migration suivante.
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


class AnnuaireChampsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="fabhome-champs-")
        cls._old_db = os.environ.get("FABHOME_DB")
        cls._old_data = os.environ.get("FABHOME_DATA")
        os.environ["FABHOME_DB"] = os.path.join(cls._tmpdir, "fabhome.db")
        os.environ["FABHOME_DATA"] = cls._tmpdir
        cls._old_token = os.environ.get("PRETGO_API_TOKEN")

        import models as fabhome_models
        cls._old_models_db = fabhome_models.DB_PATH
        fabhome_models.DB_PATH = os.environ["FABHOME_DB"]
        fabhome_models.init_db()
        cls.models = fabhome_models

        import annuaire_champs as champs_module
        cls.champs = champs_module

        import app as app_module
        app_module.app.config["TESTING"] = True
        cls.app = app_module.app
        cls.admin = app_module.app.test_client()
        with cls.admin.session_transaction() as session:
            session["admin_logged_in"] = True
            session["admin_username"] = "admin"
            session["admin_role"] = "admin"
            session["admin_unlocked_at"] = time.time()
        cls.anon = app_module.app.test_client()

    @classmethod
    def tearDownClass(cls):
        cls.models.DB_PATH = cls._old_models_db
        for key, value in (("FABHOME_DB", cls._old_db),
                           ("FABHOME_DATA", cls._old_data)):
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        if cls._old_token is None:
            os.environ.pop("PRETGO_API_TOKEN", None)
        else:
            os.environ["PRETGO_API_TOKEN"] = cls._old_token
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        conn = self.models.get_db()
        try:
            conn.execute("DELETE FROM annuaire_champs_lies")
            conn.commit()
        finally:
            conn.close()
        self.models.init_db()

    def _regle(self, cle):
        for regle in self.champs.lister_champs():
            if regle["cle"] == cle:
                return regle
        return None

    # ── Valeurs par défaut à la migration ────────────────────────

    def test_migration_seme_les_champs_connus_avec_les_valeurs_de_depart(self):
        regles = {r["cle"]: r for r in self.champs.lister_champs()}
        self.assertEqual(
            set(regles),
            {
                "fabtrack.referents",
                "fabtrack.preparateur_supplementaire",
                "pretgo.emprunteur",
                "pretgo.comptoir_personne",
                "pretgo.liste_rouge.personne",
                "fabtrack.preparateur_principal",
                "fabtrack.je_suis",
            },
        )
        referents = regles["fabtrack.referents"]
        self.assertEqual(referents["source"], {
            "mode": "types", "valeurs": ["enseignant"]})
        self.assertTrue(referents["choix_multiple"])
        self.assertFalse(referents["texte_libre"])
        self.assertTrue(referents["modifiable"])

        supplementaire = regles["fabtrack.preparateur_supplementaire"]
        self.assertEqual(supplementaire["source"], {
            "mode": "tout", "valeurs": []})
        self.assertTrue(supplementaire["choix_multiple"])
        self.assertFalse(supplementaire["texte_libre"])
        self.assertTrue(supplementaire["modifiable"])

        emprunteur = regles["pretgo.emprunteur"]
        self.assertEqual(emprunteur["source"], {"mode": "tout", "valeurs": []})
        self.assertFalse(emprunteur["choix_multiple"])
        self.assertFalse(emprunteur["texte_libre"])

        comptoir = regles["pretgo.comptoir_personne"]
        self.assertEqual(comptoir["source"], {
            "mode": "profils", "valeurs": ["administrateur"]})
        self.assertFalse(comptoir["choix_multiple"])
        self.assertFalse(comptoir["texte_libre"])

        liste_rouge = regles["pretgo.liste_rouge.personne"]
        self.assertEqual(liste_rouge["app"], "pretgo")
        self.assertEqual(liste_rouge["source"], {
            "mode": "tout", "valeurs": []})
        self.assertFalse(liste_rouge["choix_multiple"])
        self.assertFalse(liste_rouge["texte_libre"])
        self.assertTrue(liste_rouge["modifiable"])

        # Les autres champs connus sont listés en lecture seule.
        for cle in ("fabtrack.preparateur_principal", "fabtrack.je_suis"):
            self.assertFalse(regles[cle]["modifiable"])

    def test_migration_ne_reécrase_pas_un_choix_enregistré(self):
        err = self.champs.enregistrer_champ(
            "fabtrack.preparateur_supplementaire", "types", ["enseignant"],
            choix_multiple=True, texte_libre=False)
        self.assertEqual(err, "")
        self.models.init_db()
        regle = self._regle("fabtrack.preparateur_supplementaire")
        self.assertEqual(regle["source"], {
            "mode": "types", "valeurs": ["enseignant"]})

    def test_migration_actualise_libelle_description_et_ordre(self):
        conn = self.models.get_db()
        try:
            conn.execute(
                "UPDATE annuaire_champs_lies SET libelle=?, description=?, "
                "ordre=? WHERE cle=?",
                ("Ancien libellé", "Ancienne description", 99,
                 "fabtrack.preparateur_supplementaire"),
            )
            conn.commit()
        finally:
            conn.close()
        self.champs.enregistrer_champ(
            "fabtrack.preparateur_supplementaire", "types", ["enseignant"],
            choix_multiple=False, texte_libre=True)
        self.models.init_db()
        regle = self._regle("fabtrack.preparateur_supplementaire")
        self.assertEqual(regle["libelle"], "Préparateur supplémentaire")
        self.assertEqual(
            regle["description"],
            "Liste « + ajouter un préparateur » sur les saisies et les missions FabTrack.",
        )
        conn = self.models.get_db()
        try:
            ordre = conn.execute(
                "SELECT ordre FROM annuaire_champs_lies WHERE cle=?",
                ("fabtrack.preparateur_supplementaire",),
            ).fetchone()["ordre"]
        finally:
            conn.close()
        self.assertEqual(ordre, 1)
        # Les choix utilisateur restent intacts.
        self.assertEqual(regle["source"], {
            "mode": "types", "valeurs": ["enseignant"]})
        self.assertFalse(regle["choix_multiple"])
        self.assertTrue(regle["texte_libre"])

    # ── Écran admin ──────────────────────────────────────────────

    def test_ecran_admin_lisible_une_ligne_par_champ_et_résumé(self):
        reponse = self.admin.get("/annuaire/champs-lies")
        self.assertEqual(reponse.status_code, 200)
        html = reponse.get_data(as_text=True)
        self.assertIn("Champs liés aux apps", html)
        self.assertIn("fabtrack.preparateur_supplementaire", html)
        self.assertIn("Tout l&#39;Annuaire · Choix multiple · Texte libre : non", html)
        self.assertIn("Type : Enseignant · Choix multiple · Texte libre : non", html)
        self.assertIn("Profil : Administrateur · Choix simple · Texte libre : non", html)
        self.assertIn("pretgo.liste_rouge.personne", html)
        self.assertIn('data-champ="pretgo.liste_rouge.personne"', html)
        self.assertIn("Lecture seule", html)
        self.assertIn('data-champ="fabtrack.preparateur_supplementaire"', html)

    def test_ecran_anonyme_non_accessible(self):
        reponse = self.anon.get("/annuaire/champs-lies")
        self.assertNotEqual(reponse.status_code, 200)

    def test_enregistrer_une_regle_type_profil_et_options(self):
        reponse = self.admin.post("/annuaire/champs-lies", data={
            "action": "enregistrer",
            "cle": "fabtrack.preparateur_supplementaire",
            "source_mode": "types",
            "source_valeurs": ["enseignant", "personnel"],
            "choix_multiple": "1",
            "texte_libre": "1",
        })
        self.assertEqual(reponse.status_code, 302)
        regle = self._regle("fabtrack.preparateur_supplementaire")
        self.assertEqual(regle["source"], {
            "mode": "types", "valeurs": ["enseignant", "personnel"]})
        self.assertTrue(regle["choix_multiple"])
        self.assertTrue(regle["texte_libre"])

        # Profil : choix simple et texte libre non.
        reponse = self.admin.post("/annuaire/champs-lies", data={
            "action": "enregistrer",
            "cle": "pretgo.emprunteur",
            "source_mode": "profils",
            "source_valeurs": ["administrateur"],
        })
        self.assertEqual(reponse.status_code, 302)
        regle = self._regle("pretgo.emprunteur")
        self.assertEqual(regle["source"], {
            "mode": "profils", "valeurs": ["administrateur"]})
        self.assertFalse(regle["choix_multiple"])
        self.assertFalse(regle["texte_libre"])

        # Revenir à « tout l'Annuaire » efface les valeurs.
        reponse = self.admin.post("/annuaire/champs-lies", data={
            "action": "enregistrer",
            "cle": "pretgo.emprunteur",
            "source_mode": "tout",
            "source_valeurs": ["administrateur"],
            "choix_multiple": "1",
        })
        self.assertEqual(reponse.status_code, 302)
        regle = self._regle("pretgo.emprunteur")
        self.assertEqual(regle["source"], {"mode": "tout", "valeurs": []})
        self.assertTrue(regle["choix_multiple"])

    def test_refus_type_profil_inconnu_ou_liste_vide(self):
        for mode, valeurs, attendu in (
            ("types", [], "Choisissez au moins un type."),
            ("types", ["inconnu"], "Type inconnu"),
            ("profils", [], "Choisissez au moins un profil."),
            ("profils", ["inconnu"], "Profil inconnu"),
        ):
            with self.subTest(mode=mode, valeurs=valeurs):
                err = self.champs.enregistrer_champ(
                    "fabtrack.preparateur_supplementaire", mode, valeurs)
                self.assertIn(attendu, err)
        regle = self._regle("fabtrack.preparateur_supplementaire")
        self.assertEqual(regle["source"], {"mode": "tout", "valeurs": []})

    def test_champ_lecture_seule_refuse(self):
        err = self.champs.enregistrer_champ(
            "fabtrack.je_suis", "types", ["enseignant"])
        self.assertIn("lecture seule", err)

    # ── API inter-apps ───────────────────────────────────────────

    def test_api_champs_lies_avec_jeton_et_admin(self):
        os.environ["PRETGO_API_TOKEN"] = "jeton-contractuel"
        try:
            self.assertNotEqual(
                self.anon.get("/api/annuaire/champs-lies").status_code, 200)
            avec_jeton = self.anon.get(
                "/api/annuaire/champs-lies",
                headers={"X-FabSuite-Token": "jeton-contractuel"},
            )
            self.assertEqual(avec_jeton.status_code, 200)
            data = avec_jeton.get_json()
            self.assertEqual(data["version"], 1)
            regles = {r["cle"]: r for r in data["champs"]}
            self.assertEqual(regles["fabtrack.referents"]["source"], {
                "mode": "types", "valeurs": ["enseignant"]})
            self.assertEqual(
                regles["pretgo.comptoir_personne"]["source"],
                {"mode": "profils", "valeurs": ["administrateur"]},
            )
            self.assertEqual(
                regles["pretgo.liste_rouge.personne"]["source"],
                {"mode": "tout", "valeurs": []},
            )
            for regle in data["champs"]:
                self.assertEqual(
                    set(regle),
                    {"cle", "app", "libelle", "description", "source",
                     "choix_multiple", "texte_libre", "modifiable"},
                )
            admin = self.admin.get("/api/annuaire/champs-lies")
            self.assertEqual(admin.status_code, 200)
        finally:
            os.environ.pop("PRETGO_API_TOKEN", None)


if __name__ == "__main__":
    unittest.main(verbosity=2)
