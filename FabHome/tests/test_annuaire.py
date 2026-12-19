"""Tests FabHome : l'Annuaire (répertoire des humains de la FabLab Suite).

Couvre les règles validées : types éditables à code stable, identifiants
jamais réutilisés, ajout/modification, import CSV avec essai à blanc, blocages
d'en-tête et de lignes, courriel vide/partagé, nom en double signalé, conflits,
départs en archive, changement de classe et année scolaire avec historique.
"""

import io
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

HEADER = 'id;nom;prenom;courriel;type;classe;acces;statut;telephone;note'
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
                      'annuaire_types', 'annuaire_annees', 'annuaire_meta'):
            conn.execute(f'DELETE FROM {table}')
        conn.commit()
        conn.close()
        self.models.init_db()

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
        self.annuaire.add_type('Parent')
        self.annuaire.add_type('Partage')

    # ── Types ──────────────────────────────────────────────────

    def test_types_par_defaut_ajout_et_renommage_code_stable(self):
        types = self.annuaire.list_types()
        self.assertEqual([t['code'] for t in types][:4],
                         ['eleve', 'enseignant', 'personnel', 'externe'])
        self.assertEqual(types[0]['libelle'], 'Élève')

        code, error = self.annuaire.add_type('Parent')
        self.assertEqual(code, 'parent')
        self.assertEqual(error, '')
        code2, _ = self.annuaire.add_type('Parent')
        self.assertIsNone(code2)
        _, error = self.annuaire.add_type('   ')
        self.assertTrue(error)

        # Renommer un type ne change pas son code stable.
        self.assertEqual(self.annuaire.rename_type('eleve', 'Élèves'), '')
        eleve = self.annuaire.get_type('eleve')
        self.assertEqual(eleve['libelle'], 'Élèves')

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
        self.assertEqual(humans['h-0004']['note'], 'plombier référent')
        # Courriel partagé et courriels vides acceptés.
        self.assertEqual(humans['h-0002']['courriel'], 'paul.martin@exemple.fr')
        self.assertEqual(humans['h-0006']['courriel'], 'paul.martin@exemple.fr')
        self.assertEqual(humans['h-0003']['courriel'], '')
        self.assertEqual(humans['h-0005']['classe'], '')

    def test_types_manquants_signales_pour_l_ajout_guide(self):
        report = self.annuaire.analyze_import(EXEMPLE)
        self.assertFalse(report['ok'])
        self.assertEqual(report['types_inconnus'], ['parent', 'partage'])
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

    def test_annee_scolaire_reglage_historique_et_archive(self):
        info = self.annuaire.get_school_year_info()
        annee = info['annee']
        suivante = info['suivante']
        self.assertRegex(annee, r'^\d{4}-\d{4}$')
        self.assertRegex(suivante, r'^\d{4}-\d{4}$')

        eleve, _ = self.annuaire.create_humain({
            'nom': 'Martin', 'prenom': 'Paul', 'type': 'eleve',
            'classe': '2GT3', 'acces': 'aucun', 'statut': 'actif'})
        parti, _ = self.annuaire.create_humain({
            'nom': 'Dupont', 'prenom': 'Marie', 'type': 'enseignant',
            'acces': 'admin', 'statut': 'actif'})

        ok, error = self.annuaire.set_school_year(annee)
        self.assertFalse(ok)
        self.assertTrue(error)
        ok, error = self.annuaire.set_school_year('n-importe-quoi')
        self.assertFalse(ok)
        self.assertTrue(error)

        ok, error = self.annuaire.set_school_year(suivante,
                                                  archive_ids=[parti])
        self.assertTrue(ok, error)
        self.assertEqual(self.annuaire.get_school_year_info()['annee'],
                         suivante)
        self.assertEqual(
            self.annuaire.get_humain(parti)['statut'], 'archive')
        self.assertEqual(
            self.annuaire.get_humain(eleve)['statut'], 'actif')

        # L'ancienne année garde la classe d'origine.
        history = self.annuaire.get_humain(eleve)['historique']
        old = next(h for h in history if h['annee_scolaire'] == annee)
        self.assertEqual(old['classe'], '2GT3')
        self.assertEqual(old['type_libelle'], 'Élève')

        # Renommer le type ne change pas le libellé de l'historique ancien.
        self.annuaire.rename_type('eleve', 'Élèves')
        history = self.annuaire.get_humain(eleve)['historique']
        old = next(h for h in history if h['annee_scolaire'] == annee)
        self.assertEqual(old['type_libelle'], 'Élève')

    # ── Écrans et API ──────────────────────────────────────────

    def test_ecrans_et_api_reserves_admin(self):
        for path in ('/annuaire', '/annuaire/ajouter', '/annuaire/types',
                     '/annuaire/annee', '/annuaire/import',
                     '/api/annuaire/humains'):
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
            'annee': self.annuaire.get_school_year_info()['suivante']})
        self.assertEqual(annee.status_code, 302)

    def test_import_via_ecran_essai_puis_validation(self):
        # Sur une base neuve, le bouton d'ajout des types manquants débloque
        # l'exemple sans écriture de fiches.
        preview_blocked = self.admin.post('/annuaire/import', data={
            'action': 'preview', 'csv_text': EXEMPLE})
        self.assertEqual(preview_blocked.status_code, 200)
        self.assertIn('Ajouter parent, partage à la liste des types',
                      preview_blocked.get_data(as_text=True))
        self.assertEqual(self._count_humains(), 0)
        added = self.admin.post('/annuaire/import', data={
            'action': 'ajouter_types', 'csv_text': EXEMPLE})
        self.assertEqual(added.status_code, 200)
        self.assertIn('Type(s) ajouté(s)', added.get_data(as_text=True))
        self.assertEqual(self._count_humains(), 0)
        self.assertTrue(any(t['code'] == 'parent'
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


if __name__ == '__main__':
    unittest.main()
