"""Tests FabHome : l'Annuaire (répertoire des humains de la FabLab Suite).

Couvre les règles validées : types éditables à code stable, identifiants
jamais réutilisés, ajout/modification, import CSV avec essai à blanc, blocages
d'en-tête et de lignes, courriel vide/partagé, nom en double signalé, conflits,
départs en archive, changement de classe et année scolaire avec historique.
"""

import html as html_module
import io
import json
import re
import sqlite3
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from datetime import date
from unittest.mock import patch

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

HEADER = 'id;nom;prenom;courriel;type;classe;acces;statut;telephone;note'
HEADER_12 = HEADER + ';pronote_id;date_naissance'
EXEMPLE = """id;nom;prenom;courriel;type;classe;acces;statut;telephone;note
h-0001;Dupont;Marie;marie.dupont@exemple.fr;enseignant;;admin;actif;;
h-0002;Martin;Paul;paul.martin@exemple.fr;eleve;2GT3;aucun;actif;;
h-0003;Leroy;Sophie;;eleve;1G2;aucun;actif;;
h-0004;Grandjean;Marc;;externe;;aucun;actif;06 00 00 00 00;plombier référent
h-0005;Comptoir prêts;;;partage;;partage;actif;;
h-0006;Martin;Claire;paul.martin@exemple.fr;parent;;aucun;actif;;parent de Paul
"""


class AnnuaireTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='fabhome-annuaire-')
        cls._old_db = os.environ.get('FABHOME_DB')
        cls._old_data = os.environ.get('FABHOME_DATA')
        os.environ['FABHOME_DB'] = os.path.join(cls._tmpdir, 'fabhome.db')
        os.environ['FABHOME_DATA'] = cls._tmpdir

        import models as fabhome_models
        cls._old_models_db = fabhome_models.DB_PATH
        fabhome_models.DB_PATH = os.environ['FABHOME_DB']
        fabhome_models.init_db()
        cls.models = fabhome_models

        import annuaire as annuaire_module
        cls.annuaire = annuaire_module

        import keycloak_comptes as keycloak_comptes_module
        cls.keycloak_comptes = keycloak_comptes_module

        from routes import annuaire as annuaire_routes_module
        cls.annuaire_routes = annuaire_routes_module

        import app as app_module
        app_module.app.config['TESTING'] = True
        cls.app = app_module.app
        cls.admin = app_module.app.test_client()
        with cls.admin.session_transaction() as session:
            session['admin_logged_in'] = True
            session['admin_username'] = 'admin'
            session['admin_role'] = 'admin'
            # Déverrouillage admin valide : pas de fenêtre de confirmation
            # dans les tests d'écran, sans patcher globalement test_client.
            session['admin_unlocked_at'] = time.time()
        cls.anon = app_module.app.test_client()

    @classmethod
    def tearDownClass(cls):
        cls.models.DB_PATH = cls._old_models_db
        for key, value in (('FABHOME_DB', cls._old_db),
                           ('FABHOME_DATA', cls._old_data)):
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        conn = self.models.get_db()
        for table in ('annuaire_historique_classes', 'annuaire_humains',
                      'annuaire_profils_droits',
                      'annuaire_profils_autorisations',
                      'annuaire_types', 'annuaire_annees', 'annuaire_meta'):
            conn.execute(f'DELETE FROM {table}')
        conn.commit()
        conn.close()
        self.models.init_db()
        self.keycloak_comptes.reinitialiser_cache()

    # ── Helpers ────────────────────────────────────────────────

    def _csv(self, rows, delimiter=';'):
        lines = [delimiter.join(HEADER.split(';'))]
        for row in rows:
            lines.append(delimiter.join(str(cell) for cell in row))
        return '\n'.join(lines) + '\n'

    def _row(self, human_id='', nom='Dupont', prenom='Marie',
             courriel='marie@exemple.fr', type_='enseignant', classe='',
             acces='aucun', statut='actif', telephone='', note=''):
        return [human_id, nom, prenom, courriel, type_, classe, acces,
                statut, telephone, note]

    def _count_humains(self):
        return len(self.annuaire.list_humains())

    def _add_types_exemple(self):
        self.annuaire.add_type('Partage')

    def _row_etendu(self, human_id='', nom='Dupont', prenom='Marie',
                    courriel='marie@exemple.fr', type_='enseignant',
                    classe='', acces='aucun', statut='actif',
                    telephone='', note='', pronote_id='',
                    date_naissance=''):
        return self._row(
            human_id, nom, prenom, courriel, type_, classe, acces, statut,
            telephone, note) + [pronote_id, date_naissance]

    def _csv_etendu(self, rows, delimiter=';'):
        lines = [delimiter.join(HEADER_12.split(';'))]
        for row in rows:
            lines.append(delimiter.join(str(cell) for cell in row))
        return '\n'.join(lines) + '\n'

    def _set_pronote_id(self, human_id, pronote_id='', date_naissance=''):
        conn = self.models.get_db()
        conn.execute(
            'UPDATE annuaire_humains SET pronote_id=?, date_naissance=? '
            'WHERE id=?', (pronote_id, date_naissance, human_id))
        conn.commit()
        conn.close()

    # ── Types ──────────────────────────────────────────────────

    def test_types_par_defaut_ajout_et_renommage_code_stable(self):
        types = self.annuaire.list_types()
        self.assertEqual(
            [t['code'] for t in types],
            ['eleve', 'enseignant', 'personnel', 'externe',
             'responsable', 'preparateur'])
        self.assertEqual(types[0]['libelle'], 'Élève')
        self.assertEqual(types[4]['libelle'], 'Responsable')
        self.assertEqual(types[5]['libelle'], 'Préparateur')

        code, error = self.annuaire.add_type('Bénévole')
        self.assertEqual(code, 'benevole')
        self.assertEqual(error, '')
        code2, _ = self.annuaire.add_type('Bénévole')
        self.assertIsNone(code2)
        _, error = self.annuaire.add_type('   ')
        self.assertTrue(error)

        # Renommer un type ne change pas son code stable.
        self.assertEqual(self.annuaire.rename_type('eleve', 'Élèves'), '')
        eleve = self.annuaire.get_type('eleve')
        self.assertEqual(eleve['libelle'], 'Élèves')

    def test_migration_ajoute_les_types_manquants_sans_toucher_aux_existants(self):
        conn = self.models.get_db()
        conn.execute("UPDATE annuaire_types SET libelle='Élèves' WHERE code='eleve'")
        conn.execute("DELETE FROM annuaire_types WHERE code IN ('responsable','preparateur')")
        conn.commit()
        conn.close()
        self.models.init_db()
        types = {t['code']: t['libelle']
                 for t in self.annuaire.list_types()}
        self.assertEqual(types['eleve'], 'Élèves')
        self.assertEqual(types['responsable'], 'Responsable')
        self.assertEqual(types['preparateur'], 'Préparateur')

        # Un libellé déjà présent sous un autre code n'est pas dupliqué.
        conn = self.models.get_db()
        conn.execute("DELETE FROM annuaire_types WHERE code='responsable'")
        conn.execute("UPDATE annuaire_types SET libelle='Responsable' WHERE code='externe'")
        conn.commit()
        conn.close()
        self.models.init_db()
        types = {t['code']: t['libelle']
                 for t in self.annuaire.list_types()}
        self.assertNotIn('responsable', types)
        self.assertEqual(types['externe'], 'Responsable')
        self.assertEqual(types['preparateur'], 'Préparateur')

    def test_type_inconnu_bloque_l_ajout_manuel(self):
        human_id, errors = self.annuaire.create_humain({
            'nom': 'Test', 'type': 'inconnu', 'acces': 'aucun',
            'statut': 'actif'})
        self.assertIsNone(human_id)
        self.assertTrue(any('Type inconnu' in e for e in errors))

    # ── Ajout / modification à la main ─────────────────────────

    def test_ajout_manuel_identifiants_jamais_reutilises(self):
        first, errors = self.annuaire.create_humain({
            'nom': 'Dupont', 'prenom': 'Marie', 'type': 'eleve',
            'classe': '2GT3', 'acces': 'aucun', 'statut': 'actif'})
        self.assertEqual(errors, [])
        self.assertEqual(first, 'h-0001')

        second, _ = self.annuaire.create_humain({
            'nom': 'Martin', 'type': 'enseignant', 'classe': '1G2',
            'acces': 'admin', 'statut': 'actif'})
        self.assertEqual(second, 'h-0002')
        # La classe est ignorée (vidée) pour un non-élève.
        self.assertEqual(
            self.annuaire.get_humain(second)['classe'], '')

        # Archivage puis nouvelle fiche : l'identifiant n'est jamais réutilisé.
        self.annuaire.update_humain(first, {
            'nom': 'Dupont', 'prenom': 'Marie', 'type': 'eleve',
            'classe': '2GT3', 'acces': 'aucun', 'statut': 'archive'})
        third, _ = self.annuaire.create_humain({
            'nom': 'Leroy', 'type': 'externe', 'acces': 'aucun',
            'statut': 'actif'})
        self.assertEqual(third, 'h-0003')

    def test_validations_ajout_manuel(self):
        _, errors = self.annuaire.create_humain({
            'nom': '', 'type': 'eleve', 'acces': 'pirate',
            'statut': 'inconnu'})
        joined = ' '.join(errors)
        self.assertIn('nom', joined.lower())
        self.assertIn('accès', joined)
        self.assertIn('statut', joined)
        self.assertEqual(self._count_humains(), 0)

    def test_modification_fiche_et_historique_classe(self):
        human_id, _ = self.annuaire.create_humain({
            'nom': 'Martin', 'prenom': 'Paul', 'type': 'eleve',
            'classe': '2GT3', 'acces': 'aucun', 'statut': 'actif'})
        ok, errors = self.annuaire.update_humain(human_id, {
            'nom': 'Martin', 'prenom': 'Paul', 'type': 'eleve',
            'classe': '1G2', 'acces': 'aucun', 'statut': 'actif',
            'note': 'redoublant'})
        self.assertTrue(ok)
        self.assertEqual(errors, [])
        human = self.annuaire.get_humain(human_id)
        self.assertEqual(human['classe'], '1G2')
        self.assertEqual(human['note'], 'redoublant')
        annee = self.annuaire.get_school_year_info()['annee']
        hist = [h for h in human['historique'] if h['annee_scolaire'] == annee]
        self.assertEqual(len(hist), 1)
        self.assertEqual(hist[0]['classe'], '1G2')

    # ── Import CSV : exemple, essai à blanc, séparateur ────────

    def test_exemple_csv_complet_apres_ajout_des_types(self):
        self._add_types_exemple()
        report = self.annuaire.analyze_import(EXEMPLE)
        self.assertTrue(report['ok'], report['errors'])
        self.assertEqual(report['counts']['ajout'], 6)
        self.assertEqual(report['counts']['depart'], 0)
        # Essai à blanc : aucune écriture.
        self.assertEqual(self._count_humains(), 0)

        applied = self.annuaire.apply_import(EXEMPLE)
        self.assertTrue(applied['applied'])
        humans = {h['id']: h for h in self.annuaire.list_humains()}
        self.assertEqual(sorted(humans), [f'h-000{i}' for i in range(1, 7)])
        self.assertEqual(humans['h-0005']['nom'], 'Comptoir prêts')
        self.assertEqual(humans['h-0005']['prenom'], '')
        self.assertEqual(humans['h-0005']['type_code'], 'partage')
        self.assertEqual(humans['h-0006']['type_code'], 'responsable')
        self.assertEqual(humans['h-0004']['note'], 'plombier référent')
        # Courriel partagé et courriels vides acceptés.
        self.assertEqual(humans['h-0002']['courriel'], 'paul.martin@exemple.fr')
        self.assertEqual(humans['h-0006']['courriel'], 'paul.martin@exemple.fr')
        self.assertEqual(humans['h-0003']['courriel'], '')
        self.assertEqual(humans['h-0005']['classe'], '')

    def test_anciens_noms_parent_et_fabmanager_correspondent_aux_nouveaux_types(self):
        csv_text = self._csv([
            self._row('h-0001', nom='Parent', prenom='Test', type_='parent'),
            self._row('h-0002', nom='Fab', prenom='Manager', type_='fabmanager'),
        ])
        report = self.annuaire.analyze_import(csv_text)
        self.assertTrue(report['ok'], report['errors'])
        self.assertEqual(report['types_inconnus'], [])
        self.annuaire.apply_import(csv_text)
        humans = {h['id']: h for h in self.annuaire.list_humains()}
        self.assertEqual(humans['h-0001']['type_code'], 'responsable')
        self.assertEqual(humans['h-0002']['type_code'], 'preparateur')

        # Si l'admin a déjà créé un type parent, l'ancien code garde la main.
        code, error = self.annuaire.add_type('Parent')
        self.assertEqual(code, 'parent', error)
        report = self.annuaire.analyze_import(self._csv([
            self._row('h-0003', nom='Ancien', prenom='Parent', type_='parent')]))
        self.assertTrue(report['ok'], report['errors'])
        self.assertEqual(report['lines'][0]['data']['type_code'], 'parent')

    def test_types_manquants_signales_pour_l_ajout_guide(self):
        report = self.annuaire.analyze_import(EXEMPLE)
        self.assertFalse(report['ok'])
        self.assertEqual(report['types_inconnus'], ['partage'])
        # Après ajout explicite des types, l'essai à blanc passe.
        for label in report['types_inconnus']:
            code, error = self.annuaire.add_type(label)
            self.assertTrue(code, error)
        report = self.annuaire.analyze_import(EXEMPLE)
        self.assertTrue(report['ok'], report['errors'])
        self.assertEqual(report['types_inconnus'], [])

    def test_delimiteur_virgule_detecte(self):
        csv_text = self._csv([self._row(nom='Virgule', type_='externe')],
                             delimiter=',')
        report = self.annuaire.analyze_import(csv_text)
        self.assertTrue(report['ok'], report['errors'])
        self.assertEqual(report['delimiter'], ',')
        self.assertEqual(report['counts']['ajout'], 1)

    def test_entete_manquante_ou_renommee_bloque(self):
        missing = EXEMPLE.replace(';telephone', '')
        report = self.annuaire.analyze_import(missing)
        self.assertFalse(report['ok'])
        self.assertTrue(any('telephone' in e for e in report['errors']))

        renamed = EXEMPLE.replace('prenom;', 'firstname;')
        report = self.annuaire.analyze_import(renamed)
        self.assertFalse(report['ok'])
        self.assertTrue(any('prenom' in e for e in report['errors']))
        self.assertTrue(any('firstname' in e for e in report['errors']))

        applied = self.annuaire.apply_import(missing)
        self.assertFalse(applied['applied'])
        self.assertEqual(self._count_humains(), 0)

    def test_blocages_de_lignes_et_aucune_ecriture(self):
        rows = [
            self._row('h-0001', nom='', type_='eleve'),
            self._row('h-0002', nom='Acces', type_='externe', acces='root'),
            self._row('h-0003', nom='Statut', type_='externe', statut='parti'),
            self._row('h-0004', nom='Type', type_='fantome'),
            self._row('h-0005', nom='Valide', type_='externe'),
        ]
        report = self.annuaire.analyze_import(self._csv(rows))
        self.assertFalse(report['ok'])
        self.assertEqual(report['counts']['erreur'], 4)
        self.assertEqual(report['counts']['ajout'], 1)
        self.assertEqual(
            sum(1 for line in report['lines'] if line['action'] == 'erreur'), 4)
        applied = self.annuaire.apply_import(self._csv(rows))
        self.assertFalse(applied['applied'])
        # Même la ligne valide n'est pas écrite tant qu'un blocage existe.
        self.assertEqual(self._count_humains(), 0)

    def test_courriel_vide_partage_et_nom_double_non_bloquants(self):
        rows = [
            self._row('h-0001', nom='Martin', prenom='Paul', courriel=''),
            self._row('h-0002', nom='Martin', prenom='Claire',
                      courriel='famille@exemple.fr', type_='externe'),
            self._row('h-0003', nom='Martin', prenom='Paul',
                      courriel='famille@exemple.fr', type_='externe'),
        ]
        report = self.annuaire.analyze_import(self._csv(rows))
        self.assertTrue(report['ok'], report['errors'])
        joined = ' '.join(report['avertissements'])
        self.assertIn('Nom en double', joined)
        self.assertIn('Courriel partagé', joined)
        applied = self.annuaire.apply_import(self._csv(rows))
        self.assertTrue(applied['applied'])
        self.assertEqual(self._count_humains(), 3)

    # ── Changements, départs, conflits ─────────────────────────

    def test_changement_de_classe_et_depart_propose_en_archive(self):
        eleve, _ = self.annuaire.create_humain({
            'nom': 'Martin', 'prenom': 'Paul', 'type': 'eleve',
            'classe': '2GT3', 'acces': 'aucun', 'statut': 'actif'})
        parti, _ = self.annuaire.create_humain({
            'nom': 'Dupont', 'prenom': 'Marie', 'type': 'enseignant',
            'acces': 'admin', 'statut': 'actif'})
        self._set_pronote_id(parti, 'P-PARTI-1')
        csv_text = self._csv([
            self._row(eleve, nom='Martin', prenom='Paul',
                      courriel='marie@exemple.fr', type_='eleve',
                      classe='1G2')])
        report = self.annuaire.analyze_import(csv_text)
        self.assertTrue(report['ok'], report['errors'])
        self.assertEqual(report['counts']['modification'], 1)
        self.assertEqual(report['counts']['depart'], 1)
        # Mettre à jour une fiche existante ne la compte pas deux fois :
        # aucun faux avertissement de nom ou de courriel en double.
        self.assertEqual(report['avertissements'], [])
        change = report['changements'][0]
        fields = {c['champ']: (c['avant'], c['apres']) for c in change['changes']}
        self.assertEqual(fields['classe'], ('2GT3', '1G2'))
        depart = report['departs'][0]
        self.assertEqual(depart['id'], parti)
        self.assertIn('archive', depart['changes'][0]['apres'])

        applied = self.annuaire.apply_import(csv_text)
        self.assertTrue(applied['applied'])
        self.assertEqual(self.annuaire.get_humain(eleve)['classe'], '1G2')
        archived = self.annuaire.get_humain(parti)
        self.assertIsNotNone(archived)
        self.assertEqual(archived['statut'], 'archive')

        # Une fiche déjà archivée et absente n'est plus reproposée en départ.
        report2 = self.annuaire.analyze_import(csv_text)
        self.assertEqual(report2['counts']['depart'], 0)

    def test_conflit_id_avec_autre_nom_rien_n_est_ecrase(self):
        human_id, _ = self.annuaire.create_humain({
            'nom': 'Dupont', 'prenom': 'Marie', 'type': 'enseignant',
            'acces': 'admin', 'statut': 'actif'})
        csv_text = self._csv([
            self._row(human_id, nom='Martin', prenom='Paul', type_='externe')])
        report = self.annuaire.analyze_import(csv_text)
        self.assertTrue(report['ok'], report['errors'])
        self.assertEqual(report['counts']['conflit'], 1)
        applied = self.annuaire.apply_import(csv_text)
        self.assertTrue(applied['applied'])
        human = self.annuaire.get_humain(human_id)
        self.assertEqual(human['nom'], 'Dupont')
        self.assertEqual(human['prenom'], 'Marie')
        self.assertEqual(human['type_code'], 'enseignant')

    def test_deux_lignes_contradictoires_pour_un_id(self):
        csv_text = self._csv([
            self._row('h-0100', nom='Un', prenom='A', type_='externe'),
            self._row('h-0100', nom='Deux', prenom='B', type_='externe'),
        ])
        report = self.annuaire.analyze_import(csv_text)
        self.assertTrue(report['ok'], report['errors'])
        self.assertEqual(report['counts']['conflit'], 2)
        applied = self.annuaire.apply_import(csv_text)
        self.assertTrue(applied['applied'])
        self.assertIsNone(self.annuaire.get_humain('h-0100'))

    def test_fiche_archivee_revient_par_csv(self):
        human_id, _ = self.annuaire.create_humain({
            'nom': 'Dupont', 'prenom': 'Marie', 'type': 'enseignant',
            'acces': 'admin', 'statut': 'archive'})
        csv_text = self._csv([
            self._row(human_id, nom='Dupont', prenom='Marie',
                      type_='enseignant', acces='admin', statut='actif')])
        report = self.annuaire.analyze_import(csv_text)
        self.assertEqual(report['counts']['modification'], 1)
        self.annuaire.apply_import(csv_text)
        self.assertEqual(
            self.annuaire.get_humain(human_id)['statut'], 'actif')

    def test_ligne_en_double_est_ignoree(self):
        row = self._row('h-0200', nom='Double', type_='externe')
        report = self.annuaire.analyze_import(self._csv([row, row]))
        self.assertTrue(report['ok'], report['errors'])
        self.assertEqual(report['counts']['ajout'], 1)
        self.assertEqual(report['counts']['doublon'], 1)

    # ── Année scolaire et historique ───────────────────────────

    def test_annee_automatique_dates_historique_et_archive_manuelle(self):
        with patch.object(self.annuaire, '_today',
                          return_value=date(2026, 8, 20)):
            info = self.annuaire.get_school_year_info()
            self.assertEqual(info['annee'], '2025-2026')
            self.assertEqual(info['date_debut'], '2025-09-01')
            self.assertEqual(info['date_fin'], '2026-08-31')
            self.assertEqual(info['date_debut_label'], '1er septembre 2025')
            self.assertEqual(info['date_fin_label'], '31 août 2026')
            eleve, _ = self.annuaire.create_humain({
                'nom': 'Martin', 'prenom': 'Paul', 'type': 'eleve',
                'classe': '2GT3', 'acces': 'aucun', 'statut': 'actif'})
            parti, _ = self.annuaire.create_humain({
                'nom': 'Dupont', 'prenom': 'Marie', 'type': 'enseignant',
                'acces': 'admin', 'statut': 'actif'})

        # Au 1er septembre, l'année change toute seule et rien n'est archivé.
        with patch.object(self.annuaire, '_today',
                          return_value=date(2026, 9, 1)):
            info = self.annuaire.get_school_year_info()
            self.assertEqual(info['annee'], '2026-2027')
            self.assertEqual(self.annuaire.get_humain(parti)['statut'], 'actif')
            self.assertEqual(self.annuaire.get_humain(eleve)['statut'], 'actif')
            history = self.annuaire.get_humain(eleve)['historique']
            old = next(h for h in history if h['annee_scolaire'] == '2025-2026')
            self.assertEqual(old['classe'], '2GT3')
            self.assertEqual(old['type_libelle'], 'Élève')

        # Renommer le type ne change pas le libellé de l'historique ancien.
        self.annuaire.rename_type('eleve', 'Élèves')
        history = self.annuaire.get_humain(eleve)['historique']
        old = next(h for h in history if h['annee_scolaire'] == '2025-2026')
        self.assertEqual(old['type_libelle'], 'Élève')

        # L'archivage reste un choix explicite de l'admin.
        self.assertEqual(self.annuaire.archive_humains([parti]), 1)
        self.assertEqual(self.annuaire.get_humain(parti)['statut'], 'archive')
        self.assertEqual(self.annuaire.get_humain(eleve)['statut'], 'actif')

    def test_date_de_debut_corrigeable_dans_les_deux_sens(self):
        ok, error = self.annuaire.set_school_year_dates('pas-une-date')
        self.assertFalse(ok)
        self.assertTrue(error)
        with patch.object(self.annuaire, '_today',
                          return_value=date(2026, 9, 15)):
            self.assertEqual(
                self.annuaire.get_school_year_info()['annee'], '2026-2027')
            # Date mal réglée au 1er octobre : on revient à 2025-2026.
            ok, error = self.annuaire.set_school_year_dates('2026-10-01')
            self.assertTrue(ok, error)
            info = self.annuaire.get_school_year_info()
            self.assertEqual(info['annee'], '2025-2026')
            self.assertEqual(info['date_debut'], '2025-10-01')
            self.assertEqual(info['date_fin'], '2026-09-30')
            # Correction inverse : aucune action irréversible.
            ok, error = self.annuaire.set_school_year_dates('2026-09-01')
            self.assertTrue(ok, error)
            info = self.annuaire.get_school_year_info()
            self.assertEqual(info['annee'], '2026-2027')
            self.assertEqual(info['date_fin'], '2027-08-31')

    def test_correction_de_date_n_ecrase_pas_l_historique_d_une_annee_terminee(self):
        with patch.object(self.annuaire, '_today',
                          return_value=date(2026, 6, 15)):
            eleve, _ = self.annuaire.create_humain({
                'nom': 'Martin', 'prenom': 'Paul', 'type': 'eleve',
                'classe': '2GT3', 'acces': 'aucun', 'statut': 'actif'})
        with patch.object(self.annuaire, '_today',
                          return_value=date(2026, 9, 16)):
            # Passage automatique en 2026-2027, puis modification dans la
            # nouvelle année : l'ancienne année garde 2GT3.
            self.assertEqual(
                self.annuaire.get_school_year_info()['annee'], '2026-2027')
            self.annuaire.update_humain(eleve, {
                'nom': 'Martin', 'prenom': 'Paul', 'type': 'eleve',
                'classe': '1G2', 'acces': 'aucun', 'statut': 'actif'})
            # Date mal réglée au 1er octobre : retour temporaire en 2025-2026.
            ok, error = self.annuaire.set_school_year_dates('2026-10-01')
            self.assertTrue(ok, error)
            self.assertEqual(
                self.annuaire.get_school_year_info()['annee'], '2025-2026')
            # Correction au 1er septembre : l'historique 2025-2026 reste 2GT3
            # et 2026-2027 garde la modification 1G2.
            ok, error = self.annuaire.set_school_year_dates('2026-09-01')
            self.assertTrue(ok, error)
            self.assertEqual(
                self.annuaire.get_school_year_info()['annee'], '2026-2027')
            history = {h['annee_scolaire']: h['classe']
                       for h in self.annuaire.get_humain(eleve)['historique']}
            self.assertEqual(history['2025-2026'], '2GT3')
            self.assertEqual(history['2026-2027'], '1G2')

    def test_rappel_de_rentree_visible_masquable_et_reversible(self):
        with patch.object(self.annuaire, '_today',
                          return_value=date(2026, 12, 20)):
            reminder = self.annuaire.get_year_reminder()
            self.assertTrue(reminder['visible'])
            self.assertEqual(reminder['annee'], '2026-2027')
            self.assertEqual(self.annuaire.dismiss_year_reminder(), '2026-2027')
            self.assertFalse(self.annuaire.get_year_reminder()['visible'])
            self.annuaire.show_year_reminder()
            self.assertTrue(self.annuaire.get_year_reminder()['visible'])
            # Masqué pour 2026-2027, il revient pour la nouvelle année.
            self.annuaire.dismiss_year_reminder()
        with patch.object(self.annuaire, '_today',
                          return_value=date(2027, 9, 1)):
            reminder = self.annuaire.get_year_reminder()
            self.assertEqual(reminder['annee'], '2027-2028')
            self.assertTrue(reminder['visible'])

    def test_acquittement_sans_import_et_annuaire_utilisable(self):
        # Base neuve, zéro fiche, aucun import : acquitter le rappel marche
        # et l'Annuaire reste entièrement utilisable.
        with patch.object(self.annuaire, '_today',
                          return_value=date(2026, 9, 1)):
            self.assertEqual(self._count_humains(), 0)
            body = self.admin.get('/annuaire').get_data(as_text=True)
            self.assertIn('Rentrée 2026-2027', body)
            dismiss = self.admin.post('/annuaire/annee', data={
                'action': 'masquer_rappel', 'next': '/annuaire'})
            self.assertEqual(dismiss.status_code, 302)
            self.assertEqual(self._count_humains(), 0)
            self.assertFalse(self.annuaire.get_year_reminder()['visible'])
            body = self.admin.get('/annuaire').get_data(as_text=True)
            self.assertNotIn('Rentrée 2026-2027', body)
            # Aucun import effectué : ajout manuel et écrans fonctionnent.
            created = self.admin.post('/annuaire/ajouter', data={
                'nom': 'Martin', 'prenom': 'Paul', 'type': 'eleve',
                'classe': '2GT3', 'acces': 'aucun', 'statut': 'actif'})
            self.assertEqual(created.status_code, 302)
            self.assertEqual(self._count_humains(), 1)
            for path in ('/annuaire', '/annuaire/types', '/annuaire/annee',
                         '/annuaire/import'):
                with self.subTest(path=path):
                    page = self.admin.get(path)
                    self.assertEqual(page.status_code, 200)
                    self.assertNotIn('Rentrée 2026-2027',
                                     page.get_data(as_text=True))
            page = self.admin.get('/annuaire/annee').get_data(as_text=True)
            self.assertIn('rappel masqué', page)
            self.assertIn('Réafficher le rappel', page)

    def test_reglage_rappel_desactive_et_reactive(self):
        with patch.object(self.annuaire, '_today',
                          return_value=date(2026, 12, 20)):
            page = self.admin.get('/annuaire/annee').get_data(as_text=True)
            self.assertIn('name="rappel_actif" value="1"', page)
            self.assertIn('checked', page)
            self.assertTrue(self.annuaire.get_reminder_enabled())
            # Case décochée (absente du POST) : le bandeau disparaît partout.
            off = self.admin.post('/annuaire/annee', data={
                'action': 'rappel_reglage'})
            self.assertEqual(off.status_code, 302)
            self.assertFalse(self.annuaire.get_reminder_enabled())
            self.assertFalse(self.annuaire.get_year_reminder()['visible'])
            for path in ('/annuaire', '/annuaire/annee', '/annuaire/types',
                         '/annuaire/import'):
                with self.subTest(path=path):
                    page = self.admin.get(path).get_data(as_text=True)
                    self.assertNotIn('Rentrée 2026-2027', page)
            page = self.admin.get('/annuaire/annee').get_data(as_text=True)
            self.assertIn('rappel désactivé', page)
            tag = re.search(r'<input[^>]*name="rappel_actif"[^>]*>', page)
            self.assertIsNotNone(tag)
            self.assertNotIn('checked', tag.group(0))
            # Le réglage est gardé en base avec les autres réglages.
            conn = self.models.get_db()
            row = conn.execute(
                "SELECT value FROM annuaire_meta WHERE key='rappel_actif'"
            ).fetchone()
            conn.close()
            self.assertEqual(row['value'], '0')
            # Réactivation : le bandeau revient si l'année n'est pas acquittée.
            on = self.admin.post('/annuaire/annee', data={
                'action': 'rappel_reglage', 'rappel_actif': '1'})
            self.assertEqual(on.status_code, 302)
            self.assertTrue(self.annuaire.get_reminder_enabled())
            self.assertIn('Rentrée 2026-2027',
                          self.admin.get('/annuaire').get_data(as_text=True))
            # Acquis pour l'année, puis coupé/réactivé : il reste masqué.
            self.admin.post('/annuaire/annee', data={
                'action': 'masquer_rappel', 'next': '/annuaire'})
            self.admin.post('/annuaire/annee', data={
                'action': 'rappel_reglage'})
            self.admin.post('/annuaire/annee', data={
                'action': 'rappel_reglage', 'rappel_actif': '1'})
            self.assertNotIn('Rentrée 2026-2027',
                             self.admin.get('/annuaire').get_data(as_text=True))

    # ── Écrans et API ──────────────────────────────────────────

    def test_ecrans_et_api_reserves_admin(self):
        for path in ('/annuaire', '/annuaire/ajouter', '/annuaire/types',
                     '/annuaire/annee', '/annuaire/import',
                     '/annuaire/import/gabarit', '/api/annuaire/humains'):
            with self.subTest(path=path):
                response = self.anon.get(path)
                self.assertIn(response.status_code, (302, 401))

        response = self.admin.get('/annuaire')
        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        self.assertIn("L'Annuaire", body)
        self.assertIn('Ajouter une personne', body)
        self.assertIn('aucun droit réel', body)
        self.assertIn('Importer un CSV', body)

        for path in ('/annuaire/ajouter', '/annuaire/types',
                     '/annuaire/annee', '/annuaire/import'):
            with self.subTest(path=path):
                self.assertEqual(self.admin.get(path).status_code, 200)

        api = self.admin.get('/api/annuaire/humains')
        self.assertEqual(api.status_code, 200)
        data = api.get_json()
        self.assertEqual(data['humains'], [])
        self.assertIn('annee_scolaire', data)
        self.assertEqual([t['code'] for t in data['types']][:4],
                         ['eleve', 'enseignant', 'personnel', 'externe'])

    def test_api_humains_jeton_inter_apps(self):
        self.annuaire.create_humain({
            'nom': 'Dupont', 'prenom': 'Marie', 'type': 'enseignant',
            'courriel': '', 'acces': 'aucun', 'statut': 'actif'})
        with patch.dict(os.environ, {'PRETGO_API_TOKEN': 'jeton-suite-test'}):
            reponse = self.anon.get(
                '/api/annuaire/humains',
                headers={'X-FabSuite-Token': 'jeton-suite-test'})
            self.assertEqual(reponse.status_code, 200)
            data = reponse.get_json()
            self.assertEqual([h['id'] for h in data['humains']], ['h-0001'])

            bearer = self.anon.get(
                '/api/annuaire/humains',
                headers={'Authorization': 'Bearer jeton-suite-test'})
            self.assertEqual(bearer.status_code, 200)

            refuse = self.anon.get(
                '/api/annuaire/humains',
                headers={'X-FabSuite-Token': 'mauvais-jeton'})
            self.assertEqual(refuse.status_code, 401)

        sans_jeton = self.anon.get(
            '/api/annuaire/humains',
            headers={'X-FabSuite-Token': 'jeton-suite-test'})
        self.assertEqual(sans_jeton.status_code, 401)

    def _token_ajout(self, client=None):
        client = client or self.admin
        page = client.get('/annuaire/ajouter').get_data(as_text=True)
        match = re.search(
            r'name="_submission_token" value="([^"]+)"', page)
        self.assertIsNotNone(match, 'jeton de soumission absent du formulaire')
        return match.group(1)

    def _donnees_ajout(self, token, nom='Leroy', prenom='Sophie'):
        return {
            '_submission_token': token,
            'nom': nom, 'prenom': prenom, 'type': 'eleve',
            'classe': '1G2', 'acces': 'aucun', 'statut': 'actif',
        }

    def test_double_soumission_ajout_une_seule_fiche(self):
        token = self._token_ajout()
        premier = self.admin.post(
            '/annuaire/ajouter', data=self._donnees_ajout(token))
        second = self.admin.post(
            '/annuaire/ajouter', data=self._donnees_ajout(token))
        self.assertEqual(premier.status_code, 302)
        self.assertEqual(second.status_code, 302)
        self.assertIn('/annuaire/personne/h-0001', premier.headers['Location'])
        self.assertIn('/annuaire/personne/h-0001', second.headers['Location'])
        self.assertEqual(self._count_humains(), 1)
        detail = self.admin.get(second.headers['Location']).get_data(as_text=True)
        self.assertIn('déjà été créée', detail)

    def test_double_soumission_concurrente_une_seule_fiche(self):
        token = self._token_ajout()
        clients = []
        for _ in range(2):
            client = self.app.test_client()
            with client.session_transaction() as session:
                session['admin_logged_in'] = True
                session['admin_username'] = 'admin'
                session['admin_role'] = 'admin'
                session['admin_unlocked_at'] = time.time()
            clients.append(client)
        barriere = threading.Barrier(2)
        resultats = []

        def envoyer(client):
            barriere.wait(timeout=5)
            resultats.append(client.post(
                '/annuaire/ajouter', data=self._donnees_ajout(token)).status_code)

        threads = [threading.Thread(target=envoyer, args=(client,))
                   for client in clients]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)
        self.assertEqual(sorted(resultats), [302, 302])
        self.assertEqual(self._count_humains(), 1)

    def test_jeton_ajout_reutilisable_apres_erreur_de_validation(self):
        token = self._token_ajout()
        invalide = self.admin.post('/annuaire/ajouter', data={
            '_submission_token': token, 'nom': '', 'type': 'eleve',
            'acces': 'aucun', 'statut': 'actif'})
        self.assertEqual(invalide.status_code, 200)
        self.assertIn('Le nom est obligatoire.', invalide.get_data(as_text=True))
        self.assertEqual(self._count_humains(), 0)
        valide = self.admin.post(
            '/annuaire/ajouter', data=self._donnees_ajout(token))
        self.assertEqual(valide.status_code, 302)
        self.assertEqual(self._count_humains(), 1)

    def test_formulaire_ajout_contient_le_jeton_et_la_garde_double_clic(self):
        page = self.admin.get('/annuaire/ajouter').get_data(as_text=True)
        self.assertIn('name="_submission_token"', page)
        self.assertIn('data-ann-once', page)

    def test_parcours_admin_ajout_detail_modification(self):
        response = self.admin.post('/annuaire/ajouter', data={
            'nom': 'Leroy', 'prenom': 'Sophie', 'type': 'eleve',
            'classe': '1G2', 'acces': 'aucun', 'statut': 'actif'})
        self.assertEqual(response.status_code, 302)
        self.assertIn('/annuaire/personne/h-0001', response.headers['Location'])

        detail = self.admin.get('/annuaire/personne/h-0001')
        self.assertEqual(detail.status_code, 200)
        body = detail.get_data(as_text=True)
        self.assertIn('Leroy', body)
        self.assertIn('1G2', body)
        self.assertIn('aucun droit réel', body)

        edit = self.admin.post('/annuaire/personne/h-0001/modifier', data={
            'nom': 'Leroy', 'prenom': 'Sophie', 'type': 'eleve',
            'classe': 'Terminale', 'acces': 'sso', 'statut': 'actif'})
        self.assertEqual(edit.status_code, 302)
        human = self.annuaire.get_humain('h-0001')
        self.assertEqual(human['classe'], 'Terminale')
        self.assertEqual(human['acces'], 'sso')

        types = self.admin.post('/annuaire/types', data={
            'action': 'ajouter', 'libelle': 'Bénévole'})
        self.assertEqual(types.status_code, 302)
        self.assertTrue(any(t['libelle'] == 'Bénévole'
                            for t in self.annuaire.list_types()))

        annee = self.admin.post('/annuaire/annee', data={
            'action': 'dates', 'date_debut': '2026-09-01'})
        self.assertEqual(annee.status_code, 302)

        year_page = self.admin.get('/annuaire/annee').get_data(as_text=True)
        self.assertIn('Date de début de l\'année scolaire', year_page)
        self.assertIn('Date de fin (calculée)', year_page)
        self.assertIn('Notification de rentrée', year_page)
        self.assertIn('Archiver les fiches cochées', year_page)
        self.assertNotIn('Passer à 20', year_page)

    def test_import_via_ecran_essai_puis_validation(self):
        # Sur une base neuve, le bouton d'ajout des types manquants débloque
        # l'exemple sans écriture de fiches.
        preview_blocked = self.admin.post('/annuaire/import', data={
            'action': 'preview', 'csv_text': EXEMPLE})
        self.assertEqual(preview_blocked.status_code, 200)
        self.assertIn('Ajouter partage à la liste des types',
                      preview_blocked.get_data(as_text=True))
        self.assertEqual(self._count_humains(), 0)
        added = self.admin.post('/annuaire/import', data={
            'action': 'ajouter_types', 'csv_text': EXEMPLE})
        self.assertEqual(added.status_code, 200)
        self.assertIn('Type(s) ajouté(s)', added.get_data(as_text=True))
        self.assertEqual(self._count_humains(), 0)
        self.assertTrue(any(t['code'] == 'partage'
                            for t in self.annuaire.list_types()))
        upload = (io.BytesIO(EXEMPLE.encode('utf-8')), 'annuaire.csv')
        preview = self.admin.post('/annuaire/import', data={
            'action': 'preview', 'csv_file': upload,
        }, content_type='multipart/form-data')
        self.assertEqual(preview.status_code, 200)
        body = preview.get_data(as_text=True)
        self.assertIn('Rapport de l\'essai à blanc', body)
        self.assertIn('Aucune écriture', body)
        self.assertIn('Valider et appliquer', body)
        self.assertIn('Comptoir prêts', body)
        self.assertEqual(self._count_humains(), 0)

        apply = self.admin.post('/annuaire/import', data={
            'action': 'apply', 'csv_text': EXEMPLE})
        self.assertEqual(apply.status_code, 200)
        self.assertIn('Import appliqué', apply.get_data(as_text=True))
        self.assertEqual(self._count_humains(), 6)

    def test_import_route_bloquee_n_ecrit_rien(self):
        bad = EXEMPLE.replace(';telephone', '')
        preview = self.admin.post('/annuaire/import', data={
            'action': 'preview', 'csv_text': bad})
        self.assertEqual(preview.status_code, 200)
        body = preview.get_data(as_text=True)
        self.assertIn('Import bloqué', body)
        self.assertNotIn('Valider et appliquer', body)
        apply = self.admin.post('/annuaire/import', data={
            'action': 'apply', 'csv_text': bad})
        self.assertEqual(apply.status_code, 200)
        body_apply = apply.get_data(as_text=True)
        self.assertIn('été écrit', body_apply)
        self.assertNotIn('Import appliqué', body_apply)
        self.assertEqual(self._count_humains(), 0)

    def test_import_base_lecture_seule_message_clair_sans_ecriture(self):
        human_id, _ = self.annuaire.create_humain({
            'nom': 'Martin', 'prenom': 'Paul', 'type': 'eleve',
            'classe': '2GT3', 'acces': 'aucun', 'statut': 'actif'})
        csv_text = self._csv([self._row(
            human_id, nom='Martin', prenom='Paul', type_='eleve',
            classe='1G2', telephone='06 00 00 00 00')])
        real_get_db = self.models.get_db

        class ReadOnlyConn:
            def __init__(self, conn):
                self._conn = conn

            def execute(self, sql, *args, **kwargs):
                if sql.lstrip().upper().startswith(
                        ('INSERT', 'UPDATE', 'DELETE')):
                    raise sqlite3.OperationalError(
                        'attempt to write a readonly database')
                return self._conn.execute(sql, *args, **kwargs)

            def __getattr__(self, name):
                return getattr(self._conn, name)

        def read_only_get_db():
            return ReadOnlyConn(real_get_db())

        with patch.object(self.models, 'get_db', side_effect=read_only_get_db):
            apply = self.admin.post('/annuaire/import', data={
                'action': 'apply', 'csv_text': csv_text})
        self.assertEqual(apply.status_code, 200)
        body = apply.get_data(as_text=True)
        self.assertNotIn('Erreur interne du serveur', body)
        self.assertIn('lecture seule', body)
        self.assertIn('Aucune fiche n', body)
        self.assertIn('été écrite ni', body)
        self.assertNotIn('Import appliqué', body)
        unchanged = self.annuaire.get_humain(human_id)
        self.assertEqual(unchanged['classe'], '2GT3')
        self.assertEqual(unchanged['telephone'], '')

    def test_message_import_met_en_avant_les_modifications(self):
        from routes import annuaire as routes_annuaire
        changements = (
            [{'changes': [{'champ': 'classe'}]}] * 22
            + [{'changes': [{'champ': 'telephone'}]}] * 2357
            + [{'changes': [{'champ': 'classe'},
                            {'champ': 'telephone'}]}] * 188)
        report = {
            'counts': {'ajout': 0, 'modification': 2567, 'inchange': 390,
                       'conflit': 0, 'erreur': 0, 'depart': 0,
                       'doublon': 0, 'ignore': 72, 'total': 3029},
            'changements': changements,
        }
        attendu = (
            '✏️ 2 567 fiches mises à jour (210 classes, 2 545 téléphones), '
            '➕ 0 ajout, 🗂️ 0 départ en archive, '
            '⏭️ 72 lignes ignorées (nom ou prénom avec un caractère exclu)')
        applique = routes_annuaire._import_result_message(report, applied=True)
        self.assertEqual(applique, f'✅ Import validé : {attendu}.')
        apercu = routes_annuaire._import_result_message(report, applied=False)
        self.assertEqual(
            apercu,
            f"✅ Essai à blanc : {attendu}. Rien n'a été écrit : "
            'vérifiez le rapport puis validez.')
        self.assertLess(
            applique.index('2 567 fiches mises à jour'),
            applique.index('0 ajout'))

        inchange = {
            'counts': dict(report['counts'], modification=0, inchange=2957),
            'changements': [],
        }
        self.assertEqual(
            routes_annuaire._import_result_message(inchange, applied=True),
            '✅ Rien à changer : les 3 029 fiches sont déjà à jour. '
            '⏭️ 72 lignes ignorées (nom ou prénom avec un caractère exclu).')
        apercu_inchange = routes_annuaire._import_result_message(
            inchange, applied=False)
        self.assertTrue(apercu_inchange.startswith(
            '✅ Essai à blanc : rien à changer, les 3 029 fiches sont '
            'déjà à jour.'))

    def test_messages_import_essai_et_validation(self):
        human_id, _ = self.annuaire.create_humain({
            'nom': 'Martin', 'prenom': 'Paul', 'type': 'eleve',
            'classe': '2GT3', 'acces': 'aucun', 'statut': 'actif'})
        csv_text = self._csv([
            self._row(human_id, nom='Martin', prenom='Paul', courriel='',
                      type_='eleve', classe='1G2',
                      telephone='06 00 00 00 00'),
            self._row('h-0099', nom='Compte_Test', prenom='Interne',
                      courriel='', type_='externe'),
        ])
        attendu = (
            '✏️ 1 fiche mise à jour (1 classe, 1 téléphone), '
            '➕ 0 ajout, 🗂️ 0 départ en archive, '
            '⏭️ 1 ligne ignorée (nom ou prénom avec un caractère exclu).')
        preview = self.admin.post('/annuaire/import', data={
            'action': 'preview', 'csv_text': csv_text})
        self.assertEqual(preview.status_code, 200)
        body = preview.get_data(as_text=True)
        self.assertIn(f'✅ Essai à blanc : {attendu}', body)
        self.assertIn('été écrit', body)
        apply = self.admin.post('/annuaire/import', data={
            'action': 'apply', 'csv_text': csv_text})
        self.assertEqual(apply.status_code, 200)
        body = apply.get_data(as_text=True)
        self.assertIn(f'✅ Import validé : {attendu}', body)
        self.assertEqual(
            self.annuaire.get_humain(human_id)['telephone'], '06 00 00 00 00')
        again = self.admin.post('/annuaire/import', data={
            'action': 'preview', 'csv_text': csv_text})
        self.assertIn(
            '✅ Essai à blanc : rien à changer, la fiche est déjà à jour.',
            again.get_data(as_text=True))

    def test_ecran_rappel_discret_et_archivage_manuel(self):
        with patch.object(self.annuaire, '_today',
                          return_value=date(2026, 12, 20)):
            body = self.admin.get('/annuaire').get_data(as_text=True)
            self.assertIn('Rentrée 2026-2027', body)
            self.assertIn('peut-être besoin', body)
            dismiss = self.admin.post('/annuaire/annee', data={
                'action': 'masquer_rappel', 'next': '/annuaire'})
            self.assertEqual(dismiss.status_code, 302)
            body = self.admin.get('/annuaire').get_data(as_text=True)
            self.assertNotIn('Rentrée 2026-2027', body)
            page = self.admin.get('/annuaire/annee').get_data(as_text=True)
            self.assertIn('rappel masqué', page)
            self.assertIn('Réafficher le rappel', page)
            show = self.admin.post('/annuaire/annee', data={
                'action': 'afficher_rappel'})
            self.assertEqual(show.status_code, 302)
            self.assertIn('Rentrée 2026-2027',
                          self.admin.get('/annuaire').get_data(as_text=True))

            first, _ = self.annuaire.create_humain({
                'nom': 'Martin', 'prenom': 'Paul', 'type': 'eleve',
                'classe': '2GT3', 'acces': 'aucun', 'statut': 'actif'})
            second, _ = self.annuaire.create_humain({
                'nom': 'Dupont', 'prenom': 'Marie', 'type': 'enseignant',
                'acces': 'aucun', 'statut': 'actif'})
            archived = self.admin.post('/annuaire/annee', data={
                'action': 'archiver', 'archiver': [first]})
            self.assertEqual(archived.status_code, 302)
            self.assertEqual(
                self.annuaire.get_humain(first)['statut'], 'archive')
            self.assertEqual(
                self.annuaire.get_humain(second)['statut'], 'actif')
            empty = self.admin.post('/annuaire/annee', data={
                'action': 'archiver'})
            self.assertEqual(empty.status_code, 200)
            self.assertIn('Cochez au moins une fiche',
                          empty.get_data(as_text=True))

    def test_gabarit_csv_dynamique_telecharge_et_reimporte(self):
        self.annuaire.add_type('Bénévole')
        self.annuaire.rename_type('eleve', 'Élèves')
        denied = self.anon.get('/annuaire/import/gabarit')
        self.assertIn(denied.status_code, (302, 401))
        response = self.admin.get('/annuaire/import/gabarit')
        self.assertEqual(response.status_code, 200)
        self.assertIn('text/csv', response.headers['Content-Type'])
        self.assertIn('attachment', response.headers['Content-Disposition'])
        self.assertIn('gabarit-annuaire.csv',
                      response.headers['Content-Disposition'])
        text = response.data.decode('utf-8-sig')
        self.assertEqual(text.splitlines()[0], HEADER)
        for label in ('Élèves', 'Enseignant', 'Personnel', 'Externe',
                      'Responsable', 'Préparateur', 'Bénévole'):
            self.assertIn(f';{label};', text)
        self.assertNotIn(';Élève;', text)
        report = self.annuaire.analyze_import(text)
        self.assertTrue(report['ok'], report['errors'])
        self.assertEqual(report['errors'], [])
        self.assertEqual(report['counts']['erreur'], 0)
        self.assertEqual(report['counts']['ajout'], 7)
        self.assertEqual(report['delimiter'], ';')
        page = self.admin.get('/annuaire/import').get_data(as_text=True)
        self.assertIn('Télécharger le gabarit CSV', page)
        self.assertIn('pronote_id', page)
        self.assertIn('date_naissance', page)

    def test_import_lit_pronote_id_et_date_naissance_iso(self):
        csv_text = self._csv_etendu([
            self._row_etendu(nom='Fictif', prenom='Alice', courriel='',
                             type_='eleve', classe='2GT3',
                             pronote_id='P-TEST-1',
                             date_naissance='2008-09-01'),
            self._row_etendu(nom='Fictif', prenom='Bob', type_='enseignant',
                             pronote_id='P-TEST-2', date_naissance=''),
        ])
        report = self.annuaire.analyze_import(csv_text)
        self.assertTrue(report['ok'], report['errors'])
        self.assertEqual(report['counts']['ajout'], 2)
        self.assertEqual(self._count_humains(), 0)
        applied = self.annuaire.apply_import(csv_text)
        self.assertTrue(applied['applied'])
        humans = {h['pronote_id']: h for h in self.annuaire.list_humains()}
        self.assertEqual(set(humans), {'P-TEST-1', 'P-TEST-2'})
        self.assertEqual(humans['P-TEST-1']['date_naissance'], '2008-09-01')
        self.assertEqual(humans['P-TEST-1']['classe'], '2GT3')
        self.assertEqual(humans['P-TEST-2']['date_naissance'], '')
        rows = {r['pronote_id']: r
                for r in self.annuaire.get_humains_for_apps()}
        self.assertEqual(rows['P-TEST-1']['date_naissance'], '2008-09-01')

    def test_import_refuse_date_invalide_et_doublon_pronote_id_fichier(self):
        bad_date = self._csv_etendu([
            self._row_etendu(nom='Date', prenom='Fausse', type_='externe',
                             pronote_id='P-DATE-1',
                             date_naissance='01/09/2008'),
            self._row_etendu(nom='Date', prenom='Impossible', type_='externe',
                             pronote_id='P-DATE-2',
                             date_naissance='2008-02-30'),
        ])
        report = self.annuaire.analyze_import(bad_date)
        self.assertFalse(report['ok'])
        self.assertEqual(report['counts']['erreur'], 2)
        self.assertTrue(any('Date de naissance invalide' in msg
                            for line in report['lines']
                            for msg in line['messages']))
        applied = self.annuaire.apply_import(bad_date)
        self.assertFalse(applied['applied'])
        self.assertEqual(self._count_humains(), 0)

        double = self._csv_etendu([
            self._row_etendu(nom='Double', prenom='Un', type_='externe',
                             pronote_id='P-DOUBLE-1'),
            self._row_etendu(nom='Double', prenom='Deux', type_='externe',
                             pronote_id='P-DOUBLE-1'),
        ])
        report = self.annuaire.analyze_import(double)
        self.assertFalse(report['ok'])
        self.assertEqual(report['counts']['erreur'], 2)
        self.assertEqual(report['counts']['ajout'], 0)
        for line in report['lines']:
            self.assertEqual(line['action'], 'erreur')
            joined = ' '.join(line['messages'])
            self.assertIn('Identifiant Pronote en double', joined)
            self.assertNotIn('P-DOUBLE-1', joined)
        applied = self.annuaire.apply_import(double)
        self.assertFalse(applied['applied'])
        self.assertEqual(self._count_humains(), 0)

    def test_mise_a_jour_par_pronote_id_et_second_import_idempotent(self):
        initial = self._csv_etendu([
            self._row_etendu(nom='Fictif', prenom='Alice', courriel='',
                             type_='eleve', classe='2GT3',
                             pronote_id='P-MAJ-1',
                             date_naissance='2008-09-01'),
            self._row_etendu(nom='Fictif', prenom='Bob', courriel='',
                             type_='enseignant', pronote_id='P-MAJ-2',
                             date_naissance='1980-04-15'),
        ])
        applied = self.annuaire.apply_import(initial)
        self.assertTrue(applied['applied'])
        avant = {h['pronote_id']: h['id']
                 for h in self.annuaire.list_humains()}
        self.assertEqual(len(avant), 2)

        # Second import identique : aucune création, aucun doublon.
        report = self.annuaire.analyze_import(initial)
        self.assertTrue(report['ok'], report['errors'])
        self.assertEqual(report['counts']['ajout'], 0)
        self.assertEqual(report['counts']['modification'], 0)
        self.assertEqual(report['counts']['inchange'], 2)
        self.assertEqual(report['counts']['depart'], 0)
        self.assertEqual(report['counts']['conflit'], 0)
        self.assertEqual(report['counts']['erreur'], 0)
        applied = self.annuaire.apply_import(initial)
        self.assertTrue(applied['applied'])
        self.assertEqual(self._count_humains(), 2)
        self.assertEqual(
            {h['pronote_id']: h['id']
             for h in self.annuaire.list_humains()},
            avant)

        # Mise à jour par pronote_id (id CSV vide) : même fiche, classe changée.
        modifie = self._csv_etendu([
            self._row_etendu(nom='Fictif', prenom='Alice',
                             courriel='alice.fictive@example.test',
                             type_='eleve', classe='1G2',
                             pronote_id='P-MAJ-1',
                             date_naissance='2008-09-01'),
            self._row_etendu(nom='Fictif', prenom='Bob', courriel='',
                             type_='enseignant', pronote_id='P-MAJ-2',
                             date_naissance='1980-04-15'),
        ])
        report = self.annuaire.analyze_import(modifie)
        self.assertTrue(report['ok'], report['errors'])
        self.assertEqual(report['counts']['modification'], 1)
        self.assertEqual(report['counts']['inchange'], 1)
        self.assertEqual(report['counts']['ajout'], 0)
        self.assertEqual(report['counts']['depart'], 0)
        change = report['changements'][0]
        self.assertEqual(change['id'], avant['P-MAJ-1'])
        fields = {c['champ']: (c['avant'], c['apres'])
                  for c in change['changes']}
        self.assertEqual(fields['classe'], ('2GT3', '1G2'))
        self.assertEqual(fields['courriel'],
                         ('', 'alice.fictive@example.test'))
        applied = self.annuaire.apply_import(modifie)
        self.assertTrue(applied['applied'])
        self.assertEqual(self._count_humains(), 2)
        fiches = {h['pronote_id']: h for h in self.annuaire.list_humains()}
        self.assertEqual(fiches['P-MAJ-1']['id'], avant['P-MAJ-1'])
        self.assertEqual(fiches['P-MAJ-1']['classe'], '1G2')
        self.assertEqual(fiches['P-MAJ-1']['courriel'],
                         'alice.fictive@example.test')

        # Ancien CSV sans les deux colonnes, avec l'id : la clé Pronote et la
        # date de naissance déjà connues ne sont pas effacées.
        sans_colonnes = self._csv([
            self._row(avant['P-MAJ-1'], nom='Fictif', prenom='Alice',
                      courriel='alice.fictive@example.test', type_='eleve',
                      classe='1G2', note='maj'),
            self._row(avant['P-MAJ-2'], nom='Fictif', prenom='Bob',
                      courriel='', type_='enseignant'),
        ])
        report = self.annuaire.analyze_import(sans_colonnes)
        self.assertTrue(report['ok'], report['errors'])
        self.assertEqual(report['counts']['modification'], 1)
        self.assertEqual(report['counts']['depart'], 0)
        applied = self.annuaire.apply_import(sans_colonnes)
        self.assertTrue(applied['applied'])
        fiches = {h['id']: h for h in self.annuaire.list_humains()}
        fiche = fiches[avant['P-MAJ-1']]
        self.assertEqual(fiche['pronote_id'], 'P-MAJ-1')
        self.assertEqual(fiche['date_naissance'], '2008-09-01')
        self.assertEqual(fiche['note'], 'maj')
        self.assertEqual(fiches[avant['P-MAJ-2']]['pronote_id'], 'P-MAJ-2')
        self.assertEqual(
            fiches[avant['P-MAJ-2']]['date_naissance'], '1980-04-15')

    def test_fiche_sans_pronote_id_jamais_proposee_en_archive(self):
        manuel, _ = self.annuaire.create_humain({
            'nom': 'Manuel', 'prenom': 'SansCle', 'type': 'enseignant',
            'acces': 'admin', 'statut': 'actif'})
        avec_cle, _ = self.annuaire.create_humain({
            'nom': 'Connu', 'prenom': 'AvecCle', 'type': 'enseignant',
            'acces': 'aucun', 'statut': 'actif'})
        self._set_pronote_id(avec_cle, 'P-CLE-1', '1985-06-07')
        parti_cle, _ = self.annuaire.create_humain({
            'nom': 'Parti', 'prenom': 'Pronote', 'type': 'enseignant',
            'acces': 'aucun', 'statut': 'actif'})
        self._set_pronote_id(parti_cle, 'P-CLE-2', '1984-05-06')
        csv_text = self._csv_etendu([self._row_etendu(
            nom='Connu', prenom='AvecCle', courriel='',
            type_='enseignant', pronote_id='P-CLE-1',
            date_naissance='1985-06-07')])
        report = self.annuaire.analyze_import(csv_text)
        self.assertTrue(report['ok'], report['errors'])
        self.assertEqual(report['counts']['depart'], 1)
        self.assertEqual([d['id'] for d in report['departs']], [parti_cle])
        applied = self.annuaire.apply_import(csv_text)
        self.assertTrue(applied['applied'])
        self.assertEqual(
            self.annuaire.get_humain(manuel)['statut'], 'actif')
        self.assertEqual(
            self.annuaire.get_humain(avec_cle)['statut'], 'actif')
        self.assertEqual(
            self.annuaire.get_humain(parti_cle)['statut'], 'archive')

    def test_import_ne_touche_pas_acces_profil_ni_keycloak(self):
        protege, _ = self.annuaire.create_humain({
            'nom': 'Protege', 'prenom': 'Test', 'type': 'enseignant',
            'courriel': 'avant@example.test', 'acces': 'admin',
            'statut': 'actif'})
        self._set_pronote_id(protege, 'P-PROT-1', '1975-03-04')
        self.assertEqual(
            self.annuaire.set_human_profil(protege, 'lecteur'), '')
        self.assertEqual(
            self.annuaire.set_human_compte_keycloak(
                protege, 'sub-protege', 'protege'), '')
        csv_text = self._csv_etendu([self._row_etendu(
            nom='Protege', prenom='Test', courriel='apres@example.test',
            type_='enseignant', acces='aucun', pronote_id='P-PROT-1',
            date_naissance='1975-03-04')])
        report = self.annuaire.analyze_import(csv_text)
        self.assertTrue(report['ok'], report['errors'])
        self.assertEqual(report['counts']['modification'], 1)
        champs = {c['champ']
                  for c in report['changements'][0]['changes']}
        self.assertNotIn('acces', champs)
        applied = self.annuaire.apply_import(csv_text)
        self.assertTrue(applied['applied'])
        fiche = self.annuaire.get_humain(protege)
        self.assertEqual(fiche['courriel'], 'apres@example.test')
        self.assertEqual(fiche['acces'], 'admin')
        self.assertEqual(fiche['profil_code'], 'lecteur')
        self.assertEqual(fiche['keycloak_sub'], 'sub-protege')
        self.assertEqual(fiche['keycloak_username'], 'protege')

        # Un CSV qui ne diffère que par acces ne déclenche aucun changement.
        meme = self._csv_etendu([self._row_etendu(
            nom='Protege', prenom='Test', courriel='apres@example.test',
            type_='enseignant', acces='aucun', pronote_id='P-PROT-1',
            date_naissance='1975-03-04')])
        report = self.annuaire.analyze_import(meme)
        self.assertTrue(report['ok'], report['errors'])
        self.assertEqual(report['counts']['modification'], 0)
        self.assertEqual(report['counts']['inchange'], 1)

    def test_migration_pronote_id_date_naissance_sans_perte(self):
        tmp = tempfile.mkdtemp(prefix='fabhome-annuaire-mig-pronote-')
        old_path = self.models.DB_PATH
        legacy = os.path.join(tmp, 'legacy.db')
        try:
            conn = sqlite3.connect(legacy)
            conn.executescript('''
                CREATE TABLE annuaire_types (
                    code TEXT PRIMARY KEY,
                    libelle TEXT NOT NULL,
                    ordre INTEGER NOT NULL DEFAULT 0,
                    cree_le TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                INSERT INTO annuaire_types (code, libelle, ordre)
                    VALUES ('enseignant', 'Enseignant', 0);
                CREATE TABLE annuaire_humains (
                    id TEXT PRIMARY KEY,
                    nom TEXT NOT NULL,
                    prenom TEXT NOT NULL DEFAULT '',
                    courriel TEXT NOT NULL DEFAULT '',
                    type_code TEXT NOT NULL,
                    classe TEXT NOT NULL DEFAULT '',
                    acces TEXT NOT NULL DEFAULT 'aucun',
                    statut TEXT NOT NULL DEFAULT 'actif',
                    telephone TEXT NOT NULL DEFAULT '',
                    note TEXT NOT NULL DEFAULT '',
                    cree_le TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    modifie_le TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                INSERT INTO annuaire_humains
                    (id, nom, prenom, courriel, type_code, acces)
                    VALUES ('h-0001', 'Ancien', 'Admin',
                            'ancien@example.test', 'enseignant', 'admin');
            ''')
            conn.commit()
            conn.close()
            self.models.DB_PATH = legacy
            self.models.init_db()
            conn = self.models.get_db()
            colonnes = [r[1] for r in conn.execute(
                'PRAGMA table_info(annuaire_humains)').fetchall()]
            self.assertIn('pronote_id', colonnes)
            self.assertIn('date_naissance', colonnes)
            index = {r['name']: r for r in conn.execute(
                'PRAGMA index_list(annuaire_humains)').fetchall()}
            cible = index.get('idx_annuaire_humains_pronote_id_unique')
            self.assertIsNotNone(cible)
            self.assertEqual(cible['unique'], 1)
            self.assertEqual(cible['partial'], 1)
            conn.execute(
                "UPDATE annuaire_humains SET pronote_id=?, "
                "date_naissance=? WHERE id='h-0001'",
                ('P-MIG-1', '1990-01-02'))
            conn.commit()
            conn.close()
            self.models.init_db()
            human = self.annuaire.get_humain('h-0001')
            self.assertEqual(human['nom'], 'Ancien')
            self.assertEqual(human['courriel'], 'ancien@example.test')
            self.assertEqual(human['acces'], 'admin')
            self.assertEqual(human['pronote_id'], 'P-MIG-1')
            self.assertEqual(human['date_naissance'], '1990-01-02')
            conn = self.models.get_db()
            conn.execute(
                "INSERT INTO annuaire_humains "
                "(id, nom, prenom, type_code, pronote_id) "
                "VALUES ('h-0002', 'Autre', 'Test', 'enseignant', "
                "'P-MIG-2')")
            conn.execute(
                "INSERT INTO annuaire_humains "
                "(id, nom, prenom, type_code, pronote_id) "
                "VALUES ('h-0003', 'Vide', 'Test', 'enseignant', '')")
            conn.execute(
                "INSERT INTO annuaire_humains "
                "(id, nom, prenom, type_code, pronote_id) "
                "VALUES ('h-0004', 'Vide2', 'Test', 'enseignant', '')")
            conn.commit()
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "UPDATE annuaire_humains SET pronote_id='P-MIG-2' "
                    "WHERE id='h-0003'")
            conn.rollback()
            conn.close()
        finally:
            self.models.DB_PATH = old_path
            shutil.rmtree(tmp, ignore_errors=True)

    # ── Profils et autorisations ───────────────────────────────

    def test_profils_par_defaut_et_profil_systeme(self):
        profils = self.annuaire.list_profils()
        self.assertEqual(
            [p['code'] for p in profils],
            ['administrateur', 'coordinateur', 'comptoir_prets',
             'comptoir_atelier', 'enseignant', 'lecteur'])
        self.assertEqual([p['nom'] for p in profils],
                         ['Administrateur', 'Coordinateur', 'Comptoir prêts',
                          'Comptoir atelier', 'Enseignant', 'Lecteur'])
        admin = self.annuaire.get_profil('administrateur')
        self.assertEqual(admin['systeme'], 1)
        self.assertEqual(len(admin['droits']),
                         len(self.annuaire.catalogue_actions()))
        self.assertIn('annuaire.profils', admin['droits'])
        self.assertIn('pretgo.loan.delete', admin['droits'])
        lecteur = self.annuaire.get_profil('lecteur')
        self.assertEqual(lecteur['systeme'], 1)
        self.assertEqual(lecteur['droits'], [
            'annuaire.consulter', 'fabhome.dashboard.use',
            'pretgo.consulter', 'fabtrack.consult', 'fabboard.consulter',
            'fabinventory.consulter'])
        coord = self.annuaire.get_profil('coordinateur')
        self.assertEqual(coord['systeme'], 0)
        self.assertIn('fabtrack.mission.steps', coord['droits'])
        self.assertNotIn('pretgo.loan.delete', coord['droits'])
        # Catalogue : 6 sections, actions uniques et stables.
        actions = self.annuaire.catalogue_actions()
        ids = [a['id'] for a in actions]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(
            [s[0] for s in self.annuaire.ACTION_SECTIONS],
            ['general', 'fabhome', 'pretgo', 'fabtrack', 'fabboard',
             'fabinventory'])
        self.assertEqual(
            set(a['section'] for a in actions),
            set(s[0] for s in self.annuaire.ACTION_SECTIONS))

    def test_actions_historiques_fabinventory_retirees_mais_profils_existants_lisibles(self):
        actions = {a['id'] for a in self.annuaire.catalogue_actions()}
        self.assertNotIn('fabinventory.request', actions)
        self.assertNotIn('fabinventory.admin.teacher_links', actions)
        self.assertNotIn(
            'fabinventory.request',
            self.annuaire.get_profil('coordinateur')['droits'])
        conn = self.models.get_db()
        try:
            conn.execute(
                "INSERT INTO annuaire_profils_autorisations "
                "(code, nom, description, systeme, ordre) "
                "VALUES ('legacy', 'Ancien', '', 0, 99)")
            conn.execute(
                "INSERT INTO annuaire_profils_droits (profil_code, action) "
                "VALUES ('legacy', 'fabinventory.request')")
            conn.execute(
                "INSERT INTO annuaire_profils_droits (profil_code, action) "
                "VALUES ('legacy', 'annuaire.consulter')")
            conn.commit()
        finally:
            conn.close()
        self.assertEqual(
            self.annuaire.get_profil('legacy')['droits'],
            ['annuaire.consulter', 'fabinventory.request'])
        code, error = self.annuaire.create_profil(
            'Nouveau', '', ['annuaire.consulter', 'fabinventory.request'])
        self.assertEqual(error, '')
        self.assertEqual(
            self.annuaire.get_profil(code)['droits'], ['annuaire.consulter'])
        error = self.annuaire.update_profil(
            'legacy', 'Ancien', '',
            ['annuaire.consulter', 'fabinventory.request'])
        self.assertEqual(error, '')
        self.assertEqual(
            self.annuaire.get_profil('legacy')['droits'],
            ['annuaire.consulter', 'fabinventory.request'])

    def test_creation_edition_suppression_profil(self):
        code, error = self.annuaire.create_profil(
            'Bénévole', 'Aide ponctuelle', ['annuaire.consulter'])
        self.assertEqual(code, 'benevole')
        self.assertEqual(error, '')
        self.assertEqual(self.annuaire.get_profil(code)['droits'],
                         ['annuaire.consulter'])
        # Nom unique (sans accents ni casse).
        same, error = self.annuaire.create_profil('benevole')
        self.assertIsNone(same)
        self.assertIn('existe déjà', error)
        _, error = self.annuaire.create_profil('   ')
        self.assertTrue(error)
        # Action inconnue ignorée à la création.
        code2, _ = self.annuaire.create_profil(
            'Test', '', ['annuaire.consulter', 'app.future.action', ''])
        self.assertEqual(self.annuaire.get_profil(code2)['droits'],
                         ['annuaire.consulter'])
        # Édition : nom, description et droits ; code stable conservé.
        error = self.annuaire.update_profil(
            code, 'Bénévoles', 'Nouvelle description',
            ['annuaire.consulter', 'fabinventory.consulter'])
        self.assertEqual(error, '')
        profil = self.annuaire.get_profil(code)
        self.assertEqual(profil['nom'], 'Bénévoles')
        self.assertEqual(profil['description'], 'Nouvelle description')
        self.assertEqual(profil['droits'],
                         ['annuaire.consulter', 'fabinventory.consulter'])
        self.assertEqual(self.annuaire.update_profil(
            code, 'Coordinateur', '', []), 'Le profil « Coordinateur » existe déjà.')
        # Suppression d'un profil non utilisé.
        self.assertEqual(self.annuaire.delete_profil(code), '')
        self.assertIsNone(self.annuaire.get_profil(code))
        self.assertEqual(self.annuaire.delete_profil('inconnu'),
                         'Profil introuvable.')

    def test_suppression_profil_systeme_et_utilise_bloquee(self):
        self.assertIn('Profil système',
                      self.annuaire.delete_profil('administrateur'))
        self.assertIn('Profil système',
                      self.annuaire.delete_profil('lecteur'))
        code, _ = self.annuaire.create_profil('Temporaire')
        human_id, _ = self.annuaire.create_humain({
            'nom': 'Martin', 'prenom': 'Paul', 'type': 'eleve',
            'profil': code, 'acces': 'aucun', 'statut': 'actif'})
        error = self.annuaire.delete_profil(code)
        self.assertIn('utilisé par 1 personne', error)
        self.assertEqual(self.annuaire.get_profil(code)['code'], code)
        self.assertEqual(
            self.annuaire.get_humain(human_id)['profil_code'], code)
        # Une fois la personne détachée, la suppression redevient possible.
        self.assertEqual(
            self.annuaire.set_human_profil(human_id, ''), '')
        self.assertEqual(self.annuaire.delete_profil(code), '')
        self.assertIsNone(self.annuaire.get_profil(code))
        # L'Administrateur garde tous les droits même si on tente de les retirer.
        error = self.annuaire.update_profil(
            'administrateur', 'Administrateur', 'desc', [])
        self.assertEqual(error, '')
        self.assertEqual(
            len(self.annuaire.get_profil('administrateur')['droits']),
            len(self.annuaire.catalogue_actions()))

    def test_assignation_et_contrat_droits(self):
        human_id, errors = self.annuaire.create_humain({
            'nom': 'Durand', 'prenom': 'Luc', 'type': 'enseignant',
            'acces': 'aucun', 'statut': 'actif'})
        self.assertEqual(errors, [])
        # Sans profil : aucun droit, fiche claire.
        human = self.annuaire.get_humain(human_id)
        self.assertEqual(human['profil_code'], '')
        self.assertIsNone(human['profil_nom'])
        self.assertEqual(self.annuaire.get_human_rights(human_id), [])
        self.assertFalse(self.annuaire.has_right(human_id, 'annuaire.consulter'))
        # Profil inconnu refusé.
        ok, errors = self.annuaire.update_humain(human_id, {
            'nom': 'Durand', 'prenom': 'Luc', 'type': 'enseignant',
            'acces': 'aucun', 'statut': 'actif', 'profil': 'inexistant'})
        self.assertFalse(ok)
        self.assertTrue(any('Profil inconnu' in e for e in errors))
        # Assignation à un profil.
        self.assertEqual(
            self.annuaire.set_human_profil(human_id, 'enseignant'), '')
        self.assertTrue(self.annuaire.has_right(human_id, 'annuaire.consulter'))
        self.assertTrue(self.annuaire.has_right(human_id, 'pretgo.loan.create'))
        self.assertFalse(self.annuaire.has_right(human_id, 'annuaire.profils'))
        self.assertFalse(self.annuaire.has_right(human_id, 'pretgo.loan.delete'))
        self.assertEqual(self.annuaire.set_human_profil(human_id, 'nope'),
                         'Profil inconnu : « nope ».')
        self.assertEqual(self.annuaire.set_human_profil('h-9999', 'lecteur'),
                         'Fiche introuvable.')
        # Une mise à jour sans champ profil ne l'efface pas.
        ok, errors = self.annuaire.update_humain(human_id, {
            'nom': 'Durand', 'prenom': 'Luc', 'type': 'enseignant',
            'acces': 'aucun', 'statut': 'actif'})
        self.assertTrue(ok, errors)
        self.assertEqual(
            self.annuaire.get_humain(human_id)['profil_code'], 'enseignant')
        # Le contrat d'écriture pour les apps expose profil_code et profil_nom.
        rows = self.annuaire.get_humains_for_apps()
        self.assertEqual(rows[0]['profil_code'], 'enseignant')
        self.assertEqual(rows[0]['profil_nom'], 'Enseignant')
        # Un import CSV qui met à jour la fiche n'efface pas son profil.
        csv_text = self._csv([self._row(
            human_id, nom='Durand', prenom='Luc', type_='enseignant',
            note='mise à jour import')])
        applied = self.annuaire.apply_import(csv_text)
        self.assertTrue(applied['applied'])
        self.assertEqual(
            self.annuaire.get_humain(human_id)['profil_code'], 'enseignant')
        # Profil orphelin (supprimé à la main) et personne inconnue :
        # aucun droit, sans erreur.
        conn = self.models.get_db()
        conn.execute(
            "UPDATE annuaire_humains SET profil_code='disparu' WHERE id=?",
            (human_id,))
        conn.commit()
        conn.close()
        self.assertEqual(self.annuaire.get_human_rights(human_id), [])
        self.assertFalse(self.annuaire.has_right(human_id, 'annuaire.consulter'))
        self.assertEqual(self.annuaire.get_human_rights('h-9999'), [])
        self.assertFalse(self.annuaire.has_right('h-9999', 'annuaire.consulter'))

    def test_actions_inconnues_traitees_proprement(self):
        conn = self.models.get_db()
        conn.execute(
            "INSERT INTO annuaire_profils_droits (profil_code, action) "
            "VALUES ('enseignant', 'future.app.action')")
        conn.commit()
        conn.close()
        profil = self.annuaire.get_profil('enseignant')
        self.assertIn('future.app.action', profil['droits'])
        sections = self.annuaire.get_profil_sections('enseignant')
        self.assertEqual(sections[-1]['id'], 'autres')
        self.assertEqual(sections[-1]['actions'][0]['id'],
                         'future.app.action')
        self.assertTrue(sections[-1]['actions'][0]['checked'])
        page = self.admin.get(
            '/annuaire/profils?profil=enseignant').get_data(as_text=True)
        self.assertIn('Autres actions (hors catalogue)', page)
        self.assertIn('future.app.action', page)
        # Une personne de ce profil a bien l'action future.
        human_id, _ = self.annuaire.create_humain({
            'nom': 'Test', 'type': 'enseignant', 'acces': 'aucun',
            'statut': 'actif', 'profil': 'enseignant'})
        self.assertTrue(self.annuaire.has_right(human_id, 'future.app.action'))
        # Enregistrer le formulaire en gardant l'inconnue la conserve.
        error = self.annuaire.update_profil(
            'enseignant', 'Enseignant', '',
            ['annuaire.consulter', 'future.app.action', 'action.bidon'])
        self.assertEqual(error, '')
        self.assertIn('future.app.action',
                      self.annuaire.get_profil('enseignant')['droits'])
        self.assertNotIn('action.bidon',
                         self.annuaire.get_profil('enseignant')['droits'])
        # Décochée dans le formulaire, l'inconnue disparaît proprement.
        error = self.annuaire.update_profil(
            'enseignant', 'Enseignant', '', ['annuaire.consulter'])
        self.assertEqual(error, '')
        self.assertNotIn('future.app.action',
                         self.annuaire.get_profil('enseignant')['droits'])

    def test_migration_profils_depuis_base_existante(self):
        tmp = tempfile.mkdtemp(prefix='fabhome-annuaire-mig-')
        old_path = self.models.DB_PATH
        legacy = os.path.join(tmp, 'legacy.db')
        try:
            conn = sqlite3.connect(legacy)
            conn.executescript('''
                CREATE TABLE annuaire_types (
                    code TEXT PRIMARY KEY,
                    libelle TEXT NOT NULL,
                    ordre INTEGER NOT NULL DEFAULT 0,
                    cree_le TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                INSERT INTO annuaire_types (code, libelle, ordre)
                    VALUES ('enseignant', 'Enseignant', 0);
                CREATE TABLE annuaire_humains (
                    id TEXT PRIMARY KEY,
                    nom TEXT NOT NULL,
                    prenom TEXT NOT NULL DEFAULT '',
                    courriel TEXT NOT NULL DEFAULT '',
                    type_code TEXT NOT NULL,
                    classe TEXT NOT NULL DEFAULT '',
                    acces TEXT NOT NULL DEFAULT 'aucun',
                    statut TEXT NOT NULL DEFAULT 'actif',
                    telephone TEXT NOT NULL DEFAULT '',
                    note TEXT NOT NULL DEFAULT '',
                    cree_le TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    modifie_le TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                INSERT INTO annuaire_humains (id, nom, prenom, type_code)
                    VALUES ('h-0001', 'Ancien', 'Admin', 'enseignant');
            ''')
            conn.commit()
            conn.close()
            self.models.DB_PATH = legacy
            self.models.init_db()
            profils = self.annuaire.list_profils()
            self.assertEqual(len(profils), 6)
            human = self.annuaire.get_humain('h-0001')
            self.assertEqual(human['nom'], 'Ancien')
            self.assertEqual(human['profil_code'], '')
            self.assertIsNone(human['profil_nom'])
            self.assertEqual(human['keycloak_sub'], '')
            self.assertEqual(human['keycloak_username'], '')
            self.assertEqual(self.annuaire.get_human_rights('h-0001'), [])
            conn = self.models.get_db()
            colonnes = [r[1] for r in conn.execute(
                'PRAGMA table_info(annuaire_humains)').fetchall()]
            self.assertIn('keycloak_sub', colonnes)
            self.assertIn('keycloak_username', colonnes)
            index = {r['name']: r for r in conn.execute(
                'PRAGMA index_list(annuaire_humains)').fetchall()}
            cible = index.get('idx_annuaire_humains_keycloak_sub_unique')
            self.assertIsNotNone(cible)
            self.assertEqual(cible['unique'], 1)
            self.assertEqual(cible['partial'], 1)
            conn.close()
            # Le profil créé et l'assignation survivent à un second init_db.
            code, _ = self.annuaire.create_profil('Perso')
            self.annuaire.set_human_profil('h-0001', code)
            self.annuaire.update_profil(
                'coordinateur', 'Coordinateur', 'modifié',
                ['annuaire.consulter'])
            self.models.init_db()
            self.assertEqual(len(self.annuaire.list_profils()), 7)
            self.assertEqual(
                self.annuaire.get_humain('h-0001')['profil_code'], code)
            coord = self.annuaire.get_profil('coordinateur')
            self.assertEqual(coord['description'], 'modifié')
            self.assertEqual(coord['droits'], ['annuaire.consulter'])
        finally:
            self.models.DB_PATH = old_path
            shutil.rmtree(tmp, ignore_errors=True)

    def test_ecran_profils_routes_et_api(self):
        for path in ('/annuaire/profils', '/api/annuaire/profils',
                     '/api/annuaire/humains/h-0001/droits'):
            with self.subTest(path=path):
                denied = self.anon.get(path)
                self.assertIn(denied.status_code, (302, 401))
        page = self.admin.get('/annuaire/profils').get_data(as_text=True)
        for label in ('Profils et autorisations',
                      'Administrateur', 'Coordinateur', 'Comptoir prêts',
                      'Comptoir atelier', 'Enseignant', 'Lecteur',
                      'Nouveau profil', 'Générale et Annuaire', 'FabHome',
                      'PretGo', 'FabTrack', 'FabBoard', 'FabInventory',
                      'secours', 'Rechercher une autorisation',
                      'data-ann-perm-search'):
            with self.subTest(label=label):
                self.assertIn(label, page)
        self.assertIn('name="rappel_actif"',
                      self.admin.get('/annuaire/annee').get_data(as_text=True))
        # Création par l'écran.
        created = self.admin.post('/annuaire/profils', data={
            'action': 'creer_profil', 'nom': 'Bénévole',
            'description': 'Aide ponctuelle'})
        self.assertEqual(created.status_code, 302)
        self.assertIn('profil=benevole', created.headers['Location'])
        # Enregistrement des droits par l'écran.
        saved = self.admin.post('/annuaire/profils', data={
            'action': 'enregistrer_profil', 'code': 'benevole',
            'nom': 'Bénévoles', 'description': 'Aide',
            'droits': ['annuaire.consulter', 'pretgo.consulter']})
        self.assertEqual(saved.status_code, 302)
        profil = self.annuaire.get_profil('benevole')
        self.assertEqual(profil['nom'], 'Bénévoles')
        self.assertEqual(profil['droits'],
                         ['annuaire.consulter', 'pretgo.consulter'])
        # Personne assignée puis retirée depuis l'écran des profils.
        human_id, _ = self.annuaire.create_humain({
            'nom': 'Petit', 'prenom': 'Léa', 'type': 'personnel',
            'acces': 'aucun', 'statut': 'actif'})
        assigned = self.admin.post('/annuaire/profils', data={
            'action': 'assigner_personne', 'code': 'benevole',
            'human_id': human_id})
        self.assertEqual(assigned.status_code, 302)
        self.assertEqual(
            self.annuaire.get_humain(human_id)['profil_code'], 'benevole')
        page = self.admin.get('/annuaire/profils?profil=benevole')
        body = page.get_data(as_text=True)
        self.assertIn('Petit', body)
        self.assertIn('Retirer', body)
        self.assertIn('utilisé par 1 personne', body)
        # Suppression bloquée tant que la personne utilise le profil.
        blocked = self.admin.post('/annuaire/profils', data={
            'action': 'supprimer_profil', 'code': 'benevole'})
        self.assertEqual(blocked.status_code, 200)
        self.assertIn('utilisé par 1 personne',
                      blocked.get_data(as_text=True))
        removed = self.admin.post('/annuaire/profils', data={
            'action': 'retirer_personne', 'code': 'benevole',
            'human_id': human_id})
        self.assertEqual(removed.status_code, 302)
        self.assertEqual(self.annuaire.get_humain(human_id)['profil_code'], '')
        deleted = self.admin.post('/annuaire/profils', data={
            'action': 'supprimer_profil', 'code': 'benevole'})
        self.assertEqual(deleted.status_code, 302)
        self.assertIsNone(self.annuaire.get_profil('benevole'))
        blocked_sys = self.admin.post('/annuaire/profils', data={
            'action': 'supprimer_profil', 'code': 'administrateur'})
        self.assertEqual(blocked_sys.status_code, 200)
        self.assertIn('Profil système', blocked_sys.get_data(as_text=True))
        # Choix du profil depuis la fiche d'une personne.
        edited = self.admin.post(
            f'/annuaire/personne/{human_id}/modifier', data={
                'nom': 'Petit', 'prenom': 'Léa', 'type': 'personnel',
                'acces': 'aucun', 'statut': 'actif',
                'profil': 'lecteur'})
        self.assertEqual(edited.status_code, 302)
        detail = self.admin.get(f'/annuaire/personne/{human_id}')
        self.assertIn('Lecteur', detail.get_data(as_text=True))
        edit_page = self.admin.get(
            f'/annuaire/personne/{human_id}/modifier')
        self.assertIn('name="profil"', edit_page.get_data(as_text=True))
        # API : profils, catalogue et droits d'une personne.
        api = self.admin.get('/api/annuaire/profils')
        self.assertEqual(api.status_code, 200)
        data = api.get_json()
        self.assertEqual(len(data['profils']), 6)
        self.assertEqual(len(data['actions']),
                         len(self.annuaire.catalogue_actions()))
        self.assertEqual(len(data['sections']), 6)
        droits = self.admin.get(
            f'/api/annuaire/humains/{human_id}/droits').get_json()
        self.assertEqual(droits['profil_code'], 'lecteur')
        self.assertEqual(droits['profil_nom'], 'Lecteur')
        self.assertIn('annuaire.consulter', droits['droits'])
        self.assertEqual(
            self.admin.get('/api/annuaire/humains/h-9999/droits').status_code,
            404)

    def test_contrat_lecture_pour_les_apps(self):
        self.annuaire.create_humain({
            'nom': 'Dupont', 'prenom': 'Marie', 'type': 'enseignant',
            'courriel': 'marie@exemple.fr', 'acces': 'admin',
            'statut': 'actif'})
        rows = self.annuaire.get_humains_for_apps()
        self.assertEqual(len(rows), 1)
        row = rows[0]
        for key in ('id', 'nom', 'prenom', 'courriel', 'type_code',
                    'type_libelle', 'classe', 'acces', 'statut'):
            self.assertIn(key, row)
        self.assertEqual(row['type_code'], 'enseignant')
        self.assertEqual(row['type_libelle'], 'Enseignant')
        detail = self.admin.get('/api/annuaire/humains/h-0001')
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.get_json()['humain']['id'], 'h-0001')
        self.assertEqual(
            self.admin.get('/api/annuaire/humains/h-9999').status_code, 404)

    # ── Filtre « contient », archivage groupé et import filtré ─

    def test_pages_annuaire_chargent_la_fenetre_mot_de_passe_admin(self):
        human, _ = self.annuaire.create_humain({
            'nom': 'Martin', 'prenom': 'Paul', 'type': 'enseignant',
            'acces': 'aucun', 'statut': 'actif'})
        with self.admin.session_transaction() as session:
            session.pop('admin_unlocked_at', None)
        try:
            for path in ('/annuaire', f'/annuaire/personne/{human}',
                         '/annuaire/import', '/annuaire/annee'):
                with self.subTest(path=path):
                    page = self.admin.get(path)
                    body = page.get_data(as_text=True)
                    self.assertEqual(page.status_code, 200)
                    self.assertIn('acces.js', body)
                    self.assertIn('acces.css', body)

            preflight = self.admin.get(
                '/acces-admin/api/verifier',
                query_string={
                    'path': f'/annuaire/personne/{human}/compte-keycloak',
                    'method': 'POST',
                }).get_json()
            self.assertTrue(preflight['requires_password'])
            self.assertEqual(preflight['action_id'],
                             'fabhome.profiles.manage')
        finally:
            with self.admin.session_transaction() as session:
                session['admin_unlocked_at'] = time.time()

    def test_filtre_contient_nom_prenom_litteral(self):
        deja_archive, _ = self.annuaire.create_humain({
            'nom': 'Ancien_Nom', 'prenom': 'Archive',
            'type': 'enseignant', 'acces': 'aucun', 'statut': 'actif'})
        self.annuaire.archive_humains([deja_archive])
        ids = {}
        for key, nom, prenom in (
                ('underscore', 'Dupont_Invité', 'Jean'),
                ('diese', 'Martin', 'Paul#2'),
                ('etoile', 'Leroy', 'Élève*'),
                ('normal', 'Normal', 'Alice')):
            ids[key], errors = self.annuaire.create_humain({
                'nom': nom, 'prenom': prenom, 'type': 'enseignant',
                'acces': 'aucun', 'statut': 'actif'})
            self.assertEqual(errors, [])

        self.assertEqual(
            {h['id'] for h in self.annuaire.list_humains(contient='_')},
            {deja_archive, ids['underscore']})
        self.assertEqual(
            {h['id'] for h in self.annuaire.list_humains(contient='#')},
            {ids['diese']})
        self.assertEqual(
            {h['id'] for h in self.annuaire.list_humains(contient='*')},
            {ids['etoile']})
        # Le filtre est littéral et limité au nom et au prénom.
        self.assertEqual(
            self.annuaire.list_humains(contient='%'), [])
        self.assertEqual(
            {h['id'] for h in self.annuaire.list_humains(
                contient='dupont_invite')},
            {ids['underscore']})
        self.assertEqual(
            self.annuaire.list_humains(contient='enseignant'), [])

        page = self.admin.get('/annuaire', query_string={'contient': '_'})
        body = page.get_data(as_text=True)
        self.assertEqual(page.status_code, 200)
        self.assertIn('name="contient"', body)
        self.assertIn('value="_"', body)
        self.assertIn('Dupont_Invité', body)
        self.assertIn('Ancien_Nom', body)
        self.assertNotIn('Normal', body)
        self.assertIn('Archiver la fiche affichée', body)
        self.assertIn('ann-archive-dialog', body)
        self.assertIn("aucune fiche n'est supprimée définitivement", body)
        # Le panneau d'archivage est juste au-dessus de la liste.
        self.assertLess(body.index('ann-bulk-archive'),
                        body.index('ann-table-wrap'))
        self.assertGreater(body.index('ann-bulk-archive'),
                           body.index('name="contient"'))

    def test_archivage_groupe_du_filtre_contient_sans_suppression(self):
        premier, _ = self.annuaire.create_humain({
            'nom': 'Dupont_Invité', 'prenom': 'Jean',
            'type': 'enseignant', 'courriel': 'jean@example.test',
            'acces': 'admin', 'statut': 'actif'})
        self.assertEqual(
            self.annuaire.set_human_profil(premier, 'lecteur'), '')
        self.assertEqual(
            self.annuaire.set_human_compte_keycloak(
                premier, 'sub-groupe', 'jean'), '')
        second, _ = self.annuaire.create_humain({
            'nom': 'Martin', 'prenom': 'Paul_2', 'type': 'enseignant',
            'acces': 'aucun', 'statut': 'actif'})
        deja_archive, _ = self.annuaire.create_humain({
            'nom': 'Ancien_Nom', 'prenom': 'Archive',
            'type': 'enseignant', 'acces': 'aucun', 'statut': 'actif'})
        self.annuaire.archive_humains([deja_archive])
        intact, _ = self.annuaire.create_humain({
            'nom': 'Normal', 'prenom': 'Alice', 'type': 'enseignant',
            'acces': 'aucun', 'statut': 'actif'})
        autre_underscore, _ = self.annuaire.create_humain({
            'nom': 'Autre_Cible', 'prenom': 'Zoé', 'type': 'enseignant',
            'acces': 'aucun', 'statut': 'actif'})

        page = self.admin.get('/annuaire', query_string={'contient': '_'})
        body = page.get_data(as_text=True)
        self.assertIn('Archiver les 3 fiches affichées', body)
        self.assertIn('Vous allez archiver', body)
        self.assertIn("aucune fiche n'est supprimée définitivement", body)
        self.assertIn("rien n'est envoyé à Keycloak", body)

        anonyme = self.anon.post('/annuaire/archiver-filtre',
                                 data={'contient': '_'})
        self.assertIn(anonyme.status_code, (302, 401))
        self.assertEqual(
            self.annuaire.get_humain(premier)['statut'], 'actif')

        vide = self.admin.post('/annuaire/archiver-filtre',
                               data={'contient': '   '})
        self.assertEqual(vide.status_code, 302)
        self.assertIn('err=', vide.headers['Location'])
        self.assertEqual(self.annuaire.get_humain(premier)['statut'], 'actif')

        # Avec q + contient, seules les fiches visibles sont archivées.
        filtre = self.admin.get('/annuaire', query_string={
            'q': 'Martin', 'contient': '_'})
        self.assertIn('Archiver la fiche affichée',
                      filtre.get_data(as_text=True))
        cible = self.admin.post(
            '/annuaire/archiver-filtre',
            data={'q': 'Martin', 'contient': '_'})
        self.assertEqual(cible.status_code, 302)
        self.assertIn('ok=', cible.headers['Location'])
        self.assertIn('q=Martin', cible.headers['Location'])
        self.assertIn('contient=_', cible.headers['Location'])
        self.assertEqual(
            self.annuaire.get_humain(second)['statut'], 'archive')
        self.assertEqual(
            self.annuaire.get_humain(premier)['statut'], 'actif')
        self.assertEqual(
            self.annuaire.get_humain(autre_underscore)['statut'], 'actif')

        archive = self.admin.post('/annuaire/archiver-filtre',
                                  data={'contient': '_'})
        self.assertEqual(archive.status_code, 302)
        self.assertIn('ok=', archive.headers['Location'])
        self.assertIn('contient=_', archive.headers['Location'])
        self.assertEqual(
            self.annuaire.get_humain(premier)['statut'], 'archive')
        self.assertEqual(
            self.annuaire.get_humain(second)['statut'], 'archive')
        self.assertEqual(
            self.annuaire.get_humain(autre_underscore)['statut'], 'archive')
        self.assertEqual(
            self.annuaire.get_humain(deja_archive)['statut'], 'archive')
        self.assertEqual(self.annuaire.get_humain(intact)['statut'], 'actif')

        # Archivage seulement : aucune suppression, profil conservé et compte
        # Keycloak détaché (une fiche archivée ne capte plus de compte).
        self.assertEqual(self._count_humains(), 5)
        fiche = self.annuaire.get_humain(premier)
        self.assertEqual(fiche['keycloak_sub'], '')
        self.assertEqual(fiche['keycloak_username'], '')
        self.assertEqual(fiche['profil_code'], 'lecteur')
        from urllib.parse import unquote_plus
        self.assertIn('compte est détaché',
                      unquote_plus(archive.headers['Location']))

        encore = self.admin.post('/annuaire/archiver-filtre',
                                 data={'contient': '_'})
        self.assertEqual(encore.status_code, 302)
        self.assertIn('err=', encore.headers['Location'])
        self.assertEqual(self._count_humains(), 5)

    def test_panneau_archivage_visible_sans_resultat_ou_deja_archive(self):
        # Sans filtre « contient », aucun formulaire d'archivage n'est proposé
        # mais une aide indique comment l'afficher au-dessus de la liste.
        page = self.admin.get('/annuaire')
        body = page.get_data(as_text=True)
        self.assertIn('ann-archive-hint', body)
        self.assertNotIn('data-ann-archive-form', body)
        self.assertIn('Archiver les fiches affichées', body)

        # Filtre « contient » sans résultat : on le dit clairement.
        vide = self.admin.get('/annuaire', query_string={
            'contient': 'aucune_chance_de_trouver'})
        body_vide = vide.get_data(as_text=True)
        self.assertEqual(vide.status_code, 200)
        self.assertIn('Aucune fiche à archiver', body_vide)
        self.assertNotIn('data-ann-archive-form', body_vide)

        # Filtre « contient » dont les seules fiches sont déjà archivées.
        humain, _ = self.annuaire.create_humain({
            'nom': 'Ancien_Archive', 'prenom': 'Test',
            'type': 'enseignant', 'acces': 'aucun', 'statut': 'actif'})
        self.annuaire.archive_humains([humain])
        deja = self.admin.get('/annuaire', query_string={'contient': '_'})
        body_deja = deja.get_data(as_text=True)
        self.assertIn('Aucune fiche active à archiver', body_deja)
        self.assertIn('est déjà archivée', body_deja)
        self.assertNotIn('data-ann-archive-form', body_deja)

    def test_import_ignore_caracteres_et_reglage_gui_sans_keycloak(self):
        existant, _ = self.annuaire.create_humain({
            'nom': 'Ancien_Nom', 'prenom': 'Test',
            'courriel': 'keep@example.test', 'type': 'enseignant',
            'acces': 'admin', 'statut': 'actif'})
        self._set_pronote_id(existant, 'P-EXIST-UNDER', '1980-01-01')
        self.assertEqual(
            self.annuaire.set_human_profil(existant, 'lecteur'), '')
        self.assertEqual(
            self.annuaire.set_human_compte_keycloak(
                existant, 'sub-keep', 'keep'), '')

        csv_text = self._csv_etendu([
            self._row_etendu(nom='Nouveau_Truc', prenom='Alice',
                             type_='enseignant', pronote_id='P-NEW-1'),
            self._row_etendu(nom='Propre', prenom='Bob#2',
                             type_='enseignant', pronote_id='P-NEW-2'),
            self._row_etendu(nom='Etoile', prenom='*',
                             type_='enseignant', pronote_id='P-NEW-3'),
            self._row_etendu(nom='Ancien_Nom', prenom='Test',
                             courriel='keep@example.test',
                             type_='enseignant', pronote_id='P-EXIST-UNDER',
                             date_naissance='1980-01-01'),
            self._row_etendu(nom='Valide', prenom='Paul',
                             type_='enseignant', pronote_id='P-GOOD'),
        ])
        report = self.annuaire.analyze_import(csv_text)
        self.assertTrue(report['ok'], report['errors'])
        self.assertEqual(report['counts']['ignore'], 4)
        self.assertEqual(report['counts']['ajout'], 1)
        self.assertEqual(report['counts']['modification'], 0)
        self.assertEqual(report['counts']['depart'], 0)
        self.assertEqual(len(report['ignorees_caractere']), 4)
        self.assertTrue(all(entry['action'] == 'ignore'
                            for entry in report['ignorees_caractere']))
        self.assertEqual(self._count_humains(), 1)

        applied = self.annuaire.apply_import(csv_text)
        self.assertTrue(applied['applied'])
        humains = {h['pronote_id']: h
                   for h in self.annuaire.list_humains()}
        self.assertEqual(set(humains), {'P-EXIST-UNDER', 'P-GOOD'})
        fiche = humains['P-EXIST-UNDER']
        self.assertEqual(fiche['statut'], 'actif')
        self.assertEqual(fiche['keycloak_sub'], 'sub-keep')
        self.assertEqual(fiche['profil_code'], 'lecteur')
        self.assertEqual(humains['P-GOOD']['nom'], 'Valide')

        # Réglage par défaut dans le GUI.
        reglage = self.annuaire.get_import_ignore_settings()
        self.assertTrue(reglage['actif'])
        self.assertEqual(reglage['chars'], '_#*')
        page = self.admin.get('/annuaire/import').get_data(as_text=True)
        self.assertIn('name="import_ignore_actif"', page)
        self.assertIn('name="import_ignore_chars"', page)
        self.assertIn('value="_#*"', page)
        self.assertIn('Ignorer les fiches dont le nom ou le prénom contient',
                      page)

        # Le GUI change les caractères : @ ignoré, _ redevient accepté.
        change = self.admin.post('/annuaire/import', data={
            'action': 'regler_ignore', 'import_ignore_actif': '1',
            'import_ignore_chars': '@'})
        self.assertEqual(change.status_code, 302)
        self.assertIn('ok=', change.headers['Location'])
        reglage = self.annuaire.get_import_ignore_settings()
        self.assertEqual((reglage['actif'], reglage['chars']),
                         (True, '@'))

        # Les espaces de séparation « _ # * » ne deviennent pas un caractère
        # ignoré : seuls les caractères saisis comptent.
        espaces = self.admin.post('/annuaire/import', data={
            'action': 'regler_ignore', 'import_ignore_actif': '1',
            'import_ignore_chars': '_ # *'})
        self.assertEqual(espaces.status_code, 302)
        reglage = self.annuaire.get_import_ignore_settings()
        self.assertEqual((reglage['actif'], reglage['chars']),
                         (True, '_#*'))
        rapport_espace = self.annuaire.analyze_import(self._csv_etendu([
            self._row_etendu(nom='Nom Avec Espace', prenom='Paul',
                             type_='enseignant', pronote_id='P-ESPACE'),
        ]))
        self.assertEqual(rapport_espace['counts']['ignore'], 0)
        self.assertEqual(rapport_espace['counts']['ajout'], 1)

        # Retour au réglage @ pour la suite du scénario.
        change = self.admin.post('/annuaire/import', data={
            'action': 'regler_ignore', 'import_ignore_actif': '1',
            'import_ignore_chars': '@'})
        self.assertEqual(change.status_code, 302)
        self.assertIn('ok=', change.headers['Location'])
        reglage = self.annuaire.get_import_ignore_settings()
        self.assertEqual((reglage['actif'], reglage['chars']),
                         (True, '@'))
        csv2 = self._csv_etendu([
            self._row_etendu(nom='Arobase@Nom', prenom='Alice',
                             type_='enseignant', pronote_id='P-AT'),
            self._row_etendu(nom='Nouveau_Truc', prenom='Alice',
                             type_='enseignant', pronote_id='P-UNDER-OK'),
        ])
        report2 = self.annuaire.analyze_import(csv2)
        self.assertTrue(report2['ok'], report2['errors'])
        self.assertEqual(report2['counts']['ignore'], 1)
        self.assertEqual(report2['counts']['ajout'], 1)

        # Option décochée : plus aucune ligne ignorée par caractère.
        off = self.admin.post('/annuaire/import', data={
            'action': 'regler_ignore', 'import_ignore_chars': '@'})
        self.assertEqual(off.status_code, 302)
        self.assertFalse(
            self.annuaire.get_import_ignore_settings()['actif'])
        report3 = self.annuaire.analyze_import(csv2)
        self.assertTrue(report3['ok'], report3['errors'])
        self.assertEqual(report3['counts']['ignore'], 0)
        self.assertEqual(report3['counts']['ajout'], 2)
        self.assertEqual(self._count_humains(), 2)

        # Option active sans caractère : refus clair, réglage inchangé.
        vide = self.admin.post('/annuaire/import', data={
            'action': 'regler_ignore', 'import_ignore_actif': '1',
            'import_ignore_chars': '  '})
        self.assertEqual(vide.status_code, 302)
        self.assertIn('err=', vide.headers['Location'])
        self.assertFalse(
            self.annuaire.get_import_ignore_settings()['actif'])

    # ── Comptes Keycloak rattachés aux fiches ─────────────────

    def _env_keycloak_simule(self, comptes=None):
        comptes = comptes or [
            {
                'sub': 'sub-alice', 'username': 'alice',
                'nom': 'Alice Fablab', 'email': 'alice@example.org',
                'enabled': True,
            },
            {
                'sub': 'sub-bob', 'username': 'bob',
                'nom': 'Bob Fablab', 'email': 'bob@example.org',
                'enabled': True,
            },
        ]
        patcher = patch.dict(os.environ, {
            'FABSUITE_KEYCLOAK_COMPTES_MODE': 'simule',
            'FABSUITE_KEYCLOAK_COMPTES_SIMULES_JSON': json.dumps(comptes),
        })
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.keycloak_comptes.reinitialiser_cache)
        self.keycloak_comptes.reinitialiser_cache()

    def test_rattachement_compte_keycloak_unicite_et_droits(self):
        human, errors = self.annuaire.create_humain({
            'nom': 'Martin', 'prenom': 'Paul', 'type': 'enseignant',
            'courriel': 'paul@example.org', 'acces': 'aucun',
            'statut': 'actif'})
        self.assertEqual(errors, [])
        autre, _ = self.annuaire.create_humain({
            'nom': 'Durand', 'prenom': 'Luc', 'type': 'externe',
            'acces': 'aucun', 'statut': 'actif'})
        self.assertEqual(
            self.annuaire.set_human_profil(human, 'lecteur'), '')
        droits_avant = self.annuaire.get_human_rights(human)
        details = self.annuaire.get_human_rights_details(human)
        self.assertTrue(details)
        self.assertEqual(details[0]['libelle'], "Voir l'Annuaire")
        self.assertEqual(details[0]['section'], 'general')

        # Le rattachement et le détachement ne changent jamais le profil.
        self.assertEqual(
            self.annuaire.set_human_compte_keycloak(
                human, 'sub-alice', 'alice'), '')
        fiche = self.annuaire.get_humain(human)
        self.assertEqual(fiche['keycloak_sub'], 'sub-alice')
        self.assertEqual(fiche['keycloak_username'], 'alice')
        self.assertEqual(fiche['profil_code'], 'lecteur')
        self.assertEqual(self.annuaire.get_human_rights(human), droits_avant)

        # Un même compte ne peut pas pointer vers deux personnes.
        erreur = self.annuaire.set_human_compte_keycloak(
            autre, 'sub-alice', 'alice-bis')
        self.assertIn('déjà rattaché', erreur)
        self.assertIn(human, erreur)
        self.assertEqual(
            self.annuaire.get_humain(autre)['keycloak_sub'], '')
        self.assertEqual(
            self.annuaire.set_human_compte_keycloak(
                'h-9999', 'sub-x', 'x'), 'Fiche introuvable.')

        # Rapprochement SSO par identifiant stable uniquement, jamais par courriel.
        self.assertEqual(
            self.annuaire.find_humain_pour_compte_keycloak('sub-alice')['id'],
            human)
        self.assertIsNone(
            self.annuaire.find_humain_pour_compte_keycloak('sub-inconnu'))
        self.assertIsNone(
            self.annuaire.find_humain_pour_compte_keycloak('paul@example.org'))

        # Détacher retire le compte, pas le profil ni les droits.
        self.assertEqual(
            self.annuaire.set_human_compte_keycloak(human, '', ''), '')
        fiche = self.annuaire.get_humain(human)
        self.assertEqual(fiche['keycloak_sub'], '')
        self.assertEqual(fiche['keycloak_username'], '')
        self.assertEqual(fiche['profil_code'], 'lecteur')
        self.assertEqual(self.annuaire.get_human_rights(human), droits_avant)
        self.assertIsNone(
            self.annuaire.find_humain_pour_compte_keycloak('sub-alice'))

        # Une personne extérieure sans compte reste listée, sans compte lié.
        rows = {r['id']: r for r in self.annuaire.list_humains()}
        self.assertIn(autre, rows)
        self.assertEqual(rows[autre]['keycloak_sub'], '')

        # L'index unique partiel double la règle côté base.
        self.annuaire.set_human_compte_keycloak(human, 'sub-alice', 'alice')
        conn = self.models.get_db()
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute(
                "UPDATE annuaire_humains SET keycloak_sub='sub-alice' "
                'WHERE id=?', (autre,))
        conn.rollback()
        conn.close()

        # Une fiche archivée ne capte plus le compte : l'archivage le détache
        # (le profil et les droits restent) et un nouveau rattachement est refusé.
        self.assertEqual(
            self.annuaire.set_human_profil(human, 'lecteur'), '')
        self.annuaire.archive_humains([human])
        self.assertIsNone(
            self.annuaire.find_humain_pour_compte_keycloak('sub-alice'))
        fiche = self.annuaire.get_humain(human)
        self.assertEqual(fiche['statut'], 'archive')
        self.assertEqual(fiche['keycloak_sub'], '')
        self.assertEqual(fiche['keycloak_username'], '')
        self.assertEqual(fiche['profil_code'], 'lecteur')
        self.assertTrue(self.annuaire.has_right(human, 'annuaire.consulter'))
        refuse = self.annuaire.set_human_compte_keycloak(
            human, 'sub-alice', 'alice')
        self.assertIn('archivée', refuse)
        self.assertEqual(
            self.annuaire.get_humain(human)['keycloak_sub'], '')
        # Le compte détaché peut être rattaché à une autre fiche active.
        self.assertEqual(
            self.annuaire.set_human_compte_keycloak(
                autre, 'sub-alice', 'alice'), '')
        self.assertEqual(
            self.annuaire.find_humain_pour_compte_keycloak('sub-alice')['id'],
            autre)

        # Une ancienne fiche archivée qui garderait un sub ne capte rien :
        # un compte encore libre laisse place à une autre fiche active.
        archivee, _ = self.annuaire.create_humain({
            'nom': 'Ancien', 'prenom': 'Compte', 'type': 'externe',
            'acces': 'aucun', 'statut': 'archive'})
        conn = self.models.get_db()
        conn.execute(
            "UPDATE annuaire_humains SET keycloak_sub='sub-orphelin', "
            "keycloak_username='orphelin' WHERE id=?", (archivee,))
        conn.commit()
        conn.close()
        self.assertIsNone(
            self.annuaire.find_humain_pour_compte_keycloak('sub-orphelin'))
        self._env_keycloak_simule()
        self.addCleanup(self.keycloak_comptes.reinitialiser_cache)
        self.keycloak_comptes.reinitialiser_cache()
        etat = self.annuaire_routes._etat_comptes_keycloak(force=True)
        rattaches = {c['username']: c['rattache_id']
                     for c in etat['comptes']}
        self.assertEqual(rattaches.get('alice'), autre)

    def test_migration_detache_le_compte_des_fiches_archivees(self):
        tmp = tempfile.mkdtemp(prefix='fabhome-annuaire-mig-archive-')
        old_path = self.models.DB_PATH
        legacy = os.path.join(tmp, 'legacy.db')
        try:
            self.models.DB_PATH = legacy
            self.models.init_db()
            conn = self.models.get_db()
            conn.execute(
                'INSERT INTO annuaire_humains (id, nom, prenom, type_code, '
                'statut, keycloak_sub, keycloak_username, profil_code) '
                "VALUES ('h-0001', 'Ancien', 'Compte', 'enseignant', "
                "'archive', 'sub-archive', 'ancien', 'lecteur')")
            conn.execute(
                'INSERT INTO annuaire_humains (id, nom, prenom, type_code, '
                'statut, keycloak_sub, keycloak_username, profil_code) '
                "VALUES ('h-0002', 'Actif', 'Compte', 'enseignant', "
                "'actif', 'sub-actif', 'actif', 'lecteur')")
            conn.execute('PRAGMA user_version = 2026122101')
            conn.commit()
            conn.close()
            self.models.init_db()
            archivee = self.annuaire.get_humain('h-0001')
            self.assertEqual(archivee['keycloak_sub'], '')
            self.assertEqual(archivee['keycloak_username'], '')
            self.assertEqual(archivee['profil_code'], 'lecteur')
            active = self.annuaire.get_humain('h-0002')
            self.assertEqual(active['keycloak_sub'], 'sub-actif')
            self.assertEqual(active['keycloak_username'], 'actif')
            self.assertEqual(
                self.annuaire.find_humain_pour_compte_keycloak(
                    'sub-actif')['id'], 'h-0002')
        finally:
            self.models.DB_PATH = old_path
            shutil.rmtree(tmp, ignore_errors=True)

    def test_ecran_annuaire_rattachement_compte_et_droits(self):
        self._env_keycloak_simule()
        human, _ = self.annuaire.create_humain({
            'nom': 'Martin', 'prenom': 'Paul', 'type': 'enseignant',
            'acces': 'aucun', 'statut': 'actif'})
        self.assertEqual(
            self.annuaire.set_human_profil(human, 'lecteur'), '')
        second, _ = self.annuaire.create_humain({
            'nom': 'Durand', 'prenom': 'Luc', 'type': 'externe',
            'acces': 'aucun', 'statut': 'actif'})

        page = self.admin.get('/annuaire')
        texte = page.get_data(as_text=True)
        self.assertEqual(page.status_code, 200)
        for attendu in ('Compte Keycloak', 'name="compte"',
                         'list="ann-kc-comptes"', 'data-ann-kc-etat="sans-personne"',
                         '2 comptes Keycloak à rattacher', 'alice',
                         'bob', '/annuaire/rattacher-compte?compte=alice'):
            with self.subTest(attendu=attendu):
                self.assertIn(attendu, texte)

        fiche = self.admin.get(f'/annuaire/personne/{human}')
        import html
        corps = html.unescape(fiche.get_data(as_text=True))
        self.assertEqual(fiche.status_code, 200)
        for attendu in ('Profil et droits qui en découlent', 'Lecteur',
                         "Voir l'Annuaire", 'annuaire.consulter',
                         'Aucun compte rattaché'):
            with self.subTest(attendu=attendu):
                self.assertIn(attendu, corps)

        # Compte inconnu refusé, rien n'est écrit.
        refuse = self.admin.post(
            f'/annuaire/personne/{human}/compte-keycloak',
            data={'action': 'rattacher', 'compte': 'inconnu', 'next': '/annuaire'})
        self.assertEqual(refuse.status_code, 302)
        self.assertIn('err=', refuse.headers['Location'])
        self.assertEqual(
            self.annuaire.get_humain(human)['keycloak_sub'], '')

        # Rattachement réel via l'écran.
        attache = self.admin.post(
            f'/annuaire/personne/{human}/compte-keycloak',
            data={'action': 'rattacher', 'compte': 'alice', 'next': '/annuaire'})
        self.assertEqual(attache.status_code, 302)
        self.assertIn('ok=', attache.headers['Location'])
        fiche_h = self.annuaire.get_humain(human)
        self.assertEqual(fiche_h['keycloak_sub'], 'sub-alice')
        self.assertEqual(fiche_h['keycloak_username'], 'alice')
        self.assertEqual(fiche_h['profil_code'], 'lecteur')
        self.assertTrue(self.annuaire.has_right(human, 'annuaire.consulter'))

        page = self.admin.get('/annuaire')
        texte = page.get_data(as_text=True)
        self.assertIn('Détacher', texte)
        self.assertIn('data-ann-kc-etat="sans-personne"', texte)
        self.assertIn('1 compte Keycloak à rattacher', texte)

        # Doublon : le second compte déjà rattaché à une autre personne est refusé.
        doublon = self.admin.post(
            f'/annuaire/personne/{second}/compte-keycloak',
            data={'action': 'rattacher', 'compte': 'alice', 'next': '/annuaire'})
        self.assertEqual(doublon.status_code, 302)
        self.assertIn('err=', doublon.headers['Location'])
        self.assertEqual(
            self.annuaire.get_humain(second)['keycloak_sub'], '')

        # Rattacher le dernier compte fait disparaître l'avertissement.
        self.admin.post(
            f'/annuaire/personne/{second}/compte-keycloak',
            data={'action': 'rattacher', 'compte': 'bob', 'next': '/annuaire'})
        page = self.admin.get('/annuaire')
        self.assertNotIn('data-ann-kc-etat="sans-personne"',
                         page.get_data(as_text=True))

        # Détachement : le compte part, le profil et les droits restent.
        detache = self.admin.post(
            f'/annuaire/personne/{human}/compte-keycloak',
            data={'action': 'detacher', 'next': f'/annuaire/personne/{human}'})
        self.assertEqual(detache.status_code, 302)
        self.assertIn('ok=', detache.headers['Location'])
        fiche_h = self.annuaire.get_humain(human)
        self.assertEqual(fiche_h['keycloak_sub'], '')
        self.assertEqual(fiche_h['profil_code'], 'lecteur')
        self.assertTrue(self.annuaire.has_right(human, 'annuaire.consulter'))

        # Action inconnue et appel anonyme refusés.
        inconnue = self.admin.post(
            f'/annuaire/personne/{human}/compte-keycloak',
            data={'action': 'autre', 'next': '/annuaire'})
        self.assertIn('err=', inconnue.headers['Location'])
        anonyme = self.anon.post(
            f'/annuaire/personne/{human}/compte-keycloak',
            data={'action': 'rattacher', 'compte': 'alice', 'next': '/annuaire'})
        self.assertIn(anonyme.status_code, (302, 401))
        self.assertEqual(
            self.annuaire.get_humain(human)['keycloak_sub'], '')

        # L'API interne expose aussi le compte et le détail des droits.
        self.annuaire.set_human_compte_keycloak(human, 'sub-alice', 'alice')
        droits = self.admin.get(
            f'/api/annuaire/humains/{human}/droits').get_json()
        self.assertEqual(droits['keycloak_sub'], 'sub-alice')
        self.assertEqual(droits['keycloak_username'], 'alice')
        self.assertTrue(droits['droits_details'])
        self.assertEqual(
            droits['droits_details'][0]['libelle'], "Voir l'Annuaire")

    def test_ecran_guide_rattachement_explicite_et_admin_partage_hors_annuaire(self):
        self._env_keycloak_simule()
        human, _ = self.annuaire.create_humain({
            'nom': 'Martin', 'prenom': 'Paul', 'type': 'enseignant',
            'acces': 'aucun', 'statut': 'actif'})
        archive, _ = self.annuaire.create_humain({
            'nom': 'Martin', 'prenom': 'Ancien', 'type': 'enseignant',
            'acces': 'aucun', 'statut': 'archive'})

        # Écran réservé à un administrateur connecté.
        anonyme = self.anon.get('/annuaire/rattacher-compte')
        self.assertIn(anonyme.status_code, (302, 401))
        # Le parcours guidé affiche la fiche active à rattacher sans rien écrire.
        page = self.admin.get('/annuaire/rattacher-compte?compte=alice&q=Martin')
        texte = html_module.unescape(page.get_data(as_text=True))
        self.assertEqual(page.status_code, 200)
        for attendu in ('Rattacher un compte Keycloak', 'à rattacher',
                         'Rattacher à cette fiche', human, 'sub-alice'):
            with self.subTest(attendu=attendu):
                self.assertIn(attendu, texte)
        self.assertNotIn(archive, texte)
        self.assertEqual(
            self.annuaire.get_humain(human)['keycloak_sub'], '')
        # Le formulaire poste vers la route de rattachement existante.
        self.assertIn(f'/annuaire/personne/{human}/compte-keycloak', texte)
        # La fiche archivée est refusée par la route existante.
        refuse = self.admin.post(
            f'/annuaire/personne/{archive}/compte-keycloak',
            data={'action': 'rattacher', 'compte': 'alice',
                  'next': f'/annuaire/personne/{archive}'})
        self.assertIn('err=', refuse.headers['Location'])
        self.assertEqual(
            self.annuaire.get_humain(archive)['keycloak_sub'], '')

        # Rattachement explicite par l'administrateur : la route existante suffit.
        attache = self.admin.post(
            f'/annuaire/personne/{human}/compte-keycloak',
            data={'action': 'rattacher', 'compte': 'alice',
                  'next': f'/annuaire/personne/{human}'})
        self.assertEqual(attache.status_code, 302)
        self.assertIn('ok=', attache.headers['Location'])
        self.assertEqual(
            self.annuaire.get_humain(human)['keycloak_sub'], 'sub-alice')
        # Le compte déjà rattaché n'est plus proposé au rattachement.
        deja = self.admin.get('/annuaire/rattacher-compte?compte=alice')
        self.assertIn('Déjà rattaché',
                      html_module.unescape(deja.get_data(as_text=True)))

        # Le compte admin partagé reste hors Annuaire et hors rattachement.
        env = patch.dict(os.environ, {
            'FABSUITE_ADMIN_PARTAGE_USERNAME': 'service-partage-test'})
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(self.keycloak_comptes.reinitialiser_cache)
        self._env_keycloak_simule([
            {'sub': 'sub-service', 'username': 'service-partage-test'},
            {'sub': 'sub-bob', 'username': 'bob'},
        ])
        self.keycloak_comptes.reinitialiser_cache()
        page = self.admin.get('/annuaire')
        texte = page.get_data(as_text=True)
        self.assertNotIn('service-partage-test', texte)
        self.assertIn('1 compte Keycloak à rattacher', texte)
        guide = self.admin.get(
            '/annuaire/rattacher-compte?compte=service-partage-test')
        texte_guide = html_module.unescape(guide.get_data(as_text=True))
        self.assertEqual(guide.status_code, 200)
        self.assertIn('hors Annuaire', texte_guide)
        self.assertIn('Compte administrateur partagé', texte_guide)
        self.assertIn("tous les droits d'administration sans fiche", texte_guide)
        self.assertNotIn('Un compte Keycloak sans fiche est', texte_guide)
        self.assertNotIn('Rattacher à cette fiche', texte_guide)
        second, _ = self.annuaire.create_humain({
            'nom': 'Durand', 'prenom': 'Luc', 'type': 'externe',
            'acces': 'aucun', 'statut': 'actif'})
        refuse = self.admin.post(
            f'/annuaire/personne/{second}/compte-keycloak',
            data={'action': 'rattacher', 'compte': 'service-partage-test',
                  'next': '/annuaire'})
        self.assertIn('err=', refuse.headers['Location'])
        self.assertEqual(
            self.annuaire.get_humain(second)['keycloak_sub'], '')

    def test_ecran_annuaire_keycloak_injoignable_reste_lisible_et_lecture_seule(self):
        tmp = tempfile.mkdtemp(prefix='fabhome-kc-down-')
        self.addCleanup(shutil.rmtree, tmp, True)
        chemin = os.path.join(tmp, 'config.json')
        with open(chemin, 'w', encoding='utf-8') as handle:
            json.dump({
                'issuer': 'http://keycloak.invalid:8080',
                'realm': 'fabsuite',
                'console_admin': {'username': 'svc', 'password': 'x'},
            }, handle)
        env = patch.dict(os.environ, {
            'FABSUITE_KEYCLOAK_CONFIG': chemin,
            'FABSUITE_KEYCLOAK_COMPTES_MODE': 'normal',
            'FABSUITE_KEYCLOAK_TIMEOUT': '1',
        })
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(self.keycloak_comptes.reinitialiser_cache)
        self.keycloak_comptes.reinitialiser_cache()
        human, _ = self.annuaire.create_humain({
            'nom': 'Martin', 'prenom': 'Paul', 'type': 'enseignant',
            'acces': 'aucun', 'statut': 'actif'})
        self.assertEqual(
            self.annuaire.set_human_profil(human, 'lecteur'), '')
        self.assertEqual(self.annuaire.set_human_compte_keycloak(
            human, 'sub-conserve', 'alice-conservee'), '')

        with patch.object(
            self.keycloak_comptes, '_requete_json',
            side_effect=OSError('connexion refusée'),
        ):
            page = self.admin.get('/annuaire')
            texte = page.get_data(as_text=True)
            self.assertEqual(page.status_code, 200)
            for attendu in ('Comptes Keycloak indisponibles',
                            'alice-conservee', 'sub-conserve',
                            'data-ann-kc-etat="indisponible"', 'disabled',
                            'Édition désactivée',
                            'Les rattachements déjà enregistrés restent affichés',
                            'Ajouter une personne'):
                with self.subTest(attendu=attendu):
                    self.assertIn(attendu, texte)
            self.assertIn('Rechercher un nom', texte)

            fiche = self.admin.get(f'/annuaire/personne/{human}')
            import html
            corps = html.unescape(fiche.get_data(as_text=True))
            self.assertEqual(fiche.status_code, 200)
            self.assertIn('alice-conservee', corps)
            self.assertIn('Profil et droits qui en découlent', corps)
            self.assertIn("Voir l'Annuaire", corps)
            self.assertIn('disabled', corps)

            # Toute tentative d'édition est refusée, sans toucher au lien.
            avant = self.annuaire.get_humain(human)
            refus = self.admin.post(
                f'/annuaire/personne/{human}/compte-keycloak',
                data={'action': 'detacher', 'next': '/annuaire'})
            self.assertEqual(refus.status_code, 302)
            self.assertIn('err=', refus.headers['Location'])
            apres = self.annuaire.get_humain(human)
            self.assertEqual(apres['keycloak_sub'], avant['keycloak_sub'])
            self.assertEqual(apres['keycloak_username'], avant['keycloak_username'])
            self.assertEqual(apres['profil_code'], 'lecteur')

            refus2 = self.admin.post(
                f'/annuaire/personne/{human}/compte-keycloak',
                data={'action': 'rattacher', 'compte': 'alice',
                      'next': '/annuaire'})
            self.assertIn('err=', refus2.headers['Location'])
            self.assertEqual(
                self.annuaire.get_humain(human)['keycloak_sub'],
                'sub-conserve')


if __name__ == '__main__':
    unittest.main()
