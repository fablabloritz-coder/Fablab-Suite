"""Tests FabTrack : préparateurs de l'Annuaire et barre « Je suis… » du comptoir.

Couvre :
- le préparateur principal imposé (compte SSO relié ou personne du poste) ;
- l'ajout facultatif de 0, 1 ou plusieurs préparateurs (fiches Annuaire) ;
- l'absence des comptes génériques dans les listes de choix ;
- la barre « Je suis… » : habitués (5 max), recherche, changement en un clic,
  cookie durable et trace stable poste + fiche Annuaire.
"""

import json
import os
import re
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
import annuaire_personnes  # noqa: E402
import comptoir_admin  # noqa: E402
import correspondance_annuaire as corr  # noqa: E402
import models  # noqa: E402
import utilisateur_actif  # noqa: E402
from auth_support import access_headers, droits_sso_test  # noqa: E402


HUMAINS = [
    {
        "id": "h-3001", "nom": "BRUA", "prenom": "Axel",
        "type_code": "preparateur", "type_libelle": "Préparateur",
        "statut": "actif", "keycloak_sub": "sub-axel",
    },
    {
        "id": "h-3002", "nom": "HIRTZ", "prenom": "Benjamin",
        "type_code": "preparateur", "type_libelle": "Préparateur",
        "statut": "actif", "keycloak_sub": "sub-benjamin",
    },
    {
        "id": "h-3003", "nom": "LE FRANCOIS", "prenom": "Steven",
        "type_code": "preparateur", "type_libelle": "Préparateur",
        "statut": "actif", "keycloak_sub": "sub-steven",
    },
    {
        "id": "h-3004", "nom": "Professeur", "prenom": "",
        "type_code": "preparateur", "type_libelle": "Préparateur",
        "statut": "actif",
    },
    {
        "id": "h-3005", "nom": "Eleve", "prenom": "",
        "type_code": "preparateur", "type_libelle": "Préparateur",
        "statut": "actif",
    },
    {
        "id": "h-3006", "nom": "FABLAB Test", "prenom": "",
        "type_code": "enseignant", "type_libelle": "Enseignant",
        "statut": "actif",
    },
    {
        "id": "h-3007", "nom": "ASSISTANT EDUCATION", "prenom": "",
        "type_code": "personnel", "type_libelle": "Personnel",
        "statut": "actif",
    },
    {
        "id": "h-3008", "nom": "SANSCOMPTE", "prenom": "Camille",
        "type_code": "preparateur", "type_libelle": "Préparateur",
        "statut": "actif",
    },
    {
        "id": "h-3009", "nom": "UN", "prenom": "Zoé",
        "type_code": "preparateur", "type_libelle": "Préparateur",
        "statut": "actif",
    },
    {
        "id": "h-3010", "nom": "DEUX", "prenom": "Yann",
        "type_code": "preparateur", "type_libelle": "Préparateur",
        "statut": "actif",
    },
    {
        "id": "h-3011", "nom": "MARTIN", "prenom": "Léa",
        "type_code": "eleve", "type_libelle": "Élève",
        "statut": "actif", "classe": "1G1",
    },
    {
        "id": "h-3012", "nom": "DURAND", "prenom": "Paul",
        "type_code": "enseignant", "type_libelle": "Enseignant",
        "statut": "actif",
    },
    {
        "id": "h-3013", "nom": "GARCIA", "prenom": "Nadia",
        "type_code": "personnel", "type_libelle": "Personnel",
        "statut": "actif",
    },
    {
        "id": "h-3014", "nom": "INACTIF", "prenom": "Zoé",
        "type_code": "eleve", "type_libelle": "Élève",
        "statut": "inactif",
    },
]

NOMS_GENERIQUES = ("Professeur", "Eleve", "FABLAB Test", "ASSISTANT EDUCATION")


def _contexte_js(html):
    match = re.search(
        r"const ACTIVE_USER_CONTEXT = (\{.*?\});\s*\n", html, re.DOTALL
    )
    if not match:
        raise AssertionError("Contexte utilisateur actif introuvable dans la page")
    return json.loads(match.group(1))


class PreparateursAnnuaireTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._orig_data_dir = models.DATA_DIR
        cls._orig_db_path = models.DB_PATH
        cls._tmpdir = tempfile.mkdtemp(prefix="fabtrack-preps-")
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
        annuaire_personnes.reinitialiser_cache()
        utilisateur_actif.reinitialiser_cache()
        lecture = mock.patch.object(
            utilisateur_actif, "lire_humains_fabhome", return_value=HUMAINS
        )
        self.addCleanup(lecture.stop)
        lecture.start()
        for cle in (
            "FABHOME_URL", "PRETGO_API_TOKEN", "FABSUITE_OIDC_ENABLED",
            "FABSUITE_OIDC_ISSUER", "FABSUITE_OIDC_CLIENT_ID",
            "FABSUITE_OIDC_CLIENT_SECRET", "FABSUITE_OIDC_REDIRECT_URL",
        ):
            self.addCleanup(os.environ.pop, cle, None)
            os.environ.pop(cle, None)
        for nom in (
            corr.chemin_table(self._tmpdir),
            corr.chemin_snapshot(self._tmpdir),
        ):
            try:
                os.remove(nom)
            except FileNotFoundError:
                pass

        self.registre = tempfile.mkdtemp(prefix="comptoir-", dir=self._tmpdir)
        self.app.config["FABSUITE_COMPTOIR_DIR"] = self.registre

        db = models.get_db()
        try:
            for table in (
                "consommation_preparateurs", "consommation_referents",
                "consommations", "mission_preparateurs", "mission_steps",
                "missions", "poste_personnes_recentes", "preparateurs",
                "referents", "types_activite",
            ):
                db.execute(f"DELETE FROM {table}")
            for nom in (
                "Axel BRUA", "Benjamin HIRTZ", "Steven LE FRANCOIS",
                "Professeur", "Eleve",
            ):
                db.execute(
                    "INSERT INTO preparateurs (nom, actif) VALUES (?, 1)", (nom,)
                )
            db.execute(
                "INSERT INTO types_activite (nom, actif) VALUES ('Découpe', 1)"
            )
            db.commit()
            self.preps = {
                ligne["nom"]: ligne["id"]
                for ligne in db.execute("SELECT id, nom FROM preparateurs").fetchall()
            }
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

    def _client_sso(self, sub="sub-steven", nom="Steven LE FRANCOIS"):
        client = self.app.test_client()
        with client.session_transaction() as sess:
            sess["admin_logged_in"] = True
            sess["admin_username"] = nom
            sess["oidc_sub"] = sub
            sess["oidc_email"] = "steven@example.org"
            sess.pop("must_change_password", None)
        return client

    def _client_poste(self, comptoir_dir=None):
        registre = comptoir_dir or self.registre
        poste = comptoir_admin.ajouter(registre, "Comptoir prêts", cree_par="test")
        client = self.app.test_client()
        reponse = client.get(
            "/fabsuite/poste/activer",
            query_string={"poste": poste["id"], "code": poste["secret"]},
        )
        self.assertEqual(reponse.status_code, 302)
        return client, poste

    def _choisir(self, client, fiche_id, next_url="/"):
        return client.post(
            "/comptoir/je-suis",
            data={"fiche_id": fiche_id, "next": next_url},
        )

    def _saisie(self, client, **overrides):
        payload = {
            "date_saisie": "2026-12-23 10:00",
            "type_activite_id": self.type_id,
            "quantite": 1,
            "projet_nom": "Projet Annuaire",
        }
        payload.update(overrides)
        return client.post("/api/consommations", json=payload)

    def _mission(self, client, **overrides):
        payload = {"titre": "Mission Annuaire"}
        payload.update(overrides)
        return client.post("/missions/api/create", json=payload)

    def _extras_conso(self, conso_id):
        db = models.get_db()
        try:
            return [dict(r) for r in db.execute(
                "SELECT ordre, fiche_id, preparateur_id, nom "
                "FROM consommation_preparateurs WHERE consommation_id=? "
                "ORDER BY ordre", (conso_id,)
            ).fetchall()]
        finally:
            db.close()

    def _extras_mission(self, mission_id):
        db = models.get_db()
        try:
            return [dict(r) for r in db.execute(
                "SELECT ordre, fiche_id, preparateur_id, nom "
                "FROM mission_preparateurs WHERE mission_id=? "
                "ORDER BY ordre", (mission_id,)
            ).fetchall()]
        finally:
            db.close()

    # ── Listes de personnes ────────────────────────────────────────────────

    def test_listes_proposees_sans_comptes_generiques(self):
        choix = annuaire_personnes.choix_personnes()
        noms = [p["libelle"] for p in choix]
        self.assertIn("Steven LE FRANCOIS", noms)
        self.assertIn("Axel BRUA", noms)
        self.assertIn("Benjamin HIRTZ", noms)
        self.assertIn("Camille SANSCOMPTE", noms)
        for generique in NOMS_GENERIQUES:
            self.assertNotIn(generique, noms)
        for p in choix:
            self.assertTrue(p["fiche_id"].startswith("h-"))
            self.assertTrue(p["key"].startswith("fiche:"))

        client = self.app.test_client()
        html = client.get("/").get_data(as_text=True)
        self.assertEqual(html.count('id="currentUser"'), 1)
        contexte = _contexte_js(html)
        noms_js = [p["nom"] for p in contexte["personnes"]]
        for attendu in ("Steven LE FRANCOIS", "Axel BRUA", "Benjamin HIRTZ"):
            self.assertIn(attendu, noms_js)
        for generique in NOMS_GENERIQUES:
            self.assertNotIn(generique, noms_js)
        self.assertIn('id="prepExtraSearch"', html)
        self.assertIn("+ ajouter un préparateur", html)
        missions = client.get("/missions/").get_data(as_text=True)
        self.assertIn('id="missionPrepExtraSearch"', missions)
        self.assertIn("+ ajouter un préparateur", missions)

    def test_liste_supplementaire_propose_tout_annuaire_sans_generiques(self):
        choix = annuaire_personnes.choix_personnes_supplementaires()
        noms = [p["libelle"] for p in choix]
        for attendu in (
            "Steven LE FRANCOIS", "Axel BRUA", "Léa MARTIN",
            "Paul DURAND", "Nadia GARCIA",
        ):
            self.assertIn(attendu, noms)
        types = {p["type_code"] for p in choix}
        self.assertTrue(
            {"preparateur", "eleve", "enseignant", "personnel"} <= types
        )
        for generique in NOMS_GENERIQUES:
            self.assertNotIn(generique, noms)
        self.assertNotIn("Zoé INACTIF", noms)
        for p in choix:
            self.assertTrue(p["fiche_id"].startswith("h-"))

        # La barre « Je suis… » et le préparateur principal gardent leur
        # liste de rôle Préparateur : seuls les extras voient tout l'Annuaire.
        choix_principal = annuaire_personnes.choix_personnes()
        noms_principal = [p["libelle"] for p in choix_principal]
        self.assertNotIn("Léa MARTIN", noms_principal)
        self.assertNotIn("Paul DURAND", noms_principal)

        client = self.app.test_client()
        html = client.get("/").get_data(as_text=True)
        contexte = _contexte_js(html)
        noms_supp = [p["nom"] for p in contexte["personnes_supplementaires"]]
        for attendu in ("Léa MARTIN", "Paul DURAND", "Nadia GARCIA"):
            self.assertIn(attendu, noms_supp)
        for generique in NOMS_GENERIQUES:
            self.assertNotIn(generique, noms_supp)
        self.assertNotIn("Zoé INACTIF", noms_supp)
        noms_js = [p["nom"] for p in contexte["personnes"]]
        self.assertNotIn("Léa MARTIN", noms_js)
        self.assertIn("PERSONNES_SUPPLEMENTAIRES", html)
        self.assertIn("ftPlacerSuggestions", html)
        missions = client.get("/missions/").get_data(as_text=True)
        self.assertIn("PERSONNES_SUPPLEMENTAIRES", missions)
        self.assertIn("ftPlacerSuggestions", missions)

        # Empilement : la liste est en fixed hors du cadre, au-dessus des
        # cartes (transform de survol) et de la modal (z-index 1050).
        css_path = os.path.join(_APP_DIR, "static", "css", "style.css")
        with open(css_path, encoding="utf-8") as fichier:
            css = fichier.read()
        bloc = css.split(".ft-prep-extra-suggestions {", 1)[1].split("}", 1)[0]
        self.assertIn("position: fixed", bloc)
        self.assertRegex(bloc, r"z-index:\s*2000")

    def test_liste_annuaire_calcule_la_correspondance_une_seule_fois(self):
        # Toute la liste ne doit pas reconstruire la table de correspondance
        # pour chaque fiche (surcharge sur l'Annuaire réel de ~3000 fiches).
        with mock.patch.object(
            corr, "construire_table", wraps=corr.construire_table
        ) as espion:
            choix = annuaire_personnes.choix_personnes_supplementaires()
        self.assertTrue(choix)
        self.assertLessEqual(espion.call_count, 1)

    def test_liste_supplementaire_suit_la_regle_des_champs_lies(self):
        regle_enseignant = {
            "cle": "fabtrack.preparateur_supplementaire",
            "app": "fabtrack",
            "libelle": "Préparateur supplémentaire",
            "source": {"mode": "types", "valeurs": ["enseignant"]},
            "choix_multiple": True,
            "texte_libre": False,
            "modifiable": True,
        }
        with mock.patch.object(
            annuaire_personnes.champs_lies,
            "regle_champ",
            return_value=regle_enseignant,
        ):
            choix = annuaire_personnes.choix_personnes_supplementaires()
        noms = [p["libelle"] for p in choix]
        self.assertIn("Paul DURAND", noms)
        self.assertNotIn("Léa MARTIN", noms)
        self.assertNotIn("Nadia GARCIA", noms)
        self.assertNotIn("Axel BRUA", noms)
        for generique in NOMS_GENERIQUES:
            self.assertNotIn(generique, noms)
        self.assertNotIn("Zoé INACTIF", noms)

        # Le principal et la barre « Je suis… » ne lisent pas cette règle.
        with mock.patch.object(
            annuaire_personnes.champs_lies,
            "regle_champ",
            return_value=regle_enseignant,
        ) as espion:
            principal = annuaire_personnes.choix_personnes()
        self.assertNotIn("Paul DURAND", [p["libelle"] for p in principal])
        self.assertFalse(espion.called)

    def test_ajout_fiche_non_preparateur_et_selection_multiple(self):
        client = self._client_sso()
        db = models.get_db()
        try:
            nb_preps_avant = db.execute(
                "SELECT COUNT(*) AS n FROM preparateurs"
            ).fetchone()["n"]
        finally:
            db.close()

        # Deux fiches sans préparateur FabTrack : élève et enseignant.
        r = self._saisie(
            client,
            preparateurs_supplementaires=["h-3011", "h-3012"],
        )
        self.assertEqual(r.status_code, 201, r.data)
        conso_id = r.get_json()["id"]
        extras = self._extras_conso(conso_id)
        self.assertEqual([e["fiche_id"] for e in extras], ["h-3011", "h-3012"])
        self.assertEqual(
            [e["nom"] for e in extras], ["Léa MARTIN", "Paul DURAND"]
        )
        self.assertEqual([e["preparateur_id"] for e in extras], [None, None])

        # Aucune fiche ni préparateur local inventé.
        db = models.get_db()
        try:
            nb_preps_apres = db.execute(
                "SELECT COUNT(*) AS n FROM preparateurs"
            ).fetchone()["n"]
        finally:
            db.close()
        self.assertEqual(nb_preps_apres, nb_preps_avant)

        # Détail, liste et historique exposent le nom et l'identifiant stable.
        detail = client.get(f"/api/consommations/{conso_id}").get_json()["data"]
        self.assertEqual(
            detail["preparateurs_supplementaires_noms"],
            ["Léa MARTIN", "Paul DURAND"],
        )
        self.assertEqual(
            [e["fiche_id"] for e in detail["preparateurs_supplementaires"]],
            ["h-3011", "h-3012"],
        )
        liste = client.get("/api/consommations?per_page=20").get_json()["data"]
        par_id = {l["id"]: l for l in liste}
        self.assertEqual(
            par_id[conso_id]["preparateurs_supplementaires_noms"],
            ["Léa MARTIN", "Paul DURAND"],
        )

        # Désélection multiple : il n'en reste qu'un, puis aucun.
        entetes_edition = access_headers(
            self.app, "fabtrack.consumption.edit"
        )
        payload_maj = {
            "date_saisie": "2026-12-23 10:00",
            "type_activite_id": self.type_id,
            "quantite": 1,
            "projet_nom": "Projet Annuaire",
        }
        r_mod = client.put(
            f"/api/consommations/{conso_id}",
            json={**payload_maj, "preparateurs_supplementaires": ["h-3013"]},
            headers=entetes_edition,
        )
        self.assertEqual(r_mod.status_code, 200, r_mod.data)
        self.assertEqual(
            [e["fiche_id"] for e in self._extras_conso(conso_id)], ["h-3013"]
        )
        r_vide = client.put(
            f"/api/consommations/{conso_id}",
            json={**payload_maj, "preparateurs_supplementaires": []},
            headers=entetes_edition,
        )
        self.assertEqual(r_vide.status_code, 200, r_vide.data)
        self.assertEqual(self._extras_conso(conso_id), [])

        # Mission : même fonctionnement, avec remplacement des extras.
        r_m = self._mission(
            client,
            preparateurs_supplementaires=["h-3011", "h-3012"],
        )
        self.assertEqual(r_m.status_code, 201, r_m.data)
        mission = r_m.get_json()["data"]
        self.assertEqual(
            [e["fiche_id"] for e in self._extras_mission(mission["id"])],
            ["h-3011", "h-3012"],
        )
        self.assertEqual(
            mission["preparateurs_supplementaires_noms"],
            ["Léa MARTIN", "Paul DURAND"],
        )
        self.assertEqual(
            [e["preparateur_id"] for e in self._extras_mission(mission["id"])],
            [None, None],
        )
        r_m_mod = client.put(f"/missions/api/{mission['id']}", json={
            "titre": "Mission avec un seul extra",
            "preparateurs_supplementaires": ["h-3013"],
        })
        self.assertEqual(r_m_mod.status_code, 200, r_m_mod.data)
        self.assertEqual(
            [e["fiche_id"] for e in self._extras_mission(mission["id"])],
            ["h-3013"],
        )

        # Fiche inactive, générique ou inconnue toujours refusée.
        for refusee in ("h-3014", "h-3006", "h-9999"):
            self.assertEqual(
                self._saisie(
                    client, preparateurs_supplementaires=[refusee]
                ).status_code,
                400,
            )
            self.assertEqual(
                self._mission(
                    client, preparateurs_supplementaires=[refusee]
                ).status_code,
                400,
            )

    def test_repli_local_sans_annuaire_masque_aussi_les_generiques(self):
        with mock.patch.object(
            utilisateur_actif, "lire_humains_fabhome", return_value=None
        ):
            annuaire_personnes.reinitialiser_cache()
            choix = annuaire_personnes.choix_personnes()
            self.assertFalse(annuaire_personnes.annuaire_disponible())
            res, erreur = annuaire_personnes.resoudre_choix(
                preparateur_id=self.preps["Axel BRUA"]
            )
        # Mode dégradé explicite : aucun repli local silencieux.
        self.assertEqual(choix, [])
        self.assertIsNone(res)
        self.assertIn("Annuaire indisponible", erreur)

    def test_backfill_et_filtre_preparateur_sur_fiche_stable(self):
        db = models.get_db()
        try:
            steven = self.preps["Steven LE FRANCOIS"]
            eleve = self.preps["Eleve"]
            for prep_id, fiche, date in (
                (steven, "", "2026-12-20 10:00"),
                (eleve, "", "2026-12-20 11:00"),
                (steven, "h-3003", "2026-12-20 12:00"),
            ):
                db.execute(
                    "INSERT INTO consommations (date_saisie, preparateur_id, "
                    "preparateur_fiche_id, nom_preparateur, type_activite_id) "
                    "VALUES (?, ?, ?, 'Prep Test', ?)",
                    (date, prep_id, fiche, self.type_id),
                )
            db.commit()
            modifies = models.backfill_consommations_preparateur_fiche(db)
            db.commit()
            lignes = db.execute(
                "SELECT preparateur_id, preparateur_fiche_id FROM consommations"
            ).fetchall()
        finally:
            db.close()
        self.assertGreaterEqual(modifies, 1)
        steven_rows = [r for r in lignes if r["preparateur_id"] == steven]
        eleve_rows = [r for r in lignes if r["preparateur_id"] == eleve]
        self.assertTrue(all(r["preparateur_fiche_id"] == "h-3003" for r in steven_rows))
        self.assertTrue(all(r["preparateur_fiche_id"] == "" for r in eleve_rows))

        # Filtre sur la fiche stable : inclut aussi une ligne historique vide.
        db = models.get_db()
        try:
            db.execute(
                "INSERT INTO consommations (date_saisie, preparateur_id, "
                "preparateur_fiche_id, nom_preparateur, type_activite_id) "
                "VALUES ('2026-12-20 13:00', ?, '', 'Prep Test', ?)",
                (steven, self.type_id),
            )
            db.commit()
        finally:
            db.close()
        client = self._client_sso()
        par_fiche = client.get(
            "/api/consommations", query_string={
                "preparateur_fiche_id": "h-3003", "per_page": 50,
            },
        ).get_json()
        self.assertEqual(par_fiche["total"], 3)
        self.assertTrue(all(
            ligne["preparateur_fiche_id"] == "h-3003" or
            ligne["preparateur_id"] == steven
            for ligne in par_fiche["data"]
        ))
        # Compatibilité : l'ancien id local est converti vers la fiche.
        par_local = client.get(
            "/api/consommations", query_string={
                "preparateur_id": steven, "per_page": 50,
            },
        ).get_json()
        self.assertEqual(par_local["total"], 3)

        stats = client.get(
            "/api/stats/summary", query_string={
                "preparateur_fiche_id": "h-3003",
            },
        ).get_json()
        self.assertEqual(stats["total_interventions"], 3)
        self.assertEqual(len(stats["by_preparateur"]), 1)
        self.assertEqual(
            stats["by_preparateur"][0]["preparateur_fiche_id"], "h-3003"
        )
        self.assertEqual(stats["by_preparateur"][0]["count"], 3)
        activite = client.get(
            "/api/stats/activity", query_string={
                "preparateur_fiche_id": "h-3003",
            },
        ).get_json()
        self.assertEqual(
            sum(item["count"] for item in activite["by_hour_prep"]), 3
        )

        # Un appel historique avec l'id local reçoit la fiche stable connue.
        choix, erreur = annuaire_personnes.resoudre_choix(
            preparateur_id=self.preps["Axel BRUA"]
        )
        self.assertIsNone(erreur)
        self.assertEqual(choix["fiche_id"], "h-3001")
        self.assertEqual(choix["key"], "fiche:h-3001")

    def test_bandeau_mode_degrade_quand_annuaire_indisponible(self):
        client = self._client_sso()
        with mock.patch.object(
            utilisateur_actif, "lire_humains_fabhome", return_value=None
        ):
            annuaire_personnes.reinitialiser_cache()
            html = client.get("/").get_data(as_text=True)
        self.assertIn("Mode dégradé", html)
        self.assertIn('id="modeDegradeBanner"', html)
        self.assertTrue(_contexte_js(html)["annuaire_indisponible"])

    # ── Consommations ──────────────────────────────────────────────────────

    def test_consommation_principale_imposee_et_extras_0_1_plusieurs(self):
        client = self._client_sso()
        html = client.get("/").get_data(as_text=True)
        self.assertIn('data-annuaire-id="h-3003"', html)

        # 0 préparateur supplémentaire ; le préparateur local fourni est ignoré.
        r0 = self._saisie(client, preparateur_id=self.preps["Axel BRUA"])
        self.assertEqual(r0.status_code, 201, r0.data)
        id0 = r0.get_json()["id"]
        db = models.get_db()
        try:
            ligne = db.execute(
                "SELECT preparateur_id, preparateur_fiche_id, nom_preparateur "
                "FROM consommations WHERE id=?", (id0,)
            ).fetchone()
        finally:
            db.close()
        self.assertEqual(ligne["preparateur_fiche_id"], "h-3003")
        self.assertEqual(ligne["nom_preparateur"], "Steven LE FRANCOIS")
        self.assertEqual(ligne["preparateur_id"], self.preps["Steven LE FRANCOIS"])
        self.assertEqual(self._extras_conso(id0), [])

        # 1 préparateur supplémentaire.
        r1 = self._saisie(
            client, date_saisie="2026-12-23 10:05",
            preparateurs_supplementaires=["h-3001"],
        )
        self.assertEqual(r1.status_code, 201, r1.data)
        id1 = r1.get_json()["id"]
        extras = self._extras_conso(id1)
        self.assertEqual([e["fiche_id"] for e in extras], ["h-3001"])
        self.assertEqual(extras[0]["nom"], "Axel BRUA")

        # Plusieurs préparateurs, avec doublon et principal retirés.
        r2 = self._saisie(
            client,
            date_saisie="2026-12-23 10:10",
            preparateurs_supplementaires=["h-3001", "h-3001", "h-3003", "h-3002"],
        )
        self.assertEqual(r2.status_code, 201, r2.data)
        id2 = r2.get_json()["id"]
        extras = self._extras_conso(id2)
        self.assertEqual([e["fiche_id"] for e in extras], ["h-3001", "h-3002"])

        # Détail et liste exposent les préparateurs supplémentaires.
        detail = client.get(f"/api/consommations/{id2}").get_json()["data"]
        self.assertEqual(
            [e["fiche_id"] for e in detail["preparateurs_supplementaires"]],
            ["h-3001", "h-3002"],
        )
        self.assertEqual(
            detail["preparateurs_supplementaires_noms"],
            ["Axel BRUA", "Benjamin HIRTZ"],
        )
        liste = client.get("/api/consommations?per_page=20").get_json()["data"]
        par_id = {l["id"]: l for l in liste}
        self.assertEqual(
            par_id[id2]["preparateurs_supplementaires_noms"],
            ["Axel BRUA", "Benjamin HIRTZ"],
        )

        # Une fiche générique ou inconnue est refusée.
        self.assertEqual(
            self._saisie(client, preparateurs_supplementaires=["h-3004"]).status_code,
            400,
        )
        self.assertEqual(
            self._saisie(client, preparateurs_supplementaires=["h-9999"]).status_code,
            400,
        )

    def test_batch_conserve_le_principal_impose_et_les_extras(self):
        client = self._client_sso()
        reponse = client.post("/api/consommations/batch", json={
            "date_saisie": "2026-12-23 11:00",
            "preparateur_id": self.preps["Axel BRUA"],
            "preparateurs_supplementaires": ["h-3001", "h-3002"],
            "projet_nom": "Projet batch",
            "actions": [
                {"type_activite_id": self.type_id, "quantite": 1},
                {"type_activite_id": self.type_id, "quantite": 2},
            ],
        })
        self.assertEqual(reponse.status_code, 201, reponse.data)
        ids = reponse.get_json()["ids"]
        db = models.get_db()
        try:
            for conso_id in ids:
                ligne = db.execute(
                    "SELECT preparateur_fiche_id, nom_preparateur "
                    "FROM consommations WHERE id=?", (conso_id,)
                ).fetchone()
                self.assertEqual(ligne["preparateur_fiche_id"], "h-3003")
                self.assertEqual(ligne["nom_preparateur"], "Steven LE FRANCOIS")
                extras = self._extras_conso(conso_id)
                self.assertEqual(
                    [e["fiche_id"] for e in extras], ["h-3001", "h-3002"]
                )
        finally:
            db.close()

    # ── Missions ───────────────────────────────────────────────────────────

    def test_mission_principale_imposee_et_extras_0_1_plusieurs(self):
        client = self._client_sso()

        r0 = self._mission(client, preparateur_id=self.preps["Axel BRUA"])
        self.assertEqual(r0.status_code, 201, r0.data)
        m0 = r0.get_json()["data"]
        self.assertEqual(m0["preparateur_fiche_id"], "h-3003")
        self.assertEqual(m0["preparateur_nom"], "Steven LE FRANCOIS")
        self.assertEqual(m0["preparateurs_supplementaires"], [])

        r1 = self._mission(client, preparateurs_supplementaires=["h-3001"])
        self.assertEqual(r1.status_code, 201, r1.data)
        m1 = r1.get_json()["data"]
        self.assertEqual(
            [e["fiche_id"] for e in m1["preparateurs_supplementaires"]],
            ["h-3001"],
        )

        r2 = self._mission(
            client,
            preparateurs_supplementaires=["h-3001", "h-3002", "h-3003"],
        )
        self.assertEqual(r2.status_code, 201, r2.data)
        m2 = r2.get_json()["data"]
        self.assertEqual(m2["preparateur_fiche_id"], "h-3003")
        self.assertEqual(
            [e["fiche_id"] for e in m2["preparateurs_supplementaires"]],
            ["h-3001", "h-3002"],
        )
        self.assertEqual(
            [e["fiche_id"] for e in self._extras_mission(m2["id"])],
            ["h-3001", "h-3002"],
        )

        # Modification : le principal reste imposé, les extras se remplacent.
        r_mod = client.put(f"/missions/api/{m2['id']}", json={
            "titre": "Mission Annuaire modifiée",
            "preparateur_id": self.preps["Benjamin HIRTZ"],
            "preparateurs_supplementaires": ["h-3002"],
        })
        self.assertEqual(r_mod.status_code, 200, r_mod.data)
        mod = r_mod.get_json()["data"]
        self.assertEqual(mod["preparateur_fiche_id"], "h-3003")
        self.assertEqual(mod["preparateur_nom"], "Steven LE FRANCOIS")
        self.assertEqual(
            [e["fiche_id"] for e in mod["preparateurs_supplementaires"]],
            ["h-3002"],
        )

        # Modification sans le champ extras : les extras sont conservés.
        r_keep = client.put(f"/missions/api/{m2['id']}", json={
            "titre": "Mission Annuaire modifiée 2",
        })
        self.assertEqual(r_keep.status_code, 200, r_keep.data)
        self.assertEqual(
            [e["fiche_id"] for e in r_keep.get_json()["data"]["preparateurs_supplementaires"]],
            ["h-3002"],
        )

        # Étape : la personne imposée signe et sa fiche reste enregistrée.
        r_step = client.post(f"/missions/api/{m2['id']}/steps", json={
            "texte": "Étape signée",
            "auteur_id": self.preps["Axel BRUA"],
        })
        self.assertEqual(r_step.status_code, 201, r_step.data)
        etape = r_step.get_json()["data"]
        self.assertEqual(etape["auteur_fiche_id"], "h-3003")
        self.assertEqual(etape["auteur_nom"], "Steven LE FRANCOIS")

        # Liste : extras exposés.
        liste = client.get("/missions/api/list").get_json()["data"]
        par_id = {m["id"]: m for m in liste}
        self.assertEqual(
            [e["fiche_id"] for e in par_id[m2["id"]]["preparateurs_supplementaires"]],
            ["h-3002"],
        )

        # Fiche générique refusée.
        self.assertEqual(
            self._mission(client, preparateurs_supplementaires=["h-3004"]).status_code,
            400,
        )

    def test_mission_et_historique_avec_fiches_annuaire(self):
        client = self._client_sso()
        r = self._mission(
            client,
            titre="Mission historique Annuaire",
            preparateurs_supplementaires=["h-3001"],
        )
        self.assertEqual(r.status_code, 201, r.data)
        mission = r.get_json()["data"]
        self.assertEqual(mission["preparateur_fiche_id"], "h-3003")
        self.assertEqual(mission["preparateur_nom"], "Steven LE FRANCOIS")
        self.assertEqual(
            mission["preparateurs_supplementaires_noms"], ["Axel BRUA"]
        )

        r_statut = client.put(
            f"/missions/api/{mission['id']}", json={"statut": "termine"}
        )
        self.assertEqual(r_statut.status_code, 200, r_statut.data)

        historique = client.get("/missions/api/history").get_json()["data"]
        ligne = next(m for m in historique if m["id"] == mission["id"])
        self.assertEqual(ligne["preparateur_fiche_id"], "h-3003")
        self.assertEqual(ligne["preparateur_nom"], "Steven LE FRANCOIS")
        self.assertEqual(
            ligne["preparateurs_supplementaires_noms"], ["Axel BRUA"]
        )

    # ── Poste de comptoir : barre « Je suis… » ─────────────────────────────

    def test_barre_je_suis_habitudes_recherche_et_changement_en_un_clic(self):
        client, poste = self._client_poste()
        html = client.get("/").get_data(as_text=True)
        self.assertIn('id="jeSuisBar"', html)
        self.assertIn("Je suis…", html)
        self.assertIn('id="jeSuisRecherche"', html)
        self.assertIn("Aucune personne choisie", html)
        self.assertNotIn('id="currentUser"', html)
        barre = html.split('id="jeSuisBar"', 1)[1].split("</section>", 1)[0]
        self.assertIn("Steven LE FRANCOIS", barre)
        self.assertIn("Axel BRUA", barre)
        self.assertIn("Benjamin HIRTZ", barre)
        for generique in NOMS_GENERIQUES:
            self.assertNotIn(generique, barre)

        # Fiche générique ou inconnue refusée par la route du poste.
        self.assertEqual(self._choisir(client, "h-3004").status_code, 400)
        self.assertEqual(self._choisir(client, "h-9999").status_code, 400)

        # Choix en un clic : cookie durable posé et personne active affichée.
        choix = self._choisir(client, "h-3003")
        self.assertEqual(choix.status_code, 302)
        cookies = choix.headers.getlist("Set-Cookie")
        self.assertTrue(any(c.startswith("ft_poste_personne=") for c in cookies))
        self.assertTrue(any("Max-Age=31536000" in c for c in cookies))
        html = client.get("/").get_data(as_text=True)
        self.assertIn("Personne active :", html)
        self.assertIn("<strong>Steven LE FRANCOIS</strong>", html)
        self.assertIn('data-annuaire-id="h-3003"', html)

        # Saisie et mission signées par la personne du poste (fiche stable).
        r_conso = self._saisie(
            client,
            preparateur_id=self.preps["Axel BRUA"],
            preparateurs_supplementaires=["h-3001"],
        )
        self.assertEqual(r_conso.status_code, 201, r_conso.data)
        conso_id = r_conso.get_json()["id"]
        db = models.get_db()
        try:
            ligne = db.execute(
                "SELECT preparateur_id, preparateur_fiche_id, nom_preparateur, "
                "identite_cle, identite_nom, poste_id, poste_nom "
                "FROM consommations WHERE id=?", (conso_id,)
            ).fetchone()
        finally:
            db.close()
        self.assertEqual(ligne["preparateur_fiche_id"], "h-3003")
        self.assertEqual(ligne["nom_preparateur"], "Steven LE FRANCOIS")
        self.assertEqual(ligne["identite_cle"], "fiche:h-3003")
        self.assertEqual(ligne["identite_nom"], "Steven LE FRANCOIS")
        self.assertEqual(ligne["poste_id"], poste["id"])
        self.assertEqual(ligne["poste_nom"], "Comptoir prêts")
        self.assertEqual(
            [e["fiche_id"] for e in self._extras_conso(conso_id)], ["h-3001"]
        )

        r_mission = self._mission(
            client, preparateurs_supplementaires=["h-3001", "h-3002"]
        )
        self.assertEqual(r_mission.status_code, 201, r_mission.data)
        mission = r_mission.get_json()["data"]
        self.assertEqual(mission["preparateur_fiche_id"], "h-3003")
        self.assertEqual(
            [e["fiche_id"] for e in mission["preparateurs_supplementaires"]],
            ["h-3001", "h-3002"],
        )
        r_step = client.post(f"/missions/api/{mission['id']}/steps", json={
            "texte": "Étape comptoir"
        })
        self.assertEqual(r_step.status_code, 201, r_step.data)
        self.assertEqual(r_step.get_json()["data"]["auteur_fiche_id"], "h-3003")

        # Changement en un clic : Axel remplace Steven sans mot de passe.
        self.assertEqual(self._choisir(client, "h-3001").status_code, 302)
        html = client.get("/").get_data(as_text=True)
        self.assertIn("<strong>Axel BRUA</strong>", html)
        r_axel = self._saisie(client, date_saisie="2026-12-23 10:15")
        self.assertEqual(r_axel.status_code, 201, r_axel.data)
        db = models.get_db()
        try:
            ligne = db.execute(
                "SELECT preparateur_fiche_id, nom_preparateur, identite_cle "
                "FROM consommations WHERE id=?", (r_axel.get_json()["id"],)
            ).fetchone()
        finally:
            db.close()
        self.assertEqual(ligne["preparateur_fiche_id"], "h-3001")
        self.assertEqual(ligne["nom_preparateur"], "Axel BRUA")
        self.assertEqual(ligne["identite_cle"], "fiche:h-3001")

        # Fiche sans préparateur local : fonctionne aussi (aucun lien inventé).
        self.assertEqual(self._choisir(client, "h-3008").status_code, 302)
        r_sans = self._saisie(client, date_saisie="2026-12-23 10:20")
        self.assertEqual(r_sans.status_code, 201, r_sans.data)
        db = models.get_db()
        try:
            ligne = db.execute(
                "SELECT preparateur_id, preparateur_fiche_id, nom_preparateur "
                "FROM consommations WHERE id=?", (r_sans.get_json()["id"],)
            ).fetchone()
        finally:
            db.close()
        self.assertEqual(ligne["preparateur_id"], None)
        self.assertEqual(ligne["preparateur_fiche_id"], "h-3008")
        self.assertEqual(ligne["nom_preparateur"], "Camille SANSCOMPTE")

        # Habitués du poste : 5 maximum, les plus récents d'abord.
        for fiche_id in ("h-3002", "h-3009", "h-3010", "h-3003", "h-3001"):
            self.assertEqual(self._choisir(client, fiche_id).status_code, 302)
        import poste_personne
        habitues = poste_personne.habitudes(poste["id"])
        self.assertEqual(len(habitues), 5)
        self.assertEqual([h["fiche_id"] for h in habitues][0], "h-3001")
        self.assertNotIn("h-3008", [h["fiche_id"] for h in habitues])
        html = client.get("/").get_data(as_text=True)
        barre = html.split('id="jeSuisBar"', 1)[1].split("</section>", 1)[0]
        self.assertIn("Habitués du poste", barre)
        self.assertEqual(barre.count('title="Choisir '), 5)
        for hab in habitues:
            self.assertIn(hab["nom"], barre)

        # Le cookie durable reste actif même sans le cookie de session du socle.
        client.delete_cookie("fabsuite_poste_personne_fabtrack")
        html = client.get("/").get_data(as_text=True)
        self.assertIn("<strong>Axel BRUA</strong>", html)

    def test_cookie_poste_rafraichit_le_nom_quand_la_fiche_repond(self):
        client, poste = self._client_poste()
        self.assertEqual(self._choisir(client, "h-3003").status_code, 302)
        import poste_personne

        with app_module.app.test_request_context():
            ancien = poste_personne._serialiseur(
                poste_personne.SEL_DURABLE
            ).dumps({
                "p": poste["id"], "f": "h-3003", "i": "",
                "n": "Ancien Nom", "t": 1,
            })
        client.delete_cookie("fabsuite_poste_personne_fabtrack")
        client.set_cookie(poste_personne.COOKIE_DURABLE, ancien)
        reponse = client.get("/")
        self.assertEqual(reponse.status_code, 200)
        cookies = reponse.headers.getlist("Set-Cookie")
        self.assertTrue(any(
            c.startswith("ft_poste_personne=") for c in cookies
        ))
        html = reponse.get_data(as_text=True)
        self.assertIn("<strong>Steven LE FRANCOIS</strong>", html)
        self.assertNotIn("Ancien Nom", html)


if __name__ == "__main__":
    unittest.main()
