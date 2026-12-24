"""Tests de la correspondance FabTrack → Annuaire.

Jeu de données 100 % synthétique : noms « Alpha », « Beta », etc. La table et
les rapports ne doivent contenir aucun nom réel ni aucun nom local.
"""

import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError
from urllib.parse import unquote

import app as app_module
import correspondance_annuaire
import models
from auth_support import access_headers, login_admin


FICHES = [
    {"id": "h-0001", "nom": "Alpha", "prenom": "Test", "type_code": "enseignant",
     "type_libelle": "Enseignant", "classe": "1A", "date_naissance": "2000-01-01", "statut": "actif"},
    {"id": "h-0002", "nom": "Beta", "prenom": "Test", "type_code": "personnel",
     "type_libelle": "Personnel", "classe": "atelier", "date_naissance": "1985-05-05", "statut": "actif"},
    {"id": "h-0003", "nom": "Gamma", "prenom": "Test", "type_code": "enseignant",
     "type_libelle": "Enseignant", "classe": "2B", "date_naissance": "1990-03-03", "statut": "actif"},
    {"id": "h-0004", "nom": "Gamma", "prenom": "Test", "type_code": "personnel",
     "type_libelle": "Personnel", "classe": "2B", "date_naissance": "1990-03-03", "statut": "actif"},
    {"id": "h-0005", "nom": "Delta", "prenom": "Test", "type_code": "personnel",
     "type_libelle": "Personnel", "classe": "3C", "date_naissance": "1995-05-05", "statut": "actif"},
    {"id": "h-0006", "nom": "Epsilon", "prenom": "Jean Luc", "type_code": "personnel",
     "type_libelle": "Personnel", "classe": "4D", "date_naissance": "1988-08-08", "statut": "actif"},
    {"id": "h-0007", "nom": "Zeta", "prenom": "", "type_code": "enseignant",
     "type_libelle": "Enseignant", "classe": "5E", "date_naissance": "", "statut": "actif"},
    {"id": "h-0008", "nom": "Eta", "prenom": "Test", "type_code": "enseignant",
     "type_libelle": "Enseignant", "classe": "6F", "date_naissance": "1980-01-01", "statut": "actif"},
    {"id": "h-0009", "nom": "Eta", "prenom": "Test", "type_code": "enseignant",
     "type_libelle": "Enseignant", "classe": "7G", "date_naissance": "1982-02-02", "statut": "actif"},
    {"id": "h-0010", "nom": "Eta", "prenom": "Test", "type_code": "enseignant",
     "type_libelle": "Enseignant", "classe": "8H", "date_naissance": "1983-03-03", "statut": "archive"},
    {"id": "h-0011", "nom": "Thêta", "prenom": "Test", "type_code": "enseignant",
     "type_libelle": "Enseignant", "classe": "9I", "date_naissance": "2001-01-01", "statut": "actif"},
    {"id": "h-0012", "nom": "Kappa", "prenom": "Test", "type_code": "enseignant",
     "type_libelle": "Enseignant", "classe": "10J", "date_naissance": "2003-01-01", "statut": "actif"},
]

REFERENTIELS = {
    "referents": [
        {"id": 1, "nom": "Test Alpha", "categorie": "Professeur", "actif": 1},
        {"id": 2, "nom": "Test Beta", "categorie": "Agent technique", "actif": 1},
        {"id": 3, "nom": "Test Gamma", "categorie": "Professeur", "actif": 1},
        {"id": 4, "nom": "Test Delta", "categorie": "Professeur", "actif": 1},
        {"id": 5, "nom": "Zeta", "categorie": "Professeur", "actif": 1},
        {"id": 6, "nom": "Test Absent", "categorie": "Professeur", "actif": 1},
        {"id": 7, "nom": "JeanLuc Epsilon", "categorie": "Administration", "actif": 1},
        {"id": 8, "nom": "Test Eta", "categorie": "Professeur", "actif": 1},
        {"id": 9, "nom": "THÊTA TEST", "categorie": "Professeur", "actif": 1},
        {"id": 10, "nom": "Test Kappa", "categorie": "Mystère", "actif": 1},
    ],
    "preparateurs": [
        {"id": 1, "nom": "Test Beta", "actif": 1},
        {"id": 2, "nom": "Test Gamma", "actif": 1},
        {"id": 3, "nom": "Zeta", "actif": 1},
        {"id": 4, "nom": "Inconnu Test", "actif": 1},
        {"id": 5, "nom": "Test Kappa", "actif": 1},
    ],
}


def _fiches_normalisees():
    fiches, _ = correspondance_annuaire.normaliser_fiches(FICHES)
    return fiches


def _entrees(table):
    return {entree["cle"]: entree for entree in table["entrees"]}


class CorrespondanceMatchingTests(unittest.TestCase):
    def setUp(self):
        self.fiches = _fiches_normalisees()
        self.table = correspondance_annuaire.construire_table(
            self.fiches, REFERENTIELS
        )
        self.entrees = _entrees(self.table)

    def test_compteurs_et_statuts(self):
        compteurs = self.table["compteurs"]
        self.assertEqual(compteurs["total"], {
            "total": 15, "rattaches": 5, "rattaches_auto": 5,
            "rattaches_manuel": 0, "a_verifier": 6, "non_rattaches": 4,
        })
        self.assertEqual(compteurs["referents"]["rattaches"], 4)
        self.assertEqual(compteurs["referents"]["a_verifier"], 4)
        self.assertEqual(compteurs["preparateurs"]["rattaches"], 1)
        self.assertEqual(compteurs["preparateurs"]["a_verifier"], 2)

    def test_cas_uniques_rattaches_et_rapprochement_normalise(self):
        self.assertEqual(self.entrees["referent:1"]["annuaire_id"], "h-0001")
        self.assertEqual(self.entrees["referent:2"]["annuaire_id"], "h-0002")
        # Accents, casse et ordre des jetons ignorés.
        self.assertEqual(self.entrees["referent:9"]["annuaire_id"], "h-0011")
        # Espaces collés/décollés dans le prénom composé.
        self.assertEqual(self.entrees["referent:7"]["annuaire_id"], "h-0006")
        self.assertEqual(self.entrees["referent:7"]["source_nom"], "compact")
        self.assertEqual(self.entrees["preparateur:1"]["annuaire_id"], "h-0002")
        for cle in ("referent:1", "referent:2", "referent:9", "referent:7", "preparateur:1"):
            self.assertEqual(self.entrees[cle]["methode"], "auto")

    def test_ambigus_et_incomplets_jamais_rattaches_automatiquement(self):
        for cle in ("referent:3", "referent:4", "referent:8", "preparateur:2",
                    "referent:10", "preparateur:5"):
            entree = self.entrees[cle]
            self.assertEqual(entree["statut"], "a_verifier", cle)
            self.assertEqual(entree["annuaire_id"], "", cle)
            self.assertNotIn(entree["methode"], ("auto", "manuel"), cle)
        self.assertEqual(self.entrees["preparateur:5"]["motif"], "role_divergent")
        self.assertEqual(self.entrees["referent:10"]["motif"], "role_divergent")
        self.assertEqual(self.entrees["referent:3"]["motif"], "homonymie")
        self.assertEqual(self.entrees["referent:3"]["candidats"], ["h-0003", "h-0004"])
        self.assertEqual(self.entrees["referent:4"]["motif"], "role_divergent")
        self.assertEqual(self.entrees["referent:4"]["candidats"], ["h-0005"])
        self.assertEqual(self.entrees["referent:8"]["candidats"], ["h-0008", "h-0009"])
        self.assertNotIn("h-0010", self.entrees["referent:8"]["candidats"])
        for cle in ("referent:5", "referent:6", "preparateur:3", "preparateur:4"):
            entree = self.entrees[cle]
            self.assertEqual(entree["statut"], "non_rattache", cle)
            self.assertEqual(entree["annuaire_id"], "", cle)
        self.assertEqual(self.entrees["referent:5"]["motif"], "nom_incomplet")
        self.assertEqual(self.entrees["referent:5"]["candidats"], ["h-0007"])
        self.assertEqual(self.entrees["referent:6"]["motif"], "absent_annuaire")
        self.assertEqual(self.entrees["preparateur:3"]["motif"], "nom_incomplet")

    def test_table_stable_et_deterministe(self):
        self.assertEqual(
            correspondance_annuaire.serialiser_table(self.table),
            correspondance_annuaire.serialiser_table(
                correspondance_annuaire.construire_table(self.fiches, REFERENTIELS)
            ),
        )
        melange = {
            "referents": list(reversed(REFERENTIELS["referents"])),
            "preparateurs": list(reversed(REFERENTIELS["preparateurs"])),
        }
        self.assertEqual(
            correspondance_annuaire.serialiser_table(self.table),
            correspondance_annuaire.serialiser_table(
                correspondance_annuaire.construire_table(
                    list(reversed(self.fiches)), melange
                )
            ),
        )

    def test_recherche_fiche_sans_nom_et_ordre_inverse(self):
        resultats = correspondance_annuaire.rechercher_fiches(
            self.fiches, "JeanLuc Epsilon"
        )
        self.assertEqual([f["id"] for f in resultats], ["h-0006"])
        self.assertEqual(
            [f["id"] for f in correspondance_annuaire.rechercher_fiches(
                self.fiches, "h-0011"
            )],
            ["h-0011"],
        )
        self.assertEqual(correspondance_annuaire.rechercher_fiches(self.fiches, ""), [])

    def test_table_et_rapport_sans_aucun_nom(self):
        texte_table = correspondance_annuaire.serialiser_table(self.table)
        rapport = correspondance_annuaire.generer_rapport_cas(self.table, self.fiches)
        for nom in ("Alpha", "Beta", "Gamma", "Delta", "Epsilon", "Zeta",
                    "Eta", "Thêta", "Kappa", "Jean", "Luc", "Test Alpha"):
            self.assertNotIn(nom, texte_table)
            self.assertNotIn(nom, rapport)
        for entree in self.table["entrees"]:
            self.assertNotIn("nom", entree)
            self.assertNotIn("prenom", entree)
        self.assertIn("Référent #3", rapport)
        self.assertIn("2 fiches Annuaire possibles", rapport)
        self.assertIn("dates différentes", rapport)
        self.assertIn("rôle divergent : Professeur → personnel", rapport)
        self.assertIn("h-0003 · Enseignant · classe 2B", rapport)

    def test_decision_manuelle_puis_validation(self):
        decisions = {
            "referent:3": "h-0003",
            "referent:4": "h-0005",
            "referent:8": "h-0008",
            "preparateur:2": "h-0004",
            "referent:10": "h-0012",
            "preparateur:5": "h-0012",
        }
        with self.assertRaises(correspondance_annuaire.CorrespondanceErreur):
            correspondance_annuaire.definir_validation(
                dict(self.table), True, self.fiches
            )
        resolue = correspondance_annuaire.construire_table(
            self.fiches, REFERENTIELS, decisions=decisions
        )
        entrees = _entrees(resolue)
        self.assertEqual(entrees["referent:3"]["statut"], "rattache")
        self.assertEqual(entrees["referent:3"]["motif"], "decision_manuelle")
        self.assertEqual(entrees["referent:3"]["methode"], "manuel")
        self.assertEqual(entrees["referent:3"]["annuaire_id"], "h-0003")
        self.assertEqual(entrees["preparateur:2"]["annuaire_id"], "h-0004")
        self.assertEqual(resolue["compteurs"]["total"]["a_verifier"], 0)
        correspondance_annuaire.definir_validation(resolue, True, self.fiches)
        self.assertTrue(resolue["validee"])
        # Une décision invalide ou portant sur une fiche inactive est ignorée.
        propre = correspondance_annuaire.construire_table(
            self.fiches, REFERENTIELS,
            decisions={"referent:1": "h-0010", "inconnu:1": "h-0001"},
        )
        self.assertEqual(propre["decisions_manuelles"], {})
        self.assertEqual(_entrees(propre)["referent:1"]["methode"], "auto")

    def test_regeneration_conserve_ou_invalide_la_validation(self):
        validee = correspondance_annuaire.construire_table(
            self.fiches, REFERENTIELS,
            decisions={"referent:3": "h-0003", "referent:4": "h-0005",
                       "referent:8": "h-0008", "preparateur:2": "h-0004",
                       "referent:10": "h-0012", "preparateur:5": "h-0012"},
            validee=True,
        )
        inchangee = correspondance_annuaire.regenerer_table(
            self.fiches, REFERENTIELS, validee
        )
        self.assertTrue(inchangee["validee"])
        self.assertEqual(
            correspondance_annuaire.serialiser_table(validee),
            correspondance_annuaire.serialiser_table(inchangee),
        )
        decisions_modifiees = dict(validee["decisions_manuelles"])
        decisions_modifiees["referent:6"] = "h-0011"
        modifiee = correspondance_annuaire.regenerer_table(
            self.fiches, REFERENTIELS, validee, decisions=decisions_modifiees
        )
        self.assertFalse(modifiee["validee"])
        self.assertEqual(_entrees(modifiee)["referent:6"]["annuaire_id"], "h-0011")
        # Changement d'Annuaire : la validation tombe aussi.
        fiches_plus = self.fiches + [{
            "id": "h-0099", "nom": "Nouveau", "prenom": "Test",
            "type_code": "enseignant", "type_libelle": "Enseignant",
            "classe": "", "annee_naissance": "", "date_renseignee": False,
            "statut": "actif",
        }]
        avec_nouvel_annuaire = correspondance_annuaire.regenerer_table(
            fiches_plus, REFERENTIELS, validee
        )
        self.assertFalse(avec_nouvel_annuaire["validee"])
        # Changement de référentiel local : la validation tombe aussi et
        # definir_validation refuse une table devenue périmée.
        referentiels_modifies = {
            "referents": [dict(r) for r in REFERENTIELS["referents"]],
            "preparateurs": [dict(p) for p in REFERENTIELS["preparateurs"]],
        }
        referentiels_modifies["referents"][0]["categorie"] = "Administration"
        with self.assertRaises(correspondance_annuaire.CorrespondanceErreur):
            correspondance_annuaire.definir_validation(
                dict(validee), True, self.fiches, referentiels=referentiels_modifies
            )
        self.assertFalse(
            correspondance_annuaire.regenerer_table(
                self.fiches, referentiels_modifies, validee
            )["validee"]
        )
        # Le compteur stocké ne suffit pas : ce sont les entrées réelles qui
        # décident, et un snapshot absent interdit la validation.
        with self.assertRaises(correspondance_annuaire.CorrespondanceErreur):
            correspondance_annuaire.definir_validation(
                dict(validee), True, None, referentiels=REFERENTIELS
            )
        entree_falsifiee = json.loads(json.dumps(validee))
        entree_falsifiee["compteurs"]["total"]["a_verifier"] = 0
        entree_falsifiee["entrees"][0]["statut"] = "a_verifier"
        with self.assertRaises(correspondance_annuaire.CorrespondanceErreur):
            correspondance_annuaire.definir_validation(
                entree_falsifiee, True, self.fiches, referentiels=REFERENTIELS
            )

    def test_resolution_table_validee_prioritaire_sur_le_nom(self):
        entrees = [e for e in self.table["entrees"] if e["statut"] == "rattache"]
        # Table non validée : le nom peut servir de repli pour un id inconnu.
        repli = correspondance_annuaire.resoudre_personne(
            "referent", 999, "Test Alpha", "Professeur", self.fiches, self.table
        )
        self.assertEqual(repli["annuaire_id"], "h-0001")
        self.assertEqual(repli["source"], "nom")
        # Table validée : seuls les identifiants de la table comptent.
        table_validee = dict(self.table, validee=True)
        ignore_nom = correspondance_annuaire.resoudre_personne(
            "referent", 1, "Nom Totalement Different", "Professeur",
            self.fiches, table_validee,
        )
        self.assertEqual(ignore_nom["annuaire_id"], "h-0001")
        self.assertEqual(ignore_nom["source"], "table")
        absent_table = correspondance_annuaire.resoudre_personne(
            "referent", 999, "Test Alpha", "Professeur",
            self.fiches, table_validee,
        )
        self.assertIsNone(absent_table["annuaire_id"])
        self.assertEqual(absent_table["source"], "table")
        # Un cas ambigu n'est jamais rattaché, même par repli.
        ambigu = correspondance_annuaire.resoudre_personne(
            "referent", 3, "Test Gamma", "Professeur", self.fiches, None
        )
        self.assertIsNone(ambigu["annuaire_id"])
        self.assertEqual(ambigu["statut"], "a_verifier")
        # Repli par nom sans table (snapshot seul), nom complet unique.
        sans_table = correspondance_annuaire.resoudre_personne(
            "referent", 999, "THÊTA TEST", "Professeur", self.fiches, None
        )
        self.assertEqual(sans_table["annuaire_id"], "h-0011")
        self.assertEqual(sans_table["source"], "nom")
        incomplet = correspondance_annuaire.resoudre_personne(
            "referent", 5, "Zeta", "Professeur", self.fiches, None
        )
        self.assertIsNone(incomplet["annuaire_id"])

    def test_enrichissement_consommations(self):
        with tempfile.TemporaryDirectory(prefix="fabtrack-corr-enrich-") as tmp:
            lignes = [{
                "preparateur_id": 1, "preparateur_nom": "Test Beta",
                "referent_id": 1, "referent_nom": "Test Alpha",
                "referent_categorie": "Professeur",
            }]
            # Sans fichiers locaux, la réponse reste strictement inchangée.
            correspondance_annuaire.enrichir_consommations(lignes, tmp)
            self.assertNotIn("preparateur_annuaire_id", lignes[0])
            correspondance_annuaire.ecrire_snapshot(
                correspondance_annuaire.chemin_snapshot(tmp), self.fiches
            )
            table = correspondance_annuaire.construire_table(
                self.fiches, REFERENTIELS, validee=True
            )
            correspondance_annuaire.ecrire_table(
                correspondance_annuaire.chemin_table(tmp), table
            )
            enrichies = correspondance_annuaire.enrichir_consommations(lignes, tmp)
            self.assertEqual(enrichies[0]["preparateur_annuaire_id"], "h-0002")
            self.assertEqual(enrichies[0]["referent_annuaire_id"], "h-0001")
            detail = [{
                "preparateur_id": 1, "preparateur_nom": "Test Beta",
                "referent_id": 1, "referent_ids": [1, 2], "referent_nom": "A | B",
                "referent_categorie": "Professeur",
            }]
            correspondance_annuaire.enrichir_consommations(detail, tmp, detail=True)
            self.assertEqual(detail[0]["preparateur_annuaire_id"], "h-0002")
            self.assertEqual(detail[0]["referent_annuaire_ids"], ["h-0001", "h-0002"])
            # Table illisible : repli par nom sur le snapshot, sans exception.
            correspondance_annuaire.chemin_table(tmp).write_text(
                "{fichier corrompu", encoding="utf-8"
            )
            correspondance_annuaire.vider_cache()
            secours = [{
                "preparateur_id": 1, "preparateur_nom": "Test Beta",
                "referent_id": 1, "referent_nom": "Test Alpha",
                "referent_categorie": "Professeur",
            }]
            correspondance_annuaire.enrichir_consommations(secours, tmp)
            self.assertEqual(secours[0]["referent_annuaire_id"], "h-0001")
            # Repli par nom des consommations multi-référents (sans table).
            correspondance_annuaire.chemin_table(tmp).unlink()
            correspondance_annuaire.vider_cache()
            multi = [{
                "preparateur_id": 1, "preparateur_nom": "Test Beta",
                "referent_id": 2, "referent_ids": [2, 7],
                "referent_nom": "Test Beta | JeanLuc Epsilon",
                "referent_categorie": "Administration",
            }]
            correspondance_annuaire.enrichir_consommations(multi, tmp, detail=True)
            self.assertEqual(multi[0]["preparateur_annuaire_id"], "h-0002")
            self.assertEqual(multi[0]["referent_annuaire_ids"], ["h-0002", "h-0006"])
            self.assertEqual(multi[0]["referent_annuaire_id"], "h-0002")

    def test_lecture_json_csv_et_inactifs(self):
        csv_texte = (
            "id;nom;prenom;type;classe;date_naissance;statut\n"
            "h-0001;Alpha;Test;Enseignant;1A;2000-01-01;actif\n"
            "h-0002;Beta;Test;personnel;;;actif\n"
            "h-0003;Gamma;Test;enseignant;;;archive\n"
            "sans-id;Ignore;Test;enseignant;;;actif\n"
        )
        fiches, ignorees = correspondance_annuaire.lire_annuaire_texte(csv_texte)
        self.assertEqual(
            [f["id"] for f in fiches], ["h-0001", "h-0002", "h-0003"]
        )
        self.assertEqual(
            next(f for f in fiches if f["id"] == "h-0003")["statut"],
            "archive",
        )
        self.assertEqual(fiches[0]["type_code"], "enseignant")
        self.assertEqual(ignorees, 1)
        json_texte = json.dumps({"humains": FICHES})
        fiches_json, ignorees_json = correspondance_annuaire.lire_annuaire_texte(json_texte)
        self.assertEqual(ignorees_json, 0)
        self.assertEqual(len(fiches_json), 12)  # archive h-0010 incluse
        with self.assertRaises(correspondance_annuaire.CorrespondanceErreur):
            correspondance_annuaire.lire_annuaire_texte("")

    def test_pastilles_indicateurs_trois_etats_archive_ambigu(self):
        with tempfile.TemporaryDirectory(prefix="fabtrack-indics-") as tmp:
            correspondance_annuaire.ecrire_snapshot(
                correspondance_annuaire.chemin_snapshot(tmp), self.fiches
            )
            correspondance_annuaire.ecrire_table(
                correspondance_annuaire.chemin_table(tmp), self.table
            )
            indicateurs = correspondance_annuaire.indicateurs_rattachement(
                REFERENTIELS, tmp
            )
        relie = indicateurs["referent:1"]
        self.assertEqual((relie["etat"], relie["emoji"], relie["libelle"]),
                         ("relie", "✅", "Relié"))
        self.assertEqual(relie["annuaire_id"], "h-0001")
        self.assertFalse(relie["est_archive"])
        ambigu = indicateurs["referent:3"]
        self.assertEqual((ambigu["etat"], ambigu["emoji"], ambigu["libelle"]),
                         ("a_confirmer", "🟡", "À confirmer"))
        self.assertIn("Plusieurs candidats", ambigu["detail"])
        divergent = indicateurs["referent:10"]
        self.assertEqual(divergent["etat"], "a_confirmer")
        self.assertIn("Rôle divergent", divergent["detail"])
        absent = indicateurs["referent:6"]
        self.assertEqual((absent["etat"], absent["emoji"], absent["libelle"]),
                         ("sans_fiche", "❌", "Sans fiche"))
        self.assertEqual(indicateurs["preparateur:4"]["etat"], "sans_fiche")
        self.assertEqual(indicateurs["preparateur:1"]["etat"], "relie")

        # Snapshot seul : calcul en mémoire, aucun fichier de table créé.
        with tempfile.TemporaryDirectory(prefix="fabtrack-indics-snap-") as tmp:
            correspondance_annuaire.ecrire_snapshot(
                correspondance_annuaire.chemin_snapshot(tmp), self.fiches
            )
            sans_table = correspondance_annuaire.indicateurs_rattachement(
                REFERENTIELS, tmp
            )
            self.assertEqual(sans_table["referent:1"]["etat"], "relie")
            self.assertEqual(sans_table["referent:6"]["etat"], "sans_fiche")
            self.assertFalse(
                correspondance_annuaire.chemin_table(tmp).exists()
            )

        archive = correspondance_annuaire.indicateur_rattachement(
            "rattache", "h-0010",
            fiche={"id": "h-0010", "statut": "archive"},
        )
        self.assertEqual((archive["etat"], archive["emoji"]),
                         ("a_confirmer", "🟡"))
        self.assertTrue(archive["est_archive"])
        self.assertIn("archivée", archive["detail"])
        sans_annuaire = correspondance_annuaire.indicateur_rattachement(
            "rattache", "h-0001", fiche=None,
        )
        self.assertEqual(sans_annuaire["etat"], "a_confirmer")
        self.assertEqual(
            correspondance_annuaire.adresse_fabhome({
                "FABHOME_URL": "http://fabhome.test:3101/",
            }),
            "http://fabhome.test:3101",
        )
        self.assertEqual(
            correspondance_annuaire.adresse_fabhome({
                "FABHOME_OIDC_REDIRECT_URL": "http://192.168.1.65:3101/oidc/callback",
            }),
            "http://192.168.1.65:3101",
        )
        self.assertEqual(
            correspondance_annuaire.adresse_fabhome(
                {"FABHOME_PORT": "3101"}, dans_docker=True,
            ),
            "http://host.docker.internal:3101",
        )
        self.assertEqual(
            correspondance_annuaire.adresse_fabhome(
                {"FABHOME_PORT": "3101"}, dans_docker=False,
            ),
            "http://127.0.0.1:3101",
        )


class CorrespondanceCliTests(unittest.TestCase):
    def test_cli_produit_table_et_rapport_sans_modifier_les_bases(self):
        with tempfile.TemporaryDirectory(prefix="fabtrack-corr-cli-") as tmp:
            tmp = Path(tmp)
            fabtrack_db = tmp / "fabtrack.db"
            conn = sqlite3.connect(fabtrack_db)
            try:
                conn.execute(
                    "CREATE TABLE referents (id INTEGER PRIMARY KEY, nom TEXT, categorie TEXT, actif INTEGER)"
                )
                conn.execute(
                    "CREATE TABLE preparateurs (id INTEGER PRIMARY KEY, nom TEXT, actif INTEGER)"
                )
                for ref in REFERENTIELS["referents"]:
                    conn.execute(
                        "INSERT INTO referents VALUES (?, ?, ?, ?)",
                        (ref["id"], ref["nom"], ref["categorie"], ref["actif"]),
                    )
                for prep in REFERENTIELS["preparateurs"]:
                    conn.execute(
                        "INSERT INTO preparateurs VALUES (?, ?, ?)",
                        (prep["id"], prep["nom"], prep["actif"]),
                    )
                conn.commit()
            finally:
                conn.close()
            annuaire_db = tmp / "fabhome.db"
            conn = sqlite3.connect(annuaire_db)
            try:
                conn.execute("CREATE TABLE annuaire_types (code TEXT PRIMARY KEY, libelle TEXT)")
                conn.execute(
                    "CREATE TABLE annuaire_humains (id TEXT PRIMARY KEY, nom TEXT, prenom TEXT, "
                    "type_code TEXT, classe TEXT, date_naissance TEXT, statut TEXT)"
                )
                for code, libelle in (("enseignant", "Enseignant"), ("personnel", "Personnel")):
                    conn.execute("INSERT INTO annuaire_types VALUES (?, ?)", (code, libelle))
                for fiche in FICHES:
                    conn.execute(
                        "INSERT INTO annuaire_humains VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (fiche["id"], fiche["nom"], fiche["prenom"], fiche["type_code"],
                         fiche["classe"], fiche["date_naissance"], fiche["statut"]),
                    )
                conn.commit()
            finally:
                conn.close()
            avant_fabtrack = hashlib.sha256(fabtrack_db.read_bytes()).hexdigest()
            avant_annuaire = hashlib.sha256(annuaire_db.read_bytes()).hexdigest()

            table_path = tmp / "correspondance_annuaire.json"
            rapport_path = tmp / "cas-a-trancher.md"
            snapshot_path = tmp / "annuaire_snapshot.json"
            code = correspondance_annuaire.main([
                "--fabtrack-db", str(fabtrack_db),
                "--annuaire-db", str(annuaire_db),
                "--table", str(table_path),
                "--rapport", str(rapport_path),
                "--snapshot", str(snapshot_path),
            ])
            self.assertEqual(code, 0)
            self.assertTrue(table_path.exists())
            self.assertTrue(rapport_path.exists())
            self.assertTrue(snapshot_path.exists())
            self.assertEqual(
                hashlib.sha256(fabtrack_db.read_bytes()).hexdigest(), avant_fabtrack
            )
            self.assertEqual(
                hashlib.sha256(annuaire_db.read_bytes()).hexdigest(), avant_annuaire
            )
            premier = table_path.read_text(encoding="utf-8")
            table = json.loads(premier)
            self.assertEqual(table["compteurs"]["total"]["a_verifier"], 6)
            for nom in ("Alpha", "Beta", "Gamma", "Epsilon", "Thêta"):
                self.assertNotIn(nom, premier)
                self.assertNotIn(nom, rapport_path.read_text(encoding="utf-8"))
            code = correspondance_annuaire.main([
                "--fabtrack-db", str(fabtrack_db),
                "--annuaire-db", str(annuaire_db),
                "--table", str(table_path),
                "--rapport", str(rapport_path),
            ])
            self.assertEqual(code, 0)
            self.assertEqual(table_path.read_text(encoding="utf-8"), premier)


class CorrespondanceApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._orig_data_dir = models.DATA_DIR
        cls._orig_db_path = models.DB_PATH
        cls._tmpdir = tempfile.mkdtemp(prefix="fabtrack-corr-api-")
        models.DATA_DIR = cls._tmpdir
        models.DB_PATH = os.path.join(cls._tmpdir, "fabtrack_test.db")
        models.init_db()
        app_module.app.config.update(TESTING=True)
        app_module._db_initialized = True
        cls.app = app_module.app

    @classmethod
    def tearDownClass(cls):
        models.DATA_DIR = cls._orig_data_dir
        models.DB_PATH = cls._orig_db_path
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        correspondance_annuaire.vider_cache()
        for nom in (
            correspondance_annuaire.TABLE_FILENAME,
            correspondance_annuaire.SNAPSHOT_FILENAME,
        ):
            chemin = Path(self._tmpdir) / nom
            if chemin.exists():
                chemin.unlink()
        db = models.get_db()
        try:
            db.execute("DELETE FROM consommation_referents")
            db.execute("DELETE FROM consommations")
            db.execute("DELETE FROM referents")
            db.execute("DELETE FROM preparateurs")
            db.execute("DELETE FROM types_activite")
            self.prep_id = db.execute(
                "INSERT INTO preparateurs (nom, actif) VALUES ('Test Beta', 1)"
            ).lastrowid
            self.ref_alpha = db.execute(
                "INSERT INTO referents (nom, categorie, actif) VALUES ('Test Alpha', 'Professeur', 1)"
            ).lastrowid
            self.ref_gamma = db.execute(
                "INSERT INTO referents (nom, categorie, actif) VALUES ('Test Gamma', 'Professeur', 1)"
            ).lastrowid
            self.ref_absent = db.execute(
                "INSERT INTO referents (nom, categorie, actif) VALUES ('Test Absent', 'Professeur', 1)"
            ).lastrowid
            self.type_id = db.execute(
                "INSERT INTO types_activite (nom, actif) VALUES ('Type Test', 1)"
            ).lastrowid
            db.commit()
        finally:
            db.close()
        self.client = self.app.test_client()
        login_admin(self.client)
        self.headers = access_headers(self.app, "fabtrack.ref.manage")

    def _snapshot_json(self):
        return json.dumps({"humains": FICHES})

    def _charger_snapshot(self):
        reponse = self.client.post(
            "/api/correspondance-annuaire/snapshot",
            json={"nom_fichier": "annuaire.json", "contenu": self._snapshot_json()},
            headers=self.headers,
        )
        self.assertEqual(reponse.status_code, 200, reponse.data)
        return reponse.get_json()["data"]

    def _photo(self):
        db = models.get_db()
        try:
            return {
                "referents": [dict(r) for r in db.execute("SELECT id, nom, categorie, actif FROM referents ORDER BY id")],
                "preparateurs": [dict(r) for r in db.execute("SELECT id, nom, actif FROM preparateurs ORDER BY id")],
                "consommations": [dict(r) for r in db.execute("SELECT id, preparateur_id, referent_id, projet_nom FROM consommations ORDER BY id")],
            }
        finally:
            db.close()

    def test_protection_admin_des_pages_et_ecritures(self):
        anonyme = self.app.test_client()
        self.assertEqual(anonyme.get("/correspondance-annuaire").status_code, 302)
        self.assertEqual(
            anonyme.get("/api/correspondance-annuaire/etat").status_code, 401
        )
        self.assertEqual(
            anonyme.get("/api/correspondance-annuaire/annuaire?q=Alpha").status_code,
            401,
        )
        for chemin in ("/snapshot", "/decision", "/regenerer", "/validation"):
            with self.subTest(chemin=chemin):
                self.assertEqual(
                    anonyme.post(
                        "/api/correspondance-annuaire" + chemin, json={}
                    ).status_code,
                    401,
                )
        page = self.client.get("/correspondance-annuaire")
        self.assertEqual(page.status_code, 200)
        self.assertIn("Correspondance Annuaire", page.get_data(as_text=True))
        etat = self.client.get("/api/correspondance-annuaire/etat")
        self.assertEqual(etat.status_code, 200)
        self.assertFalse(etat.get_json()["data"]["table"]["present"])

    def test_cycle_snapshot_decision_regeneration_validation(self):
        photo_avant = self._photo()
        etat = self._charger_snapshot()
        self.assertTrue(etat["table"]["present"])
        self.assertTrue(etat["snapshot"]["present"])
        self.assertEqual(etat["table"]["compteurs"]["total"]["rattaches"], 2)
        self.assertEqual(etat["table"]["compteurs"]["total"]["a_verifier"], 1)
        self.assertEqual(etat["table"]["compteurs"]["total"]["non_rattaches"], 1)
        self.assertFalse(etat["table"]["validee"])
        table_path = Path(self._tmpdir) / correspondance_annuaire.TABLE_FILENAME
        self.assertTrue(table_path.exists())
        contenu_table = table_path.read_text(encoding="utf-8")
        for nom in ("Alpha", "Beta", "Gamma"):
            self.assertNotIn(nom, contenu_table)
            self.assertNotIn(nom, json.dumps(etat))

        # Validation refusée tant qu'il reste un cas à vérifier.
        refus = self.client.post(
            "/api/correspondance-annuaire/validation",
            json={"validee": True},
            headers=self.headers,
        )
        self.assertEqual(refus.status_code, 400, refus.data)
        # Décision manuelle sur le cas ambigu.
        decision = self.client.post(
            "/api/correspondance-annuaire/decision",
            json={"cle": f"referent:{self.ref_gamma}", "annuaire_id": "h-0004"},
            headers=self.headers,
        )
        self.assertEqual(decision.status_code, 200, decision.data)
        donnees = decision.get_json()["data"]
        self.assertEqual(donnees["table"]["compteurs"]["total"]["a_verifier"], 0)
        self.assertEqual(donnees["table"]["compteurs"]["total"]["rattaches"], 3)
        gamma = [e for e in donnees["entrees"] if e["cle"] == f"referent:{self.ref_gamma}"][0]
        self.assertEqual(gamma["statut"], "rattache")
        self.assertEqual(gamma["annuaire_id"], "h-0004")
        self.assertEqual(gamma["methode"], "manuel")

        # Décisions invalides refusées.
        for corps in (
            {"cle": f"referent:{self.ref_gamma}", "annuaire_id": "h-9999"},
            {"cle": f"referent:{self.ref_gamma}", "annuaire_id": "h-0010"},
            {"cle": "referent:99999", "annuaire_id": "h-0001"},
            {"cle": "", "annuaire_id": "h-0001"},
        ):
            with self.subTest(corps=corps):
                refus = self.client.post(
                    "/api/correspondance-annuaire/decision",
                    json=corps, headers=self.headers,
                )
                self.assertEqual(refus.status_code, 400)
                if corps.get("annuaire_id") == "h-0010":
                    self.assertIn("doublon", refus.get_json()["error"])

        # Régénération : la décision est conservée.
        regen = self.client.post(
            "/api/correspondance-annuaire/regenerer", json={}, headers=self.headers
        )
        self.assertEqual(regen.status_code, 200, regen.data)
        gamma = [e for e in regen.get_json()["data"]["entrees"]
                 if e["cle"] == f"referent:{self.ref_gamma}"][0]
        self.assertEqual(gamma["annuaire_id"], "h-0004")

        # Recherche d'une fiche Annuaire : résultat sans aucun nom.
        recherche = self.client.get("/api/correspondance-annuaire/annuaire?q=Alpha")
        self.assertEqual(recherche.status_code, 200, recherche.data)
        resultats = recherche.get_json()["data"]["resultats"]
        self.assertEqual([r["id"] for r in resultats], ["h-0001"])
        self.assertNotIn("Alpha", json.dumps(resultats))
        recherche_id = self.client.get("/api/correspondance-annuaire/annuaire?q=h-0004")
        self.assertEqual(
            [r["id"] for r in recherche_id.get_json()["data"]["resultats"]],
            ["h-0004"],
        )

        # Un référentiel modifié après la table interdit la validation tant
        # que la table n'est pas régénérée.
        db = models.get_db()
        try:
            db.execute(
                "UPDATE referents SET categorie = 'Administration' WHERE id = ?",
                (self.ref_absent,),
            )
            db.commit()
        finally:
            db.close()
        perimee = self.client.post(
            "/api/correspondance-annuaire/validation",
            json={"validee": True},
            headers=self.headers,
        )
        self.assertEqual(perimee.status_code, 400, perimee.data)
        fresque = self.client.post(
            "/api/correspondance-annuaire/regenerer", json={}, headers=self.headers
        )
        self.assertEqual(fresque.status_code, 200, fresque.data)
        self.assertTrue(fresque.get_json()["data"]["table"]["referentiels_correspond"])

        # Validation puis lecture par la table uniquement.
        validation = self.client.post(
            "/api/correspondance-annuaire/validation",
            json={"validee": True},
            headers=self.headers,
        )
        self.assertEqual(validation.status_code, 200, validation.data)
        self.assertTrue(validation.get_json()["data"]["table"]["validee"])
        db = models.get_db()
        try:
            db.execute(
                "UPDATE referents SET categorie = 'Professeur' WHERE id = ?",
                (self.ref_absent,),
            )
            db.commit()
        finally:
            db.close()

        # Le rapport téléchargeable ne contient aucun nom.
        rapport = self.client.get("/correspondance-annuaire/rapport.md")
        self.assertEqual(rapport.status_code, 200)
        texte_rapport = rapport.get_data(as_text=True)
        self.assertIn("Cas à vérifier", texte_rapport)
        self.assertIn("Aucun cas à vérifier", texte_rapport)
        for nom in ("Alpha", "Beta", "Gamma"):
            self.assertNotIn(nom, texte_rapport)

        # Aucune table métier FabTrack n'a été modifiée.
        self.assertEqual(self._photo(), photo_avant)

    def test_invalidation_et_changement_annuaire(self):
        self._charger_snapshot()
        self.client.post(
            "/api/correspondance-annuaire/decision",
            json={"cle": f"referent:{self.ref_gamma}", "annuaire_id": "h-0004"},
            headers=self.headers,
        )
        self.client.post(
            "/api/correspondance-annuaire/validation",
            json={"validee": True}, headers=self.headers,
        )
        invalidation = self.client.post(
            "/api/correspondance-annuaire/validation",
            json={"validee": False}, headers=self.headers,
        )
        self.assertEqual(invalidation.status_code, 200)
        self.assertFalse(invalidation.get_json()["data"]["table"]["validee"])
        # Nouvel import d'Annuaire identique : une table non validée reste non validée.
        etat = self._charger_snapshot()
        self.assertFalse(etat["table"]["validee"])
        # Changement d'Annuaire : l'empreinte diffère et un cas manquant réapparaît.
        humains = json.loads(self._snapshot_json())["humains"]
        humains.append({
            "id": "h-0020", "nom": "Nouveau", "prenom": "Test",
            "type_code": "enseignant", "classe": "", "date_naissance": "1999-01-01",
            "statut": "actif",
        })
        reponse = self.client.post(
            "/api/correspondance-annuaire/snapshot",
            json={"contenu": json.dumps({"humains": humains})},
            headers=self.headers,
        )
        self.assertEqual(reponse.status_code, 200, reponse.data)
        donnees = reponse.get_json()["data"]
        self.assertTrue(donnees["table"]["present"])
        self.assertFalse(donnees["table"]["validee"])
        self.assertTrue(donnees["table"]["snapshot_correspond"])
        # Une décision antérieure reste conservée après régénération.
        gamma = [e for e in donnees["entrees"] if e["cle"] == f"referent:{self.ref_gamma}"][0]
        self.assertEqual(gamma["annuaire_id"], "h-0004")

    def test_table_perimee_reste_signalee_avec_classements_live(self):
        self._charger_snapshot()
        db = models.get_db()
        try:
            db.execute(
                "UPDATE referents SET categorie = 'Administration' WHERE id = ?",
                (self.ref_absent,),
            )
            db.commit()
        finally:
            db.close()
        with patch.object(correspondance_annuaire,
                          "recuperer_classements_fabhome",
                          return_value={}):
            etat = self.client.get(
                "/api/correspondance-annuaire/etat"
            ).get_json()["data"]
        self.assertFalse(etat["table"]["referentiels_correspond"])

    def test_actions_regles_effectives_et_compteurs_inter_apps(self):
        self._charger_snapshot()
        correspondance_annuaire.reinitialiser_cache_classements()
        classements = {
            "fiche:h-0001": {
                "regle_id": 1, "regle_nom": "Règle ignorer",
                "action": "ignorer", "action_libelle": "Ignorer",
            },
        }
        with patch.object(correspondance_annuaire,
                          "recuperer_classements_fabhome",
                          return_value=classements):
            etat = self.client.get(
                "/api/correspondance-annuaire/etat"
            ).get_json()["data"]
        alpha = next(e for e in etat["entrees"]
                     if e["cle"] == f"referent:{self.ref_alpha}")
        self.assertEqual(alpha["statut"], "ignore")
        self.assertEqual(alpha["classe_par_regle"], "ignorer")
        self.assertEqual(alpha["classement"]["regle_nom"], "Règle ignorer")
        self.assertEqual(etat["table"]["compteurs"]["total"]["ignores"], 1)
        with patch.object(correspondance_annuaire,
                          "recuperer_classements_fabhome",
                          return_value=classements):
            reference = self.client.get("/api/reference").get_json()
        refs = {r["nom"]: r["rattachement"] for r in reference["referents"]}
        self.assertEqual(refs["Test Alpha"]["etat"], "ignore")
        self.assertEqual(refs["Test Alpha"]["libelle"], "Ignoré")
        self.assertEqual(refs["Test Alpha"]["regle_nom"], "Règle ignorer")

        with patch.object(correspondance_annuaire,
                          "recuperer_classements_fabhome",
                          return_value={}):
            etat_normal = self.client.get(
                "/api/correspondance-annuaire/etat"
            ).get_json()["data"]
        alpha_normal = next(e for e in etat_normal["entrees"]
                            if e["cle"] == f"referent:{self.ref_alpha}")
        self.assertEqual(alpha_normal["statut"], "rattache")
        self.assertEqual(alpha_normal["annuaire_id"], "h-0001")
        self.assertNotIn("ignores", etat_normal["table"]["compteurs"]["total"])

        env = {"PRETGO_API_TOKEN": "jeton-fabtrack"}
        with patch.dict(os.environ, env):
            self.assertEqual(
                self.client.get("/api/fabsuite/compteurs-correspondance").status_code,
                401,
            )
            with patch.object(correspondance_annuaire,
                              "recuperer_classements_fabhome",
                              return_value=classements):
                reponse = self.client.get(
                    "/api/fabsuite/compteurs-correspondance",
                    headers={"X-FabSuite-Token": "jeton-fabtrack"},
                )
            self.assertEqual(reponse.status_code, 200, reponse.data)
            donnees = reponse.get_json()
            self.assertEqual(
                donnees["compteurs"]["total"]["ignores"], 1)
            self.assertTrue(donnees["present"])
        page = self.client.get("/correspondance-annuaire").get_data(as_text=True)
        self.assertIn("Ignorés", page)
        self.assertIn("Techniques / tests", page)

    def test_classements_regles_tri_exposes_et_pastille(self):
        fiches = []
        for fiche in FICHES:
            copie = dict(fiche)
            if copie["id"] == "h-0001":
                copie.update({
                    "tri_action": "a_rattacher",
                    "tri_action_libelle": "À rattacher",
                    "tri_regle_id": 12,
                    "tri_regle_nom": "Règle test Alpha",
                })
            fiches.append(copie)
        reponse = self.client.post(
            "/api/correspondance-annuaire/snapshot",
            json={"nom_fichier": "annuaire.json",
                  "contenu": json.dumps({"humains": fiches})},
            headers=self.headers,
        )
        self.assertEqual(reponse.status_code, 200, reponse.data)
        data = reponse.get_json()["data"]
        alpha = next(e for e in data["entrees"]
                     if e["cle"] == f"referent:{self.ref_alpha}")
        self.assertEqual(alpha["classement"]["regle_nom"], "Règle test Alpha")
        self.assertEqual(alpha["classement"]["action"], "a_rattacher")
        self.assertEqual(alpha["classement"]["action_libelle"], "À rattacher")
        self.assertEqual(alpha["candidats_details"][0]["tri_regle_nom"],
                         "Règle test Alpha")

        with patch.object(
            correspondance_annuaire, "adresse_fabhome",
            return_value="http://fabhome.test:3101",
        ):
            reference = self.client.get("/api/reference").get_json()
        refs = {r["nom"]: r["rattachement"] for r in reference["referents"]}
        alpha_ref = refs["Test Alpha"]
        self.assertEqual(alpha_ref["regle_nom"], "Règle test Alpha")
        self.assertEqual(alpha_ref["regle_action"], "a_rattacher")
        self.assertIn("Règle : Règle test Alpha", alpha_ref["titre"])
        page = self.client.get("/correspondance-annuaire").get_data(as_text=True)
        self.assertIn("corr-regle-tri", page)
        self.assertIn("⚖️ Règle :", page)
        parametres = self.client.get("/parametres").get_data(as_text=True)
        self.assertIn("fs-rattachement-regle", parametres)
        self.assertIn("Classé par la règle", parametres)

    def test_table_corrompue_se_regenere_depuis_l_ecran(self):
        self._charger_snapshot()
        table_path = Path(self._tmpdir) / correspondance_annuaire.TABLE_FILENAME
        table_path.write_text("{corrompu", encoding="utf-8")
        correspondance_annuaire.vider_cache()
        reponse = self.client.post(
            "/api/correspondance-annuaire/regenerer", json={}, headers=self.headers
        )
        self.assertEqual(reponse.status_code, 200, reponse.data)
        self.assertTrue(reponse.get_json()["data"]["table"]["present"])
        table_path.write_text("{corrompu", encoding="utf-8")
        correspondance_annuaire.vider_cache()
        reponse = self.client.post(
            "/api/correspondance-annuaire/snapshot",
            json={"contenu": self._snapshot_json()},
            headers=self.headers,
        )
        self.assertEqual(reponse.status_code, 200, reponse.data)
        self.assertTrue(reponse.get_json()["data"]["table"]["present"])
        self.assertEqual(
            reponse.get_json()["data"]["table"]["compteurs"]["total"]["a_verifier"],
            1,
        )

    def test_consommations_lisent_ids_annuaire_et_repli(self):
        db = models.get_db()
        try:
            conso_id = db.execute(
                "INSERT INTO consommations (date_saisie, preparateur_id, referent_id, "
                "nom_preparateur, nom_referent, type_activite_id) "
                "VALUES ('2026-12-21 10:00', ?, ?, 'Test Beta', 'Test Alpha', ?)",
                (self.prep_id, self.ref_alpha, self.type_id),
            ).lastrowid
            db.execute(
                "INSERT INTO consommation_referents (consommation_id, referent_id, nom_referent, ordre) "
                "VALUES (?, ?, 'Test Alpha', 0)", (conso_id, self.ref_alpha)
            )
            db.commit()
        finally:
            db.close()
        # Avant tout snapshot, la réponse de liste reste inchangée.
        avant = self.client.get("/api/consommations?per_page=10").get_json()["data"][0]
        self.assertNotIn("referent_annuaire_id", avant)
        self.assertNotIn("preparateur_annuaire_id", avant)

        self._charger_snapshot()
        liste = self.client.get("/api/consommations?per_page=10").get_json()["data"]
        ligne = [l for l in liste if l["id"] == conso_id][0]
        self.assertEqual(ligne["referent_annuaire_id"], "h-0001")
        self.assertEqual(ligne["preparateur_annuaire_id"], "h-0002")
        detail = self.client.get(f"/api/consommations/{conso_id}").get_json()["data"]
        self.assertEqual(detail["referent_annuaire_ids"], ["h-0001"])
        self.assertEqual(detail["referent_annuaire_id"], "h-0001")
        self.assertEqual(detail["preparateur_annuaire_id"], "h-0002")

        # Une fois la table validée, renommer localement ne change plus l'ID.
        self.client.post(
            "/api/correspondance-annuaire/validation",
            json={"validee": True}, headers=self.headers,
        )
        db = models.get_db()
        try:
            db.execute(
                "UPDATE referents SET nom = 'Nom Modifié' WHERE id = ?",
                (self.ref_alpha,),
            )
            db.commit()
        finally:
            db.close()
        detail = self.client.get(f"/api/consommations/{conso_id}").get_json()["data"]
        self.assertEqual(detail["referent_annuaire_id"], "h-0001")

        # Table corrompue : les consommations restent servies (fail-open).
        table_path = Path(self._tmpdir) / correspondance_annuaire.TABLE_FILENAME
        table_path.write_text("{corrompu", encoding="utf-8")
        correspondance_annuaire.vider_cache()
        self.assertEqual(self.client.get("/api/consommations?per_page=10").status_code, 200)
        self.assertEqual(self.client.get(f"/api/consommations/{conso_id}").status_code, 200)

    def test_reference_expose_pastilles_et_liens(self):
        tableau = Path(self._tmpdir) / correspondance_annuaire.TABLE_FILENAME
        sans_snapshot = self.client.get("/api/reference").get_json()
        refs = {r["nom"]: r["rattachement"] for r in sans_snapshot["referents"]}
        self.assertEqual(refs["Test Alpha"]["etat"], "sans_fiche")
        self.assertEqual(refs["Test Alpha"]["emoji"], "❌")
        self.assertEqual(refs["Test Alpha"]["libelle"], "Sans fiche")
        self.assertFalse(tableau.exists())

        self._charger_snapshot()
        photo_avant = self._photo()
        with patch.object(
            correspondance_annuaire, "adresse_fabhome",
            return_value="http://fabhome.test:3101",
        ):
            data = self.client.get("/api/reference").get_json()
        self.assertEqual(self._photo(), photo_avant)
        refs = {r["nom"]: r["rattachement"] for r in data["referents"]}
        preps = {p["nom"]: p["rattachement"] for p in data["preparateurs"]}

        alpha = refs["Test Alpha"]
        self.assertEqual((alpha["etat"], alpha["emoji"], alpha["libelle"]),
                         ("relie", "✅", "Relié"))
        self.assertEqual(alpha["url"], alpha["url_correspondance"])
        self.assertIn(
            f"/correspondance-annuaire?cle=referent:{self.ref_alpha}",
            unquote(alpha["url"]),
        )
        gamma = refs["Test Gamma"]
        self.assertEqual((gamma["etat"], gamma["emoji"], gamma["libelle"]),
                         ("a_confirmer", "🟡", "À confirmer"))
        self.assertIn(
            f"/correspondance-annuaire?cle=referent:{self.ref_gamma}",
            unquote(gamma["url"]),
        )
        self.assertEqual(unquote(gamma["url"]), gamma["url_correspondance"])
        absent = refs["Test Absent"]
        self.assertEqual((absent["etat"], absent["emoji"], absent["libelle"]),
                         ("sans_fiche", "❌", "Sans fiche"))
        self.assertIn(
            f"/correspondance-annuaire?cle=referent:{self.ref_absent}",
            unquote(absent["url"]),
        )
        beta = preps["Test Beta"]
        self.assertEqual((beta["etat"], beta["emoji"]),
                         ("relie", "✅"))
        self.assertEqual(beta["url"], beta["url_correspondance"])
        self.assertIn(
            f"/correspondance-annuaire?cle=preparateur:{self.prep_id}",
            unquote(beta["url"]),
        )

        # Référent ajouté après la table non validée : repli par nom.
        db = models.get_db()
        try:
            nouveau_id = db.execute(
                "INSERT INTO referents (nom, categorie, actif) "
                "VALUES ('Test Thêta', 'Professeur', 1)"
            ).lastrowid
            db.commit()
        finally:
            db.close()
        data = self.client.get("/api/reference").get_json()
        nouveau = next(
            r["rattachement"] for r in data["referents"]
            if r["id"] == nouveau_id
        )
        self.assertEqual((nouveau["etat"], nouveau["emoji"]),
                         ("relie", "✅"))
        self.assertEqual(nouveau["annuaire_id"], "h-0011")

        # Fiche archivée : candidat jaune, jamais vert, badge dans le détail.
        db = models.get_db()
        try:
            archive_id = db.execute(
                "INSERT INTO referents (nom, categorie, actif) "
                "VALUES ('Test Archive', 'Professeur', 1)"
            ).lastrowid
            db.commit()
        finally:
            db.close()
        fiches = FICHES + [{
            "id": "h-0099", "nom": "Archive", "prenom": "Test",
            "type_code": "enseignant", "type_libelle": "Enseignant",
            "classe": "", "date_naissance": "", "statut": "archive",
        }]
        reponse = self.client.post(
            "/api/correspondance-annuaire/snapshot",
            json={"nom_fichier": "annuaire.json",
                  "contenu": json.dumps({"humains": fiches})},
            headers=self.headers,
        )
        self.assertEqual(reponse.status_code, 200, reponse.data)
        etat = self.client.get("/api/correspondance-annuaire/etat").get_json()
        entree_archive = next(
            e for e in etat["data"]["entrees"]
            if e["cle"] == f"referent:{archive_id}"
        )
        self.assertEqual(entree_archive["statut"], "rattache")
        self.assertEqual(entree_archive["annuaire_id"], "h-0099")
        self.assertTrue(entree_archive["fiche"]["est_archive"])
        with patch.object(
            correspondance_annuaire, "adresse_fabhome",
            return_value="http://fabhome.test:3101",
        ):
            data = self.client.get("/api/reference").get_json()
        archive = {
            r["nom"]: r["rattachement"] for r in data["referents"]
        }["Test Archive"]
        self.assertEqual((archive["etat"], archive["emoji"], archive["libelle"]),
                         ("a_confirmer", "🟡", "À confirmer"))
        self.assertTrue(archive["est_archive"])
        self.assertIn("archivée", archive["detail"])
        self.assertTrue(archive["url"].startswith("/correspondance-annuaire"))

        # Pages : pastille dans les paramètres et sélection dans la correspondance.
        parametres = self.client.get("/parametres").get_data(as_text=True)
        self.assertIn("pastilleRattachement", parametres)
        self.assertIn('id="section-referents"', parametres)
        self.assertIn('id="section-preparateurs"', parametres)
        self.assertNotIn('id="refForm"', parametres)
        self.assertNotIn('id="prepForm"', parametres)
        corr_page = self.client.get(
            f"/correspondance-annuaire?cle=referent:{self.ref_gamma}"
        ).get_data(as_text=True)
        self.assertIn("selectionCle", corr_page)
        self.assertIn("corrSelectionInfo", corr_page)
        self.assertIn("corrVoirTout", corr_page)
        self.assertIn("est_archive", corr_page)
        self.assertIn("archivée", corr_page)


class CorrespondanceCaracteresSpeciauxTests(unittest.TestCase):
    """Règle 2026-12-23 : ignorer les caractères spéciaux des noms/prénoms."""

    @staticmethod
    def _fiche(identifiant, nom, prenom, type_code="enseignant", statut="actif"):
        return {
            "id": identifiant, "nom": nom, "prenom": prenom,
            "type_code": type_code, "type_libelle": type_code,
            "statut": statut,
        }

    def _table(self, fiches, nom, categorie="Professeur"):
        normalisees, _ = correspondance_annuaire.normaliser_fiches(fiches)
        referentiels = {
            "referents": [
                {"id": 1, "nom": nom, "categorie": categorie, "actif": 1}
            ],
            "preparateurs": [],
        }
        table = correspondance_annuaire.construire_table(normalisees, referentiels)
        return _entrees(table)["referent:1"]

    def test_tokens_identite_ignore_caracteres_speciaux_et_chiffres(self):
        cas = {
            "_AGENOR": ["agenor"],
            "*JAUZE": ["jauze"],
            "@Jean#Luc": ["jean", "luc"],
            "LEROY_10": ["leroy"],
            "Élève-2": ["eleve"],
        }
        for valeur, attendu in cas.items():
            with self.subTest(valeur=valeur):
                self.assertEqual(
                    correspondance_annuaire.tokens_identite(valeur), attendu
                )

    def test_archive_unique_rattachee_automatiquement(self):
        entree = self._table(
            [self._fiche("h-2582", "_AGENOR", "Laurent", statut="archive")],
            "Laurent AGENOR",
        )
        self.assertEqual(entree["statut"], "rattache")
        self.assertEqual(entree["motif"], "nom_unique")
        self.assertEqual(entree["methode"], "auto")
        self.assertEqual(entree["annuaire_id"], "h-2582")

    def test_caracteres_speciaux_des_deux_cotes(self):
        entree = self._table(
            [self._fiche("h-3001", "Dupont", "Marie", type_code="personnel")],
            "*DUPONT_10 @Marie", categorie="Agent technique",
        )
        self.assertEqual(entree["statut"], "rattache")
        self.assertEqual(entree["annuaire_id"], "h-3001")

    def test_plusieurs_archives_restent_ambigues(self):
        entree = self._table(
            [
                self._fiche("h-4001", "_MARTIN", "Paul", statut="archive"),
                self._fiche("h-4002", "*MARTIN", "Paul", statut="archive"),
            ],
            "Paul MARTIN",
        )
        self.assertEqual(entree["statut"], "a_verifier")
        self.assertEqual(entree["motif"], "homonymie")
        self.assertEqual(entree["candidats"], ["h-4001", "h-4002"])
        self.assertEqual(entree["annuaire_id"], "")

    def test_fiche_active_prioritaire_sur_archive_doublon(self):
        entree = self._table(
            [
                self._fiche("h-2710", "DORN", "Claire", statut="actif"),
                self._fiche("h-2639", "_DORN", "Claire", statut="archive"),
            ],
            "Claire DORN",
        )
        self.assertEqual(entree["statut"], "rattache")
        self.assertEqual(entree["annuaire_id"], "h-2710")
        self.assertEqual(entree["candidats"], ["h-2710"])

    def test_archive_doublon_exclue_des_cibles_et_des_candidats(self):
        fiches, _ = correspondance_annuaire.normaliser_fiches([
            self._fiche("h-2710", "DORN", "Claire", statut="actif"),
            self._fiche("h-2639", "_DORN", "Claire", statut="archive"),
        ])
        index = correspondance_annuaire.indexer_fiches(fiches)
        self.assertIn("h-2710", index["fiches"])
        self.assertNotIn("h-2639", index["fiches"])
        referentiels = {
            "referents": [
                {"id": 1, "nom": "Claire DORN", "categorie": "Professeur", "actif": 1}
            ],
            "preparateurs": [],
        }
        table = correspondance_annuaire.construire_table(
            fiches, referentiels, decisions={"referent:1": "h-2639"}
        )
        entree = _entrees(table)["referent:1"]
        self.assertEqual(entree["statut"], "rattache")
        self.assertEqual(entree["annuaire_id"], "h-2710")
        self.assertEqual(table["decisions_manuelles"], {})

    def test_archive_role_divergent_jamais_rattachee(self):
        entree = self._table(
            [self._fiche("h-2621", "*JAUZE", "Théo", statut="archive")],
            "Théo JAUZE", categorie="Agent technique",
        )
        self.assertEqual(entree["statut"], "a_verifier")
        self.assertEqual(entree["motif"], "role_divergent")
        self.assertEqual(entree["annuaire_id"], "")

    def test_snapshot_conserve_les_archivees(self):
        fiches, _ = correspondance_annuaire.normaliser_fiches([
            self._fiche("h-0001", "Alpha", "Test"),
            self._fiche("h-0002", "_AGENOR", "Laurent", statut="archive"),
        ])
        with tempfile.TemporaryDirectory(prefix="fabtrack-snap-") as tmp:
            chemin = Path(tmp) / correspondance_annuaire.SNAPSHOT_FILENAME
            correspondance_annuaire.ecrire_snapshot(chemin, fiches)
            relues = correspondance_annuaire.lire_snapshot_chemin(chemin)
            charge = json.loads(chemin.read_text(encoding="utf-8"))
        self.assertEqual(len(relues), 2)
        self.assertEqual({f["statut"] for f in relues}, {"actif", "archive"})
        self.assertEqual(charge["actifs"], 1)
        self.assertEqual(charge["archivees"], 1)


class CorrespondanceActionsReglesTests(unittest.TestCase):
    """Actions effectives des règles de tri, priorité manuelle et retour arrière."""

    def setUp(self):
        self.fiches = _fiches_normalisees()

    @staticmethod
    def _classes(action, fiche_id="h-0001", nom="Règle test"):
        return {
            "fiche:" + fiche_id: {
                "regle_id": 1, "regle_nom": nom, "action": action,
                "action_libelle": action,
            }
        }

    def _table(self, classements):
        fiches = correspondance_annuaire.appliquer_classements_aux_fiches(
            self.fiches, classements)
        return correspondance_annuaire.construire_table(fiches, REFERENTIELS)

    def test_ignorer_et_classer_a_part_hors_compteurs_et_pastille(self):
        table = self._table(self._classes("ignorer"))
        entries = _entrees(table)
        alpha = entries["referent:1"]
        self.assertEqual(alpha["statut"], "ignore")
        self.assertEqual(alpha["motif"], "regle_ignorer")
        self.assertEqual(alpha["annuaire_id"], "")
        self.assertFalse(alpha["copie_secondaire"])
        self.assertEqual(table["compteurs"]["total"]["total"], 14)
        self.assertEqual(table["compteurs"]["total"]["ignores"], 1)
        self.assertEqual(table["compteurs"]["total"]["rattaches"], 4)
        self.assertEqual(table["compteurs"]["total"]["a_verifier"], 6)
        ind = correspondance_annuaire.indicateur_rattachement(
            "ignore", classement=alpha.get("classement"))
        self.assertEqual(ind["etat"], "ignore")
        self.assertEqual(ind["libelle"], "Ignoré")

        table2 = self._table(self._classes("classer_a_part", "h-0002"))
        entries2 = _entrees(table2)
        self.assertEqual(entries2["referent:2"]["statut"], "technique")
        self.assertEqual(entries2["preparateur:1"]["statut"], "technique")
        self.assertEqual(table2["compteurs"]["total"]["techniques"], 2)
        self.assertEqual(table2["compteurs"]["total"]["total"], 13)
        self.assertEqual(table2["compteurs"]["total"]["rattaches"], 3)
        ind2 = correspondance_annuaire.indicateur_rattachement(
            "technique", classement=entries2["referent:2"].get("classement"))
        self.assertEqual(ind2["etat"], "technique")
        self.assertEqual(ind2["libelle"], "Classé à part")

    def test_copie_secondaire_jamais_auto_manuel_et_fiche_active(self):
        table = self._table(self._classes("copie_secondaire"))
        alpha = _entrees(table)["referent:1"]
        self.assertEqual(alpha["statut"], "non_rattache")
        self.assertEqual(alpha["motif"], "copie_secondaire")
        self.assertEqual(alpha["annuaire_id"], "")
        self.assertTrue(alpha["copie_secondaire"])
        self.assertNotEqual(alpha["methode"], "auto")
        ind = correspondance_annuaire.indicateur_rattachement(
            alpha["statut"], motif=alpha["motif"],
            classement=alpha.get("classement"))
        self.assertEqual(ind["libelle"], "Copie secondaire")
        self.assertNotEqual(ind["etat"], "relie")

        # Le classement manuel reste prioritaire sur la règle.
        decisions = {"referent:1": "h-0001"}
        fiches = correspondance_annuaire.appliquer_classements_aux_fiches(
            self.fiches, self._classes("copie_secondaire"))
        table_manuel = correspondance_annuaire.construire_table(
            fiches, REFERENTIELS, decisions=decisions)
        alpha_manuel = _entrees(table_manuel)["referent:1"]
        self.assertEqual(alpha_manuel["statut"], "rattache")
        self.assertEqual(alpha_manuel["methode"], "manuel")
        self.assertEqual(alpha_manuel["annuaire_id"], "h-0001")
        self.assertTrue(
            alpha_manuel["classement"]["prioritaire_manuel"])

        # La fiche active reste prioritaire sur l'archive classée copie.
        fiches_prio = list(self.fiches) + [{
            "id": "h-0013", "nom": "_Alpha", "prenom": "Test",
            "type_code": "enseignant", "type_libelle": "Enseignant",
            "classe": "1A", "annee_naissance": "2000",
            "date_renseignee": True, "statut": "archive",
        }]
        fiches_eff = correspondance_annuaire.appliquer_classements_aux_fiches(
            fiches_prio, self._classes("copie_secondaire", "h-0013"))
        table_prio = correspondance_annuaire.construire_table(
            fiches_eff, REFERENTIELS)
        alpha_prio = _entrees(table_prio)["referent:1"]
        self.assertEqual(alpha_prio["annuaire_id"], "h-0001")
        self.assertEqual(alpha_prio["methode"], "auto")
        self.assertFalse(alpha_prio["copie_secondaire"])

    def test_echec_lecture_classements_mis_en_cache(self):
        correspondance_annuaire.reinitialiser_cache_classements()
        appels = []

        def faux_urlopen(requete, timeout=None):
            appels.append(requete.full_url)
            raise URLError("refused")

        env = {"FABHOME_URL": "http://fabhome.test:3101",
               "PRETGO_API_TOKEN": "jeton-test"}
        with patch.dict(os.environ, env), patch.object(
            correspondance_annuaire, "urlopen", side_effect=faux_urlopen
        ):
            self.assertIsNone(
                correspondance_annuaire.recuperer_classements_fabhome()
            )
            self.assertIsNone(
                correspondance_annuaire.recuperer_classements_fabhome()
            )
            self.assertEqual(len(appels), 1)
            self.assertIsNone(
                correspondance_annuaire.recuperer_classements_fabhome(
                    forcer=True
                )
            )
            self.assertEqual(len(appels), 2)
        correspondance_annuaire.reinitialiser_cache_classements()

    def test_proposer_et_interdire_jamais_relies_automatiquement(self):
        table = self._table(self._classes("proposer_a_confirmer"))
        alpha = _entrees(table)["referent:1"]
        self.assertEqual(alpha["statut"], "a_verifier")
        self.assertEqual(alpha["motif"], "regle_a_confirmer")
        self.assertEqual(alpha["annuaire_id"], "")
        ind = correspondance_annuaire.indicateur_rattachement(
            alpha["statut"], motif=alpha["motif"],
            classement=alpha.get("classement"))
        self.assertEqual(ind["etat"], "a_confirmer")
        self.assertEqual(ind["emoji"], "🟡")
        self.assertEqual(ind["libelle"], "À confirmer")

        table2 = self._table(self._classes("interdire_lien_auto"))
        alpha2 = _entrees(table2)["referent:1"]
        self.assertEqual(alpha2["statut"], "a_verifier")
        self.assertEqual(alpha2["motif"], "lien_auto_interdit")
        self.assertEqual(alpha2["annuaire_id"], "")
        ind2 = correspondance_annuaire.indicateur_rattachement(
            alpha2["statut"], motif=alpha2["motif"],
            classement=alpha2.get("classement"))
        self.assertEqual(ind2["etat"], "ambigu")
        self.assertEqual(ind2["emoji"], "🟠")
        self.assertEqual(ind2["libelle"], "Ambiguë")

    def test_a_rattacher_et_classement_manuel_prioritaire(self):
        table = self._table(self._classes("a_rattacher"))
        alpha = _entrees(table)["referent:1"]
        self.assertEqual(alpha["statut"], "non_rattache")
        self.assertEqual(alpha["motif"], "a_rattacher_regle")
        self.assertTrue(alpha["a_rattacher_regle"])
        self.assertEqual(alpha["annuaire_id"], "")
        ind = correspondance_annuaire.indicateur_rattachement(
            alpha["statut"], motif=alpha["motif"],
            classement=alpha.get("classement"))
        self.assertEqual(ind["libelle"], "À rattacher")
        self.assertEqual(table["compteurs"]["total"]["non_rattaches"], 5)

        # Un lien manuel reste prioritaire même si la fiche est classée ignorer.
        fiches = correspondance_annuaire.appliquer_classements_aux_fiches(
            self.fiches, self._classes("ignorer"))
        table_manuel = correspondance_annuaire.construire_table(
            fiches, REFERENTIELS, decisions={"referent:1": "h-0001"})
        alpha_manuel = _entrees(table_manuel)["referent:1"]
        self.assertEqual(alpha_manuel["statut"], "rattache")
        self.assertEqual(alpha_manuel["methode"], "manuel")
        self.assertTrue(alpha_manuel["classement"]["prioritaire_manuel"])
        self.assertNotIn("ignores", table_manuel["compteurs"]["total"])

    def test_desactivation_retour_arriere_compteurs(self):
        baseline = correspondance_annuaire.construire_table(
            self.fiches, REFERENTIELS)
        self.assertEqual(baseline["compteurs"]["total"]["total"], 15)
        self.assertEqual(_entrees(baseline)["referent:1"]["statut"], "rattache")
        self.assertEqual(_entrees(baseline)["referent:1"]["annuaire_id"], "h-0001")

        avec_regle = self._table(self._classes("ignorer"))
        self.assertEqual(avec_regle["compteurs"]["total"]["total"], 14)
        self.assertEqual(avec_regle["compteurs"]["total"]["ignores"], 1)
        # Désactivation : FabHome renvoie une liste vide, les champs tri sont
        # effacés et les compteurs reviennent exactement à l'état normal.
        retour = self._table({})
        self.assertEqual(retour["compteurs"]["total"],
                         baseline["compteurs"]["total"])
        self.assertEqual(_entrees(retour)["referent:1"]["statut"], "rattache")
        self.assertEqual(_entrees(retour)["referent:1"]["annuaire_id"],
                         "h-0001")
        self.assertNotIn("ignores", retour["compteurs"]["total"])


if __name__ == "__main__":
    unittest.main()
