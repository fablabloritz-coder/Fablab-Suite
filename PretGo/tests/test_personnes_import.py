"""Rapprochement CSV de personnes : lecture seule, aucune création locale.

L'Annuaire FabHome est la seule source des personnes. Le fichier CSV sert
uniquement à vérifier qui existe déjà dans l'Annuaire ; les personnes absentes
sont signalées avec un renvoi vers l'ajout d'une fiche dans l'Annuaire.
"""

from __future__ import annotations

import io
import os
import shutil
import sys
import tempfile
import unittest
from html import unescape
from unittest import mock

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

os.environ["TESTING"] = "1"

import annuaire_personnes  # noqa: E402
import correspondance_annuaire as corr  # noqa: E402
import database  # noqa: E402

HEADER = "nom;prenom;categorie;classe;email\n"
URL_AJOUT = "http://fabhome.exemple:3101/annuaire/ajouter"

HUMAINS = [
    {
        "id": "h-0001", "nom": "DUPONT", "prenom": "Marie",
        "type_code": "eleve", "type_libelle": "Élève",
        "profil_code": "lecteur", "classe": "3A", "statut": "actif",
    },
    {
        "id": "h-0002", "nom": "MARTIN", "prenom": "Lucas",
        "type_code": "eleve", "type_libelle": "Élève",
        "profil_code": "lecteur", "classe": "4B", "statut": "actif",
    },
    {
        "id": "h-0003", "nom": "MARTIN", "prenom": "Lucas",
        "type_code": "eleve", "type_libelle": "Élève",
        "profil_code": "lecteur", "classe": "4C", "statut": "actif",
    },
    {
        "id": "h-0004", "nom": "DURAND", "prenom": "Alice",
        "type_code": "enseignant", "type_libelle": "Enseignant",
        "profil_code": "enseignant", "classe": "", "statut": "actif",
    },
]


class PersonnesImportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="pretgo-import-")
        cls._orig_db = database.DATABASE_PATH
        cls._orig_data = database.DATA_DIR
        database.DATA_DIR = cls._tmpdir
        database.DATABASE_PATH = os.path.join(cls._tmpdir, "test.db")
        database.init_db()
        annuaire_personnes.reinitialiser_cache()
        corr.ecrire_snapshot(
            corr.chemin_snapshot(database.DATA_DIR),
            corr.normaliser_fiches(HUMAINS)[0],
            source="test",
        )

        import app as app_module
        from access_support import enable_auto_access
        enable_auto_access(app_module.app)

        app_module.app.config.update(
            TESTING=True, SECRET_KEY="test-import", WTF_CSRF_ENABLED=False
        )
        cls.app = app_module.app

    @classmethod
    def tearDownClass(cls):
        database.DATA_DIR = cls._orig_data
        database.DATABASE_PATH = cls._orig_db
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        annuaire_personnes.reinitialiser_cache()
        conn = database.get_db()
        try:
            conn.execute("DELETE FROM personnes_import_drafts")
            conn.execute("DELETE FROM personnes_import_log")
            conn.execute("DELETE FROM valeurs_champs_personnalises")
            conn.execute("DELETE FROM champs_personnalises")
            conn.execute("DELETE FROM liste_rouge")
            conn.execute("DELETE FROM reservations")
            conn.execute("DELETE FROM prets")
            conn.execute("DELETE FROM personnes")
            conn.commit()
        finally:
            conn.close()
        self.client = self.app.test_client()
        with self.client.session_transaction() as session:
            session["admin_logged_in"] = True
            session["admin_username"] = "admin"
            session["must_change_password"] = False

    # ── helpers ─────────────────────────────────────────────────

    def _conn(self):
        return database.get_db()

    def _personne(
        self,
        nom="DUPONT",
        prenom="Marie",
        categorie="eleve",
        classe="3A",
        email="marie.dupont@ecole.fr",
        actif=1,
    ):
        conn = self._conn()
        try:
            cursor = conn.execute(
                """INSERT INTO personnes
                   (nom, prenom, categorie, classe, email, actif)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (nom, prenom, categorie, classe, email, actif),
            )
            conn.commit()
            return cursor.lastrowid
        finally:
            conn.close()

    def _state(self, personne_id):
        conn = self._conn()
        try:
            return conn.execute(
                "SELECT * FROM personnes WHERE id = ?", (personne_id,)
            ).fetchone()
        finally:
            conn.close()

    def _count(self, table):
        conn = self._conn()
        try:
            return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        finally:
            conn.close()

    def _post_csv(self, contenu, mode=None, filename="liste.csv"):
        data = {
            "fichier_csv": (io.BytesIO(contenu.encode("utf-8")), filename),
        }
        if mode is not None:
            data["mode"] = mode
        return self.client.post(
            "/personnes/importer",
            data=data,
            content_type="multipart/form-data",
            follow_redirects=True,
        )

    @staticmethod
    def _texte(reponse):
        return unescape(reponse.get_data(as_text=True))

    # ── écran et rapprochement ──────────────────────────────────

    def test_page_import_est_un_rapprochement_sans_mode_ajouter(self):
        with mock.patch(
            "routes.personnes.annuaire.url_ajout_fiche", return_value=URL_AJOUT
        ):
            reponse = self.client.get("/personnes/importer")
        texte = self._texte(reponse)
        self.assertEqual(reponse.status_code, 200)
        self.assertIn("Rapprocher un CSV avec l'Annuaire", texte)
        self.assertIn("L'Annuaire FabHome est la seule source des personnes", texte)
        self.assertIn(URL_AJOUT, texte)
        self.assertIn("csvPreview", texte)
        self.assertIn("Aperçu avant import", texte)
        self.assertIn("previewCsv", texte)
        self.assertNotIn('name="mode"', texte)
        self.assertNotIn("Ajouter uniquement", texte)
        self.assertNotIn("Synchroniser la base", texte)

    def test_import_csv_ne_cree_aucune_personne_et_oriente_vers_annuaire(self):
        contenu = (
            HEADER
            + "DUPONT;Marie;eleve;3A;marie.dupont@ecole.fr\n"
            + "NOUVEAU;Alice;eleve;6B;alice.nouveau@ecole.fr\n"
        )
        with mock.patch(
            "routes.personnes.annuaire.url_ajout_fiche", return_value=URL_AJOUT
        ):
            reponse = self._post_csv(contenu)
        texte = self._texte(reponse)
        self.assertEqual(reponse.status_code, 200)
        self.assertIn("Trouvée", texte)
        self.assertIn("DUPONT", texte)
        self.assertIn("Absente", texte)
        self.assertIn("Ajouter une fiche", texte)
        self.assertIn(URL_AJOUT, texte)
        self.assertIn("Aucune personne n'a été créée ni modifiée dans PretGo", texte)
        self.assertEqual(self._count("personnes"), 0)
        self.assertEqual(self._count("personnes_import_drafts"), 0)
        self.assertEqual(self._count("personnes_import_log"), 0)

    def test_mode_ajouter_historique_refuse_et_ne_cree_rien(self):
        contenu = HEADER + "NOUVEAU;Alice;eleve;6B;alice@ecole.fr\n"
        with mock.patch(
            "routes.personnes.annuaire.url_ajout_fiche", return_value=URL_AJOUT
        ):
            reponse = self._post_csv(contenu, mode="ajouter")
        texte = self._texte(reponse)
        self.assertEqual(reponse.status_code, 200)
        self.assertIn("Le mode « Ajouter » a été supprimé", texte)
        self.assertIn("Aucune personne n'est créée", texte)
        self.assertEqual(self._count("personnes"), 0)
        self.assertEqual(self._count("personnes_import_drafts"), 0)
        self.assertEqual(self._count("personnes_import_log"), 0)

    def test_import_csv_ne_modifie_ni_ne_desactive_les_personnes_locales(self):
        modifiee = self._personne(
            nom="DUPONT", prenom="Marie", classe="3A", email="marie@ecole.fr"
        )
        absente = self._personne(
            nom="ABSENT", prenom="Alice", classe="1A", email="absent@ecole.fr"
        )
        contenu = HEADER + "DUPONT;Marie;enseignant;4B;nouveau@ecole.fr\n"
        reponse = self._post_csv(contenu)
        self.assertEqual(reponse.status_code, 200)

        etat = self._state(modifiee)
        self.assertEqual(etat["categorie"], "eleve")
        self.assertEqual(etat["classe"], "3A")
        self.assertEqual(etat["email"], "marie@ecole.fr")
        self.assertEqual(etat["actif"], 1)
        self.assertEqual(self._state(absente)["actif"], 1)
        self.assertEqual(self._count("personnes"), 2)
        self.assertEqual(self._count("personnes_import_drafts"), 0)
        self.assertEqual(self._count("personnes_import_log"), 0)

    def test_import_csv_ne_touche_pas_prets_et_reservations(self):
        personne_id = self._personne()
        conn = self._conn()
        try:
            pret_id = conn.execute(
                """INSERT INTO prets
                   (personne_id, descriptif_objets, date_emprunt,
                    retour_confirme, emprunteur_fiche_id, emprunteur_nom)
                   VALUES (?, 'Ordinateur portable', '2026-12-01 09:00:00',
                           0, 'h-0001', 'Marie Dupont')""",
                (personne_id,),
            ).lastrowid
            reservation_id = conn.execute(
                """INSERT INTO reservations
                   (personne_id, date_reservation, date_fin_reservation, statut,
                    emprunteur_fiche_id, emprunteur_nom)
                   VALUES (?, '2030-01-10 09:00:00', '2030-01-10 17:00:00',
                           'confirmee', 'h-0001', 'Marie Dupont')""",
                (personne_id,),
            ).lastrowid
            conn.commit()
        finally:
            conn.close()

        self._post_csv(
            HEADER
            + "DUPONT;Marie;eleve;4B;marie@ecole.fr\n"
            + "NOUVEAU;Alice;eleve;6B;alice@ecole.fr\n"
        )

        conn = self._conn()
        try:
            pret = conn.execute(
                "SELECT * FROM prets WHERE id = ?", (pret_id,)
            ).fetchone()
            reservation = conn.execute(
                "SELECT * FROM reservations WHERE id = ?", (reservation_id,)
            ).fetchone()
        finally:
            conn.close()
        self.assertEqual(pret["personne_id"], personne_id)
        self.assertEqual(pret["emprunteur_fiche_id"], "h-0001")
        self.assertEqual(pret["emprunteur_nom"], "Marie Dupont")
        self.assertEqual(reservation["personne_id"], personne_id)
        self.assertEqual(reservation["emprunteur_fiche_id"], "h-0001")
        self.assertEqual(reservation["emprunteur_nom"], "Marie Dupont")
        self.assertEqual(self._count("personnes"), 1)

    def test_homonymes_signales_sans_creation(self):
        reponse = self._post_csv(HEADER + "MARTIN;Lucas;eleve;4B;lucas@ecole.fr\n")
        texte = self._texte(reponse)
        self.assertEqual(reponse.status_code, 200)
        self.assertIn("Plusieurs fiches", texte)
        self.assertIn("2 fiches dans l'Annuaire", texte)
        self.assertIn("/correspondance-annuaire?q=Lucas%20MARTIN", texte)
        self.assertEqual(self._count("personnes"), 0)

    def test_personne_locale_absente_de_l_annuaire_est_signalee_absente(self):
        locale = self._personne(nom="LOCAL", prenom="Seul", email="local@ecole.fr")
        reponse = self._post_csv(HEADER + "LOCAL;Seul;eleve;3A;local@ecole.fr\n")
        texte = self._texte(reponse)
        self.assertEqual(reponse.status_code, 200)
        self.assertIn("Absente", texte)
        self.assertNotIn('<span class="badge bg-success">Trouvée</span>', texte)
        self.assertEqual(self._count("personnes"), 1)
        self.assertEqual(self._state(locale)["actif"], 1)

    def test_annuaire_indisponible_ne_modifie_rien(self):
        locale = self._personne()
        with mock.patch(
            "routes.personnes.annuaire.fiches_annuaire", return_value=None
        ):
            reponse = self._post_csv(
                HEADER + "DUPONT;Marie;eleve;4B;marie@ecole.fr\n"
            )
        texte = self._texte(reponse)
        self.assertEqual(reponse.status_code, 200)
        self.assertIn("Rapprochement impossible", texte)
        self.assertIn("Annuaire FabHome est indisponible", texte)
        self.assertEqual(self._state(locale)["classe"], "3A")
        self.assertEqual(self._count("personnes"), 1)

    def test_fichier_vide_ne_cree_rien(self):
        reponse = self._post_csv("nom;prenom;categorie;classe;email\n")
        texte = self._texte(reponse)
        self.assertEqual(reponse.status_code, 200)
        self.assertIn("Aucune personne n'a été lue", texte)
        self.assertEqual(self._count("personnes"), 0)

    def test_nom_sans_prenom_signale_incomplet(self):
        reponse = self._post_csv("nom;prenom;classe\nDUPONT;;3A\n")
        texte = self._texte(reponse)
        self.assertEqual(reponse.status_code, 200)
        self.assertIn("Nom incomplet", texte)
        self.assertEqual(self._count("personnes"), 0)

    def test_rapprochement_accepte_virgule_et_entetes_majuscules(self):
        contenu = "Nom,Prénom,Classe\nDUPONT,Marie,3A\n"
        reponse = self._post_csv(contenu)
        texte = self._texte(reponse)
        self.assertEqual(reponse.status_code, 200)
        self.assertIn("Trouvée", texte)
        self.assertIn("h-0001", texte)
        self.assertEqual(self._count("personnes"), 0)


if __name__ == "__main__":
    unittest.main()
