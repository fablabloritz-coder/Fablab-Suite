"""Tests FabTrack : champ Référent(s) lié à l'Annuaire et rapprochement des référents.

Couvre :
- la liste lue dans la règle ``fabtrack.referents`` (type Enseignant par défaut)
  et son changement quand FabHome change la règle ;
- le repli sur les référents locaux quand l'Annuaire ne répond pas ;
- le stockage de la fiche stable ``h-XXXX``, du nom figé et de l'ancien id local ;
- le texte libre accepté seulement si la règle l'autorise ;
- le rapprochement par lot des référents existants (net, ambigu, sans fiche),
  sans création de fiche, avec historique et nom figé conservés.
"""

import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock
from urllib.parse import unquote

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


HUMAINS = [
    {
        "id": "h-4001", "nom": "DURAND", "prenom": "Paul",
        "type_code": "enseignant", "type_libelle": "Enseignant",
        "statut": "actif", "classe": "1G1",
    },
    {
        "id": "h-4002", "nom": "MARTIN", "prenom": "Claire",
        "type_code": "enseignant", "type_libelle": "Enseignant",
        "statut": "actif",
    },
    {
        "id": "h-4003", "nom": "MARTIN", "prenom": "Claire",
        "type_code": "enseignant", "type_libelle": "Enseignant",
        "statut": "actif",
    },
    {
        "id": "h-4004", "nom": "GARCIA", "prenom": "Nadia",
        "type_code": "personnel", "type_libelle": "Personnel",
        "statut": "actif",
    },
    {
        "id": "h-4005", "nom": "LEFEVRE", "prenom": "Hugo",
        "type_code": "enseignant", "type_libelle": "Enseignant",
        "statut": "archive",
    },
    {
        "id": "h-4006", "nom": "Professeur", "prenom": "",
        "type_code": "enseignant", "type_libelle": "Enseignant",
        "statut": "actif",
    },
]


class ReferentsAnnuaireTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._orig_data_dir = models.DATA_DIR
        cls._orig_db_path = models.DB_PATH
        cls._tmpdir = tempfile.mkdtemp(prefix="fabtrack-ref-annuaire-")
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

    def setUp(self):
        annuaire_personnes.reinitialiser_cache()
        utilisateur_actif.reinitialiser_cache()
        referents_annuaire.reinitialiser_cache()
        champs_lies.reinitialiser_cache()
        for cle in ("FABHOME_URL", "PRETGO_API_TOKEN"):
            self.addCleanup(os.environ.pop, cle, None)
            os.environ.pop(cle, None)
        for chemin in (
            corr.chemin_table(self._tmpdir),
            corr.chemin_snapshot(self._tmpdir),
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
            db.execute("INSERT INTO preparateurs (nom, actif) VALUES ('Prep Test', 1)")
            db.execute(
                "INSERT INTO types_activite (nom, actif, unite_defaut) "
                "VALUES ('Type Test', 1, '')"
            )
            self.prep_id = db.execute(
                "SELECT id FROM preparateurs WHERE nom='Prep Test'"
            ).fetchone()["id"]
            self.type_id = db.execute(
                "SELECT id FROM types_activite WHERE nom='Type Test'"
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

    def _regle(self, mode="types", valeurs=("enseignant",), multiple=True,
               texte_libre=False):
        return mock.patch.object(
            annuaire_personnes.champs_lies, "regle_champ", return_value={
                "cle": "fabtrack.referents", "app": "fabtrack",
                "libelle": "Référents d'une saisie",
                "source": {"mode": mode, "valeurs": list(valeurs)},
                "choix_multiple": multiple,
                "texte_libre": texte_libre,
                "modifiable": True,
            },
        )

    def _ajouter_referent(self, nom, categorie="Professeur", annuaire_id=""):
        db = models.get_db()
        try:
            cur = db.execute(
                "INSERT INTO referents (nom, categorie, annuaire_id, actif) "
                "VALUES (?, ?, ?, 1)",
                (nom, categorie, annuaire_id),
            )
            db.commit()
            return cur.lastrowid
        finally:
            db.close()

    def _saisie(self, **overrides):
        payload = {
            "date_saisie": "2026-12-23 10:00",
            "preparateur_id": self.prep_id,
            "type_activite_id": self.type_id,
            "quantite": 1,
            "projet_nom": "Projet Référent",
        }
        payload.update(overrides)
        return self.client.post("/api/consommations", json=payload)

    # ── Choix et règle ────────────────────────────────────────────────────

    def test_choix_referent_suit_la_regle_et_filtre_par_type(self):
        with self._regle():
            choix = annuaire_personnes.choix_referents()
        ids = {c["fiche_id"] for c in choix}
        self.assertEqual(ids, {"h-4001", "h-4002", "h-4003"})
        # Les comptes génériques et archives ne sont jamais proposés.
        self.assertNotIn("h-4005", ids)
        self.assertNotIn("h-4006", ids)
        self.assertTrue(all(c["key"].startswith("fiche:h-") for c in choix))

    def test_regle_changee_depuis_fabhome_change_la_liste(self):
        with self._regle(mode="types", valeurs=("personnel",)):
            choix = annuaire_personnes.choix_referents(forcer=True)
        self.assertEqual([c["fiche_id"] for c in choix], ["h-4004"])
        with self._regle(
            mode="types", valeurs=("enseignant", "personnel")
        ):
            choix = annuaire_personnes.choix_referents(forcer=True)
        self.assertEqual(
            {c["fiche_id"] for c in choix},
            {"h-4001", "h-4002", "h-4003", "h-4004"},
        )
        with self._regle(mode="tout", valeurs=()):
            choix = annuaire_personnes.choix_referents(forcer=True)
        self.assertEqual(
            {c["fiche_id"] for c in choix},
            {"h-4001", "h-4002", "h-4003", "h-4004"},
        )

    def test_repli_sur_les_defauts_et_les_referents_locaux(self):
        # Sans FabHome configuré, la règle par défaut vient de annuaire_champs.json.
        regle = annuaire_personnes.regle_referents()
        self.assertEqual(regle["source"],
                         {"mode": "types", "valeurs": ["enseignant"]})
        self.assertTrue(regle["choix_multiple"])
        self.assertFalse(regle["texte_libre"])

        self._ajouter_referent("Paul DURAND", "Professeur")
        self._ajouter_referent("Nadia GARCIA", "Agent technique")
        with mock.patch.object(
            utilisateur_actif, "lire_humains_fabhome", return_value=None
        ):
            annuaire_personnes.reinitialiser_cache()
            choix = annuaire_personnes.choix_referents(forcer=True)
            self.assertFalse(annuaire_personnes.annuaire_disponible())
        # Mode dégradé explicite : plus de repli local silencieux.
        self.assertEqual(choix, [])

    def test_ancien_referent_sans_fiche_refuse_en_saisie_et_reste_marque(self):
        ref_id = self._ajouter_referent("Ancien Referent Local", "Professeur")
        with self._regle():
            res = self._saisie(referent_choix=[f"referent:{ref_id}"])
        self.assertEqual(res.status_code, 400, res.data)
        self.assertIn("n'est plus acceptée", res.get_json()["error"])
        self.assertIn("Correspondance", res.get_json()["error"])

        # L'historique reste lisible et modifiable sans rattachement.
        db = models.get_db()
        try:
            conso_id = db.execute(
                "INSERT INTO consommations (date_saisie, preparateur_id, "
                "referent_id, nom_preparateur, nom_referent, type_activite_id) "
                "VALUES ('2026-12-21 10:00', ?, ?, 'Prep Test', 'Ancien Referent Local', ?)",
                (self.prep_id, ref_id, self.type_id),
            ).lastrowid
            db.commit()
        finally:
            db.close()
        detail = self.client.get(
            f"/api/consommations/{conso_id}"
        ).get_json()["data"]
        self.assertEqual(detail["referent_ids"], [ref_id])
        self.assertEqual(detail["referent_nom"], "Ancien Referent Local")

        data = self.client.get("/api/reference").get_json()
        ind = next(
            r["rattachement"] for r in data["referents"] if r["id"] == ref_id
        )
        self.assertEqual(
            (ind["etat"], ind["emoji"], ind["libelle"]),
            ("sans_fiche", "❌", "Sans fiche"),
        )
        self.assertIn("à rattacher", ind["titre"])
        self.assertEqual(ind["url"], ind["url_correspondance"])
        self.assertIn(
            f"/correspondance-annuaire?cle=referent:{ref_id}",
            unquote(ind["url"]),
        )

    def test_referent_local_refuse_meme_lie_et_historique_conserve(self):
        rid = self._ajouter_referent("Paul DURAND", "Professeur", annuaire_id="h-4001")
        with self._regle():
            # Même relié à une fiche, l'ancien contournement referent:<id>
            # n'est plus accepté pour une nouvelle sélection.
            res = self._saisie(referent_choix=[f"referent:{rid}"])
            self.assertEqual(res.status_code, 400, res.data)
            self.assertIn("n'est plus acceptée", res.get_json()["error"])
            liens, erreur = annuaire_personnes.resoudre_referents(
                [f"referent:{rid}"]
            )
        self.assertIsNone(liens)
        self.assertIn("n'est plus acceptée", erreur)
        # L'édition d'une saisie historique conserve son lien local.
        with self._regle():
            liens, erreur = annuaire_personnes.resoudre_referents(
                [f"referent:{rid}"],
                liens_existants=[{
                    "referent_id": rid,
                    "fiche_id": "h-4001",
                    "nom": "Paul DURAND",
                }],
            )
        self.assertIsNone(erreur)
        self.assertEqual(liens[0]["referent_id"], rid)
        self.assertEqual(liens[0]["fiche_id"], "h-4001")

    def test_parametres_consultation_et_routes_personnes_retirees(self):
        ref_id = self._ajouter_referent("Referent Existant", "Professeur")
        with mock.patch.dict(
            os.environ, {"FABHOME_URL": "http://fabhome.test:3101/"}, clear=False
        ):
            page = self.client.get("/parametres").get_data(as_text=True)
        self.assertEqual(
            page.count("http://fabhome.test:3101/annuaire/ajouter"), 2
        )
        self.assertIn(
            "Une nouvelle personne s'ajoute d'abord dans l'Annuaire FabHome",
            page,
        )
        self.assertIn("Les référents existants et leur historique", page)
        self.assertIn("Les préparateurs existants et leur historique", page)
        for absent in (
            'id="refForm"', 'id="prepForm"', 'saveReferent', 'savePreparateur',
            'editReferent', 'editPreparateur', 'resetRefForm', 'resetPrepForm',
            'massDeleteSelected(\'referents\')',
            'massDeleteSelected(\'preparateurs\')',
            'selectAllReferents', 'selectAllPreparateurs',
        ):
            self.assertNotIn(absent, page)
        self.assertIn("pastilleRattachement", page)
        self.assertIn("renderReferents", page)
        self.assertIn("renderPreparateurs", page)
        self.assertIn("Classes (lecture seule)", page)
        for absent in (
            'id="classeForm"', 'saveClasse', 'editClasse',
            "massDeleteSelected('classes')", 'selectAllClasses',
        ):
            self.assertNotIn(absent, page)
        self.assertIn("Rapprocher les 1 référents sans fiche", page)
        self.assertIn(
            '/correspondance-annuaire?filtre=sans_fiche', page
        )
        corr_page = self.client.get(
            "/correspondance-annuaire?filtre=sans_fiche"
        ).get_data(as_text=True)
        self.assertIn('data-filtre="sans_fiche"', corr_page)
        self.assertIn("corrTabSansFiche", corr_page)
        self.assertIn("Aucun référent sans fiche à rapprocher.", corr_page)

        for methode, chemin in (
            ("post", "/api/referents"),
            ("put", f"/api/referents/{ref_id}"),
            ("delete", f"/api/referents/{ref_id}"),
            ("post", "/api/preparateurs"),
            ("put", f"/api/preparateurs/{self.prep_id}"),
            ("delete", f"/api/preparateurs/{self.prep_id}"),
        ):
            reponse = getattr(self.client, methode)(chemin, json={"nom": "x"})
            self.assertEqual(reponse.status_code, 404, (methode, chemin))
        for chemin in (
            "/api/referents/mass-delete",
            "/api/preparateurs/mass-delete",
            f"/api/referents/{ref_id}/replace-and-delete",
            f"/api/preparateurs/{self.prep_id}/replace-and-delete",
        ):
            reponse = self.client.post(
                chemin,
                json={"ids": [ref_id]},
                headers=access_headers(self.app, "fabtrack.ref.bulk"),
            )
            self.assertEqual(reponse.status_code, 400, chemin)
        self.assertEqual(
            self.client.get(f"/api/referents/{ref_id}/usage-count").status_code,
            400,
        )
        data = self.client.get("/api/reference").get_json()
        self.assertIn(ref_id, {r["id"] for r in data["referents"]})
        self.assertIn(self.prep_id, {p["id"] for p in data["preparateurs"]})

    # ── Stockage des choix ───────────────────────────────────────────────

    def test_saisie_avec_fiche_stocke_h_xxxx_nom_fige_et_id_local(self):
        ref_id = self._ajouter_referent(
            "Ancien Nom Local", "Professeur", annuaire_id="h-4001"
        )
        with self._regle():
            res = self._saisie(referent_choix=["fiche:h-4001"])
        self.assertEqual(res.status_code, 201, res.data)
        conso_id = res.get_json()["id"]
        db = models.get_db()
        try:
            conso = db.execute(
                "SELECT referent_id, referent_fiche_id, nom_referent "
                "FROM consommations WHERE id=?",
                (conso_id,),
            ).fetchone()
            lien = db.execute(
                "SELECT referent_id, fiche_id, nom_referent "
                "FROM consommation_referents WHERE consommation_id=?",
                (conso_id,),
            ).fetchone()
        finally:
            db.close()
        self.assertEqual(conso["referent_id"], ref_id)
        self.assertEqual(conso["referent_fiche_id"], "h-4001")
        self.assertEqual(conso["nom_referent"], "Paul DURAND")
        self.assertEqual(lien["referent_id"], ref_id)
        self.assertEqual(lien["fiche_id"], "h-4001")
        self.assertEqual(lien["nom_referent"], "Paul DURAND")

        detail = self.client.get(f"/api/consommations/{conso_id}").get_json()["data"]
        self.assertEqual(detail["referent_fiche_id"], "h-4001")
        self.assertIn("h-4001", detail["referent_fiches"])
        self.assertEqual(detail["referent_ids"], [ref_id])

    def test_saisie_avec_fiche_sans_referent_local_ne_cree_rien(self):
        with self._regle():
            res = self._saisie(referent_choix=["fiche:h-4002"])
        self.assertEqual(res.status_code, 201, res.data)
        db = models.get_db()
        try:
            nb_referents = db.execute("SELECT COUNT(*) FROM referents").fetchone()[0]
            conso = db.execute(
                "SELECT referent_id, referent_fiche_id, nom_referent "
                "FROM consommations WHERE id=?",
                (res.get_json()["id"],),
            ).fetchone()
        finally:
            db.close()
        self.assertEqual(nb_referents, 0)
        self.assertIsNone(conso["referent_id"])
        self.assertEqual(conso["referent_fiche_id"], "h-4002")
        self.assertEqual(conso["nom_referent"], "Claire MARTIN")

    def test_fiche_hors_regle_refusee(self):
        with self._regle(mode="types", valeurs=("enseignant",)):
            res = self._saisie(referent_choix=["fiche:h-4004"])
        self.assertEqual(res.status_code, 400)
        self.assertIn("autorisée", res.get_json()["error"])

    def test_texte_libre_refuse_si_regle_interdit(self):
        with self._regle(texte_libre=False):
            res = self._saisie(referent_choix=["libre:Entreprise Extérieure"])
        self.assertEqual(res.status_code, 400)
        self.assertIn("texte libre", res.get_json()["error"])

    def test_texte_libre_accepte_si_regle_autorise(self):
        with self._regle(texte_libre=True):
            res = self._saisie(referent_choix=["libre:Entreprise Extérieure"])
        self.assertEqual(res.status_code, 201, res.data)
        db = models.get_db()
        try:
            conso = db.execute(
                "SELECT referent_id, referent_fiche_id, nom_referent "
                "FROM consommations WHERE id=?",
                (res.get_json()["id"],),
            ).fetchone()
        finally:
            db.close()
        self.assertIsNone(conso["referent_id"])
        self.assertEqual(conso["referent_fiche_id"], "")
        self.assertEqual(conso["nom_referent"], "Entreprise Extérieure")

    def test_choix_multiple_refuse_si_regle_simple(self):
        with self._regle(multiple=False):
            res = self._saisie(
                referent_choix=["fiche:h-4001", "fiche:h-4002"]
            )
        self.assertEqual(res.status_code, 400)
        self.assertIn("seul référent", res.get_json()["error"])

    # ── Rapprochement des référents existants ────────────────────────────

    def test_rapprochement_net_ambigu_sans_fiche_et_historique(self):
        net = self._ajouter_referent("Paul* DURAND@#", "Professeur")
        homonyme = self._ajouter_referent("Claire MARTIN", "Professeur")
        divergent = self._ajouter_referent("Nadia GARCIA", "Professeur")
        absent = self._ajouter_referent("Personne ABSENTE", "Professeur")
        archive = self._ajouter_referent("Hugo LEFEVRE", "Professeur")

        # Saisie historique déjà en base avec un nom figé à conserver.
        db = models.get_db()
        try:
            conso_id = db.execute(
                "INSERT INTO consommations (date_saisie, preparateur_id, "
                "referent_id, nom_preparateur, nom_referent, type_activite_id) "
                "VALUES ('2026-12-21 10:00', ?, ?, 'Prep Test', 'Nom Figé', ?)",
                (self.prep_id, net, self.type_id),
            ).lastrowid
            db.commit()
        finally:
            db.close()

        resume = referents_annuaire.synchroniser(humains=HUMAINS)
        self.assertIsNotNone(resume)
        self.assertEqual(resume["compteurs"]["total"], 5)
        self.assertEqual(resume["compteurs"]["relies"], 1)
        self.assertEqual(resume["compteurs"]["a_confirmer"], 3)
        self.assertEqual(resume["compteurs"]["sans_fiche"], 1)

        db = models.get_db()
        try:
            liens = {
                row["nom"]: row["annuaire_id"]
                for row in db.execute("SELECT nom, annuaire_id FROM referents").fetchall()
            }
            conso = db.execute(
                "SELECT referent_id, referent_fiche_id, nom_referent "
                "FROM consommations WHERE id=?",
                (conso_id,),
            ).fetchone()
            # Aucune fiche créée par le rapprochement.
            self.assertEqual(len(liens), 5)
            self.assertEqual(liens["Paul* DURAND@#"], "h-4001")
            self.assertEqual(liens["Claire MARTIN"], "")
            self.assertEqual(liens["Nadia GARCIA"], "")
            self.assertEqual(liens["Personne ABSENTE"], "")
            self.assertEqual(liens["Hugo LEFEVRE"], "")
            # L'identifiant local historique reste valable, la fiche est tracée.
            self.assertEqual(conso["referent_id"], net)
            self.assertEqual(conso["referent_fiche_id"], "h-4001")
            self.assertEqual(conso["nom_referent"], "Nom Figé")
        finally:
            db.close()

        # Pastilles ✅ / 🟡 / ❌ et lien vers la correspondance.
        data = self.client.get("/api/reference").get_json()
        pastilles = {r["id"]: r["rattachement"] for r in data["referents"]}
        self.assertEqual((pastilles[net]["emoji"], pastilles[net]["etat"]),
                         ("✅", "relie"))
        for rid in (homonyme, divergent, archive):
            self.assertEqual((pastilles[rid]["emoji"], pastilles[rid]["etat"]),
                             ("🟡", "a_confirmer"))
        self.assertEqual((pastilles[absent]["emoji"], pastilles[absent]["etat"]),
                         ("❌", "sans_fiche"))
        self.assertIn(
            f"/correspondance-annuaire?cle=referent:{absent}",
            pastilles[absent]["url"],
        )

        # Le nom figé reste inchangé même si le référent local est renommé.
        db = models.get_db()
        try:
            db.execute("UPDATE referents SET nom='Nom Renommé' WHERE id=?", (net,))
            db.commit()
        finally:
            db.close()
        detail = self.client.get(f"/api/consommations/{conso_id}").get_json()["data"]
        self.assertEqual(detail["referent_nom"], "Nom Figé")
        listing = self.client.get("/api/consommations?per_page=10").get_json()["data"]
        ligne = [l for l in listing if l["id"] == conso_id][0]
        self.assertEqual(ligne["referent_nom"], "Nom Figé")

        # La table et le snapshot sont écrits sans aucun nom.
        table = corr.charger_table_chemin(corr.chemin_table(self._tmpdir))
        self.assertTrue(table["entrees"])
        self.assertTrue(corr.chemin_snapshot(self._tmpdir).exists())
        # Le moteur compte l'archive comme candidate auto dans la table ;
        # la pastille et le lien la gardent en 🟡 à confirmer.
        self.assertEqual(
            table["compteurs"]["referents"]["rattaches_auto"], 2
        )
        self.assertEqual(table["compteurs"]["referents"]["a_verifier"], 2)
        self.assertEqual(table["compteurs"]["referents"]["non_rattaches"], 1)

    def test_synchronisation_sans_annuaire_ne_touche_rien(self):
        rid = self._ajouter_referent("Paul DURAND", "Professeur", annuaire_id="h-4001")
        with mock.patch.object(
            utilisateur_actif, "lire_humains_fabhome", return_value=None
        ):
            resume = referents_annuaire.synchroniser(humains=None, forcer=True)
        self.assertIsNone(resume)
        self.assertFalse(corr.chemin_table(self._tmpdir).exists())
        db = models.get_db()
        try:
            lien = db.execute(
                "SELECT annuaire_id FROM referents WHERE id=?", (rid,)
            ).fetchone()["annuaire_id"]
        finally:
            db.close()
        self.assertEqual(lien, "h-4001")


if __name__ == "__main__":
    unittest.main()
