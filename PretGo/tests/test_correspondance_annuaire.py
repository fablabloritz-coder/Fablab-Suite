"""Correspondance PretGo → Annuaire FabHome : module, API, écran et badges.

Aucune donnée réelle : personnes et fiches fictives dans une base temporaire.
Vérifie le stockage local, l'absence de confirmation automatique, les
homonymies, les divergences, l'historique, les badges et les droits admin.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

os.environ["TESTING"] = "1"

import correspondance_annuaire as corr  # noqa: E402
import database  # noqa: E402

FICHES = [
    {"id": "h-0001", "nom": "Alpha", "prenom": "Test", "type_code": "eleve",
     "type_libelle": "Élève", "classe": "3A", "date_naissance": "2010-01-01",
     "statut": "actif"},
    {"id": "h-0002", "nom": "Beta", "prenom": "Test", "type_code": "enseignant",
     "type_libelle": "Enseignant", "classe": "", "date_naissance": "",
     "statut": "actif"},
    {"id": "h-0003", "nom": "Gamma", "prenom": "Test", "type_code": "personnel",
     "type_libelle": "Personnel", "classe": "", "date_naissance": "",
     "statut": "actif"},
    {"id": "h-0004", "nom": "Gamma", "prenom": "Test", "type_code": "enseignant",
     "type_libelle": "Enseignant", "classe": "", "date_naissance": "",
     "statut": "actif"},
    {"id": "h-0005", "nom": "Epsilon", "prenom": "Jean Luc", "type_code": "eleve",
     "type_libelle": "Élève", "classe": "4D", "date_naissance": "",
     "statut": "actif"},
    {"id": "h-0006", "nom": "Dupont", "prenom": "Marie-Claire", "type_code": "eleve",
     "type_libelle": "Élève", "classe": "5E", "date_naissance": "2010-05-06",
     "pronote_id": "PN-1", "statut": "actif"},
    {"id": "h-0007", "nom": "Martin", "prenom": "Paul", "type_code": "enseignant",
     "type_libelle": "Enseignant", "classe": "", "date_naissance": "",
     "pronote_id": "PN-9", "statut": "actif"},
    {"id": "h-0008", "nom": "Durand", "prenom": "Luc", "type_code": "eleve",
     "type_libelle": "Élève", "classe": "6F", "date_naissance": "2005-05-04",
     "statut": "actif"},
    {"id": "h-0009", "nom": "Petit", "prenom": "Anne", "type_code": "eleve",
     "type_libelle": "Élève", "classe": "6G", "date_naissance": "2006-06-06",
     "statut": "actif"},
    {"id": "h-0010", "nom": "Petit", "prenom": "Anne", "type_code": "eleve",
     "type_libelle": "Élève", "classe": "6H", "date_naissance": "2006-06-07",
     "statut": "actif"},
    {"id": "h-0011", "nom": "Moreau", "prenom": "Claire", "type_code": "enseignant",
     "type_libelle": "Enseignant", "classe": "", "date_naissance": "",
     "statut": "actif"},
    {"id": "h-0012", "nom": "Zeta", "prenom": "Test", "type_code": "personnel",
     "type_libelle": "Personnel", "classe": "", "date_naissance": "",
     "statut": "archive"},
    {"id": "h-0013", "nom": "Eta", "prenom": "Test", "type_code": "personnel",
     "type_libelle": "Personnel", "classe": "", "date_naissance": "",
     "statut": "actif"},
    {"id": "x-invalide", "nom": "Invalide", "prenom": "Test", "type_code": "eleve"},
]

CSV_FICHIER = (
    "id;nom;prenom;type;classe;statut;date_naissance;pronote_id\n"
    "h-1001;Csv;Test;Élève;2B;actif;2011-02-03;P-1\n"
    "h-1002;Ancien;Test;Personnel;;archive;;\n"
    "h-1003;SansId;Test;Élève;;actif;;\n"
    "x-1;Invalide;Test;Élève;;actif;;\n"
)


def _snapshot_json(fiches=None):
    return json.dumps({"humains": FICHES if fiches is None else fiches})


class _FakeReponse:
    def __init__(self, charge):
        self._charge = charge
        self.status = 200

    def read(self, *args):
        return self._charge

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class CorrespondanceAnnuaireTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="pretgo-corr-")
        cls._orig_db = database.DATABASE_PATH
        cls._orig_data = database.DATA_DIR
        database.DATA_DIR = cls._tmpdir
        database.DATABASE_PATH = os.path.join(cls._tmpdir, "test.db")
        database.init_db()

        import app as app_module
        from access_support import enable_auto_access

        cls._orig_testing = app_module.app.config.get("TESTING")
        cls._orig_secret = app_module.app.config.get("SECRET_KEY")
        enable_auto_access(app_module.app)
        app_module.app.config.update(TESTING=True, SECRET_KEY="test-pretgo-corr")
        cls.app = app_module.app

    @classmethod
    def tearDownClass(cls):
        cls.app.config["TESTING"] = cls._orig_testing
        cls.app.config["SECRET_KEY"] = cls._orig_secret
        database.DATABASE_PATH = cls._orig_db
        database.DATA_DIR = cls._orig_data
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        for nom in (corr.TABLE_FILENAME, corr.SNAPSHOT_FILENAME):
            try:
                (Path(self._tmpdir) / nom).unlink()
            except FileNotFoundError:
                pass
        conn = database.get_db()
        try:
            conn.execute("DELETE FROM prets")
            conn.execute("DELETE FROM personnes")
            conn.commit()
        finally:
            conn.close()
        self.ids = {}
        self._ajouter("alpha", "Test", "Alpha", "eleve")
        self._ajouter("beta", "Test", "Beta", "enseignant")
        self._ajouter("gamma", "Test", "Gamma", "agent")
        self._ajouter("absent", "Test", "Absent", "non_enseignant")
        self._ajouter("delta", "Test", "Delta", "eleve", actif=0)
        self._ajouter("epsilon", "Epsilon", "JeanLuc", "eleve")
        self._ajouter("dupont", "Dupont", "Marie", "eleve", pronote_id="PN-1")
        self._ajouter("martin", "Martin", "Paul", "enseignant", pronote_id="PN-2")
        self._ajouter("durand", "Durand", "Luc", "eleve", date_naissance="2005-05-05")
        self._ajouter("petit", "Petit", "Anne", "eleve", date_naissance="2006-06-06")
        self._ajouter("moreau", "Moreau", "Claire", "eleve")
        self._ajouter("zeta", "Test", "Zeta", "agent")
        self._ajouter("solo", "Solo", "", "")
        self._ajouter("eta", "Test", "Eta", "agent")
        self.client = self.app.test_client()
        with self.client.session_transaction() as session:
            session["admin_logged_in"] = True
            session["admin_username"] = "admin"
            session["must_change_password"] = False

    def _ajouter(self, cle, nom, prenom, categorie, actif=1, pronote_id="",
                 date_naissance="", classe=""):
        conn = database.get_db()
        try:
            curseur = conn.execute(
                "INSERT INTO personnes "
                "(nom, prenom, categorie, classe, actif, pronote_id, date_naissance) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (nom, prenom, categorie, classe, actif, pronote_id, date_naissance),
            )
            conn.commit()
            self.ids[cle] = curseur.lastrowid
        finally:
            conn.close()

    def _charger_snapshot(self, fiches=None):
        reponse = self.client.post(
            "/api/correspondance-annuaire/snapshot",
            json={"nom_fichier": "annuaire.json",
                  "contenu": _snapshot_json(fiches)},
        )
        self.assertEqual(reponse.status_code, 200, reponse.data)
        return reponse.get_json()["data"]

    def _entree(self, etat, cle):
        return next(e for e in etat["entrees"] if e["personne_id"] == self.ids[cle])

    # ── Lecture JSON / CSV ────────────────────────────────────

    def test_lecture_json_inclut_archive_et_ignore_invalide(self):
        fiches, ignorees = corr.lire_annuaire_texte(_snapshot_json())
        self.assertEqual(ignorees, 1)
        self.assertEqual(len(fiches), 13)
        par_id = {f["id"]: f for f in fiches}
        self.assertIn("h-0012", par_id)
        self.assertEqual(par_id["h-0012"]["statut"], "archive")
        self.assertNotIn("x-invalide", par_id)
        self.assertEqual(par_id["h-0001"]["type_code"], "eleve")
        self.assertEqual(par_id["h-0001"]["type_libelle"], "Élève")

    def test_lecture_csv_export_fabhome(self):
        fiches, ignorees = corr.lire_annuaire_texte(CSV_FICHIER)
        self.assertEqual(ignorees, 1)
        self.assertEqual(
            [f["id"] for f in fiches], ["h-1001", "h-1002", "h-1003"]
        )
        self.assertEqual(
            next(f for f in fiches if f["id"] == "h-1002")["statut"],
            "archive",
        )
        premiere = fiches[0]
        self.assertEqual(premiere["type_code"], "eleve")
        self.assertEqual(premiere["date_naissance"], "2011-02-03")
        self.assertEqual(premiere["pronote_id"], "P-1")
        self.assertEqual(premiere["annee_naissance"], "2011")

    def test_lecture_texte_invalide(self):
        for contenu in ("", "{}", "[]", "foo;bar\n1;2\n", "id;nom\nx-1;Test\n"):
            with self.subTest(contenu=contenu):
                with self.assertRaises(corr.CorrespondanceErreur):
                    corr.lire_annuaire_texte(contenu)

    def test_lecture_csv_import_message_clair(self):
        csv_import = "id;nom;prenom;type;classe\n;Dupont;Marie;Élève;2B\n"
        with self.assertRaises(corr.CorrespondanceErreur) as ctx:
            corr.lire_annuaire_texte(csv_import)
        msg = str(ctx.exception)
        self.assertIn("fichier d'import FabHome", msg)
        self.assertIn("Mettre à jour depuis l'Annuaire", msg)
        self.assertNotIn("h-XXXX requis", msg)
        reponse = self.client.post(
            "/api/correspondance-annuaire/snapshot",
            json={"nom_fichier": "import.csv", "contenu": csv_import},
        )
        self.assertEqual(reponse.status_code, 400)
        self.assertIn("Mettre à jour depuis l'Annuaire", reponse.get_json()["error"])

    def test_adresses_fabhome_deduites_variables_suite(self):
        env = {
            "FABHOME_OIDC_REDIRECT_URL": "http://192.168.1.65:3101/oidc/callback",
            "FABHOME_PORT": "3101",
            "FABSUITE_LOCAL_IP": "192.168.1.65",
        }
        adresses = corr.adresses_fabhome(env, dans_docker=True)
        self.assertEqual(
            adresses,
            ["http://192.168.1.65:3101", "http://host.docker.internal:3101"],
        )
        self.assertEqual(
            corr.adresses_fabhome(
                {"FABHOME_URL": "http://fabhome.prive:3101/"}, dans_docker=True
            ),
            ["http://fabhome.prive:3101"],
        )
        self.assertEqual(
            corr.adresses_fabhome(
                {"FABHOME_PORT": "3101", "FABSUITE_LOCAL_IP": "192.168.1.65"},
                dans_docker=False,
            ),
            ["http://192.168.1.65:3101", "http://127.0.0.1:3101"],
        )
        self.assertEqual(corr.adresses_fabhome({}, dans_docker=True), [])

    # ── Protection admin et état initial ──────────────────────

    def test_protection_admin_des_pages_et_ecritures(self):
        anonyme = self.app.test_client()
        self.assertEqual(anonyme.get("/correspondance-annuaire").status_code, 302)
        self.assertEqual(
            anonyme.get("/personnes/correspondance-annuaire").status_code, 302
        )
        for chemin in ("/etat", "/annuaire?q=Alpha"):
            with self.subTest(chemin=chemin):
                reponse = anonyme.get(
                    "/api/correspondance-annuaire" + chemin,
                    headers={"Accept": "application/json"},
                )
                self.assertEqual(reponse.status_code, 401)
        for chemin in ("/snapshot", "/mettre-a-jour", "/confirmer-liens-surs",
                       "/decision", "/reinitialiser"):
            with self.subTest(chemin=chemin):
                reponse = anonyme.post(
                    "/api/correspondance-annuaire" + chemin,
                    json={},
                    headers={"Accept": "application/json"},
                )
                self.assertEqual(reponse.status_code, 401)

        page = self.client.get("/personnes/correspondance-annuaire")
        self.assertEqual(page.status_code, 200)
        html = page.get_data(as_text=True)
        self.assertIn("Correspondance Annuaire", html)
        self.assertIn("Mettre à jour depuis l'Annuaire", html)
        self.assertIn("Fichier de secours", html)
        self.assertIn("mise à jour automatique", html)
        self.assertIn("n'est créée automatiquement", html)
        self.assertIn("Réinitialiser les liens locaux", html)
        self.assertIn("Historique des décisions locales", html)
        self.assertIn("Confirmer les liens sûrs", html)
        self.assertIn("corrModalConfirmerSurs", html)
        self.assertEqual(self.client.get("/correspondance-annuaire").status_code, 200)

    def test_etat_avant_snapshot_et_recherche_refusee(self):
        etat = self.client.get("/api/correspondance-annuaire/etat").get_json()["data"]
        self.assertFalse(etat["snapshot"]["present"])
        self.assertEqual(etat["entrees"], [])
        self.assertEqual(etat["compteurs"]["total"], 14)
        self.assertEqual(etat["compteurs"]["actifs"], 13)
        self.assertEqual(etat["compteurs"]["reliees"], 0)
        recherche = self.client.get("/api/correspondance-annuaire/annuaire?q=Alpha")
        self.assertEqual(recherche.status_code, 400)

    def test_etat_et_compteurs_apres_chargement(self):
        etat = self._charger_snapshot()
        self.assertTrue(etat["snapshot"]["present"])
        self.assertEqual(etat["snapshot"]["actifs"], 12)
        self.assertEqual(etat["snapshot"]["archivees"], 1)
        self.assertEqual(etat["ignorees"], 1)
        self.assertEqual(len(etat["entrees"]), 14)
        compteurs = etat["compteurs"]
        self.assertEqual(compteurs["total"], 14)
        self.assertEqual(compteurs["actifs"], 13)
        self.assertEqual(compteurs["inactifs"], 1)
        self.assertEqual(compteurs["reliees"], 0)
        self.assertEqual(compteurs["a_confirmer"], 8)
        self.assertEqual(compteurs["ambigues"], 3)
        self.assertEqual(compteurs["sans_fiche"], 3)
        self.assertEqual(compteurs["sans_fiche_a_rattacher"], 3)
        self.assertEqual(compteurs["sans_fiche_laisses"], 0)

        alpha = self._entree(etat, "alpha")
        self.assertEqual(alpha["statut"], "a_confirmer")
        self.assertEqual(alpha["motif"], "nom_unique")
        self.assertEqual(alpha["annuaire_id"], "h-0001")
        self.assertEqual(alpha["candidats"][0]["nom_complet"], "Test Alpha")

        epsilon = self._entree(etat, "epsilon")
        self.assertEqual(epsilon["statut"], "a_confirmer")
        self.assertEqual(epsilon["annuaire_id"], "h-0005")

        dupont = self._entree(etat, "dupont")
        self.assertEqual(dupont["statut"], "a_confirmer")
        self.assertEqual(dupont["motif"], "pronote_id")
        self.assertTrue(dupont["divergence_nom"])

        gamma = self._entree(etat, "gamma")
        self.assertEqual(gamma["statut"], "ambigu")
        self.assertEqual(gamma["motif"], "homonymie")
        self.assertEqual({c["id"] for c in gamma["candidats"]}, {"h-0003", "h-0004"})

        martin = self._entree(etat, "martin")
        self.assertEqual(martin["statut"], "ambigu")
        self.assertEqual(martin["motif"], "identifiant_divergent")

        durand = self._entree(etat, "durand")
        self.assertEqual(durand["statut"], "ambigu")
        self.assertEqual(durand["motif"], "date_divergente")

        petit = self._entree(etat, "petit")
        self.assertEqual(petit["statut"], "a_confirmer")
        self.assertEqual(petit["motif"], "nom_et_date")
        self.assertEqual(petit["candidats"][0]["id"], "h-0009")

        moreau = self._entree(etat, "moreau")
        self.assertEqual(moreau["statut"], "a_confirmer")
        self.assertTrue(moreau["divergence_categorie"])

        absent = self._entree(etat, "absent")
        self.assertEqual(absent["statut"], "sans_fiche")
        self.assertEqual(absent["motif"], "absent_annuaire")

        zeta = self._entree(etat, "zeta")
        self.assertEqual(zeta["statut"], "a_confirmer")
        self.assertEqual(zeta["motif"], "nom_unique")
        self.assertEqual(zeta["annuaire_id"], "h-0012")
        self.assertTrue(zeta["candidats"][0]["est_archive"])
        self.assertEqual(zeta["candidats"][0]["statut"], "archive")
        solo = self._entree(etat, "solo")
        self.assertEqual(solo["motif"], "nom_incomplet")

        # Le stockage local n'a rien créé tant qu'aucune décision n'est prise.
        self.assertFalse((Path(self._tmpdir) / corr.TABLE_FILENAME).exists())
        self.assertTrue((Path(self._tmpdir) / corr.SNAPSHOT_FILENAME).exists())

    # ── Décisions, historique et absence d'écriture en base ───

    def test_confirmer_changer_detacher_et_historique(self):
        self._charger_snapshot()
        avant = database.get_db().execute(
            "SELECT id, nom, prenom, categorie, classe, actif FROM personnes ORDER BY id"
        ).fetchall()
        avant = [tuple(r) for r in avant]

        reponse = self.client.post(
            "/api/correspondance-annuaire/decision",
            json={"personne_id": self.ids["alpha"], "action": "rattacher",
                  "annuaire_id": "h-0001"},
        )
        self.assertEqual(reponse.status_code, 200, reponse.data)
        etat = reponse.get_json()["data"]
        self.assertEqual(etat["compteurs"]["reliees"], 1)
        self.assertEqual(etat["compteurs"]["a_confirmer"], 7)
        alpha = self._entree(etat, "alpha")
        self.assertEqual(alpha["statut"], "relie")
        self.assertEqual(alpha["fiche"]["id"], "h-0001")
        self.assertEqual(alpha["nom_local_au_lien"], "Alpha Test")

        chemin = Path(self._tmpdir) / corr.TABLE_FILENAME
        self.assertTrue(chemin.exists())
        table = json.loads(chemin.read_text(encoding="utf-8"))
        self.assertEqual(table["type"], corr.TABLE_TYPE)
        self.assertEqual(
            table["liens"][str(self.ids["alpha"])]["annuaire_id"], "h-0001"
        )
        self.assertEqual(table["historique"][-1]["action"], "rattacher")
        self.assertEqual(table["historique"][-1]["nom_local"], "Alpha Test")

        # Changement manuel vers une autre fiche : divergence signalée et
        # ancienne valeur gardée dans l'historique.
        reponse = self.client.post(
            "/api/correspondance-annuaire/decision",
            json={"personne_id": self.ids["alpha"], "action": "rattacher",
                  "annuaire_id": "h-0011"},
        )
        self.assertEqual(reponse.status_code, 200, reponse.data)
        etat = reponse.get_json()["data"]
        alpha = self._entree(etat, "alpha")
        self.assertEqual(alpha["fiche"]["id"], "h-0011")
        self.assertTrue(alpha["divergence_nom"])
        self.assertTrue(alpha["divergence_categorie"])
        self.assertEqual(alpha["nom_local_au_lien"], "Alpha Test")
        table = json.loads(chemin.read_text(encoding="utf-8"))
        self.assertEqual(table["historique"][-1]["action"], "changer")
        self.assertEqual(table["historique"][-1]["ancien_annuaire_id"], "h-0001")
        self.assertEqual(table["historique"][-1]["nouvel_annuaire_id"], "h-0011")
        self.assertEqual(table["historique"][-1]["nom_local"], "Alpha Test")
        self.assertEqual(len(table["liens"][str(self.ids["alpha"])]["historique"]), 2)

        # Détachement : le lien disparaît, l'historique garde l'ancien nom local.
        reponse = self.client.post(
            "/api/correspondance-annuaire/decision",
            json={"personne_id": self.ids["alpha"], "action": "detacher"},
        )
        self.assertEqual(reponse.status_code, 200, reponse.data)
        etat = reponse.get_json()["data"]
        self.assertEqual(etat["compteurs"]["reliees"], 0)
        self.assertEqual(etat["compteurs"]["a_confirmer"], 8)
        self.assertEqual(self._entree(etat, "alpha")["statut"], "a_confirmer")
        table = json.loads(chemin.read_text(encoding="utf-8"))
        self.assertNotIn(str(self.ids["alpha"]), table["liens"])
        self.assertEqual(table["historique"][-1]["action"], "detacher")
        self.assertEqual(table["historique"][-1]["ancien_annuaire_id"], "h-0011")
        self.assertEqual(table["historique"][-1]["nom_local"], "Alpha Test")

        apres = database.get_db().execute(
            "SELECT id, nom, prenom, categorie, classe, actif FROM personnes ORDER BY id"
        ).fetchall()
        self.assertEqual([tuple(r) for r in apres], avant)

    def test_choisir_homonyme_et_laisser_tel_quel(self):
        self._charger_snapshot()
        reponse = self.client.post(
            "/api/correspondance-annuaire/decision",
            json={"personne_id": self.ids["gamma"], "action": "rattacher",
                  "annuaire_id": "h-0004"},
        )
        self.assertEqual(reponse.status_code, 200, reponse.data)
        etat = reponse.get_json()["data"]
        self.assertEqual(etat["compteurs"]["ambigues"], 2)
        gamma = self._entree(etat, "gamma")
        self.assertEqual(gamma["statut"], "relie")
        self.assertTrue(gamma["divergence_categorie"])
        self.assertEqual(gamma["fiche"]["id"], "h-0004")

        self.assertEqual(corr.personnes_a_rattacher(
            database.get_db(), self._tmpdir
        ), {self.ids["absent"], self.ids["delta"], self.ids["solo"]})

        reponse = self.client.post(
            "/api/correspondance-annuaire/decision",
            json={"personne_id": self.ids["absent"],
                  "action": "laisser_tel_quel"},
        )
        self.assertEqual(reponse.status_code, 200, reponse.data)
        etat = reponse.get_json()["data"]
        self.assertEqual(etat["compteurs"]["sans_fiche_laisses"], 1)
        self.assertEqual(etat["compteurs"]["sans_fiche_a_rattacher"], 2)
        absent = self._entree(etat, "absent")
        self.assertTrue(absent["laisse_tel_quel"])
        self.assertEqual(absent["motif"], "laisse_tel_quel")
        self.assertNotIn(
            self.ids["absent"],
            corr.personnes_a_rattacher(database.get_db(), self._tmpdir),
        )

        reponse = self.client.post(
            "/api/correspondance-annuaire/decision",
            json={"personne_id": self.ids["absent"], "action": "retablir"},
        )
        self.assertEqual(reponse.status_code, 200, reponse.data)
        etat = reponse.get_json()["data"]
        self.assertEqual(etat["compteurs"]["sans_fiche_laisses"], 0)
        self.assertEqual(etat["compteurs"]["sans_fiche_a_rattacher"], 3)
        self.assertFalse(self._entree(etat, "absent")["laisse_tel_quel"])

        # Le filtrage par identifiants sert aux badges sans recalcul complet.
        cible = corr.personnes_a_rattacher(
            database.get_db(), self._tmpdir,
            [self.ids["absent"], self.ids["alpha"]],
        )
        self.assertEqual(cible, {self.ids["absent"]})

    def test_ecarter_une_proposition_ou_une_ambiguite(self):
        self._charger_snapshot()
        # Une proposition erronée peut être écartée, comme une ambiguïté.
        reponse = self.client.post(
            "/api/correspondance-annuaire/decision",
            json={"personne_id": self.ids["alpha"],
                  "action": "laisser_tel_quel"},
        )
        self.assertEqual(reponse.status_code, 200, reponse.data)
        etat = reponse.get_json()["data"]
        self.assertEqual(etat["compteurs"]["a_confirmer"], 7)
        self.assertEqual(etat["compteurs"]["sans_fiche"], 4)
        self.assertEqual(etat["compteurs"]["sans_fiche_a_rattacher"], 3)
        self.assertEqual(etat["compteurs"]["sans_fiche_laisses"], 1)
        alpha = self._entree(etat, "alpha")
        self.assertEqual(alpha["statut"], "sans_fiche")
        self.assertEqual(alpha["motif"], "laisse_tel_quel")
        self.assertEqual(alpha["candidats"], [])
        self.assertTrue(alpha["laisse_tel_quel"])

        reponse = self.client.post(
            "/api/correspondance-annuaire/decision",
            json={"personne_id": self.ids["gamma"],
                  "action": "laisser_tel_quel"},
        )
        self.assertEqual(reponse.status_code, 200, reponse.data)
        etat = reponse.get_json()["data"]
        self.assertEqual(etat["compteurs"]["ambigues"], 2)
        self.assertEqual(etat["compteurs"]["sans_fiche_laisses"], 2)
        self.assertEqual(self._entree(etat, "gamma")["statut"], "sans_fiche")

        reponse = self.client.post(
            "/api/correspondance-annuaire/decision",
            json={"personne_id": self.ids["alpha"], "action": "retablir"},
        )
        self.assertEqual(reponse.status_code, 200, reponse.data)
        etat = reponse.get_json()["data"]
        self.assertEqual(etat["compteurs"]["a_confirmer"], 8)
        self.assertEqual(etat["compteurs"]["sans_fiche_laisses"], 1)

        # L'historique local est exposé en lecture pour l'écran.
        recents = etat["table"]["historique_recent"]
        self.assertEqual(recents[0]["action"], "retablir")
        self.assertEqual(recents[0]["libelle_action"], "Alerte rétablie")
        self.assertTrue(any(
            evt["action"] == "laisser_tel_quel"
            and evt["nom_local"] == "Alpha Test"
            for evt in recents
        ))

    def test_liens_surs_regle_exclut_ambigu_sans_fiche_et_pronote(self):
        etat = self._charger_snapshot()
        self.assertEqual(etat["liens_surs"], 7)
        surs = corr.liens_surs(
            corr.lire_snapshot_chemin(Path(self._tmpdir) / corr.SNAPSHOT_FILENAME),
            corr.lire_personnes_pretgo(database.get_db()),
        )
        cles = {e["personne_id"] for e in surs}
        self.assertEqual(
            cles,
            {self.ids[c] for c in ("alpha", "beta", "epsilon", "petit",
                                   "moreau", "eta", "zeta")},
        )
        # Ambiguës, sans fiche et laissées telles quelles sont exclues.
        for cle in ("gamma", "martin", "durand", "absent", "solo",
                    "delta"):
            with self.subTest(cle=cle):
                self.assertFalse(corr.est_lien_sur(self._entree(etat, cle)))
        # Un identifiant Pronote au nom divergent n'est pas un lien sûr.
        dupont = self._entree(etat, "dupont")
        self.assertEqual(dupont["statut"], "a_confirmer")
        self.assertEqual(dupont["motif"], "pronote_id")
        self.assertFalse(corr.est_lien_sur(dupont))
        # Laisser une proposition telle quelle la retire du lot.
        self.client.post(
            "/api/correspondance-annuaire/decision",
            json={"personne_id": self.ids["alpha"],
                  "action": "laisser_tel_quel"},
        )
        etat = self.client.get("/api/correspondance-annuaire/etat").get_json()["data"]
        self.assertEqual(etat["liens_surs"], 6)

    def test_confirmer_liens_surs_route_bilan_et_detachement(self):
        self._charger_snapshot()
        conn = database.get_db()
        requete = (
            "SELECT id, nom, prenom, categorie, classe, actif, pronote_id, "
            "date_naissance FROM personnes ORDER BY id"
        )
        avant = [tuple(r) for r in conn.execute(requete).fetchall()]
        # Une personne sans fiche laissée telle quelle reste hors du lot.
        self.client.post(
            "/api/correspondance-annuaire/decision",
            json={"personne_id": self.ids["absent"],
                  "action": "laisser_tel_quel"},
        )
        reponse = self.client.post(
            "/api/correspondance-annuaire/confirmer-liens-surs", json={}
        )
        self.assertEqual(reponse.status_code, 200, reponse.data)
        data = reponse.get_json()["data"]
        self.assertEqual(data["confirmation"]["confirmes"], 7)
        # Reste 1 \u00e0 confirmer (dupont, Pronote), 3 ambigu\u00ebs et
        # 2 personnes sans fiche \u00e0 rattacher (la 3e est laiss\u00e9e telle quelle).
        self.assertEqual(data["confirmation"]["restant_a_trancher"], 6)
        self.assertEqual(data["liens_surs"], 0)
        compteurs = data["compteurs"]
        self.assertEqual(compteurs["reliees"], 7)
        self.assertEqual(compteurs["a_confirmer"], 1)
        self.assertEqual(compteurs["ambigues"], 3)
        self.assertEqual(compteurs["sans_fiche"], 3)
        self.assertEqual(compteurs["sans_fiche_laisses"], 1)
        self.assertEqual(compteurs["sans_fiche_a_rattacher"], 2)

        alpha = self._entree(data, "alpha")
        self.assertEqual(alpha["statut"], "relie")
        self.assertEqual(alpha["fiche"]["id"], "h-0001")
        self.assertEqual(alpha["lien_annuaire_id"], "h-0001")
        self.assertEqual(self._entree(data, "petit")["fiche"]["id"], "h-0009")
        self.assertEqual(self._entree(data, "zeta")["statut"], "relie")
        self.assertEqual(self._entree(data, "zeta")["fiche"]["id"], "h-0012")

        # Les cas ambigus restent intacts, avec leurs candidats.
        gamma = self._entree(data, "gamma")
        self.assertEqual(gamma["statut"], "ambigu")
        self.assertEqual({c["id"] for c in gamma["candidats"]},
                         {"h-0003", "h-0004"})
        self.assertEqual(self._entree(data, "durand")["statut"], "ambigu")
        self.assertEqual(self._entree(data, "martin")["statut"], "ambigu")
        # Les cas sans fiche et laissés tels quels restent ignorés.
        absent = self._entree(data, "absent")
        self.assertEqual(absent["statut"], "sans_fiche")
        self.assertTrue(absent["laisse_tel_quel"])
        # L'identifiant Pronote au nom divergent reste à confirmer.
        dupont = self._entree(data, "dupont")
        self.assertEqual(dupont["statut"], "a_confirmer")
        self.assertEqual(dupont["motif"], "pronote_id")

        chemin = Path(self._tmpdir) / corr.TABLE_FILENAME
        table = json.loads(chemin.read_text(encoding="utf-8"))
        self.assertEqual(len(table["liens"]), 7)
        self.assertNotIn(str(self.ids["absent"]), table["liens"])
        self.assertNotIn(str(self.ids["gamma"]), table["liens"])
        self.assertEqual(table["historique"][-1]["action"],
                         "confirmer_liens_surs")
        self.assertEqual(table["historique"][-1]["nombre"], 7)
        for cle in ("alpha", "beta", "epsilon", "petit", "moreau", "eta",
                    "zeta"):
            with self.subTest(cle=cle):
                lien = table["liens"][str(self.ids[cle])]
                self.assertEqual(lien["historique"][-1]["action"], "rattacher")
                self.assertTrue(lien["confirme_le"])
        self.assertEqual(
            data["table"]["historique_recent"][0]["libelle_action"],
            "Liens s\u00fbrs confirm\u00e9s en lot",
        )

        # Second appel : rien de plus à confirmer.
        reponse = self.client.post(
            "/api/correspondance-annuaire/confirmer-liens-surs", json={}
        )
        self.assertEqual(
            reponse.get_json()["data"]["confirmation"]["confirmes"], 0
        )

        # Chaque lien reste détachable un par un.
        reponse = self.client.post(
            "/api/correspondance-annuaire/decision",
            json={"personne_id": self.ids["alpha"], "action": "detacher"},
        )
        self.assertEqual(reponse.status_code, 200, reponse.data)
        etat = reponse.get_json()["data"]
        self.assertEqual(etat["compteurs"]["reliees"], 6)
        self.assertEqual(self._entree(etat, "alpha")["statut"], "a_confirmer")
        self.assertEqual(etat["liens_surs"], 1)

        # La base PretGo n'a jamais été modifiée par la confirmation.
        apres = [tuple(r) for r in conn.execute(requete).fetchall()]
        self.assertEqual(apres, avant)

    def test_confirmer_liens_surs_refuse_si_classements_indisponibles(self):
        self._charger_snapshot()
        corr.reinitialiser_cache_classements()
        chemin = Path(self._tmpdir) / corr.TABLE_FILENAME
        avant = chemin.read_bytes() if chemin.exists() else None
        env = {"FABHOME_URL": "http://fabhome.test:3101",
               "PRETGO_API_TOKEN": "jeton-test"}
        with patch.dict(os.environ, env), patch.object(
            corr, "urlopen", side_effect=URLError("refused")
        ):
            reponse = self.client.post(
                "/api/correspondance-annuaire/confirmer-liens-surs", json={}
            )
        self.assertEqual(reponse.status_code, 503, reponse.data)
        self.assertIn("indisponibles", reponse.get_json()["error"])
        apres = chemin.read_bytes() if chemin.exists() else None
        self.assertEqual(apres, avant)
        corr.reinitialiser_cache_classements()

    def test_confirmer_liens_surs_sans_snapshot_refuse(self):
        reponse = self.client.post(
            "/api/correspondance-annuaire/confirmer-liens-surs", json={}
        )
        self.assertEqual(reponse.status_code, 400)
        self.assertIn("Chargez l'Annuaire d'abord", reponse.get_json()["error"])
        self.assertFalse((Path(self._tmpdir) / corr.TABLE_FILENAME).exists())

    def test_reinitialiser_liens_locaux_et_recuperation_corrompue(self):
        self._charger_snapshot()
        self.client.post(
            "/api/correspondance-annuaire/decision",
            json={"personne_id": self.ids["alpha"], "action": "rattacher",
                  "annuaire_id": "h-0001"},
        )
        self.client.post(
            "/api/correspondance-annuaire/decision",
            json={"personne_id": self.ids["absent"],
                  "action": "laisser_tel_quel"},
        )
        reponse = self.client.post(
            "/api/correspondance-annuaire/reinitialiser", json={}
        )
        self.assertEqual(reponse.status_code, 200, reponse.data)
        etat = reponse.get_json()["data"]
        self.assertEqual(etat["compteurs"]["reliees"], 0)
        self.assertEqual(etat["compteurs"]["a_confirmer"], 8)
        self.assertEqual(etat["compteurs"]["sans_fiche_laisses"], 0)
        self.assertEqual(etat["table"]["liens_enregistres"], 0)
        self.assertEqual(etat["table"]["historique"], 0)
        self.assertTrue(etat["snapshot"]["present"])

        # Un fichier local corrompu se répare depuis l'interface.
        chemin = Path(self._tmpdir) / corr.TABLE_FILENAME
        chemin.write_text("{ pas du json", encoding="utf-8")
        self.assertEqual(
            self.client.get("/api/correspondance-annuaire/etat").status_code,
            400,
        )
        reponse = self.client.post(
            "/api/correspondance-annuaire/reinitialiser", json={}
        )
        self.assertEqual(reponse.status_code, 200, reponse.data)
        self.assertEqual(
            self.client.get("/api/correspondance-annuaire/etat").status_code,
            200,
        )

    def test_sauvegarde_et_restauration_fichiers_correspondance(self):
        import zipfile
        from unittest import mock

        import utils

        self._charger_snapshot()
        self.client.post(
            "/api/correspondance-annuaire/decision",
            json={"personne_id": self.ids["alpha"], "action": "rattacher",
                  "annuaire_id": "h-0001"},
        )
        sauvegardes = Path(self._tmpdir) / "sauvegardes_test"
        uploads = Path(self._tmpdir) / "uploads_test"
        documents = Path(self._tmpdir) / "documents_test"
        uploads.mkdir(exist_ok=True)
        documents.mkdir(exist_ok=True)
        with mock.patch.object(utils, "DATABASE_PATH", database.DATABASE_PATH), \
                mock.patch.object(utils, "UPLOAD_FOLDER", str(uploads)), \
                mock.patch.object(utils, "DOCUMENTS_DIR", str(documents)):
            succes, message, archive = utils.effectuer_backup(str(sauvegardes))
        self.assertTrue(succes, message)
        with zipfile.ZipFile(archive) as zf:
            noms = set(zf.namelist())
            self.assertIn("correspondance/correspondance_annuaire.json", noms)
            self.assertIn("correspondance/annuaire_snapshot.json", noms)

        restauration = Path(self._tmpdir) / "restauration_test"
        restauration.mkdir(exist_ok=True)
        with zipfile.ZipFile(archive) as zf:
            corr.restaurer_fichiers_depuis_archive(zf, str(restauration))
        self.assertEqual(
            (restauration / corr.TABLE_FILENAME).read_text(encoding="utf-8"),
            (Path(self._tmpdir) / corr.TABLE_FILENAME).read_text(encoding="utf-8"),
        )
        self.assertTrue((restauration / corr.SNAPSHOT_FILENAME).exists())

        # Une archive plus ancienne, sans ces fichiers, retire les fichiers
        # locaux pour ne pas réappliquer d'anciens liens à la base restaurée.
        ancienne = Path(self._tmpdir) / "ancienne.pretgo"
        with zipfile.ZipFile(ancienne, "w") as zf:
            zf.writestr("gestion_prets.db", b"ancienne-base")
        with zipfile.ZipFile(ancienne) as zf:
            corr.restaurer_fichiers_depuis_archive(zf, str(restauration))
        self.assertFalse((restauration / corr.TABLE_FILENAME).exists())
        self.assertFalse((restauration / corr.SNAPSHOT_FILENAME).exists())

    def test_decisions_refusees(self):
        self._charger_snapshot()
        cas = [
            ({"personne_id": 999999, "action": "rattacher", "annuaire_id": "h-0001"}, 404),
            ({"personne_id": self.ids["alpha"], "action": "rattacher",
              "annuaire_id": "abc"}, 400),
            ({"personne_id": self.ids["alpha"], "action": "rattacher",
              "annuaire_id": "h-9999"}, 400),
            ({"personne_id": self.ids["beta"], "action": "detacher"}, 400),
            ({"personne_id": self.ids["alpha"], "action": "inconnue"}, 400),
            ({"personne_id": "x", "action": "detacher"}, 400),
        ]
        for payload, code in cas:
            with self.subTest(payload=payload):
                reponse = self.client.post(
                    "/api/correspondance-annuaire/decision", json=payload
                )
                self.assertEqual(reponse.status_code, code, reponse.data)

        self.client.post(
            "/api/correspondance-annuaire/decision",
            json={"personne_id": self.ids["alpha"], "action": "rattacher",
                  "annuaire_id": "h-0001"},
        )
        reponse = self.client.post(
            "/api/correspondance-annuaire/decision",
            json={"personne_id": self.ids["alpha"], "action": "laisser_tel_quel"},
        )
        self.assertEqual(reponse.status_code, 400)
        self.assertIn("détachez le lien", reponse.get_json()["error"])

        # Une archive doublon d'une active est refusée comme cible manuelle.
        doublon = {
            "id": "h-0099", "nom": "Alpha", "prenom": "Test",
            "type_code": "eleve", "type_libelle": "Élève", "statut": "archive",
        }
        self._charger_snapshot(FICHES + [doublon])
        refus = self.client.post(
            "/api/correspondance-annuaire/decision",
            json={"personne_id": self.ids["beta"], "action": "rattacher",
                  "annuaire_id": "h-0099"},
        )
        self.assertEqual(refus.status_code, 400, refus.data)
        self.assertIn("doublon", refus.get_json()["error"])

        for contenu in ("", "pas du json", '{"humains": []}'):
            with self.subTest(contenu=contenu):
                reponse = self.client.post(
                    "/api/correspondance-annuaire/snapshot",
                    json={"nom_fichier": "x.csv", "contenu": contenu},
                )
                self.assertEqual(reponse.status_code, 400, reponse.data)

    def test_mise_a_jour_depuis_fabhome(self):
        appels = []

        def faux_urlopen(requete, timeout=None):
            appels.append(requete)
            return _FakeReponse(_snapshot_json().encode("utf-8"))

        env = {"FABHOME_URL": "http://fabhome.test:3101",
               "PRETGO_API_TOKEN": "jeton-test"}
        with patch.dict(os.environ, env), patch.object(
            corr, "urlopen", side_effect=faux_urlopen
        ):
            reponse = self.client.post(
                "/api/correspondance-annuaire/mettre-a-jour", json={}
            )
        self.assertEqual(reponse.status_code, 200, reponse.data)
        data = reponse.get_json()["data"]
        self.assertEqual(data["snapshot"]["actifs"], 12)
        self.assertEqual(data["snapshot"]["archivees"], 1)
        self.assertEqual(data["snapshot"]["source"], "fabhome")
        self.assertEqual(data["rafraichissement"]["ignorees"], 1)
        self.assertEqual(self._entree(data, "alpha")["statut"], "a_confirmer")
        self.assertEqual(self._entree(data, "gamma")["statut"], "ambigu")
        self.assertEqual(self._entree(data, "absent")["statut"], "sans_fiche")
        self.assertEqual(len(appels), 1)
        self.assertEqual(
            appels[0].full_url,
            "http://fabhome.test:3101/api/annuaire/humains",
        )
        self.assertEqual(appels[0].get_header("X-fabsuite-token"), "jeton-test")

    def test_mise_a_jour_fabhome_indisponible_conserve_snapshot(self):
        self._charger_snapshot()
        snapshot_path = Path(self._tmpdir) / corr.SNAPSHOT_FILENAME
        avant = snapshot_path.read_bytes()
        env = {"FABHOME_URL": "http://fabhome.test:3101",
               "PRETGO_API_TOKEN": "jeton-test"}
        with patch.dict(os.environ, env), patch.object(
            corr, "urlopen", side_effect=URLError("refused")
        ):
            reponse = self.client.post(
                "/api/correspondance-annuaire/mettre-a-jour", json={}
            )
        self.assertEqual(reponse.status_code, 502)
        message = reponse.get_json()["error"]
        self.assertIn("FabHome ne répond pas", message)
        self.assertIn("conservé", message)
        self.assertEqual(snapshot_path.read_bytes(), avant)
        etat = self.client.get("/api/correspondance-annuaire/etat").get_json()["data"]
        self.assertEqual(etat["snapshot"]["actifs"], 12)

    def test_mise_a_jour_jeton_refuse_conserve_snapshot(self):
        self._charger_snapshot()
        env = {"FABHOME_URL": "http://fabhome.test:3101",
               "PRETGO_API_TOKEN": "mauvais-jeton"}
        erreur = HTTPError(
            "http://fabhome.test:3101/api/annuaire/humains", 401,
            "Unauthorized", {}, None,
        )
        with patch.dict(os.environ, env), patch.object(
            corr, "urlopen", side_effect=erreur
        ):
            reponse = self.client.post(
                "/api/correspondance-annuaire/mettre-a-jour", json={}
            )
        self.assertEqual(reponse.status_code, 502)
        message = reponse.get_json()["error"]
        self.assertIn("refusé l'accès", message)
        self.assertIn("conservé", message)
        etat = self.client.get("/api/correspondance-annuaire/etat").get_json()["data"]
        self.assertEqual(etat["snapshot"]["actifs"], 12)

    def test_snapshot_csv_via_api(self):
        reponse = self.client.post(
            "/api/correspondance-annuaire/snapshot",
            json={"nom_fichier": "annuaire.csv", "contenu": CSV_FICHIER},
        )
        self.assertEqual(reponse.status_code, 200, reponse.data)
        etat = reponse.get_json()["data"]
        self.assertEqual(etat["snapshot"]["actifs"], 2)
        self.assertEqual(etat["snapshot"]["archivees"], 1)
        self.assertEqual(etat["ignorees"], 1)
        self.assertEqual(etat["snapshot"]["nom_fichier"], "annuaire.csv")
        self.assertEqual(etat["compteurs"]["sans_fiche"], 14)

    def test_mise_a_jour_bascule_sur_candidat_suivant(self):
        appels = []

        def faux_urlopen(requete, timeout=None):
            appels.append(requete.full_url)
            if len(appels) == 1:
                raise HTTPError(requete.full_url, 404, "Not Found", {}, None)
            return _FakeReponse(_snapshot_json().encode("utf-8"))

        env = {
            "FABHOME_OIDC_REDIRECT_URL": "http://externe.test:3101/oidc/callback",
            "FABSUITE_LOCAL_IP": "10.0.0.5",
            "FABHOME_PORT": "3101",
            "PRETGO_API_TOKEN": "jeton-test",
        }
        with patch.dict(os.environ, env), patch.object(
            corr, "urlopen", side_effect=faux_urlopen
        ):
            reponse = self.client.post(
                "/api/correspondance-annuaire/mettre-a-jour", json={}
            )
        self.assertEqual(reponse.status_code, 200, reponse.data)
        self.assertEqual(
            appels,
            [
                "http://externe.test:3101/api/annuaire/humains",
                "http://10.0.0.5:3101/api/annuaire/humains",
            ],
        )

    def test_snapshot_rafraichi_signale_une_fiche_disparue(self):
        self._charger_snapshot()
        self.client.post(
            "/api/correspondance-annuaire/decision",
            json={"personne_id": self.ids["eta"], "action": "rattacher",
                  "annuaire_id": "h-0013"},
        )
        self.client.post(
            "/api/correspondance-annuaire/decision",
            json={"personne_id": self.ids["alpha"], "action": "rattacher",
                  "annuaire_id": "h-0001"},
        )
        sans_eta = [f for f in FICHES if f["id"] != "h-0013"]
        etat = self._charger_snapshot(sans_eta)
        self.assertEqual(etat["compteurs"]["reliees"], 1)
        eta = self._entree(etat, "eta")
        self.assertEqual(eta["statut"], "a_confirmer")
        self.assertEqual(eta["motif"], "fiche_disparue")
        self.assertEqual(eta["ancien_annuaire_id"], "h-0013")
        self.assertEqual(eta["lien_annuaire_id"], "h-0013")
        self.assertEqual(self._entree(etat, "alpha")["statut"], "relie")

        # Détacher l'ancien lien reste possible malgré la fiche disparue.
        reponse = self.client.post(
            "/api/correspondance-annuaire/decision",
            json={"personne_id": self.ids["eta"], "action": "detacher"},
        )
        self.assertEqual(reponse.status_code, 200, reponse.data)
        etat = reponse.get_json()["data"]
        self.assertEqual(self._entree(etat, "eta")["statut"], "sans_fiche")

    def test_table_locale_corrompue_refusee(self):
        (Path(self._tmpdir) / corr.TABLE_FILENAME).write_text(
            "{ pas du json", encoding="utf-8"
        )
        reponse = self.client.get("/api/correspondance-annuaire/etat")
        self.assertEqual(reponse.status_code, 400, reponse.data)

    # ── Recherche, écran, badges et intégrations ───────────────

    def test_recherche_fiche_et_badges_personne_pret(self):
        self._charger_snapshot()
        reponse = self.client.get("/api/correspondance-annuaire/annuaire?q=Alpha")
        self.assertEqual(reponse.status_code, 200, reponse.data)
        resultats = reponse.get_json()["data"]["resultats"]
        self.assertEqual(len(resultats), 1)
        self.assertEqual(resultats[0]["id"], "h-0001")
        self.assertEqual(resultats[0]["nom_complet"], "Test Alpha")

        par_id = self.client.get(
            "/api/correspondance-annuaire/annuaire?q=h-0007"
        ).get_json()["data"]["resultats"]
        self.assertEqual([r["id"] for r in par_id], ["h-0007"])
        aucun = self.client.get(
            "/api/correspondance-annuaire/annuaire?q=PersonneInexistante"
        ).get_json()["data"]["resultats"]
        self.assertEqual(aucun, [])

        # Liens de navigation et pastille de rattachement.
        personnes = self.client.get("/personnes").get_data(as_text=True)
        self.assertIn("Correspondance Annuaire", personnes)
        self.assertIn("fs-rattachement", personnes)
        self.assertIn("Sans fiche", personnes)
        accueil = self.client.get("/").get_data(as_text=True)
        self.assertIn("Correspondance Annuaire", accueil)

        fiche_personne = "/personnes?q=Absent"
        avant = self.client.get(fiche_personne).get_data(as_text=True)
        self.assertIn("fs-rattachement--sans_fiche", avant)
        self.assertIn("Sans fiche", avant)

        conn = database.get_db()
        try:
            curseur = conn.execute(
                "INSERT INTO prets (personne_id, descriptif_objets, date_emprunt, "
                "duree_pret_jours, type_duree) VALUES (?, ?, ?, ?, ?)",
                (self.ids["absent"], "Vidéoprojecteur test", "2026-12-22 10:00:00",
                 7, "defaut"),
            )
            pret_id = curseur.lastrowid
            conn.commit()
        finally:
            conn.close()
        avant_pret = self.client.get(f"/pret/{pret_id}")
        self.assertEqual(avant_pret.status_code, 200)
        self.assertIn("À rattacher", avant_pret.get_data(as_text=True))

        self.client.post(
            "/api/correspondance-annuaire/decision",
            json={"personne_id": self.ids["absent"], "action": "laisser_tel_quel"},
        )
        apres = self.client.get(fiche_personne).get_data(as_text=True)
        self.assertIn("fs-rattachement--sans_fiche", apres)
        self.assertNotIn("À rattacher", apres)
        apres_pret = self.client.get(f"/pret/{pret_id}").get_data(as_text=True)
        self.assertNotIn("À rattacher", apres_pret)

    # ── Pastilles de rattachement et filtre actifs ────────────

    def test_liste_filtree_actifs_sans_fiche_lecture_seule(self):
        etat = self._charger_snapshot()
        attendus = [
            e for e in etat["entrees"]
            if e.get("actif") and e.get("statut") != "relie"
        ]
        self.assertEqual(etat["compteurs"]["sans_fiche_actifs"], len(attendus))
        self.assertEqual(etat["compteurs"]["sans_fiche_actifs"], 13)
        self.assertTrue(all(e["actif"] for e in attendus))

        conn = database.get_db()
        try:
            avant = [tuple(r) for r in conn.execute(
                "SELECT id, nom, prenom, actif, annuaire_id FROM personnes ORDER BY id"
            ).fetchall()]
        finally:
            conn.close()
        page = self.client.get("/correspondance-annuaire")
        self.assertEqual(page.status_code, 200)
        html = page.get_data(as_text=True)
        self.assertIn('data-filtre="actifs_sans_fiche"', html)
        self.assertIn('id="corrTabActifsSansFiche"', html)
        self.assertIn("aucune fiche n'est créée automatiquement", html)
        self.assertIn("aucune personne n'est archivée automatiquement", html)
        self.assertIn("un administrateur tranche", html)
        # La liste filtrée ne modifie ni les personnes ni l'Annuaire.
        self.client.get("/api/correspondance-annuaire/etat")
        conn = database.get_db()
        try:
            apres = [tuple(r) for r in conn.execute(
                "SELECT id, nom, prenom, actif, annuaire_id FROM personnes ORDER BY id"
            ).fetchall()]
        finally:
            conn.close()
        self.assertEqual(avant, apres)

    def test_indicateur_trois_etats_archive_ambigu(self):
        relie = corr.indicateur_rattachement({
            "statut": "relie", "annuaire_id": "h-0001", "actif": True,
            "fiche": {"id": "h-0001", "statut": "actif"},
        })
        self.assertEqual((relie["etat"], relie["emoji"], relie["libelle"]),
                         ("relie", "✅", "Relié"))
        self.assertFalse(relie["est_archive"])

        archive = corr.indicateur_rattachement({
            "statut": "relie", "annuaire_id": "h-0012", "actif": True,
            "fiche": {"id": "h-0012", "statut": "archive"},
        })
        self.assertEqual((archive["etat"], archive["emoji"], archive["libelle"]),
                         ("a_confirmer", "🟡", "À confirmer"))
        self.assertTrue(archive["est_archive"])
        self.assertIn("archivée", archive["detail"])

        candidat_archive = corr.indicateur_rattachement({
            "statut": "a_confirmer", "actif": True,
            "candidats": [{"id": "h-0012", "est_archive": True}],
        })
        self.assertEqual(candidat_archive["etat"], "a_confirmer")
        self.assertTrue(candidat_archive["est_archive"])
        self.assertIn("archivée", candidat_archive["detail"])

        divergence = corr.indicateur_rattachement({
            "statut": "a_confirmer", "actif": True,
            "divergence_nom": True, "candidats": [{"id": "h-0006"}],
        })
        self.assertEqual(divergence["etat"], "a_confirmer")
        self.assertIn("divergence de nom", divergence["detail"])

        ambigu = corr.indicateur_rattachement({
            "statut": "ambigu", "actif": True,
            "candidats": [{"id": "h-0003"}, {"id": "h-0004"}],
        })
        self.assertEqual((ambigu["etat"], ambigu["emoji"]),
                         ("a_confirmer", "🟡"))
        self.assertIn("Plusieurs candidats", ambigu["detail"])

        sans_fiche = corr.indicateur_rattachement({
            "statut": "sans_fiche", "actif": True,
        })
        self.assertEqual((sans_fiche["etat"], sans_fiche["emoji"],
                          sans_fiche["libelle"]),
                         ("sans_fiche", "❌", "Sans fiche"))

    def test_filtre_actifs_session_compteurs_sans_ecriture(self):
        self._charger_snapshot()
        conn = database.get_db()
        try:
            personnes_avant = [tuple(r) for r in conn.execute(
                "SELECT id, nom, prenom, categorie, actif FROM personnes ORDER BY id"
            ).fetchall()]
        finally:
            conn.close()

        tableau = Path(self._tmpdir) / corr.TABLE_FILENAME
        self.assertFalse(tableau.exists())
        tous = self.client.get("/api/correspondance-annuaire/etat").get_json()["data"]
        self.assertEqual(len(tous["entrees"]), 14)
        self.assertEqual(tous["compteurs"]["total"], 14)
        self.assertEqual(tous["compteurs"]["actifs"], 13)
        self.assertEqual(tous["compteurs"]["inactifs"], 1)
        self.assertEqual(tous["compteurs"]["sans_fiche"], 3)
        self.assertEqual(tous["filtre"], {
            "actifs_seulement": False, "total_tous": 14, "total_actifs": 13,
        })
        self.assertIn(self.ids["delta"],
                      [e["personne_id"] for e in tous["entrees"]])

        reponse = self.client.post(
            "/api/correspondance-annuaire/filtre",
            json={"actifs_seulement": True},
        )
        self.assertEqual(reponse.status_code, 200, reponse.data)
        actifs = reponse.get_json()["data"]
        self.assertEqual(actifs["filtre"], {
            "actifs_seulement": True, "total_tous": 14, "total_actifs": 13,
        })
        self.assertEqual(len(actifs["entrees"]), 13)
        self.assertTrue(all(e["actif"] for e in actifs["entrees"]))
        self.assertNotIn(self.ids["delta"],
                         [e["personne_id"] for e in actifs["entrees"]])
        self.assertEqual(actifs["compteurs"]["total"], 13)
        self.assertEqual(actifs["compteurs"]["actifs"], 13)
        self.assertEqual(actifs["compteurs"]["inactifs"], 0)
        self.assertEqual(actifs["compteurs"]["sans_fiche"], 2)
        self.assertEqual(actifs["compteurs"]["a_confirmer"], 8)
        self.assertEqual(actifs["compteurs"]["ambigues"], 3)

        # Le choix est conservé dans la session, sans écriture ni table.
        session = self.client.get("/api/correspondance-annuaire/etat").get_json()["data"]
        self.assertEqual(len(session["entrees"]), 13)
        self.assertTrue(session["filtre"]["actifs_seulement"])
        lecture_tous = self.client.get(
            "/api/correspondance-annuaire/etat?actifs=0"
        ).get_json()["data"]
        self.assertEqual(len(lecture_tous["entrees"]), 14)
        self.assertFalse(lecture_tous["filtre"]["actifs_seulement"])
        # La lecture avec ?actifs=0 ne modifie pas la session.
        self.assertTrue(self.client.get(
            "/api/correspondance-annuaire/etat"
        ).get_json()["data"]["filtre"]["actifs_seulement"])
        self.assertFalse(tableau.exists())

        # La page accepte ?actifs= et mémorise le choix.
        page = self.client.get("/correspondance-annuaire?actifs=1")
        self.assertEqual(page.status_code, 200)
        html = page.get_data(as_text=True)
        self.assertIn("Comptes actifs seulement", html)
        self.assertIn("corrActifsNb", html)
        self.assertTrue(self.client.get(
            "/api/correspondance-annuaire/etat"
        ).get_json()["data"]["filtre"]["actifs_seulement"])

        retour = self.client.post(
            "/api/correspondance-annuaire/filtre",
            json={"actifs_seulement": False},
        ).get_json()["data"]
        self.assertEqual(len(retour["entrees"]), 14)
        self.assertFalse(tableau.exists())
        conn = database.get_db()
        try:
            personnes_apres = [tuple(r) for r in conn.execute(
                "SELECT id, nom, prenom, categorie, actif FROM personnes ORDER BY id"
            ).fetchall()]
        finally:
            conn.close()
        self.assertEqual(personnes_apres, personnes_avant)

        refus = self.client.post(
            "/api/correspondance-annuaire/filtre", json={"actifs_seulement": 1}
        )
        self.assertEqual(refus.status_code, 400)

    def test_pastilles_liste_fiche_liens_et_inactif_gris(self):
        self._charger_snapshot()
        for payload in (
            {"personne_id": self.ids["alpha"], "action": "rattacher",
             "annuaire_id": "h-0001"},
            {"personne_id": self.ids["zeta"], "action": "rattacher",
             "annuaire_id": "h-0012"},
        ):
            reponse = self.client.post(
                "/api/correspondance-annuaire/decision", json=payload,
            )
            self.assertEqual(reponse.status_code, 200, reponse.data)

        with patch.object(corr, "adresses_fabhome",
                          return_value=["http://fabhome.test:3101"]):
            personnes = self.client.get("/personnes").get_data(as_text=True)
            historique = self.client.get(
                f"/personnes/historique/{self.ids['alpha']}"
            ).get_data(as_text=True)

        self.assertEqual(personnes.count('<a class="fs-rattachement'), 13)
        self.assertIn("fs-rattachement--relie", personnes)
        self.assertIn("Relié", personnes)
        self.assertIn("fs-rattachement--a_confirmer", personnes)
        self.assertIn("À confirmer", personnes)
        self.assertIn("fs-rattachement--sans_fiche", personnes)
        self.assertIn("Sans fiche", personnes)
        self.assertNotIn("fs-rattachement--inactif", personnes)
        # Toutes les pastilles de la consultation mènent à la correspondance.
        self.assertIn("/correspondance-annuaire?q=", personnes)
        self.assertNotIn("http://fabhome.test:3101/annuaire/personne/",
                         personnes)
        self.assertIn(f"personne_id={self.ids['absent']}", personnes)
        self.assertIn("actifs=1", personnes)

        # Lien vers l'écran de correspondance avec le compte sélectionné.
        page = self.client.get(
            f"/correspondance-annuaire?personne_id={self.ids['absent']}"
            "&q=Test+Absent&actifs=0"
        )
        self.assertEqual(page.status_code, 200)
        self.assertIn("personneSelectionnee", page.get_data(as_text=True))
        self.assertIn("Effacer la sélection", page.get_data(as_text=True))

        self.assertIn("fs-rattachement--relie", historique)
        self.assertIn("/correspondance-annuaire?q=", historique)
        self.assertIn(f"personne_id={self.ids['alpha']}", historique)

    def test_compteurs_effectifs_endpoint_et_droits(self):
        self._charger_snapshot()
        corr.reinitialiser_cache_classements()
        classements = {
            f"pretgo:{self.ids['alpha']}": {
                "regle_id": 1, "regle_nom": "Règle ignorer",
                "action": "ignorer", "action_libelle": "Ignorer",
            },
        }
        env = {"PRETGO_API_TOKEN": "jeton-compteurs"}
        with patch.dict(os.environ, env):
            self.assertEqual(
                self.client.get("/api/fabsuite/compteurs-correspondance").status_code,
                401,
            )
            with patch.object(corr, "recuperer_classements_fabhome",
                              return_value=classements):
                reponse = self.client.get(
                    "/api/fabsuite/compteurs-correspondance?fresh=1",
                    headers={"X-FabSuite-Token": "jeton-compteurs"},
                )
            self.assertEqual(reponse.status_code, 200, reponse.data)
            donnees = reponse.get_json()
            self.assertEqual(donnees["compteurs"]["ignores"], 1)
            self.assertTrue(donnees["snapshot_present"])
            with patch.object(corr, "recuperer_classements_fabhome",
                              return_value=classements):
                etat = self.client.get(
                    "/api/correspondance-annuaire/etat"
                ).get_json()["data"]
            alpha = self._entree(etat, "alpha")
            self.assertEqual(alpha["statut"], "ignore")
            self.assertEqual(alpha["indicateur"]["libelle"], "Ignoré")
            # Retour arrière immédiat quand la règle est désactivée.
            with patch.object(corr, "recuperer_classements_fabhome",
                              return_value={}):
                etat_normal = self.client.get(
                    "/api/correspondance-annuaire/etat"
                ).get_json()["data"]
            alpha_normal = self._entree(etat_normal, "alpha")
            self.assertEqual(alpha_normal["statut"], "a_confirmer")
            self.assertEqual(etat_normal["compteurs"]["ignores"], 0)
            page = self.client.get("/correspondance-annuaire").get_data(as_text=True)
            self.assertIn("Ignorés", page)
            self.assertIn("Techniques / tests", page)

    def test_classements_regles_tri_affiches_et_endpoint_inter_apps(self):
        self._charger_snapshot()
        corr.reinitialiser_cache_classements()
        classements = {
            f"pretgo:{self.ids['alpha']}": {
                "regle_id": 4, "regle_nom": "Règle test Alpha",
                "action": "a_rattacher", "action_libelle": "À rattacher",
            },
            "fiche:h-0012": {
                "regle_id": 1, "regle_nom": "Règle préfixe",
                "action": "copie_secondaire", "action_libelle": "Copie secondaire",
            },
        }
        with patch.object(corr, "recuperer_classements_fabhome",
                          return_value=classements):
            etat = self.client.get(
                "/api/correspondance-annuaire/etat"
            ).get_json()["data"]
            alpha = self._entree(etat, "alpha")
            self.assertEqual(alpha["classement"]["regle_nom"], "Règle test Alpha")
            self.assertEqual(alpha["classement"]["action"], "a_rattacher")
            self.assertEqual(alpha["indicateur"]["regle_nom"], "Règle test Alpha")
            self.assertIn("Règle : Règle test Alpha", alpha["indicateur"]["titre"])
            zeta = self._entree(etat, "zeta")
            self.assertEqual(zeta["annuaire_id"], "h-0012")
            self.assertEqual(zeta["classement"]["regle_nom"], "Règle préfixe")

            personnes = self.client.get("/personnes").get_data(as_text=True)
            self.assertIn('data-regle="Règle test Alpha"', personnes)
            self.assertIn("fs-rattachement-regle", personnes)
            self.assertIn("⚖️", personnes)
            self.assertIn("Règle : Règle test Alpha", personnes)
            page = self.client.get("/correspondance-annuaire").get_data(as_text=True)
            self.assertIn("corr-regle-tri", page)
            self.assertIn("⚖️ Règle :", page)

        # Endpoint inter-apps en lecture seule : jeton obligatoire, champs limités.
        env = {"PRETGO_API_TOKEN": "jeton-inter-apps"}
        with patch.dict(os.environ, env):
            self.assertEqual(
                self.client.get("/api/fabsuite/comptes-annuaire").status_code,
                401,
            )
            refus = self.client.get(
                "/api/fabsuite/comptes-annuaire",
                headers={"X-FabSuite-Token": "mauvais"},
            )
            self.assertEqual(refus.status_code, 401)
            reponse = self.client.get(
                "/api/fabsuite/comptes-annuaire",
                headers={"X-FabSuite-Token": "jeton-inter-apps"},
            )
        self.assertEqual(reponse.status_code, 200, reponse.data)
        data = reponse.get_json()
        self.assertTrue(data["snapshot_present"])
        un = next(c for c in data["comptes"] if c["id"] == self.ids["alpha"])
        self.assertEqual(set(un), {
            "id", "nom", "prenom", "categorie", "classe", "actif",
            "pret_en_cours", "derniere_activite",
            "situation", "fiche_archivee",
        })
        self.assertNotIn("pronote_id", json.dumps(data))
        self.assertNotIn("date_naissance", json.dumps(data))

    def test_comptes_annuaire_expose_activite_pour_ancien_compte(self):
        self._charger_snapshot()
        conn = database.get_db()
        try:
            conn.execute(
                "UPDATE personnes SET date_creation=?, actif=0 WHERE id=?",
                ("2025-01-15 10:00:00", self.ids["alpha"]),
            )
            conn.execute(
                "INSERT INTO prets (personne_id, descriptif_objets, "
                "date_emprunt, date_retour, retour_confirme) "
                "VALUES (?, ?, ?, ?, 1)",
                (self.ids["alpha"], "Test", "2025-06-01 10:00:00",
                 "2025-06-02 09:00:00"),
            )
            conn.execute(
                "UPDATE personnes SET date_creation=?, actif=0 WHERE id=?",
                ("2025-01-15 10:00:00", self.ids["beta"]),
            )
            conn.execute(
                "INSERT INTO prets (personne_id, descriptif_objets, "
                "date_emprunt, retour_confirme) VALUES (?, ?, ?, 0)",
                (self.ids["beta"], "Test", "2025-07-01 10:00:00"),
            )
            conn.commit()
        finally:
            conn.close()
        with patch.dict(os.environ, {"PRETGO_API_TOKEN": "jeton-activite"}):
            reponse = self.client.get(
                "/api/fabsuite/comptes-annuaire",
                headers={"X-FabSuite-Token": "jeton-activite"},
            )
        self.assertEqual(reponse.status_code, 200, reponse.data)
        comptes = {c["id"]: c for c in reponse.get_json()["comptes"]}
        alpha = comptes[self.ids["alpha"]]
        self.assertFalse(alpha["actif"])
        self.assertFalse(alpha["pret_en_cours"])
        self.assertEqual(alpha["derniere_activite"], "2025-06-02")
        beta = comptes[self.ids["beta"]]
        self.assertEqual(beta["derniere_activite"], "2025-07-01")
        self.assertTrue(beta["pret_en_cours"])
        self.assertFalse(comptes[self.ids["gamma"]]["pret_en_cours"])

    def test_confirmer_liens_surs_respecte_filtre_actifs(self):
        self._ajouter("inactif_sur", "Unique", "Inactif", "personnel", actif=0)
        fiches = [{
            "id": "h-0100", "nom": "Unique", "prenom": "Inactif",
            "type_code": "personnel", "type_libelle": "Personnel",
            "classe": "", "date_naissance": "", "statut": "actif",
        }]
        self._charger_snapshot(fiches)
        tableau = Path(self._tmpdir) / corr.TABLE_FILENAME
        filtre = self.client.post(
            "/api/correspondance-annuaire/filtre",
            json={"actifs_seulement": True},
        ).get_json()["data"]
        self.assertEqual(filtre["liens_surs"], 0)
        self.assertNotIn(self.ids["inactif_sur"],
                         [e["personne_id"] for e in filtre["entrees"]])
        reponse = self.client.post(
            "/api/correspondance-annuaire/confirmer-liens-surs", json={}
        )
        self.assertEqual(reponse.status_code, 200, reponse.data)
        conf = reponse.get_json()["data"]["confirmation"]
        self.assertEqual(conf["confirmes"], 0)
        self.assertFalse(tableau.exists())

        tous = self.client.post(
            "/api/correspondance-annuaire/filtre",
            json={"actifs_seulement": False},
        ).get_json()["data"]
        self.assertEqual(tous["liens_surs"], 1)
        reponse = self.client.post(
            "/api/correspondance-annuaire/confirmer-liens-surs", json={}
        )
        self.assertEqual(reponse.status_code, 200, reponse.data)
        self.assertEqual(
            reponse.get_json()["data"]["confirmation"]["confirmes"], 1
        )
        self.assertTrue(tableau.exists())
        table = json.loads(tableau.read_text(encoding="utf-8"))
        self.assertIn(str(self.ids["inactif_sur"]), table["liens"])


class CorrespondanceCaracteresSpeciauxTests(unittest.TestCase):
    """Règle 2026-12-23 : ignorer les caractères spéciaux des noms/prénoms."""

    @staticmethod
    def _fiche(identifiant, nom, prenom, type_code="enseignant", statut="actif"):
        return {
            "id": identifiant, "nom": nom, "prenom": prenom,
            "type_code": type_code, "type_libelle": type_code,
            "statut": statut,
        }

    @staticmethod
    def _personne(nom_complet, categorie="enseignant", actif=True):
        return {
            "id": 1, "nom_complet": nom_complet,
            "categorie": categorie, "actif": actif,
        }

    def _classer(self, fiches, personne):
        normalisees, _ = corr.normaliser_fiches(fiches)
        return corr.classifier_personne(personne, corr.indexer_fiches(normalisees))

    def test_tokens_identite_ignore_caracteres_speciaux_et_chiffres(self):
        cas = {
            "_AGENOR": ["agenor"],
            "*JAUZE": ["jauze"],
            "@Jean#Luc": ["jean", "luc"],
            "LEROY_10": ["leroy"],
            "Élève-2": ["eleve"],
            "Marie_Claire": ["marie", "claire"],
        }
        for valeur, attendu in cas.items():
            with self.subTest(valeur=valeur):
                self.assertEqual(corr.tokens_identite(valeur), attendu)

    def test_compte_special_rapproche_archive_unique_a_confirmer(self):
        resultat = self._classer(
            [self._fiche("h-2582", "_AGENOR", "Laurent", statut="archive")],
            self._personne("Laurent AGENOR"),
        )
        self.assertEqual(resultat["statut"], "a_confirmer")
        self.assertEqual(resultat["motif"], "nom_unique")
        self.assertEqual(resultat["annuaire_id"], "h-2582")
        self.assertTrue(resultat["candidats"][0]["est_archive"])
        self.assertIn("archivée", resultat["candidats"][0]["libelle"])

    def test_caracteres_speciaux_des_deux_cotes(self):
        resultat = self._classer(
            [self._fiche("h-3001", "Dupont", "Marie", type_code="personnel")],
            self._personne("*DUPONT_10 @Marie", categorie="agent"),
        )
        self.assertEqual(resultat["statut"], "a_confirmer")
        self.assertEqual(resultat["annuaire_id"], "h-3001")

    def test_plusieurs_archives_apres_normalisation_restent_ambigues(self):
        resultat = self._classer(
            [
                self._fiche("h-4001", "_MARTIN", "Paul", statut="archive"),
                self._fiche("h-4002", "*MARTIN", "Paul", statut="archive"),
            ],
            self._personne("Paul MARTIN"),
        )
        self.assertEqual(resultat["statut"], "ambigu")
        self.assertEqual(resultat["motif"], "homonymie")
        self.assertEqual({c["id"] for c in resultat["candidats"]},
                         {"h-4001", "h-4002"})

    def test_fiche_active_prioritaire_sur_archive_doublon(self):
        fiches, _ = corr.normaliser_fiches([
            self._fiche("h-2710", "DORN", "Claire", statut="actif"),
            self._fiche("h-2639", "_DORN", "Claire", statut="archive"),
        ])
        index = corr.indexer_fiches(fiches)
        self.assertIn("h-2710", index["fiches"])
        self.assertNotIn("h-2639", index["fiches"])
        resultat = corr.classifier_personne(
            self._personne("Claire DORN"), index
        )
        self.assertEqual(resultat["statut"], "a_confirmer")
        self.assertEqual(resultat["annuaire_id"], "h-2710")
        self.assertEqual([c["id"] for c in resultat["candidats"]], ["h-2710"])
        self.assertFalse(resultat["candidats"][0]["est_archive"])

    def test_archive_categorie_incompatible_reste_sans_fiche(self):
        resultat = self._classer(
            [self._fiche("h-2621", "*JAUZE", "Théo", statut="archive")],
            self._personne("Théo JAUZE", categorie="eleve", actif=False),
        )
        self.assertEqual(resultat["statut"], "sans_fiche")
        self.assertEqual(resultat["motif"], "absent_annuaire")

    def test_snapshot_conserve_archivees_et_empreinte(self):
        fiches, _ = corr.normaliser_fiches([
            self._fiche("h-0001", "Alpha", "Test"),
            self._fiche("h-0002", "_AGENOR", "Laurent", statut="archive"),
        ])
        with tempfile.TemporaryDirectory(prefix="pretgo-snap-") as tmp:
            chemin = Path(tmp) / corr.SNAPSHOT_FILENAME
            corr.ecrire_snapshot(chemin, fiches, "test.json")
            complet = corr.lire_snapshot_complet(chemin)
        self.assertEqual(complet["actifs"], 1)
        self.assertEqual(complet["archivees"], 1)
        self.assertEqual(len(complet["fiches"]), 2)
        self.assertNotEqual(
            corr.empreinte_annuaire(fiches),
            corr.empreinte_annuaire([f for f in fiches if f["statut"] == "actif"]),
        )


class CorrespondanceActionsReglesTests(unittest.TestCase):
    """Actions effectives des règles de tri, priorité manuelle et retour arrière."""

    @staticmethod
    def _fiche(identifiant, nom, prenom, statut="actif"):
        return {
            "id": identifiant, "nom": nom, "prenom": prenom,
            "type_code": "enseignant", "type_libelle": "Enseignant",
            "classe": "", "statut": statut,
        }

    @staticmethod
    def _personne(identifiant, nom, prenom, actif=True, categorie="enseignant"):
        return {
            "id": identifiant, "nom": nom, "prenom": prenom,
            "nom_complet": corr.nom_complet(nom, prenom),
            "categorie": categorie, "categorie_libelle": categorie,
            "classe": "", "actif": actif,
        }

    @staticmethod
    def _classer(action, cible="pretgo", cible_id="1", nom="Règle test"):
        return {
            cible + ":" + cible_id: {
                "regle_id": 1, "regle_nom": nom,
                "action": action, "action_libelle": action,
            }
        }

    def test_ignorer_retire_des_compteurs_et_garde_une_trace(self):
        fiches = [self._fiche("h-0001", "Alpha", "Test")]
        personnes = [self._personne(1, "Alpha", "Test")]
        classements = self._classer("ignorer")
        etat = corr.construire_etat(fiches, personnes, None, classements)
        entree = etat["entrees"][0]
        self.assertEqual(entree["statut"], "ignore")
        self.assertEqual(entree["motif"], "regle_ignorer")
        self.assertEqual(etat["compteurs"]["total"], 0)
        self.assertEqual(etat["compteurs"]["ignores"], 1)
        self.assertEqual(etat["compteurs"]["a_confirmer"], 0)
        self.assertEqual(etat["compteurs"]["sans_fiche"], 0)
        self.assertEqual(entree["indicateur"]["etat"], "ignore")
        self.assertEqual(entree["indicateur"]["libelle"], "Ignoré")
        self.assertFalse(corr.est_lien_sur(entree))
        with tempfile.TemporaryDirectory(prefix="pretgo-tri-") as tmp:
            chemin = Path(tmp) / corr.TABLE_FILENAME
            self.assertEqual(corr.confirmer_liens_surs(
                chemin, fiches, personnes, classements=classements), 0)
            table = corr.lire_table_chemin(chemin) or corr.table_vide()
            self.assertEqual(table["liens"], {})
        # Retour arrière : sans classement, le compteur et le statut reviennent.
        normal = corr.construire_etat(fiches, personnes, None, {})
        self.assertEqual(normal["compteurs"]["total"], 1)
        self.assertEqual(normal["compteurs"]["a_confirmer"], 1)
        self.assertEqual(normal["compteurs"]["ignores"], 0)
        self.assertEqual(normal["entrees"][0]["statut"], "a_confirmer")

    def test_classer_a_part_sort_des_compteurs_personnes(self):
        fiches = [self._fiche("h-0001", "Alpha", "Test")]
        personnes = [self._personne(1, "Alpha", "Test")]
        classements = self._classer("classer_a_part")
        etat = corr.construire_etat(fiches, personnes, None, classements)
        entree = etat["entrees"][0]
        self.assertEqual(entree["statut"], "technique")
        self.assertEqual(etat["compteurs"]["total"], 0)
        self.assertEqual(etat["compteurs"]["techniques"], 1)
        self.assertEqual(etat["compteurs"]["actifs_techniques"], 1)
        self.assertEqual(entree["indicateur"]["etat"], "technique")
        self.assertEqual(entree["indicateur"]["libelle"], "Classé à part")
        self.assertFalse(corr.est_lien_sur(entree))

    def test_copie_secondaire_jamais_auto_et_fiche_active_prioritaire(self):
        fiches = [self._fiche("h-0001", "_Alpha", "Test", statut="archive")]
        personnes = [self._personne(1, "Alpha", "Test")]
        classements = self._classer("copie_secondaire", "fiche", "h-0001")
        etat = corr.construire_etat(fiches, personnes, None, classements)
        entree = etat["entrees"][0]
        self.assertTrue(entree["copie_secondaire"])
        self.assertEqual(entree["indicateur"]["libelle"], "Copie secondaire")
        self.assertFalse(corr.est_lien_sur(entree))
        with tempfile.TemporaryDirectory(prefix="pretgo-tri-") as tmp:
            chemin = Path(tmp) / corr.TABLE_FILENAME
            self.assertEqual(corr.confirmer_liens_surs(
                chemin, fiches, personnes, classements=classements), 0)
            table = corr.lire_table_chemin(chemin) or corr.table_vide()
            self.assertEqual(table["liens"], {})
        # Une fiche active reste prioritaire sur sa copie archivée classée.
        fiches2 = [
            self._fiche("h-0001", "_Dorn", "Claire", statut="archive"),
            self._fiche("h-0002", "Dorn", "Claire", statut="actif"),
        ]
        classements2 = self._classer("copie_secondaire", "fiche", "h-0001")
        etat2 = corr.construire_etat(
            fiches2, [self._personne(1, "Dorn", "Claire")], None, classements2)
        entree2 = etat2["entrees"][0]
        self.assertEqual(entree2["annuaire_id"], "h-0002")
        self.assertFalse(entree2["copie_secondaire"])

    def test_proposer_a_confirmer_reste_jaune(self):
        fiches = [self._fiche("h-0001", "Alpha", "Test")]
        personnes = [self._personne(1, "Alpha", "Test")]
        classements = self._classer("proposer_a_confirmer")
        etat = corr.construire_etat(fiches, personnes, None, classements)
        entree = etat["entrees"][0]
        self.assertEqual(entree["statut"], "a_confirmer")
        self.assertEqual(entree["indicateur"]["etat"], "a_confirmer")
        self.assertEqual(entree["indicateur"]["emoji"], "🟡")
        self.assertEqual(entree["indicateur"]["libelle"], "À confirmer")

    def test_interdire_lien_auto_reste_ambigu_et_jamais_confirme(self):
        fiches = [self._fiche("h-0001", "Alpha", "Test")]
        personnes = [self._personne(1, "Alpha", "Test")]
        classements = self._classer("interdire_lien_auto")
        etat = corr.construire_etat(fiches, personnes, None, classements)
        entree = etat["entrees"][0]
        self.assertEqual(entree["statut"], "ambigu")
        self.assertEqual(entree["indicateur"]["etat"], "ambigu")
        self.assertEqual(entree["indicateur"]["emoji"], "🟠")
        self.assertEqual(entree["indicateur"]["libelle"], "Ambiguë")
        self.assertFalse(corr.est_lien_sur(entree))
        with tempfile.TemporaryDirectory(prefix="pretgo-tri-") as tmp:
            chemin = Path(tmp) / corr.TABLE_FILENAME
            self.assertEqual(corr.confirmer_liens_surs(
                chemin, fiches, personnes, classements=classements), 0)
        normal = corr.construire_etat(fiches, personnes, None, {})
        self.assertEqual(normal["entrees"][0]["statut"], "a_confirmer")

    def test_a_rattacher_sans_fiche_et_sans_creation(self):
        personnes = [self._personne(1, "Absent", "Test")]
        classements = self._classer("a_rattacher")
        etat = corr.construire_etat([], personnes, None, classements)
        entree = etat["entrees"][0]
        self.assertEqual(entree["statut"], "sans_fiche")
        self.assertEqual(entree["motif"], "regle_a_rattacher")
        self.assertTrue(entree["a_rattacher_regle"])
        self.assertEqual(entree["indicateur"]["libelle"], "À rattacher")
        self.assertEqual(etat["compteurs"]["sans_fiche_a_rattacher"], 1)
        self.assertEqual(etat["compteurs"]["total"], 1)
        self.assertFalse(corr.est_lien_sur(entree))

    def test_classement_manuel_toujours_prioritaire(self):
        fiches = [self._fiche("h-0001", "Alpha", "Test")]
        personnes = [self._personne(1, "Alpha", "Test"),
                     self._personne(2, "Beta", "Test")]
        table = corr.table_vide()
        table["liens"]["1"] = {
            "annuaire_id": "h-0001", "confirme_le": "2026-12-23T10:00:00",
            "nom_local_au_lien": "Test Alpha", "historique": [],
        }
        table["laisses"]["2"] = {
            "laisse_le": "2026-12-23T10:00:00", "nom_local": "Test Beta",
        }
        classements = {
            "pretgo:1": {"regle_id": 1, "regle_nom": "Interdire",
                         "action": "interdire_lien_auto",
                         "action_libelle": "Interdire le lien automatique"},
            "pretgo:2": {"regle_id": 2, "regle_nom": "Technique",
                         "action": "classer_a_part", "action_libelle": "Classer à part"},
        }
        etat = corr.construire_etat(fiches, personnes, table, classements)
        par_id = {e["personne_id"]: e for e in etat["entrees"]}
        self.assertEqual(par_id[1]["statut"], "relie")
        self.assertTrue(par_id[1]["classement"]["prioritaire_manuel"])
        # La pastille suit la décision manuelle, jamais l'action de la règle.
        self.assertEqual(par_id[1]["indicateur"]["etat"], "relie")
        self.assertEqual(par_id[1]["indicateur"]["libelle"], "Relié")
        self.assertEqual(par_id[2]["statut"], "sans_fiche")
        self.assertTrue(par_id[2]["laisse_tel_quel"])
        self.assertTrue(par_id[2]["classement"]["prioritaire_manuel"])
        self.assertEqual(par_id[2]["indicateur"]["etat"], "sans_fiche")
        self.assertEqual(etat["compteurs"]["reliees"], 1)
        self.assertEqual(etat["compteurs"]["sans_fiche_laisses"], 1)
        self.assertEqual(etat["compteurs"]["ignores"], 0)
        self.assertEqual(etat["compteurs"]["techniques"], 0)


if __name__ == "__main__":
    unittest.main()
