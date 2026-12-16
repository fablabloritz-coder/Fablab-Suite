"""Import Pronote : aperçu, choix par ligne, blocages et trace.

Les tests passent par les routes réelles, sans réseau : Pronote est remplacé
par un patch de ``fetch_students``. Ils vérifient qu'aucune valeur n'est
écrasée sans un choix explicite.
"""

from __future__ import annotations

import io
import os
import re
import shutil
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

os.environ["TESTING"] = "1"
os.environ["FABSUITE_PRONOTE_ENABLED"] = "1"

import database  # noqa: E402
from pronote_annuaire import AnnuaireUnavailable  # noqa: E402

HEADER = "nom;prenom;categorie;classe;email\n"


class PersonnesImportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="pretgo-import-")
        cls._orig_db = database.DATABASE_PATH
        cls._orig_data = database.DATA_DIR
        database.DATA_DIR = cls._tmpdir
        database.DATABASE_PATH = os.path.join(cls._tmpdir, "test.db")
        database.init_db()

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
        conn = database.get_db()
        try:
            conn.execute("DELETE FROM personnes_import_drafts")
            conn.execute("DELETE FROM personnes_import_log")
            conn.execute("DELETE FROM valeurs_champs_personnalises")
            conn.execute("DELETE FROM champs_personnalises")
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

    def _post_csv(self, contenu, mode="synchroniser"):
        return self.client.post(
            "/personnes/importer",
            data={
                "mode": mode,
                "fichier_csv": (io.BytesIO(contenu.encode("utf-8")), "pronote.csv"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )

    @staticmethod
    def _token(html):
        match = re.search(r'name="token" value="([^"]+)"', html)
        return match.group(1) if match else ""

    @staticmethod
    def _choice_names(html):
        return sorted(set(re.findall(r'name="(choix_[^"]+)"', html)))

    def _apply(self, html, names):
        data = {"token": self._token(html)}
        for name in names:
            data[name] = "prendre"
        return self.client.post(
            "/personnes/importer/appliquer", data=data, follow_redirects=True
        )

    def _create_custom_field(self, name="bus", label="Bus"):
        conn = self._conn()
        try:
            cursor = conn.execute(
                """INSERT INTO champs_personnalises
                   (entite, nom_champ, label, type_champ, ordre, actif)
                   VALUES ('personne', ?, ?, 'texte', 1, 1)""",
                (name, label),
            )
            conn.commit()
            return cursor.lastrowid
        finally:
            conn.close()

    # ── valeur actuelle par défaut ──────────────────────────────

    def test_classe_modifiee_a_la_main_reste_par_defaut(self):
        personne_id = self._personne(classe="991 DNM4", email="marie@ecole.fr")
        html = self._post_csv(
            HEADER + "DUPONT;Marie;eleve;990 DNM3;marie@ecole.fr\n"
        ).get_data(as_text=True)

        self.assertIn("991 DNM4", html)
        self.assertIn("990 DNM3", html)
        self.assertRegex(
            html,
            rf'name="choix_{personne_id}:classe"[^>]*value="garder"[^>]*checked',
        )
        self.assertNotRegex(
            html,
            rf'name="choix_{personne_id}:classe"[^>]*value="prendre"[^>]*checked',
        )

        # Sans choix envoyé, l'application ne change rien.
        response = self.client.post(
            "/personnes/importer/appliquer",
            data={"token": self._token(html)},
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("Aucune ligne choisie", response.get_data(as_text=True))
        self.assertEqual(self._state(personne_id)["classe"], "991 DNM4")

    def test_prendre_la_classe_change_et_laisse_une_trace(self):
        personne_id = self._personne(classe="991 DNM4", email="marie@ecole.fr")
        html = self._post_csv(
            HEADER + "DUPONT;Marie;eleve;990 DNM3;marie@ecole.fr\n"
        ).get_data(as_text=True)
        response = self._apply(html, [f"choix_{personne_id}:classe"])
        page = response.get_data(as_text=True)

        self.assertEqual(self._state(personne_id)["classe"], "990 DNM3")
        self.assertIn("Compte rendu de l'import", page)
        self.assertIn("991 DNM4", page)
        self.assertIn("990 DNM3", page)

        conn = self._conn()
        try:
            log = conn.execute("SELECT * FROM personnes_import_log").fetchone()
        finally:
            conn.close()
        self.assertEqual(log["modifications"], 1)
        self.assertIn("991 DNM4", log["detail_json"])
        self.assertIn("990 DNM3", log["detail_json"])

    # ── chaque type de différence ───────────────────────────────

    def test_tous_les_champs_sont_proposes_separement(self):
        personne_id = self._personne(
            categorie="eleve", classe="3A", email="ancien@ecole.fr"
        )
        self._create_custom_field()
        conn = self._conn()
        try:
            champ_id = conn.execute(
                "SELECT id FROM champs_personnalises WHERE nom_champ = 'bus'"
            ).fetchone()["id"]
            conn.execute(
                "INSERT INTO valeurs_champs_personnalises (champ_id, entite_id, valeur) "
                "VALUES (?, ?, 'non')",
                (champ_id, personne_id),
            )
            conn.commit()
        finally:
            conn.close()

        html = self._post_csv(
            "nom;prenom;categorie;classe;email;custom_bus\n"
            + "DUPONT;Marie;enseignant;4B;nouveau@ecole.fr;oui\n"
        ).get_data(as_text=True)

        for label in ("Catégorie", "Classe", "Email", "Bus"):
            self.assertIn(label, html)
        self.assertIn(f"choix_{personne_id}:categorie", html)
        self.assertIn(f"choix_{personne_id}:classe", html)
        self.assertIn(f"choix_{personne_id}:email", html)
        self.assertIn(f"choix_{personne_id}:bus", html)
        self.assertIn("Champ personnalisé", html)

        response = self._apply(html, self._choice_names(html))
        self.assertEqual(response.status_code, 200)
        personne = self._state(personne_id)
        self.assertEqual(personne["categorie"], "enseignant")
        self.assertEqual(personne["classe"], "4B")
        self.assertEqual(personne["email"], "nouveau@ecole.fr")
        conn = self._conn()
        try:
            valeur = conn.execute(
                "SELECT valeur FROM valeurs_champs_personnalises "
                "WHERE entite_id = ?",
                (personne_id,),
            ).fetchone()
        finally:
            conn.close()
        self.assertIsNotNone(
            valeur, response.get_data(as_text=True)[-3000:]
        )
        self.assertEqual(valeur["valeur"], "oui")

    def test_ajout_est_propose_et_peut_etre_refuse(self):
        html = self._post_csv(
            HEADER + "MARTIN;Lucas;eleve;4B;lucas@ecole.fr\n"
        ).get_data(as_text=True)
        self.assertIn("Ajout", html)
        self.assertIn("MARTIN", html)
        self.assertEqual(self._choice_names(html), ["choix_add:2"])

        # Aucun ajout ne part sans un choix explicite.
        self.assertRegex(
            html, r'name="choix_add:2"[^>]*value="garder"[^>]*checked'
        )
        self.assertNotRegex(
            html, r'name="choix_add:2"[^>]*value="prendre"[^>]*checked'
        )
        response = self.client.post(
            "/personnes/importer/appliquer",
            data={"token": self._token(html), "choix_add:2": "garder"},
            follow_redirects=True,
        )
        self.assertIn("Aucune ligne choisie", response.get_data(as_text=True))
        conn = self._conn()
        try:
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM personnes").fetchone()[0], 0
            )
        finally:
            conn.close()

        html = self._post_csv(
            HEADER + "MARTIN;Lucas;eleve;4B;lucas@ecole.fr\n"
        ).get_data(as_text=True)
        self._apply(html, ["choix_add:2"])
        conn = self._conn()
        try:
            personne = conn.execute(
                "SELECT * FROM personnes WHERE nom = 'MARTIN'"
            ).fetchone()
        finally:
            conn.close()
        self.assertIsNotNone(personne)
        self.assertEqual(personne["classe"], "4B")

    def test_homonymes_ne_sont_pas_desactives_automatiquement(self):
        premier = self._personne(
            nom="MARTIN", prenom="Lucas", classe="3A", email="lucas.a@ecole.fr"
        )
        second = self._personne(
            nom="MARTIN", prenom="Lucas", classe="3B", email="lucas.b@ecole.fr"
        )
        html = self._post_csv(
            "nom;prenom;categorie;classe\n"
            "MARTIN;Lucas;eleve;4A\n"
        ).get_data(as_text=True)
        self.assertIn("Homonymes à vérifier", html)
        self.assertIn("2 fiches locales", html)
        self.assertNotIn(f"choix_off:{premier}", html)
        self.assertNotIn(f"choix_off:{second}", html)
        self.assertEqual(self._state(premier)["actif"], 1)
        self.assertEqual(self._state(second)["actif"], 1)

    def test_deux_lignes_du_meme_nom_sont_un_conflit_visible(self):
        personne_id = self._personne(nom="DUPONT", prenom="Marie", classe="3A")
        html = self._post_csv(
            "nom;prenom;categorie;classe\n"
            "DUPONT;Marie;eleve;4B\n"
            "DUPONT;Marie;eleve;4C\n"
        ).get_data(as_text=True)
        self.assertIn("2 lignes du fichier portent ce nom", html)
        self.assertEqual(html.count("Rapprochement manuel nécessaire"), 2)
        self.assertNotIn(f"choix_{personne_id}:classe", html)
        self.assertEqual(self._state(personne_id)["classe"], "3A")

    def test_pronote_ajout_conserve_l_identifiant_stable(self):
        eleve = SimpleNamespace(
            source_id="P9",
            nom="PETIT",
            prenom="Emma",
            categorie="eleve",
            classe="6C",
        )
        with mock.patch(
            "routes.personnes.fetch_students", return_value=[eleve]
        ):
            html = self.client.post(
                "/personnes/importer/pronote"
            ).get_data(as_text=True)
        self._apply(html, ["choix_add:1"])
        conn = self._conn()
        try:
            personne = conn.execute(
                "SELECT * FROM personnes WHERE nom = 'PETIT'"
            ).fetchone()
        finally:
            conn.close()
        self.assertIsNotNone(personne)
        self.assertEqual(personne["pronote_id"], "P9")

    def test_colonne_absente_ne_propose_pas_de_suppression(self):
        personne_id = self._personne(
            classe="3A", email="marie@ecole.fr"
        )
        self._create_custom_field()
        conn = self._conn()
        try:
            champ_id = conn.execute(
                "SELECT id FROM champs_personnalises WHERE nom_champ = 'bus'"
            ).fetchone()["id"]
            conn.execute(
                "INSERT INTO valeurs_champs_personnalises (champ_id, entite_id, valeur) "
                "VALUES (?, ?, 'oui')",
                (champ_id, personne_id),
            )
            conn.commit()
        finally:
            conn.close()

        # Ni email ni custom_bus dans le fichier : ces champs ne doivent pas
        # être comparés à une valeur vide.
        html = self._post_csv(
            "nom;prenom;categorie;classe\n"
            "DUPONT;Marie;eleve;4B\n"
        ).get_data(as_text=True)
        self.assertNotIn(f"choix_{personne_id}:email", html)
        self.assertNotIn(f"choix_{personne_id}:bus", html)
        self.assertIn(f"choix_{personne_id}:classe", html)

        self._apply(html, [f"choix_{personne_id}:classe"])
        personne = self._state(personne_id)
        self.assertEqual(personne["classe"], "4B")
        self.assertEqual(personne["email"], "marie@ecole.fr")
        conn = self._conn()
        try:
            valeur = conn.execute(
                "SELECT valeur FROM valeurs_champs_personnalises WHERE entite_id = ?",
                (personne_id,),
            ).fetchone()
        finally:
            conn.close()
        self.assertIsNotNone(valeur)
        self.assertEqual(valeur["valeur"], "oui")

    def test_pronote_direct_ne_propose_pas_email_ni_champs_inconnus(self):
        personne_id = self._personne(classe="3A", email="marie@ecole.fr")
        eleve = SimpleNamespace(
            source_id="P1",
            nom="DUPONT",
            prenom="Marie",
            categorie="eleve",
            classe="4B",
        )
        with mock.patch(
            "routes.personnes.fetch_students", return_value=[eleve]
        ):
            html = self.client.post(
                "/personnes/importer/pronote"
            ).get_data(as_text=True)
        self.assertIn(f"choix_{personne_id}:classe", html)
        self.assertNotIn(f"choix_{personne_id}:email", html)
        self.assertNotIn("Champ personnalisé", html)

        self._apply(html, [f"choix_{personne_id}:classe"])
        personne = self._state(personne_id)
        self.assertEqual(personne["classe"], "4B")
        self.assertEqual(personne["email"], "marie@ecole.fr")

    def test_depart_libre_est_propose_et_reste_actif_par_defaut(self):
        personne_id = self._personne(
            nom="ABSENT", prenom="Alice", email="absent@ecole.fr"
        )
        html = self._post_csv(
            HEADER + "DUPONT;Marie;eleve;3A;marie.dupont@ecole.fr\n"
        ).get_data(as_text=True)
        self.assertIn("Départ", html)
        self.assertIn(f"choix_off:{personne_id}", html)
        self.assertRegex(
            html,
            rf'name="choix_off:{personne_id}"[^>]*value="garder"[^>]*checked',
        )

        self._apply(html, [f"choix_off:{personne_id}"])
        self.assertEqual(self._state(personne_id)["actif"], 0)

    # ── départs bloqués et historique ───────────────────────────

    def test_depart_avec_pret_bloque_et_liste_le_pret(self):
        personne_id = self._personne(
            nom="ABSENT", prenom="Alice", email="absent@ecole.fr"
        )
        conn = self._conn()
        try:
            conn.execute(
                """INSERT INTO prets
                   (personne_id, descriptif_objets, date_emprunt, retour_confirme)
                   VALUES (?, 'Ordinateur portable', '2026-12-01 09:00:00', 0)""",
                (personne_id,),
            )
            conn.commit()
        finally:
            conn.close()

        html = self._post_csv(
            HEADER + "DUPONT;Marie;eleve;3A;marie.dupont@ecole.fr\n"
        ).get_data(as_text=True)
        self.assertIn("Départs bloqués", html)
        self.assertIn("Ordinateur portable", html)
        self.assertIn("prêté le 2026-12-01", html)
        self.assertIn("disabled", html)

        response = self._apply(html, [f"choix_off:{personne_id}"])
        self.assertIn("départ(s) bloqué(s)", response.get_data(as_text=True))
        self.assertEqual(self._state(personne_id)["actif"], 1)
        conn = self._conn()
        try:
            log = conn.execute("SELECT * FROM personnes_import_log").fetchone()
        finally:
            conn.close()
        self.assertEqual(log["bloques"], 1)

    def test_classe_historique_du_pret_est_conservee(self):
        personne_id = self._personne(classe="3A")
        conn = self._conn()
        try:
            conn.execute(
                """INSERT INTO prets
                   (personne_id, descriptif_objets, date_emprunt,
                    classe_snapshot, annee_scolaire, retour_confirme)
                   VALUES (?, 'Tablette', '2026-12-01 09:00:00',
                           '3A', '2026-2027', 0)""",
                (personne_id,),
            )
            conn.commit()
        finally:
            conn.close()

        html = self._post_csv(
            HEADER + "DUPONT;Marie;eleve;4B;marie.dupont@ecole.fr\n"
        ).get_data(as_text=True)
        self._apply(html, [f"choix_{personne_id}:classe"])
        self.assertEqual(self._state(personne_id)["classe"], "4B")
        conn = self._conn()
        try:
            pret = conn.execute(
                "SELECT classe_snapshot, annee_scolaire FROM prets WHERE personne_id = ?",
                (personne_id,),
            ).fetchone()
        finally:
            conn.close()
        self.assertEqual(pret["classe_snapshot"], "3A")
        self.assertEqual(pret["annee_scolaire"], "2026-2027")

    # ── cas normal et erreurs ───────────────────────────────────

    def test_aucune_difference_est_annoncee_sans_formulaire(self):
        self._personne(classe="3A", email="marie@ecole.fr")
        html = self._post_csv(
            HEADER + "DUPONT;Marie;eleve;3A;marie@ecole.fr\n"
        ).get_data(as_text=True)
        self.assertIn("Aucune différence", html)
        self.assertIn("Rien à appliquer", html)
        self.assertNotIn('id="formImport"', html)
        self.assertNotIn('name="token"', html)

    def test_pronote_en_erreur_n_applique_rien_et_dit_pourquoi(self):
        personne_id = self._personne(classe="3A")
        with mock.patch(
            "routes.personnes.fetch_students",
            side_effect=AnnuaireUnavailable(
                "Connexion Pronote impossible : identifiants refusés.",
                code="identifiants",
            ),
        ):
            response = self.client.post(
                "/personnes/importer/pronote", follow_redirects=True
            )
        page = response.get_data(as_text=True)
        self.assertIn("Connexion Pronote impossible", page)
        self.assertIn("identifiants refusés", page)
        self.assertNotIn('id="formImport"', page)
        self.assertEqual(self._state(personne_id)["classe"], "3A")

    def test_pronote_partiel_refuse_tout_l_import(self):
        personne_id = self._personne(classe="3A")
        eleves = SimpleNamespace(
            echecs=[SimpleNamespace(classe="6A", erreur="droit refusé")],
            __iter__=lambda self: iter([]),
        )
        # Un objet itérable simple suffit pour la route : les échecs sont
        # vérifiés avant la conversion des élèves.
        with mock.patch("routes.personnes.fetch_students", return_value=eleves):
            response = self.client.post(
                "/personnes/importer/pronote", follow_redirects=True
            )
        page = response.get_data(as_text=True)
        self.assertIn("lecture Pronote est incomplète", page)
        self.assertIn("6A", page)
        self.assertNotIn('id="formImport"', page)
        self.assertEqual(self._state(personne_id)["classe"], "3A")

    def test_fichier_vide_n_applique_rien(self):
        personne_id = self._personne(classe="3A")
        response = self._post_csv("nom;prenom;categorie;classe;email\n")
        page = response.get_data(as_text=True)
        self.assertIn("Aucune personne n&#39;a été lue", page)
        self.assertEqual(self._state(personne_id)["classe"], "3A")


if __name__ == "__main__":
    unittest.main()
