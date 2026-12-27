"""Tests FabTrack : utilisateur actif issu de la personne connectée.

Un compte Keycloak relié à une fiche de l'Annuaire impose le préparateur
FabTrack relié à cette fiche (même lien que les pastilles). Le compte admin
local partagé ou un compte sans fiche ne bloquent rien : bandeau + choix
manuel provisoire. Un visiteur non connecté garde l'ancien comportement.
"""

import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
for _chemin in (_APP_DIR, _TESTS_DIR):
    if _chemin not in sys.path:
        sys.path.insert(0, _chemin)

import app as app_module  # noqa: E402
import correspondance_annuaire as corr  # noqa: E402
import models  # noqa: E402
import utilisateur_actif  # noqa: E402
from auth_support import droits_sso_test, login_admin  # noqa: E402

ENV_OIDC = {
    "FABSUITE_OIDC_ENABLED": "1",
    "FABSUITE_OIDC_ISSUER": "https://authdesk.example/realms/fabdesk",
    "FABSUITE_OIDC_CLIENT_ID": "fabtrack",
    "FABSUITE_OIDC_CLIENT_SECRET": "secret-de-test",
    "FABSUITE_OIDC_REDIRECT_URL": "https://fabtrack.example/oidc/callback",
}

HUMAINS = [
    {
        "id": "h-0100", "nom": "Dupont", "prenom": "Alice",
        "type_code": "personnel", "type_libelle": "Personnel",
        "statut": "actif", "keycloak_sub": "sub-alice",
    },
    {
        "id": "h-0200", "nom": "Martin", "prenom": "Bob",
        "type_code": "preparateur", "type_libelle": "Préparateur",
        "statut": "actif", "keycloak_sub": "sub-bob",
    },
    {
        "id": "h-0300", "nom": "Zorro", "prenom": "Diego",
        "type_code": "preparateur", "type_libelle": "Préparateur",
        "statut": "actif", "keycloak_sub": "sub-sans-preparateur",
    },
]


class UtilisateurActifTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._orig_data_dir = models.DATA_DIR
        cls._orig_db_path = models.DB_PATH
        cls._tmpdir = tempfile.mkdtemp(prefix="fabtrack-actif-")
        models.DATA_DIR = cls._tmpdir
        models.DB_PATH = os.path.join(cls._tmpdir, "fabtrack_test.db")
        models.init_db()
        app_module.app.config.update(TESTING=True)
        cls._orig_db_flag = app_module._db_initialized
        app_module._db_initialized = True
        cls.app = app_module.app

        store = cls.app.extensions["fabsuite_auth"]
        cls._orig_auth = (store.data_dir, store.path)
        store.data_dir = cls._tmpdir
        store.path = os.path.join(cls._tmpdir, "admin_auth.json")
        store.ensure_account()

    @classmethod
    def tearDownClass(cls):
        store = cls.app.extensions["fabsuite_auth"]
        store.data_dir, store.path = cls._orig_auth
        app_module._db_initialized = cls._orig_db_flag
        models.DATA_DIR = cls._orig_data_dir
        models.DB_PATH = cls._orig_db_path
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        self.addCleanup(droits_sso_test(self.app))
        utilisateur_actif.reinitialiser_cache()
        lecture = mock.patch.object(
            utilisateur_actif, "lire_humains_fabhome", return_value=HUMAINS
        )
        self.addCleanup(lecture.stop)
        lecture.start()
        for cle in tuple(ENV_OIDC) + ("PRETGO_API_TOKEN", "FABHOME_URL"):
            os.environ.pop(cle, None)
        for nom in (
            corr.chemin_table(self._tmpdir),
            corr.chemin_snapshot(self._tmpdir),
        ):
            try:
                os.remove(nom)
            except FileNotFoundError:
                pass
        db = models.get_db()
        try:
            db.execute("DELETE FROM consommation_referents")
            db.execute("DELETE FROM consommations")
            db.execute("DELETE FROM mission_steps")
            db.execute("DELETE FROM missions")
            db.execute("DELETE FROM preparateurs")
            db.execute("DELETE FROM referents")
            db.execute("DELETE FROM types_activite")
            db.execute("INSERT INTO preparateurs (nom, actif) VALUES ('Alice Dupont', 1)")
            db.execute("INSERT INTO preparateurs (nom, actif) VALUES ('Bob Martin', 1)")
            db.execute("INSERT INTO types_activite (nom, actif) VALUES ('Découpe', 1)")
            db.commit()
            self.alice_id = db.execute(
                "SELECT id FROM preparateurs WHERE nom='Alice Dupont'"
            ).fetchone()["id"]
            self.bob_id = db.execute(
                "SELECT id FROM preparateurs WHERE nom='Bob Martin'"
            ).fetchone()["id"]
            self.type_id = db.execute(
                "SELECT id FROM types_activite WHERE nom='Découpe'"
            ).fetchone()["id"]
            referentiels = corr.lire_referentiels_fabtrack(db)
        finally:
            db.close()
        self.table = corr.construire_table(HUMAINS, referentiels)
        corr.ecrire_snapshot(corr.chemin_snapshot(self._tmpdir), HUMAINS)
        corr.ecrire_table(corr.chemin_table(self._tmpdir), self.table)

    # ── Aides ──────────────────────────────────────────────────────────────

    def _client_sso(self, sub="sub-alice", nom="Alice Dupont"):
        client = self.app.test_client()
        with client.session_transaction() as sess:
            sess["admin_logged_in"] = True
            sess["admin_username"] = nom
            sess["oidc_sub"] = sub
            sess["oidc_email"] = "alice@example.org"
            sess.pop("must_change_password", None)
        return client

    def _html(self, client, chemin="/"):
        reponse = client.get(chemin)
        self.assertEqual(reponse.status_code, 200)
        return reponse.get_data(as_text=True)

    def _saisie(self, client, **overrides):
        payload = {
            "date_saisie": "2026-12-23 10:00",
            "preparateur_id": self.bob_id,
            "type_activite_id": self.type_id,
            "quantite": 1,
            "projet_nom": "Projet actif",
        }
        payload.update(overrides)
        return client.post("/api/consommations", json=payload)

    def _mission(self, client):
        db = models.get_db()
        try:
            mission_id = db.execute(
                "INSERT INTO missions (titre, statut) VALUES ('Mission actif', 'en_cours')"
            ).lastrowid
            db.commit()
            return mission_id
        finally:
            db.close()

    # ── Compte relié à une fiche : fiche imposée ───────────────────────────

    def test_compte_sso_relie_impose_le_preparateur_de_sa_fiche(self):
        client = self._client_sso()
        html = self._html(client)
        self.assertIn('id="activeUserFixe"', html)
        self.assertIn('data-preparateur-id="%s"' % self.alice_id, html)
        self.assertIn('data-annuaire-id="h-0100"', html)
        self.assertIn("Alice Dupont", html)
        self.assertIn("fiche h-0100", html)
        self.assertNotIn('id="activeUserBanner"', html)
        self.assertIn('"impose": true', html)

    def test_saisie_force_le_preparateur_du_compte_connecte(self):
        client = self._client_sso()
        reponse = self._saisie(client, preparateur_id=self.bob_id)
        self.assertEqual(reponse.status_code, 201, reponse.data)
        conso_id = reponse.get_json()["id"]
        db = models.get_db()
        try:
            ligne = db.execute(
                "SELECT preparateur_id, nom_preparateur, identite_cle, identite_nom "
                "FROM consommations WHERE id=?",
                (conso_id,),
            ).fetchone()
        finally:
            db.close()
        self.assertEqual(ligne["preparateur_id"], self.alice_id)
        self.assertEqual(ligne["nom_preparateur"], "Alice Dupont")
        # L'identifiant stable du compte connecté reste dans la trace.
        self.assertEqual(ligne["identite_cle"], "sub-alice")
        self.assertEqual(ligne["identite_nom"], "Alice Dupont")

    def test_saisie_batch_force_le_preparateur_du_compte_connecte(self):
        client = self._client_sso()
        reponse = client.post("/api/consommations/batch", json={
            "date_saisie": "2026-12-23 11:00",
            "preparateur_id": self.bob_id,
            "projet_nom": "Projet batch",
            "actions": [{"type_activite_id": self.type_id, "quantite": 1}],
        })
        self.assertEqual(reponse.status_code, 201, reponse.data)
        conso_id = reponse.get_json()["ids"][0]
        db = models.get_db()
        try:
            ligne = db.execute(
                "SELECT preparateur_id, identite_cle FROM consommations WHERE id=?",
                (conso_id,),
            ).fetchone()
        finally:
            db.close()
        self.assertEqual(ligne["preparateur_id"], self.alice_id)
        self.assertEqual(ligne["identite_cle"], "sub-alice")

    def test_etape_mission_attribuee_au_preparateur_impose_et_garde_la_cle_du_compte(self):
        client = self._client_sso()
        mission_id = self._mission(client)
        db = models.get_db()
        try:
            db.execute(
                "INSERT INTO mission_steps (mission_id, texte, auteur_nom, identite_nom) "
                "VALUES (?, 'Ancienne étape', 'Ancien Nom', 'Ancien Nom')",
                (mission_id,),
            )
            db.commit()
        finally:
            db.close()

        with mock.patch.dict(os.environ, ENV_OIDC):
            reponse = client.post(
                f"/missions/api/{mission_id}/steps",
                json={"texte": "Étape du compte relié", "auteur_id": self.bob_id},
            )
        self.assertEqual(reponse.status_code, 201, reponse.get_data(as_text=True))
        db = models.get_db()
        try:
            lignes = db.execute(
                "SELECT texte, auteur_id, auteur_nom, identite_cle, identite_nom "
                "FROM mission_steps WHERE mission_id=? ORDER BY id",
                (mission_id,),
            ).fetchall()
        finally:
            db.close()
        self.assertEqual(lignes[0]["texte"], "Ancienne étape")
        self.assertEqual(lignes[0]["auteur_id"], None)
        self.assertEqual(lignes[0]["auteur_nom"], "Ancien Nom")
        self.assertEqual(lignes[0]["identite_nom"], "Ancien Nom")
        self.assertEqual(lignes[1]["auteur_id"], self.alice_id)
        self.assertEqual(lignes[1]["auteur_nom"], "Alice Dupont")
        self.assertEqual(lignes[1]["identite_cle"], "sub-alice")
        self.assertEqual(lignes[1]["identite_nom"], "Alice Dupont")

    def test_les_donnees_deja_enregistrees_ne_sont_pas_modifiees(self):
        db = models.get_db()
        try:
            db.execute(
                "INSERT INTO consommations (date_saisie, preparateur_id, "
                "nom_preparateur, identite_cle, identite_nom) "
                "VALUES ('2026-01-01 09:00', ?, 'Bob Martin', 'ancien-compte', 'Bob Martin')",
                (self.bob_id,),
            )
            db.commit()
            avant = dict(db.execute(
                "SELECT * FROM consommations ORDER BY id DESC LIMIT 1"
            ).fetchone())
        finally:
            db.close()
        client = self._client_sso()
        self.assertEqual(self._saisie(client, date_saisie="2026-12-23 12:00").status_code, 201)
        db = models.get_db()
        try:
            apres = dict(db.execute(
                "SELECT * FROM consommations WHERE id=?", (avant["id"],)
            ).fetchone())
        finally:
            db.close()
        self.assertEqual(apres, avant)

    # ── Compte admin local, compte sans fiche : bandeau + secours ──────────

    def test_admin_local_bandeau_et_choix_manuel_provisoire(self):
        client = self.app.test_client()
        login_admin(client)
        html = self._html(client)
        self.assertIn('id="activeUserBanner"', html)
        self.assertIn("🏷️ compte non rattaché à une fiche", html)
        self.assertIn("Compte administrateur local partagé", html)
        self.assertIn('href="/correspondance-annuaire"', html)
        self.assertIn('id="currentUser"', html)
        self.assertIn("choix provisoire", html)
        self.assertNotIn('id="activeUserFixe"', html)

        # Le choix manuel reste accepté et la trace garde la clé « admin ».
        reponse = self._saisie(client, preparateur_id=self.bob_id)
        self.assertEqual(reponse.status_code, 201, reponse.data)
        db = models.get_db()
        try:
            ligne = db.execute(
                "SELECT preparateur_id, identite_cle FROM consommations WHERE id=?",
                (reponse.get_json()["id"],),
            ).fetchone()
        finally:
            db.close()
        self.assertEqual(ligne["preparateur_id"], self.bob_id)
        self.assertEqual(ligne["identite_cle"], "admin")

    def test_sso_sans_fiche_bandeau_et_secours_manuel(self):
        client = self._client_sso(sub="sub-inconnu", nom="Bob Inconnu")
        html = self._html(client)
        self.assertIn("🏷️ compte non rattaché à une fiche", html)
        self.assertIn("Aucune fiche active de l&#39;Annuaire", html)
        self.assertIn('href="/correspondance-annuaire"', html)
        self.assertIn("choix provisoire", html)
        self.assertNotIn('id="activeUserFixe"', html)

        # Étape de mission : le choix manuel provisoire est accepté.
        mission_id = self._mission(client)
        with mock.patch.dict(os.environ, ENV_OIDC):
            reponse = client.post(
                f"/missions/api/{mission_id}/steps",
                json={"texte": "Étape provisoire", "auteur_id": self.bob_id},
            )
        self.assertEqual(reponse.status_code, 201, reponse.get_data(as_text=True))
        db = models.get_db()
        try:
            ligne = db.execute(
                "SELECT auteur_id, auteur_nom, identite_cle, identite_nom "
                "FROM mission_steps WHERE mission_id=?",
                (mission_id,),
            ).fetchone()
        finally:
            db.close()
        self.assertEqual(ligne["auteur_id"], self.bob_id)
        self.assertEqual(ligne["auteur_nom"], "Bob Martin")
        self.assertEqual(ligne["identite_cle"], "sub-inconnu")
        self.assertEqual(ligne["identite_nom"], "Bob Inconnu")

    def test_sso_fiche_sans_preparateur_fabtrack_garde_le_secours(self):
        client = self._client_sso(sub="sub-sans-preparateur", nom="Diego Zorro")
        html = self._html(client)
        self.assertIn("🏷️ compte non rattaché à une fiche", html)
        self.assertIn("aucun préparateur FabTrack ne correspond", html)
        self.assertIn('id="currentUser"', html)
        self.assertNotIn('id="activeUserFixe"', html)

    def test_sso_annuaire_injoignable_ne_bloque_pas_et_ne_devine_pas(self):
        client = self._client_sso()
        with mock.patch.object(
            utilisateur_actif, "lire_humains_fabhome", return_value=None
        ):
            html = self._html(client)
        self.assertIn("🏷️ compte non rattaché à une fiche", html)
        self.assertIn("n&#39;a pas pu être cherchée dans l&#39;Annuaire", html)
        self.assertIn('id="currentUser"', html)
        self.assertNotIn('id="activeUserFixe"', html)

    def test_utilisateur_actif_sans_fichier_de_correspondance_utilise_l_annuaire(self):
        from fabsuite_core.identity import Identity, SOURCE_SSO

        os.remove(corr.chemin_table(self._tmpdir))
        os.remove(corr.chemin_snapshot(self._tmpdir))
        identite = Identity(
            nom="Alice Dupont", initiales="AD", avatar=None, source=SOURCE_SSO,
            email="alice@example.org", identifiant="sub-alice",
        )
        contexte = utilisateur_actif.contexte_utilisateur_actif(identite)
        self.assertEqual(contexte["etat"], "relie")
        self.assertEqual(contexte["preparateur"]["id"], self.alice_id)
        self.assertEqual(contexte["fiche"]["id"], "h-0100")

    # ── Visiteur non connecté : ancien comportement ────────────────────────

    def test_visiteur_non_connecte_garde_l_ancien_selecteur(self):
        client = self.app.test_client()
        html = self._html(client)
        self.assertNotIn('id="activeUserFixe"', html)
        self.assertNotIn('id="activeUserBanner"', html)
        self.assertIn('id="currentUser"', html)
        self.assertIn("Choisir utilisateur...", html)
        self.assertIn('"etat": "anonyme"', html)
        self.assertNotIn("choix provisoire", html)


if __name__ == "__main__":
    unittest.main()
