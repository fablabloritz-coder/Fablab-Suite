"""Tests du convertisseur d'exports Pronote vers l'Annuaire FabHome.

Toutes les données des fichiers factices sont inventées (noms, courriels,
dates, identifiants Pronote) et ne représentent aucune personne réelle.
"""

from __future__ import annotations

import contextlib
import csv
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts.pronote_annuaire import (  # noqa: E402
    CSV_COLUMNS,
    convert_files,
    main,
    write_report,
)


def _write(path, text, encoding='utf-8-sig'):
    Path(path).write_bytes(text.encode(encoding))
    return str(path)


class PronoteAnnuaireTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_eleves_colonnes_reordonnees_et_champs_ignores(self):
        source = _write(self.tmp / 'eleves.csv', (
            'Sexe,Classe,Adresse E-mail,Nom,Prénom,Né(e) le,'
            'Identifiant PRONOTE-ENT\n'
            'Féminin,BTS CIEL1,alice.fictive@example.test,Fictive,Alice,'
            '01/09/2008,P-ELEVE-1\n'
            'Masculin,CPGE PT*,,Fictif,Bob,,P-ELEVE-2\n'
        ))
        rows, report = convert_files({'eleves': source})

        self.assertEqual(len(rows), 2)
        premier = rows[0]
        self.assertEqual(premier['nom'], 'Fictive')
        self.assertEqual(premier['prenom'], 'Alice')
        self.assertEqual(premier['courriel'], 'alice.fictive@example.test')
        self.assertEqual(premier['type'], 'Élève')
        self.assertEqual(premier['classe'], 'BTS CIEL1')
        self.assertEqual(premier['acces'], 'aucun')
        self.assertEqual(premier['statut'], 'actif')
        self.assertEqual(premier['telephone'], '')
        self.assertEqual(premier['note'], '')
        self.assertEqual(premier['date_naissance'], '2008-09-01')
        self.assertEqual(premier['pronote_id'], 'P-ELEVE-1')
        self.assertEqual(rows[1]['classe'], 'CPGE PT*')
        self.assertEqual(rows[1]['courriel'], '')
        self.assertEqual(rows[1]['date_naissance'], '')

        eleves = report['par_type']['Élève']
        self.assertEqual(eleves['lignes'], 2)
        self.assertEqual(eleves['avec_pronote_id'], 2)
        self.assertEqual(eleves['avec_date_naissance'], 1)
        self.assertEqual(eleves['avec_classe'], 2)
        self.assertEqual(eleves['classes_distinctes'], 2)
        self.assertEqual(eleves['avec_courriel'], 1)
        self.assertEqual(eleves['sans_courriel'], 1)
        self.assertEqual(report['fichiers']['eleves']['encodage'], 'utf-8-sig')
        self.assertEqual(report['fichiers']['eleves']['separateur'], ',')
        self.assertEqual(report['fichiers']['eleves']['lignes_entete'], 1)

    def test_guillemets_pronote_et_colonnes_vides_finales(self):
        entete = (
            'Nom,Prénom,' + '"""Né(e) le""",Sexe,Classe,"""Adresse E-mail""",'
            '"""Identifiant PRONOTE-ENT""",,,,,,,,,,,,,,,,,,'
        )
        ligne = (
            'Fictive,Alice,"""12/03/2009""",Féminin,"""2GT3""",'
            'alice.fictive@example.test,P-ELEVE-3,,,,,,,,,,,,,,,,,,'
        )
        source = _write(
            self.tmp / 'eleves.csv', entete + '\n' + ligne + '\n')
        rows, report = convert_files({'eleves': source})

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['date_naissance'], '2009-03-12')
        self.assertEqual(rows[0]['classe'], '2GT3')
        self.assertEqual(rows[0]['pronote_id'], 'P-ELEVE-3')
        self.assertEqual(rows[0]['courriel'], 'alice.fictive@example.test')
        self.assertEqual(
            report['fichiers']['eleves']['colonnes_entete'][2], 'Né(e) le')
        self.assertEqual(
            report['fichiers']['eleves']['colonnes_detectees']['date_naissance'],
            'Né(e) le')

    def test_classe_ressemblant_a_une_date_videe_et_comptee(self):
        source = _write(self.tmp / 'eleves.csv', (
            'Nom,Prénom,Né(e) le,Sexe,Classe,Adresse E-mail,'
            'Identifiant PRONOTE-ENT\n'
            'Fictive,Alice,01/01/2007,Féminin,05/12/1901,,P-ELEVE-9\n'
        ))
        rows, report = convert_files({'eleves': source})

        self.assertEqual(rows[0]['classe'], '')
        self.assertEqual(
            report['anomalies']['classes_ressemblant_a_une_date'], 1)
        self.assertEqual(
            report['fichiers']['eleves']['classes_ressemblant_a_une_date'], 1)
        self.assertEqual(report['par_type']['Élève']['avec_classe'], 0)

    def test_professeurs_point_virgule_cp1252_et_ordre_libre(self):
        source = _write(self.tmp / 'professeurs.csv', (
            'Prénom;Nom;Né(e) le;Adresse E-mail;Identifiant PRONOTE-ENT;'
            'Classe;\n'
            'Claire;Martin;15/04/1980;claire.martin@example.test;'
            'P-PROF-1;3A;\n'
            ';Durand;;;P-PROF-2;;\n'
        ), encoding='cp1252')
        rows, report = convert_files({'professeurs': source})

        self.assertEqual(len(rows), 2)
        self.assertTrue(all(row['type'] == 'Enseignant' for row in rows))
        self.assertTrue(all(row['classe'] == '' for row in rows))
        self.assertEqual(rows[0]['date_naissance'], '1980-04-15')
        self.assertEqual(rows[0]['courriel'], 'claire.martin@example.test')
        self.assertEqual(rows[0]['note'], '')
        self.assertEqual(rows[1]['prenom'], '')
        self.assertEqual(rows[1]['date_naissance'], '')
        self.assertEqual(rows[1]['courriel'], '')
        self.assertEqual(
            report['fichiers']['professeurs']['encodage'], 'cp1252')
        self.assertEqual(
            report['fichiers']['professeurs']['separateur'], ';')
        self.assertEqual(report['fichiers']['professeurs']['prenoms_vides'], 1)
        self.assertEqual(
            report['par_type']['Enseignant']['avec_date_naissance'], 1)
        self.assertEqual(report['par_type']['Enseignant']['avec_courriel'], 1)

    def test_personnels_entete_deux_lignes_libelle_en_note(self):
        source = _write(self.tmp / 'personnels.csv', (
            'Fonction;;Civilité;Nom;Prénoms;E-mail;Identifiant PRONOTE-ENT;\n'
            'Libellé;Genre;;;;;;\n'
            'Secrétaire;Administratif;Mme;Martin;Claire;'
            'claire.martin@example.test;P-PERS-1;\n'
            'AESH;Accompagnant;M.;Durand;Paul;;P-PERS-2;\n'
            'Agent;Autre fonction;M.;Petit;;;P-PERS-3;\n'
        ), encoding='utf-8')
        rows, report = convert_files({'personnels': source})

        self.assertEqual(len(rows), 3)
        self.assertTrue(all(row['type'] == 'Personnel' for row in rows))
        self.assertEqual(rows[0]['note'], 'Secrétaire')
        self.assertEqual(rows[1]['note'], 'AESH')
        self.assertEqual(rows[2]['note'], 'Agent')
        self.assertEqual(rows[0]['date_naissance'], '')
        self.assertEqual(rows[2]['prenom'], '')
        self.assertEqual(rows[2]['courriel'], '')
        fichier = report['fichiers']['personnels']
        self.assertEqual(fichier['lignes_entete'], 2)
        self.assertEqual(fichier['encodage'], 'utf-8')
        self.assertEqual(fichier['separateur'], ';')
        self.assertEqual(fichier['colonnes_detectees']['fonction'],
                         'Fonction Libellé')
        self.assertEqual(fichier['prenoms_vides'], 1)
        self.assertEqual(report['par_type']['Personnel']['avec_note'], 3)

    def test_personnels_contient_lignes_eleves_dedupliquees(self):
        eleves = _write(self.tmp / 'eleves.csv', (
            'Nom,Prénom,Né(e) le,Sexe,Classe,Adresse E-mail,'
            'Identifiant PRONOTE-ENT\n'
            'Fictive,Alice,12/03/2009,Féminin,2GT3,'
            'alice.fictive@example.test,P-ELEVE-3\n'
        ))
        personnels = _write(self.tmp / 'personnels.csv', (
            'Fonction,,Civilité,Nom,Prénoms,E-mail,Identifiant PRONOTE-ENT\n'
            'Libellé,Genre,,,,,,\n'
            'Secrétaire,Administratif,Mme,Martin,Claire,'
            'claire.martin@example.test,P-PERS-1\n'
            'Fictive,Alice,12/03/2009,Féminin,2GT3,'
            'alice.fictive@example.test,P-ELEVE-3\n'
            'Fictif,Bob,02/02/2010,Masculin,2GT3,'
            'bob.fictif@example.test,P-ELEVE-4\n'
        ))
        rows, report = convert_files({
            'eleves': eleves,
            'personnels': personnels,
        })

        self.assertEqual(len(rows), 3)
        self.assertEqual(
            [row['type'] for row in rows], ['Élève', 'Personnel', 'Élève'])
        eleve_personnels = rows[2]
        self.assertEqual(eleve_personnels['nom'], 'Fictif')
        self.assertEqual(eleve_personnels['prenom'], 'Bob')
        self.assertEqual(eleve_personnels['classe'], '2GT3')
        self.assertEqual(eleve_personnels['date_naissance'], '2010-02-02')
        self.assertEqual(eleve_personnels['pronote_id'], 'P-ELEVE-4')
        self.assertEqual(eleve_personnels['note'], '')
        self.assertEqual(rows[1]['note'], 'Secrétaire')

        self.assertEqual(report['par_type']['Élève']['lignes'], 2)
        self.assertEqual(report['par_type']['Personnel']['lignes'], 1)
        self.assertEqual(
            report['doublons']['pronote_id_lignes_ignorees'], 1)
        self.assertEqual(report['doublons']['pronote_id_conflits'], 0)
        self.assertEqual(
            report['anomalies']['personnels_lignes_eleves'], 2)
        self.assertEqual(
            report['anomalies']['personnels_lignes_eleves_doublons'], 1)
        self.assertEqual(
            report['anomalies']['personnels_lignes_eleves_conservees'], 1)

    def test_sans_pronote_id_doublons_et_rapport_sans_donnees(self):
        source = _write(self.tmp / 'eleves.csv', (
            'Nom,Prénom,Né(e) le,Classe,Adresse E-mail,'
            'Identifiant PRONOTE-ENT\n'
            'Manuel,SansId,10/10/2010,2GT1,,\n'
            'Fictive,Alice,01/09/2008,2GT1,alice.fictive@example.test,'
            'P-3001\n'
            'Fictive,Alice,01/09/2008,2GT1,alice.fictive@example.test,'
            'P-3001\n'
            'Fictive,Alice,01/09/2008,2GT1,alice.fictive@example.test,'
            'P-3002\n'
            'Fictive,Alice,02/09/2008,2GT1,alice.fictive@example.test,'
            'P-3003\n'
            'Conflit,Nom,01/01/2000,2GT1,,P-3004\n'
            'Autre,Nom,01/01/2000,2GT1,,P-3004\n'
            'SansDate,Paul,,2GT1,,P-3005\n'
            'SansDate,Paul,,2GT1,,P-3006\n'
        ))
        rows, report = convert_files({'eleves': source})

        self.assertEqual(len(rows), 7)
        self.assertEqual(rows[0]['nom'], 'Manuel')
        self.assertEqual(rows[0]['pronote_id'], '')
        self.assertEqual(report['sans_pronote_id'], 1)
        self.assertEqual(report['par_type']['Élève']['sans_pronote_id'], 1)
        self.assertEqual(report['par_type']['Élève']['avec_pronote_id'], 6)
        self.assertEqual(
            report['doublons']['pronote_id_lignes_ignorees'], 1)
        self.assertEqual(report['doublons']['pronote_id_conflits'], 1)
        self.assertEqual(report['doublons']['nom_prenom'],
                         {'lignes_en_trop': 3, 'groupes': 2})
        self.assertEqual(report['doublons']['nom_prenom_date'],
                         {'lignes_en_trop': 1, 'groupes': 1})
        self.assertEqual(report['doublons']['nom_prenom_par_type'],
                         {'Élève': 2})
        self.assertEqual(report['doublons']['courriel_partage'],
                         {'lignes': 3, 'groupes': 1})
        self.assertEqual(rows[0]['courriel'], '')
        self.assertEqual(report['par_type']['Élève']['sans_courriel'], 4)

        rapport_path = self.tmp / 'rapport.json'
        write_report(report, rapport_path)
        texte = rapport_path.read_text(encoding='utf-8')
        for interdit in (
                'Fictive', 'Alice', 'Manuel', 'SansId', 'Conflit',
                'SansDate', 'Paul', 'alice.fictive', '@example.test',
                '01/09/2008', '2008-09-01', 'P-3001', 'P-3004'):
            self.assertNotIn(interdit, texte)
        self.assertIn('"sans_pronote_id": 1', texte)

    def test_cli_ecrit_csv_gabarit_et_rapport(self):
        source = _write(self.tmp / 'eleves.csv', (
            'Nom,Prénom,Né(e) le,Classe,Adresse E-mail,'
            'Identifiant PRONOTE-ENT\n'
            'Fictive,Alice,01/09/2008,2GT3,,P-CLI-1\n'
        ))
        sortie = self.tmp / 'annuaire-import.csv'
        rapport = self.tmp / 'rapport.json'
        tampon = io.StringIO()
        with contextlib.redirect_stdout(tampon):
            code = main([
                '--eleves', source, '--out', str(sortie),
                '--report', str(rapport),
            ])

        self.assertEqual(code, 0)
        self.assertTrue(sortie.exists())
        self.assertTrue(rapport.exists())
        with sortie.open(encoding='utf-8-sig', newline='') as handle:
            lignes = list(csv.reader(handle, delimiter=';'))
        self.assertEqual(lignes[0], list(CSV_COLUMNS))
        self.assertEqual(len(lignes[0]), 12)
        self.assertEqual(len(lignes), 2)
        self.assertEqual(lignes[1][0], '')
        self.assertEqual(lignes[1][1], 'Fictive')
        self.assertEqual(lignes[1][4], 'Élève')
        self.assertEqual(lignes[1][5], '2GT3')
        self.assertEqual(lignes[1][10], 'P-CLI-1')
        self.assertEqual(lignes[1][11], '2008-09-01')
        self.assertNotIn('Fictive', tampon.getvalue())
        self.assertNotIn('Alice', tampon.getvalue())

    def test_tabulation_et_professeur_sans_prenom(self):
        source = _write(self.tmp / 'professeurs.csv', (
            'Nom\tPrénom\tNé(e) le\tAdresse E-mail\t'
            'Identifiant PRONOTE-ENT\n'
            'Fictif\tClaire\t\t\tP-TAB-1\n'
        ))
        rows, report = convert_files({'professeurs': source})

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['type'], 'Enseignant')
        self.assertEqual(rows[0]['pronote_id'], 'P-TAB-1')
        self.assertEqual(
            report['fichiers']['professeurs']['separateur'], 'tabulation')

    def test_date_invalide_comptee_et_videe(self):
        source = _write(self.tmp / 'eleves.csv', (
            'Nom,Prénom,Né(e) le,Classe,Identifiant PRONOTE-ENT\n'
            'Fictive,Alice,32/13/2008,2GT3,P-DATE-1\n'
        ))
        rows, report = convert_files({'eleves': source})

        self.assertEqual(rows[0]['date_naissance'], '')
        self.assertEqual(report['anomalies']['dates_invalides'], 1)

    def test_colonne_nom_absente_ou_fichier_vide_refuses(self):
        sans_nom = _write(
            self.tmp / 'eleves.csv', 'Prénom,Classe\nAlice,2GT3\n')
        with self.assertRaises(ValueError) as ctx:
            convert_files({'eleves': sans_nom})
        self.assertIn('Nom', str(ctx.exception))

        vide = _write(self.tmp / 'eleves.csv', '\n\n')
        with self.assertRaises(ValueError) as ctx:
            convert_files({'eleves': vide})
        self.assertIn('vide', str(ctx.exception).lower())

    def test_cli_sans_export_refuse(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                main(['--out', str(self.tmp / 'sortie.csv')])


if __name__ == '__main__':
    unittest.main()
