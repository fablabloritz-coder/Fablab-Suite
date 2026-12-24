"""Synchro de l'annuaire : diff proposé, garde-fous et réversibilité.

Aucun réseau : la source Pronote est remplacée par des ``SourcePerson`` ou par
un patch de ``fetch_students``. Les neuf cas demandés sont couverts :
identique, ajout, classe, prêt en cours, réservation à venir, départ libre,
réapparition, Pronote en erreur, homonymes.
"""

from __future__ import annotations

import datetime as dt
import io
import os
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

import annuaire_sync  # noqa: E402
import database  # noqa: E402
import pronote_annuaire  # noqa: E402
from annuaire_sync import SourcePerson, apply_selected, build_diff  # noqa: E402
from pronote_annuaire import AnnuaireUnavailable  # noqa: E402
from pronote_config import PronoteConfigError  # noqa: E402

FUTUR = "2099-06-01 10:00:00"


class AnnuaireSyncTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="pretgo-annuaire-")
        cls._orig_db = database.DATABASE_PATH
        cls._orig_data = database.DATA_DIR
        database.DATA_DIR = cls._tmpdir
        database.DATABASE_PATH = os.path.join(cls._tmpdir, "test.db")
        database.init_db()

        import app as app_module
        from access_support import enable_auto_access
        enable_auto_access(app_module.app)

        app_module.app.config.update(
            TESTING=True, SECRET_KEY="test-annuaire-sync", WTF_CSRF_ENABLED=False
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
            conn.execute("DELETE FROM annuaire_sync_log")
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

    # ── helpers ────────────────────────────────────────────────

    def _conn(self):
        return database.get_db()

    def _personne(self, nom="Dupont", prenom="Marie", classe="3A", actif=1,
                  pronote_id="", date_naissance=""):
        conn = self._conn()
        try:
            cursor = conn.execute(
                """INSERT INTO personnes
                   (nom, prenom, categorie, classe, actif, pronote_id, date_naissance)
                   VALUES (?, ?, 'eleve', ?, ?, ?, ?)""",
                (nom, prenom, classe, actif, pronote_id, date_naissance),
            )
            conn.commit()
            return cursor.lastrowid
        finally:
            conn.close()

    def _conn_total(self, table):
        conn = self._conn()
        try:
            return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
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

    def _diff(self, source, now=None):
        conn = self._conn()
        try:
            return build_diff(conn, source, now=now or dt.datetime(2026, 12, 7, 9, 0))
        finally:
            conn.close()

    # ── diff ───────────────────────────────────────────────────

    def test_identique_aucun_changement(self):
        self._personne(pronote_id="P1", classe="3A")
        diff = self._diff([SourcePerson("P1", "Dupont", "Marie", "3A")])
        self.assertEqual(diff.rows, [])
        self.assertEqual(sum(diff.counts.values()), 0)

    def test_nouveau_ajout_seul(self):
        diff = self._diff([SourcePerson("P7", "Martin", "Lucas", "4B")])
        self.assertEqual([row.kind for row in diff.rows], ["ajout"])
        self.assertEqual(diff.rows[0].classe, "4B")

        conn = self._conn()
        try:
            result = apply_selected(conn, diff, [diff.rows[0].key])
            conn.commit()
            rows = conn.execute("SELECT * FROM personnes").fetchall()
        finally:
            conn.close()
        self.assertEqual(result.counts["ajouts"], 1)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["pronote_id"], "P7")
        self.assertEqual(rows[0]["classe"], "4B")
        self.assertEqual(rows[0]["categorie"], "eleve")

    def test_classe_changee_mise_a_jour_seule(self):
        personne_id = self._personne(pronote_id="P2", classe="3A", actif=1)
        diff = self._diff([SourcePerson("P2", "Dupont", "Marie", "3B")])
        self.assertEqual([row.kind for row in diff.rows], ["classe"])
        self.assertEqual(diff.rows[0].ancienne_classe, "3A")
        self.assertEqual(diff.rows[0].classe, "3B")

        conn = self._conn()
        try:
            apply_selected(conn, diff, [diff.rows[0].key])
            conn.commit()
        finally:
            conn.close()
        personne = self._state(personne_id)
        self.assertEqual(personne["classe"], "3B")
        self.assertEqual(personne["nom"], "Dupont")
        self.assertEqual(personne["prenom"], "Marie")
        self.assertEqual(personne["pronote_id"], "P2")

    def test_depart_bloque_par_pret_en_cours(self):
        personne_id = self._personne(pronote_id="P3", classe="3A")
        conn = self._conn()
        try:
            conn.execute(
                "INSERT INTO prets (personne_id, descriptif_objets, date_emprunt, retour_confirme) "
                "VALUES (?, 'Ordinateur portable', '2026-12-01 09:00:00', 0)",
                (personne_id,),
            )
            conn.commit()
            diff = build_diff(conn, [], now=dt.datetime(2026, 12, 7, 9, 0))
            self.assertEqual([row.kind for row in diff.rows], ["bloquee"])
            self.assertIn("prêt", diff.rows[0].raison.lower())
            self.assertIn("Ordinateur portable", diff.rows[0].raison)
            apply_selected(conn, diff, [diff.rows[0].key])
            conn.commit()
        finally:
            conn.close()
        self.assertEqual(self._state(personne_id)["actif"], 1)

    def test_depart_bloque_par_reservation_a_venir(self):
        personne_id = self._personne(pronote_id="P4", classe="3A")
        conn = self._conn()
        try:
            conn.execute(
                "INSERT INTO reservations (personne_id, date_reservation, date_fin_reservation, statut) "
                "VALUES (?, ?, ?, 'confirmee')",
                (personne_id, FUTUR, FUTUR),
            )
            conn.commit()
            diff = build_diff(conn, [], now=dt.datetime(2026, 12, 7, 9, 0))
            self.assertEqual([row.kind for row in diff.rows], ["bloquee"])
            self.assertIn("réservation", diff.rows[0].raison.lower())
        finally:
            conn.close()

    def test_blocage_liste_les_deux_motifs(self):
        personne_id = self._personne(pronote_id="P4B", classe="3A")
        conn = self._conn()
        try:
            conn.execute(
                "INSERT INTO prets (personne_id, descriptif_objets, date_emprunt, retour_confirme) "
                "VALUES (?, 'Tablette', '2026-12-01 09:00:00', 0)",
                (personne_id,),
            )
            conn.execute(
                "INSERT INTO reservations (personne_id, date_reservation, date_fin_reservation, statut) "
                "VALUES (?, ?, ?, 'confirmee')",
                (personne_id, FUTUR, FUTUR),
            )
            conn.commit()
            diff = build_diff(conn, [], now=dt.datetime(2026, 12, 7, 9, 0))
        finally:
            conn.close()
        raison = diff.rows[0].raison.lower()
        self.assertIn("prêt", raison)
        self.assertIn("réservation", raison)

    def test_depart_libre_desactive(self):
        personne_id = self._personne(pronote_id="P5", classe="3A")
        diff = self._diff([])
        self.assertEqual([row.kind for row in diff.rows], ["desactivation"])
        conn = self._conn()
        try:
            apply_selected(conn, diff, [diff.rows[0].key])
            conn.commit()
        finally:
            conn.close()
        personne = self._state(personne_id)
        self.assertEqual(personne["actif"], 0)
        self.assertEqual(personne["classe"], "3A")  # historique lisible, rien d'effacé

    def test_personne_reapparue_reactivee_sans_doublon(self):
        personne_id = self._personne(pronote_id="P6", classe="3A", actif=0)
        diff = self._diff([SourcePerson("P6", "Dupont", "Marie", "4B")])
        self.assertEqual([row.kind for row in diff.rows], ["reactivation"])

        conn = self._conn()
        try:
            apply_selected(conn, diff, [diff.rows[0].key])
            conn.commit()
            total = conn.execute("SELECT COUNT(*) FROM personnes").fetchone()[0]
        finally:
            conn.close()
        self.assertEqual(total, 1)
        personne = self._state(personne_id)
        self.assertEqual(personne["actif"], 1)
        self.assertEqual(personne["classe"], "4B")

    def test_personne_absente_sans_identifiant_jamais_desactivee(self):
        personne_id = self._personne(pronote_id="", classe="", actif=1)
        diff = self._diff([])
        self.assertEqual(diff.rows, [])
        self.assertEqual(self._state(personne_id)["actif"], 1)

    def test_homonymes_jamais_fusionnes(self):
        self._personne(nom="Martin", prenom="Lucas", pronote_id="", classe="3A")
        self._personne(nom="Martin", prenom="Lucas", pronote_id="", classe="3B")
        diff = self._diff([SourcePerson("P9", "Martin", "Lucas", "4A")])
        self.assertEqual([row.kind for row in diff.rows], ["conflit"])
        self.assertIn("2 personnes", diff.rows[0].raison)
        self.assertEqual(diff.counts["ajouts"], 0)

    def test_homonymes_dates_de_naissance_departagent(self):
        premier = self._personne(nom="Martin", prenom="Lucas", pronote_id="",
                                 classe="3A", date_naissance="2010-01-01")
        second = self._personne(nom="Martin", prenom="Lucas", pronote_id="",
                                classe="3B", date_naissance="2011-02-02")
        # Deux candidats locaux : même avec une date, on ne fusionne pas.
        diff = self._diff([
            SourcePerson("P10", "Martin", "Lucas", "4A", "2010-01-01"),
        ])
        self.assertEqual([row.kind for row in diff.rows], ["conflit"])
        self.assertEqual(self._state(premier)["classe"], "3A")
        self.assertEqual(self._state(second)["classe"], "3B")

    def test_identifiant_different_ne_reecrit_pas_l_identite(self):
        personne_id = self._personne(pronote_id="ANCIEN_ID", classe="3A")
        diff = self._diff([SourcePerson("NOUVEL_ID", "Dupont", "Marie", "3B")])
        self.assertEqual([row.kind for row in diff.rows], ["conflit"])
        self.assertIn("Identifiant Pronote différent", diff.rows[0].raison)
        self.assertEqual(diff.desactivations, [])

        conn = self._conn()
        try:
            apply_selected(conn, diff, [row.key for row in diff.rows])
            conn.commit()
        finally:
            conn.close()
        personne = self._state(personne_id)
        self.assertEqual(personne["pronote_id"], "ANCIEN_ID")
        self.assertEqual(personne["classe"], "3A")
        self.assertEqual(personne["actif"], 1)

    def test_volume_inhabituel_exige_confirmation(self):
        from routes import annuaire as annuaire_routes

        conn = self._conn()
        try:
            for index in range(20):
                conn.execute(
                    "INSERT INTO personnes (nom, prenom, categorie, classe, actif, pronote_id) "
                    "VALUES (?, 'Eleve', 'eleve', '6A', 1, ?)",
                    (f"ELEVE{index}", f"P{index}"),
                )
            conn.commit()
            diff = build_diff(conn, [])
            self.assertTrue(diff.volume_alerte)
            selection = [row.key for row in diff.desactivations]
        finally:
            conn.close()

        with mock.patch.object(annuaire_routes, "fetch_students", return_value=[]):
            self.client.post(
                "/annuaire/synchronisation/appliquer",
                data={"lignes": selection},
                follow_redirects=True,
            )
        conn = self._conn()
        try:
            restants = conn.execute(
                "SELECT COUNT(*) FROM personnes WHERE actif = 1"
            ).fetchone()[0]
        finally:
            conn.close()
        self.assertEqual(restants, 20)

        with mock.patch.object(annuaire_routes, "fetch_students", return_value=[]):
            self.client.post(
                "/annuaire/synchronisation/appliquer",
                data={"lignes": selection, "confirmer_volume": "1"},
                follow_redirects=True,
            )
        conn = self._conn()
        try:
            restants = conn.execute(
                "SELECT COUNT(*) FROM personnes WHERE actif = 1"
            ).fetchone()[0]
        finally:
            conn.close()
        self.assertEqual(restants, 0)

    def test_rattachement_legacy_puis_depart(self):
        personne_id = self._personne(pronote_id="", classe="3A")
        diff = self._diff([SourcePerson("P11", "Dupont", "Marie", "3A")])
        self.assertEqual([row.kind for row in diff.rows], ["lien"])
        conn = self._conn()
        try:
            apply_selected(conn, diff, [diff.rows[0].key])
            conn.commit()
        finally:
            conn.close()
        self.assertEqual(self._state(personne_id)["pronote_id"], "P11")

        # À la synchro suivante, l'absence est bien détectée.
        diff2 = self._diff([])
        self.assertEqual([row.kind for row in diff2.rows], ["desactivation"])

    def test_seule_la_selection_est_appliquee(self):
        personne_id = self._personne(pronote_id="P12", classe="3A")
        diff = self._diff([
            SourcePerson("P12", "Dupont", "Marie", "3B"),
            SourcePerson("P13", "Durand", "Alice", "4A"),
        ])
        ajout = next(row for row in diff.rows if row.kind == "ajout")
        conn = self._conn()
        try:
            result = apply_selected(conn, diff, [ajout.key])
            conn.commit()
            total = conn.execute("SELECT COUNT(*) FROM personnes").fetchone()[0]
        finally:
            conn.close()
        self.assertEqual(result.counts["ajouts"], 1)
        self.assertEqual(result.counts["classes"], 0)
        self.assertEqual(total, 2)
        self.assertEqual(self._state(personne_id)["classe"], "3A")

    def test_journal_ecrit_et_lisible(self):
        diff = self._diff([SourcePerson("P14", "Petit", "Zoé", "5C")])
        conn = self._conn()
        try:
            apply_selected(conn, diff, [diff.rows[0].key])
            conn.commit()
            journal = conn.execute("SELECT * FROM annuaire_sync_log").fetchall()
        finally:
            conn.close()
        self.assertEqual(len(journal), 1)
        self.assertEqual(journal[0]["ajouts"], 1)
        import json

        detail = json.loads(journal[0]["detail_json"])
        self.assertEqual(detail[0]["nom"], "PETIT")
        self.assertEqual(detail[0]["prenom"], "Zoé")

    # ── route / Pronote absent ────────────────────────────────

    def test_page_sans_preparation_ne_lit_pas_pronote(self):
        from routes import annuaire as annuaire_routes

        with mock.patch.object(
            annuaire_routes, "fetch_students", side_effect=AssertionError("appel inattendu")
        ):
            reponse = self.client.get("/annuaire/synchronisation")
        self.assertEqual(reponse.status_code, 200)
        self.assertIn("Préparer l’aperçu", reponse.get_data(as_text=True))

    def test_pronote_refuse_message_actionnable_sans_trace(self):
        from routes import annuaire as annuaire_routes

        message = (
            "Pronote n'a pas autorisé la lecture de la liste des élèves. Le compte "
            "doit pouvoir consulter les élèves et leurs classes."
        )
        with mock.patch.object(
            annuaire_routes,
            "fetch_students",
            side_effect=AnnuaireUnavailable(message, code="annuaire_refuse"),
        ):
            reponse = self.client.get("/annuaire/synchronisation?preparer=1")
        texte = reponse.get_data(as_text=True)
        self.assertEqual(reponse.status_code, 200)
        self.assertIn("Synchro impossible", texte)
        self.assertIn("/admin/reglages#section-pronote", texte)
        self.assertNotIn("Traceback", texte)
        self.assertNotIn("pronotepy", texte)

    def test_pronote_en_erreur_import_csv_ne_cree_plus_personne(self):
        from routes import annuaire as annuaire_routes

        with mock.patch.object(
            annuaire_routes,
            "fetch_students",
            side_effect=AnnuaireUnavailable("Pronote injoignable."),
        ):
            page = self.client.get("/annuaire/synchronisation?preparer=1")
            self.assertEqual(page.status_code, 200)

        self.assertEqual(self.client.get("/personnes/importer").status_code, 200)
        contenu = "nom;prenom;categorie;classe;email\nDurand;Alice;eleve;2B;a@example.fr\n"
        reponse = self.client.post(
            "/personnes/importer",
            data={
                "fichier_csv": (io.BytesIO(contenu.encode("utf-8")), "liste.csv"),
                "mode": "ajouter",
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertEqual(reponse.status_code, 200)
        self.assertIn("Rapprochement", reponse.get_data(as_text=True))
        conn = self._conn()
        try:
            rows = conn.execute("SELECT * FROM personnes").fetchall()
        finally:
            conn.close()
        self.assertEqual(rows, [])
        self.assertEqual(self._conn_total("personnes_import_drafts"), 0)
        self.assertEqual(self._conn_total("personnes_import_log"), 0)

    def test_application_route_selectionnee(self):
        from routes import annuaire as annuaire_routes

        personne_id = self._personne(pronote_id="P15", classe="3A")
        source = [
            SourcePerson("P15", "Dupont", "Marie", "3C"),
            SourcePerson("P16", "Roux", "Noah", "4D"),
        ]
        with mock.patch.object(annuaire_routes, "fetch_students", return_value=source):
            apercu = self.client.get("/annuaire/synchronisation?preparer=1")
            self.assertIn("4D", apercu.get_data(as_text=True))
            reponse = self.client.post(
                "/annuaire/synchronisation/appliquer",
                data={"lignes": ["class:%s" % personne_id, "add:P16"]},
                follow_redirects=True,
            )
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(self._state(personne_id)["classe"], "3C")
        conn = self._conn()
        try:
            total = conn.execute("SELECT COUNT(*) FROM personnes").fetchone()[0]
            journal = conn.execute("SELECT * FROM annuaire_sync_log").fetchall()
        finally:
            conn.close()
        self.assertEqual(total, 2)
        self.assertEqual(len(journal), 1)
        self.assertEqual(journal[0]["classes"], 1)
        self.assertEqual(journal[0]["ajouts"], 1)

    def test_build_diff_refuse_une_lecture_partielle(self):
        conn = self._conn()
        try:
            source = pronote_annuaire.AnnuaireEleves(
                [],
                echecs=[pronote_annuaire.ClassFailure("507", "Could not follow path")],
                classes_lues=3,
                classes_total=4,
            )
            with self.assertRaises(annuaire_sync.DiffIncompleteError) as ctx:
                build_diff(conn, source)
        finally:
            conn.close()
        self.assertIn("507", str(ctx.exception))

    def test_une_classe_en_echec_bloque_le_diff_et_les_desactivations(self):
        from routes import annuaire as annuaire_routes

        personne_id = self._personne(pronote_id="P15", classe="3A")
        source = pronote_annuaire.AnnuaireEleves(
            [],
            echecs=[
                pronote_annuaire.ClassFailure(
                    "507", "ParsingError: Could not follow path", "sexe"
                )
            ],
            classes_lues=3,
            classes_total=4,
        )
        with mock.patch.object(
            annuaire_routes, "fetch_students", return_value=source
        ):
            apercu = self.client.get("/annuaire/synchronisation?preparer=1")
            texte = apercu.get_data(as_text=True)
            self.assertEqual(apercu.status_code, 200)
            self.assertIn("Diff non calculé", texte)
            self.assertIn("507", texte)
            self.assertIn("Could not follow path", texte)
            self.assertNotIn("Appliquer la sélection", texte)
            self.assertNotIn("Désactivation", texte)

            reponse = self.client.post(
                "/annuaire/synchronisation/appliquer",
                data={"lignes": ["off:%s" % personne_id]},
                follow_redirects=True,
            )
        texte = reponse.get_data(as_text=True)
        self.assertEqual(reponse.status_code, 200)
        self.assertIn("Lecture Pronote incomplète", texte)
        self.assertIn("507", texte)
        self.assertEqual(self._state(personne_id)["actif"], 1)

    def test_import_csv_ne_touche_pas_une_reservation_a_venir(self):
        personne_id = self._personne(nom="ABSENT", prenom="Test", pronote_id="", classe="1A")
        conn = self._conn()
        try:
            conn.execute(
                "INSERT INTO reservations (personne_id, date_reservation, date_fin_reservation, statut) "
                "VALUES (?, ?, ?, 'confirmee')",
                (personne_id, FUTUR, FUTUR),
            )
            conn.commit()
        finally:
            conn.close()

        contenu = "nom;prenom;categorie;classe\nNOUVEAU;Alice;eleve;2B\n"
        reponse = self.client.post(
            "/personnes/importer",
            data={
                "fichier_csv": (io.BytesIO(contenu.encode("utf-8")), "liste.csv"),
                "mode": "synchroniser",
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertEqual(reponse.status_code, 200)
        self.assertIn("réservation", reponse.get_data(as_text=True))
        self.assertEqual(self._state(personne_id)["actif"], 1)
        self.assertEqual(self._conn_total("personnes"), 1)

    def test_page_import_csv_affiche_apercu(self):
        reponse = self.client.get("/personnes/importer")
        texte = reponse.get_data(as_text=True)
        self.assertEqual(reponse.status_code, 200)
        self.assertIn("csvPreview", texte)
        self.assertIn("Aperçu avant import", texte)
        self.assertIn("previewCsv", texte)

    def _fake_client(self, classes):
        """Client Pronote minimal qui répond à ListeRessources (onglet 105)."""

        class FakeClient:
            def __init__(self, entries):
                self.classes = [entry[0] for entry in entries]
                self._entries = {entry[0].id: entry for entry in entries}

            def post(self, function, tab, payload):
                assert function == "ListeRessources"
                assert tab == 105
                entry = self._entries[payload["classe"]["N"]]
                if entry[2] is not None:
                    raise entry[2]
                if len(entry) > 3:
                    return entry[3]
                items = entry[1]
                return {"dataSec": {"data": {"listeRessources": {"V": items}}}}

        return FakeClient(classes)

    @staticmethod
    def _fake_class(class_id, name):
        return SimpleNamespace(id=class_id, name=name)

    def test_fetch_students_normalise_et_deduplique(self):
        eleve = {
            "G": 4,
            "N": "S1",
            "L": "DUPONT Marie",
            "neLe": {"V": "04/05/2010"},
        }
        classes = [
            (self._fake_class("C1", "3A"), [eleve], None),
            (self._fake_class("C2", "3A"), [eleve], None),
            (self._fake_class("C3", "4B"), [], None),
        ]
        client = self._fake_client(classes)
        with mock.patch.object(pronote_annuaire, "build_client", return_value=client), \
                mock.patch.object(pronote_annuaire, "_pick_period", return_value=None):
            eleves = pronote_annuaire.fetch_students(dt.date(2026, 12, 7))
        self.assertEqual(len(eleves), 1)
        self.assertTrue(eleves.complet)
        self.assertEqual(eleves.classes_lues, 3)
        self.assertEqual(eleves.classes_total, 3)
        self.assertEqual(eleves[0].source_id, "S1")
        self.assertEqual(eleves[0].nom, "DUPONT")
        self.assertEqual(eleves[0].prenom, "Marie")
        self.assertEqual(eleves[0].classe, "3A")
        self.assertEqual(eleves[0].date_naissance, "2010-05-04")

    def test_une_classe_en_echec_est_ignoree_et_signalee(self):
        try:
            from pronotepy.exceptions import ParsingError
        except ImportError as exc:
            self.skipTest(f"pronotepy indisponible : {exc}")
        eleve = {"G": 4, "N": "S1", "L": "DUPONT Marie"}
        classes = [
            (self._fake_class("C1", "3A"), [eleve], None),
            (
                self._fake_class("C507", "507"),
                [],
                ParsingError("Could not follow path", {}, ("sexe",)),
            ),
        ]
        client = self._fake_client(classes)
        with mock.patch.object(pronote_annuaire, "build_client", return_value=client), \
                mock.patch.object(pronote_annuaire, "_pick_period", return_value=None):
            eleves = pronote_annuaire.fetch_students()
        self.assertEqual(len(eleves), 1)
        self.assertFalse(eleves.complet)
        self.assertEqual(eleves.classes_lues, 1)
        self.assertEqual(eleves.classes_total, 2)
        self.assertEqual(eleves.echecs[0].classe, "507")
        self.assertEqual(eleves.echecs[0].champ, "sexe")
        self.assertIn("ParsingError", eleves.echecs[0].erreur)
        self.assertIn("Could not follow path", eleves.echecs[0].erreur)
        self.assertIn("507", eleves.details_echecs)

    def test_reponse_sans_liste_ressources_est_classee_en_echec(self):
        eleve = {"G": 4, "N": "S1", "L": "DUPONT Marie"}
        classes = [
            (self._fake_class("C1", "506"), [eleve], None),
            (
                self._fake_class("C507", "507"),
                [],
                None,
                {"dataSec": {"data": {}}},
            ),
        ]
        client = self._fake_client(classes)
        with mock.patch.object(pronote_annuaire, "build_client", return_value=client), \
                mock.patch.object(pronote_annuaire, "_pick_period", return_value=None):
            eleves = pronote_annuaire.fetch_students()
        self.assertEqual(len(eleves), 1)
        self.assertFalse(eleves.complet)
        self.assertEqual(eleves.classes_lues, 1)
        self.assertEqual(eleves.echecs[0].classe, "507")
        self.assertEqual(eleves.echecs[0].champ, "listeRessources")
        self.assertIn("sans listeRessources", eleves.echecs[0].erreur)

    def test_element_non_eleve_est_classee_en_echec(self):
        eleve = {"G": 4, "N": "S1", "L": "DUPONT Marie"}
        classes = [
            (self._fake_class("C1", "506"), [eleve], None),
            (
                self._fake_class("C507", "507"),
                [{"G": 3, "N": "S2", "L": "MARTIN Luc"}],
                None,
            ),
        ]
        client = self._fake_client(classes)
        with mock.patch.object(pronote_annuaire, "build_client", return_value=client), \
                mock.patch.object(pronote_annuaire, "_pick_period", return_value=None):
            eleves = pronote_annuaire.fetch_students()
        self.assertEqual(len(eleves), 1)
        self.assertFalse(eleves.complet)
        self.assertEqual(eleves.classes_lues, 1)
        self.assertEqual(eleves.echecs[0].classe, "507")
        self.assertEqual(eleves.echecs[0].champ, "G")
        self.assertIn("G=3", eleves.echecs[0].erreur)

    def test_eleve_sans_identifiant_est_classee_en_echec(self):
        eleve = {"G": 4, "N": "S1", "L": "DUPONT Marie"}
        classes = [
            (self._fake_class("C1", "506"), [eleve], None),
            (
                self._fake_class("C507", "507"),
                [{"G": 4, "L": "MARTIN Luc"}],
                None,
            ),
        ]
        client = self._fake_client(classes)
        with mock.patch.object(pronote_annuaire, "build_client", return_value=client), \
                mock.patch.object(pronote_annuaire, "_pick_period", return_value=None):
            eleves = pronote_annuaire.fetch_students()
        self.assertEqual(len(eleves), 1)
        self.assertFalse(eleves.complet)
        self.assertEqual(eleves.echecs[0].classe, "507")
        self.assertEqual(eleves.echecs[0].champ, "N")
        self.assertIn("sans identifiant", eleves.echecs[0].erreur)

    def test_eleve_sans_nom_mais_avec_prenom_est_normalise(self):
        eleve = {
            "G": 4,
            "N": "S1",
            "L": "DUPONT Marie",
            "prenoms": "Marie",
        }
        client = self._fake_client([(self._fake_class("C1", "3A"), [eleve], None)])
        with mock.patch.object(pronote_annuaire, "build_client", return_value=client), \
                mock.patch.object(pronote_annuaire, "_pick_period", return_value=None):
            eleves = pronote_annuaire.fetch_students()
        self.assertTrue(eleves.complet)
        self.assertEqual(len(eleves), 1)
        self.assertEqual(eleves[0].nom, "DUPONT")
        self.assertEqual(eleves[0].prenom, "Marie")

    def test_toutes_classes_en_echec_reponse_inattendue(self):
        client = self._fake_client(
            [
                (
                    self._fake_class("C507", "507"),
                    [],
                    RuntimeError("Could not follow path ('sexe',)"),
                )
            ]
        )
        with mock.patch.object(pronote_annuaire, "build_client", return_value=client), \
                mock.patch.object(pronote_annuaire, "_pick_period", return_value=None):
            with self.assertRaises(AnnuaireUnavailable) as ctx:
                pronote_annuaire.fetch_students()
        self.assertEqual(ctx.exception.code, "annuaire_inattendu")
        self.assertIn("réponse inattendue", str(ctx.exception))
        self.assertIn("507", str(ctx.exception))
        self.assertIn("Could not follow path", str(ctx.exception))
        self.assertNotIn("n'a pas autorisé", str(ctx.exception))

    def test_fetch_students_refus_et_liste_vide(self):
        client = self._fake_client(
            [(self._fake_class("C1", "3A"), [], RuntimeError("droit refusé"))]
        )
        with mock.patch.object(pronote_annuaire, "build_client", return_value=client), \
                mock.patch.object(pronote_annuaire, "_pick_period", return_value=None):
            with self.assertRaises(AnnuaireUnavailable) as ctx:
                pronote_annuaire.fetch_students()
        self.assertEqual(ctx.exception.code, "annuaire_refuse")
        self.assertIn("n'a pas autorisé", str(ctx.exception))
        self.assertNotIn("droit refusé", str(ctx.exception))

        with mock.patch.object(
            pronote_annuaire, "build_client",
            return_value=SimpleNamespace(classes=[]),
        ):
            with self.assertRaises(AnnuaireUnavailable) as ctx:
                pronote_annuaire.fetch_students()
        self.assertEqual(ctx.exception.code, "annuaire_vide")

    def test_compat_pronotepy_champ_student_manquant(self):
        try:
            import pronote_tournee
            from pronotepy.dataClasses import Student
        except ImportError as exc:
            self.skipTest(f"pronotepy indisponible : {exc}")
        pronote_tournee._install_pronotepy_compat()
        payload = {
            "L": "DUPONT Marie",
            "N": "S1",
            "entree": {"V": "01/09/2024"},
            "neLe": {"V": "04/05/2010"},
            "listeProjets": {"V": []},
            "nom": "Dupont",
            "prenoms": "Marie",
        }
        eleve = Student(object(), payload)
        self.assertEqual(eleve.id, "S1")
        self.assertEqual(eleve.full_name, "DUPONT Marie")
        self.assertEqual(eleve.sex, "")

        sans_date = dict(payload)
        sans_date.pop("neLe")
        eleve_sans_date = Student(object(), sans_date)
        self.assertIsNone(eleve_sans_date.date_of_birth)

    def test_erreur_generique_mentionne_aussi_les_droits(self):
        from pronote_tournee import PronoteUnavailable

        with mock.patch.object(
            pronote_annuaire, "build_client",
            side_effect=PronoteUnavailable("Pronote injoignable."),
        ):
            with self.assertRaises(AnnuaireUnavailable) as ctx:
                pronote_annuaire.fetch_students()
        self.assertEqual(ctx.exception.code, "pronote_indisponible")
        self.assertIn("Vérifiez la connexion", str(ctx.exception))
        self.assertIn("refuse explicitement", str(ctx.exception))
        self.assertIn("Réglages", str(ctx.exception))

    def test_configuration_invalide_message_actionnable(self):
        with mock.patch.object(
            pronote_annuaire, "build_client",
            side_effect=PronoteConfigError("URL Pronote invalide."),
        ):
            with self.assertRaises(AnnuaireUnavailable) as ctx:
                pronote_annuaire.fetch_students()
        self.assertEqual(ctx.exception.code, "config_invalide")
        self.assertIn("Configuration Pronote invalide", str(ctx.exception))
        self.assertIn("Réglages", str(ctx.exception))

    def test_migration_additive_idempotente(self):
        personne_id = self._personne(pronote_id="", classe="3A")
        conn = self._conn()
        try:
            conn.execute(
                "UPDATE personnes SET email = 'marie@example.fr', actif = 1 WHERE id = ?",
                (personne_id,),
            )
            conn.commit()
        finally:
            conn.close()

        database.init_db()
        database.init_db()

        personne = self._state(personne_id)
        self.assertEqual(personne["email"], "marie@example.fr")
        self.assertEqual(personne["classe"], "3A")
        self.assertEqual(personne["actif"], 1)
        conn = self._conn()
        try:
            colonnes = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(personnes)").fetchall()
            }
        finally:
            conn.close()
        self.assertTrue(
            {"pronote_id", "nom_normalise", "prenom_normalise", "date_naissance"}
            <= colonnes
        )

    def test_normalisation(self):
        self.assertEqual(annuaire_sync.normalize_identity("Éléonore  D’Angelo"),
                         "eleonore d angelo")
        self.assertEqual(annuaire_sync.normalize_identity("JEAN-PIERRE"),
                         "jean pierre")


if __name__ == "__main__":
    unittest.main()
