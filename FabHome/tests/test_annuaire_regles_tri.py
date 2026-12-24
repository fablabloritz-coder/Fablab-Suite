"""Tests FabHome — règles de tri de l'Annuaire (Thunderbird/Gmail).

Vérifie l'ordre d'application, le ET des conditions, la normalisation R1,
l'absence d'écriture pendant l'aperçu, l'effet nul d'une règle désactivée,
l'absence de lien automatique, les droits admin et le CRUD.
"""

import html as html_module
import inspect
import json
import os
import re
import shutil
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)


class ReglesTriTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='fabhome-regles-tri-')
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
        import annuaire_tri as tri_module
        cls.tri = tri_module

        import app as app_module
        app_module.app.config['TESTING'] = True
        cls.app = app_module.app
        cls.admin = app_module.app.test_client()
        with cls.admin.session_transaction() as session:
            session['admin_logged_in'] = True
            session['admin_username'] = 'admin'
            session['admin_role'] = 'admin'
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
        for table in ('annuaire_tri_classements', 'annuaire_regles_tri',
                      'annuaire_historique_classes', 'annuaire_humains',
                      'annuaire_types', 'annuaire_annees', 'annuaire_meta'):
            conn.execute(f'DELETE FROM {table}')
        conn.commit()
        conn.close()
        self.models.init_db()

    def _compte(self, cible_type='pretgo', cible_id='1', nom='Test',
                prenom='Alpha', type_code='eleve', classe='',
                actif=True, archive=False, situation='', source=None,
                pret_en_cours=False, derniere_activite=''):
        return {
            'cible_type': cible_type,
            'cible_id': str(cible_id),
            'nom': nom,
            'prenom': prenom,
            'type_code': type_code,
            'classe': classe,
            'actif': actif,
            'pret_en_cours': pret_en_cours,
            'derniere_activite': derniere_activite,
            'archive': archive,
            'situation': situation,
            'affiche': (nom + (' ' + prenom if prenom else '')).strip(),
            'source': source or ('PretGo' if cible_type == 'pretgo' else 'Annuaire'),
        }

    def _regle(self, nom='R', conditions=None, action='ignorer', ordre=1,
               actif=True, regle_id=1):
        conditions = conditions or [
            {'champ': 'nom', 'operateur': 'contient', 'valeur': 'Test'}]
        return {
            'id': regle_id,
            'nom': nom,
            'conditions': conditions,
            'action': action,
            'actif': actif,
            'ordre': ordre,
        }

    def _compter_table(self, table):
        conn = self.models.get_db()
        try:
            return conn.execute(f'SELECT COUNT(*) AS n FROM {table}').fetchone()['n']
        finally:
            conn.close()

    # ── Liste initiale ─────────────────────────────────────────

    def test_liste_initiale_desactivee_par_defaut(self):
        regles = self.tri.list_regles()
        self.assertGreaterEqual(len(regles), 10)
        self.assertTrue(all(not r['actif'] for r in regles))
        self.assertTrue(all(r['action'] in self.tri.ACTIONS for r in regles))
        self.assertEqual(
            [r['ordre'] for r in regles],
            list(range(1, len(regles) + 1)),
        )
        noms = ' '.join(r['nom'] for r in regles)
        for attendu in ('EXAMEN', 'ESSAI', 'REZ', 'UFA', '_10', 'S00x',
                        'inactif', 'candidat', 'ambigu'):
            self.assertIn(attendu, noms)

    # ── Ordre d'application ────────────────────────────────────

    def test_ordre_application_premiere_regle_gagne(self):
        premiere = self._regle(
            nom='Copie', ordre=1, action='copie_secondaire',
            conditions=[{'champ': 'nom', 'operateur': 'contient', 'valeur': 'MARTIN'}])
        seconde = self._regle(
            nom='Test', ordre=2, action='classer_a_part', regle_id=2,
            conditions=[{'champ': 'nom', 'operateur': 'contient', 'valeur': 'MARTIN'}])
        resultat = self.tri.evaluer(
            [self._compte(nom='_MARTIN')], [seconde, premiere])
        self.assertEqual(len(resultat['classements']), 1)
        self.assertEqual(resultat['classements'][0]['regle_nom'], 'Copie')
        self.assertEqual(resultat['classements'][0]['action'], 'copie_secondaire')
        self.assertEqual(resultat['compteurs']['copie_secondaire'], 1)
        self.assertEqual(resultat['compteurs']['classer_a_part'], 0)

    def test_et_des_conditions(self):
        regle = self._regle(
            conditions=[
                {'champ': 'nom', 'operateur': 'contient', 'valeur': 'DUPONT'},
                {'champ': 'compte_actif', 'operateur': 'est', 'valeur': 'non'},
            ],
            action='ignorer')
        resultat = self.tri.evaluer([
            self._compte(nom='DUPONT', actif=False),
            self._compte(cible_id='2', nom='DUPONT', actif=True),
            self._compte(cible_id='3', nom='MARTIN', actif=False),
        ], [regle])
        self.assertEqual(resultat['total'], 1)
        self.assertEqual(resultat['classements'][0]['cible_id'], '1')

    def test_caracteres_speciaux_ignores_R1(self):
        # Comparaison de lettres : accents, casse, ponctuation et chiffres ignorés.
        self.assertTrue(self.tri.condition_correspond(
            {'nom': '_MARTIN*'}, {'champ': 'nom', 'operateur': 'est_exactement', 'valeur': 'Martin'}))
        self.assertTrue(self.tri.condition_correspond(
            {'nom': 'ÉLODIE-2'}, {'champ': 'nom', 'operateur': 'commence_par', 'valeur': 'elodie'}))
        self.assertTrue(self.tri.condition_correspond(
            {'nom': 'MARTIN_10'}, {'champ': 'nom', 'operateur': 'contient', 'valeur': 'martin'}))
        # Motifs techniques reconnus tels quels (préfixe / suffixe).
        self.assertTrue(self.tri.condition_correspond(
            {'nom': '_MARTIN'}, {'champ': 'nom', 'operateur': 'commence_par', 'valeur': '_'}))
        self.assertTrue(self.tri.condition_correspond(
            {'nom': 'MARTIN_10'}, {'champ': 'nom', 'operateur': 'contient', 'valeur': '_10'}))
        self.assertTrue(self.tri.condition_correspond(
            {'nom': 'S00X'}, {'champ': 'nom', 'operateur': 'commence_par', 'valeur': 'S0'}))
        self.assertFalse(self.tri.condition_correspond(
            {'nom': 'GOSSEREZ'}, {'champ': 'nom', 'operateur': 'est_exactement', 'valeur': 'REZ'}))
        self.assertFalse(self.tri.condition_correspond(
            {'nom': 'MARTIN'}, {'champ': 'nom', 'operateur': 'commence_par', 'valeur': '_'}))

    def test_R1_tirets_apostrophes_et_chiffres_dans_une_valeur(self):
        self.assertTrue(self.tri.condition_correspond(
            {'nom': 'JEAN-LUC'}, {'champ': 'nom', 'operateur': 'est_exactement', 'valeur': 'JeanLuc'}))
        self.assertTrue(self.tri.condition_correspond(
            {'nom': "O'BRIEN"}, {'champ': 'nom', 'operateur': 'est_exactement', 'valeur': 'OBrien'}))
        self.assertTrue(self.tri.condition_correspond(
            {'nom': 'MARTIN 2'}, {'champ': 'nom', 'operateur': 'contient', 'valeur': 'MARTIN'}))
        self.assertFalse(self.tri.condition_correspond(
            {'nom': 'DUPONT'}, {'champ': 'nom', 'operateur': 'contient', 'valeur': 'MARTIN'}))

    def test_nom_sans_aucune_lettre(self):
        condition = {'champ': 'nom_sans_lettre', 'operateur': 'est'}
        self.assertTrue(self.tri.condition_correspond({'nom': '123_#'}, condition))
        self.assertFalse(self.tri.condition_correspond({'nom': 'S00X'}, condition))

    def test_s00x_sans_prenom_seulement(self):
        regle = next(
            r for r in self.tri.list_regles() if 'S00x' in r['nom'])
        self.assertFalse(regle['actif'])
        resultat = self.tri.evaluer([
            self._compte(cible_id='1', nom='S00X', prenom=''),
            self._compte(cible_id='2', nom='S00X', prenom='Paul'),
        ], [regle], actives_seulement=False)
        self.assertEqual(resultat['total'], 1)
        self.assertEqual(resultat['classements'][0]['cible_id'], '1')
        self.assertEqual(resultat['classements'][0]['action'], 'copie_secondaire')

    # ── Aperçu sans écriture, règle désactivée, application ────

    def test_apercu_sans_ecriture_et_regle_desactivee_sans_effet(self):
        conn = self.models.get_db()
        conn.execute(
            "INSERT INTO annuaire_humains (id, nom, prenom, type_code, statut) "
            "VALUES ('h-0001', '_MARTIN', 'Jean', 'enseignant', 'archive')")
        conn.commit()
        conn.close()

        regles = self.tri.list_regles()
        regle_copie = next(r for r in regles if 'préfixe _' in r['nom'])
        regle_test = next(r for r in regles if 'EXAMEN' in r['nom'])
        faux_pretgo = [
            self._compte(cible_id='10', nom='EXAMEN', prenom='.', actif=False,
                         situation='sans_fiche'),
            self._compte(cible_id='11', nom='MARTIN', prenom='Paul', actif=True,
                         situation='relie'),
            self._compte(cible_id='12', nom='DUPONT', prenom='Claire', actif=False,
                         situation='sans_fiche',
                         derniere_activite='2020-01-01'),
        ]
        with patch.object(self.tri, 'recuperer_comptes_pretgo',
                          return_value=(faux_pretgo, '')):
            avant_regles = self._compter_table('annuaire_regles_tri')
            avant_classements = self._compter_table('annuaire_tri_classements')
            page = self.admin.get('/annuaire/regles-tri?apercu=1')
            self.assertEqual(page.status_code, 200)
            texte = page.get_data(as_text=True)
            self.assertIn('Aucun compte touché', texte)
            self.assertIn('Rien n', texte)
            self.assertEqual(self._compter_table('annuaire_regles_tri'), avant_regles)
            self.assertEqual(self._compter_table('annuaire_tri_classements'), avant_classements)

            # Règle désactivée : aucun effet, même si elle correspond.
            resultat_inactif = self.tri.appliquer_regles()
            self.assertFalse(resultat_inactif['ok'])
            self.assertEqual(self._compter_table('annuaire_tri_classements'), 0)

            # Activer la règle puis appliquer : seul le compte concerné est classé.
            self.tri.basculer_regle(regle_test['id'])
            self.tri.basculer_regle(regle_copie['id'])
            apercu = self.tri.simuler_apercu()
            self.assertEqual(apercu['actif']['compteurs']['classer_a_part'], 1)
            self.assertEqual(apercu['actif']['compteurs']['copie_secondaire'], 1)
            self.assertEqual(self._compter_table('annuaire_tri_classements'), 0)
            self.assertEqual(apercu['simulation']['compteurs']['ignorer'], 1)
            self.assertEqual(
                len(apercu['simulation']['par_regle'][regle_test['id']]['comptes']), 1)

            applique = self.tri.appliquer_regles()
            self.assertTrue(applique['ok'])
            self.assertEqual(applique['total'], 2)
            classes = self.tri.list_classements()
            cibles = {(c['cible_type'], c['cible_id'], c['action']) for c in classes}
            self.assertIn(('fiche', 'h-0001', 'copie_secondaire'), cibles)
            self.assertIn(('pretgo', '10', 'classer_a_part'), cibles)
            self.assertNotIn(('pretgo', '11', 'ignorer'), cibles)

            # Les fiches de l'API portent la règle qui les a classées.
            with patch.dict(os.environ, {'PRETGO_API_TOKEN': 'jeton'}):
                api = self.admin.get('/api/annuaire/humains').get_json()
            fiche = next(h for h in api['humains'] if h['id'] == 'h-0001')
            self.assertEqual(fiche['tri_action'], 'copie_secondaire')
            self.assertIn('préfixe _', fiche['tri_regle_nom'])

    def test_aucune_regle_ne_peut_relier_automatiquement(self):
        # Le vocabulaire fermé ne contient aucune action de lien.
        for definition in self.tri.ACTIONS.values():
            texte = (definition['libelle'] + ' ' + definition['court']).lower()
            self.assertNotIn('relier à', texte)
            self.assertNotIn('créer un lien', texte)
        self.assertNotIn('relier', self.tri.ACTIONS)
        self.assertNotIn('lier', self.tri.ACTIONS)
        # Appliquer ne touche pas aux liens : seul annuaire_tri_classements est écrit.
        conn = self.models.get_db()
        try:
            tables_avant = {
                t: conn.execute(f'SELECT COUNT(*) AS n FROM {t}').fetchone()['n']
                for t in ('annuaire_tri_classements', 'annuaire_humains')
            }
            regle = self.tri.list_regles()[0]
            self.tri.basculer_regle(regle['id'])
            with patch.object(self.tri, 'recuperer_comptes_pretgo',
                              return_value=([self._compte(nom='EXAMEN')], '')):
                resultat = self.tri.appliquer_regles()
            self.assertTrue(resultat['ok'])
            self.assertEqual(
                conn.execute('SELECT COUNT(*) AS n FROM annuaire_humains').fetchone()['n'],
                tables_avant['annuaire_humains'])
            classes = self.tri.list_classements()
            self.assertEqual(len(classes), 1)
            self.assertEqual(classes[0]['cible_type'], 'pretgo')
        finally:
            conn.close()

    def test_application_refusee_sans_regle_active(self):
        avant = self._compter_table('annuaire_tri_classements')
        resultat = self.tri.appliquer_regles()
        self.assertFalse(resultat['ok'])
        self.assertIn('Aucune règle active', resultat['erreur'])
        self.assertEqual(self._compter_table('annuaire_tri_classements'), avant)

    def test_application_refusee_si_lecture_pretgo_incomplete(self):
        regle = next(r for r in self.tri.list_regles() if 'EXAMEN' in r['nom'])
        self.tri.basculer_regle(regle['id'])
        with patch.object(self.tri, 'recuperer_comptes_pretgo',
                          return_value=([], 'PretGo indisponible.')):
            resultat = self.tri.appliquer_regles()
        self.assertFalse(resultat['ok'])
        self.assertIn('Lecture incomplète', resultat['erreur'])
        self.assertEqual(self._compter_table('annuaire_tri_classements'), 0)

    def test_desactivation_retire_les_classements_de_la_regle(self):
        regle = next(r for r in self.tri.list_regles() if 'EXAMEN' in r['nom'])
        self.tri.basculer_regle(regle['id'])
        with patch.object(self.tri, 'recuperer_comptes_pretgo',
                          return_value=([self._compte(cible_id='1', nom='EXAMEN')], '')):
            resultat = self.tri.appliquer_regles()
        self.assertTrue(resultat['ok'])
        self.assertEqual(len(self.tri.list_classements()), 1)
        actif, _ = self.tri.basculer_regle(regle['id'])
        self.assertFalse(actif)
        self.assertEqual(len(self.tri.list_classements()), 0)

    def test_supprimer_toutes_les_regles_ne_reinsere_pas_la_liste(self):
        for regle in self.tri.list_regles():
            self.tri.supprimer_regle(regle['id'])
        self.assertEqual(self.tri.list_regles(), [])
        self.assertEqual(self.tri.initialiser_regles_si_vide(), 0)
        self.assertEqual(self.tri.list_regles(), [])

    # ── CRUD ───────────────────────────────────────────────────

    def test_creer_modifier_reordonner_basculer_supprimer(self):
        regle_id, erreur = self.tri.creer_regle(
            'Ma règle',
            [{'champ': 'nom', 'operateur': 'contient', 'valeur': 'EXAMEN'}],
            'classer_a_part')
        self.assertEqual(erreur, '')
        regle = self.tri.get_regle(regle_id)
        self.assertFalse(regle['actif'])
        self.assertTrue(regle['nom'] == 'Ma règle')

        ok, erreur = self.tri.modifier_regle(
            regle_id, 'Ma règle modifiée',
            [{'champ': 'prenom', 'operateur': 'commence_par', 'valeur': 'Exa'},
             {'champ': 'compte_actif', 'operateur': 'est', 'valeur': 'non'}],
            'ignorer')
        self.assertTrue(ok, erreur)
        regle = self.tri.get_regle(regle_id)
        self.assertEqual(regle['action'], 'ignorer')
        self.assertEqual(len(regle['conditions']), 2)
        self.assertIn('ET', regle['conditions_libelle'])

        # Validation du vocabulaire fermé.
        _, erreur = self.tri.creer_regle(
            'Invalide', [{'champ': 'nom', 'operateur': 'regex', 'valeur': '.*'}],
            'ignorer')
        self.assertIn('Opérateur inconnu', erreur)
        _, erreur = self.tri.creer_regle(
            'Invalide', [{'champ': 'nom', 'operateur': 'contient', 'valeur': 'x'}],
            'relier')
        self.assertIn('Action inconnue', erreur)

        # Réordonner : la nouvelle règle est en dernière position.
        regles = self.tri.list_regles()
        self.assertEqual(regles[-1]['id'], regle_id)
        ok, _ = self.tri.deplacer_regle(regle_id, -1)
        self.assertTrue(ok)
        regles = self.tri.list_regles()
        self.assertEqual(regles[-2]['id'], regle_id)
        self.assertEqual([r['ordre'] for r in regles],
                         list(range(1, len(regles) + 1)))

        actif, _ = self.tri.basculer_regle(regle_id)
        self.assertTrue(actif)
        self.assertTrue(self.tri.get_regle(regle_id)['actif'])
        actif, _ = self.tri.basculer_regle(regle_id)
        self.assertFalse(actif)

        ok, _ = self.tri.supprimer_regle(regle_id)
        self.assertTrue(ok)
        self.assertIsNone(self.tri.get_regle(regle_id))

    def test_routes_admin_page_et_application(self):
        reponse = self.anon.get('/annuaire/regles-tri')
        self.assertNotEqual(reponse.status_code, 200)
        avant = self._compter_table('annuaire_regles_tri')
        reponse = self.anon.post('/annuaire/regles-tri', data={
            'action': 'creer', 'nom': 'Pirate',
            'cond_champ': 'nom', 'cond_operateur': 'contient',
            'cond_valeur': 'X', 'action_regle': 'ignorer'})
        self.assertNotEqual(reponse.status_code, 200)
        self.assertEqual(self._compter_table('annuaire_regles_tri'), avant)

        page = self.admin.get('/annuaire/regles-tri')
        self.assertEqual(page.status_code, 200)
        texte = html_module.unescape(page.get_data(as_text=True))
        self.assertIn('Règles de tri', texte)
        self.assertIn('Tester sur les données actuelles', texte)
        self.assertIn('Appliquer', texte)
        self.assertIn('Porte sur', texte)
        self.assertIn('Active', texte)
        self.assertIn('Ajoutée le', texte)
        self.assertIn('_csrf_token', texte)

        # Création par formulaire avec CSRF.
        with self.admin.session_transaction() as session:
            csrf = session.get('_csrf_token') or ''
        page = self.admin.get('/annuaire/regles-tri')
        texte = page.get_data(as_text=True)
        import re
        match = re.search(r'name="_csrf_token" value="([^"]+)"', texte)
        self.assertIsNotNone(match)
        csrf = html_module.unescape(match.group(1))
        reponse = self.admin.post('/annuaire/regles-tri', data={
            '_csrf_token': csrf,
            'action': 'creer',
            'nom': 'Règle formulaire',
            'cond_champ': ['nom', 'classe'],
            'cond_operateur': ['contient', 'contient'],
            'cond_valeur': ['MARTIN', '2GT'],
            'action_regle': 'copie_secondaire',
        }, follow_redirects=True)
        self.assertEqual(reponse.status_code, 200)
        self.assertIn('Règle créée', reponse.get_data(as_text=True))
        creee = next(r for r in self.tri.list_regles()
                     if r['nom'] == 'Règle formulaire')
        self.assertFalse(creee['actif'])
        self.assertEqual(len(creee['conditions']), 2)

        # Appliquer par POST admin (règle active) : confirmation séparée.
        self.tri.basculer_regle(creee['id'])
        with patch.object(self.tri, 'recuperer_comptes_pretgo',
                          return_value=([self._compte(nom='MARTIN', classe='2GT')], '')):
            reponse = self.admin.post('/annuaire/regles-tri', data={
                '_csrf_token': csrf, 'action': 'appliquer'},
                follow_redirects=True)
        self.assertEqual(reponse.status_code, 200)
        self.assertIn('Application terminée', reponse.get_data(as_text=True))
        self.assertEqual(len(self.tri.list_classements()), 1)
        self.assertIn('aucun lien', reponse.get_data(as_text=True).lower())


    def test_bilan_application_actions_et_compteurs_avant_apres(self):
        import copy
        import html as html_module
        import re

        regle = next(r for r in self.tri.list_regles() if 'EXAMEN' in r['nom'])
        self.tri.basculer_regle(regle['id'])
        compte = self._compte(cible_id='1', nom='EXAMEN', actif=False)

        def etat_compteurs(ignores, techniques, total, sans_fiche):
            return {
                'pretgo': {
                    'disponible': True, 'present': True, 'erreur': '',
                    'compteurs': {
                        'total': total, 'actifs': 0, 'inactifs': total,
                        'reliees': 0, 'a_confirmer': 0, 'ambigues': 0,
                        'sans_fiche': sans_fiche,
                        'sans_fiche_a_rattacher': sans_fiche,
                        'ignores': ignores, 'techniques': techniques,
                    },
                },
                'fabtrack': {
                    'disponible': True, 'present': True, 'erreur': '',
                    'compteurs': {'total': {
                        'total': total, 'rattaches': 0, 'a_verifier': 0,
                        'non_rattaches': sans_fiche,
                        'ignores': ignores, 'techniques': techniques,
                    }},
                },
            }

        avant = etat_compteurs(0, 0, 2, 2)
        apres = etat_compteurs(0, 1, 1, 1)
        with patch.object(self.tri, 'recuperer_comptes_pretgo',
                          return_value=([compte], '')), patch.object(
                self.tri, 'lire_compteurs_correspondance',
                side_effect=[avant, apres]):
            resultat = self.tri.appliquer_regles()
        self.assertTrue(resultat['ok'], resultat)
        bilan = resultat['bilan']
        self.assertEqual(bilan['compteurs_actions']['classer_a_part'], 1)
        self.assertEqual(bilan['total'], 1)
        corr = bilan['correspondance']
        self.assertEqual(corr['avant']['pretgo']['compteurs']['total'], 2)
        self.assertEqual(corr['apres']['pretgo']['compteurs']['techniques'], 1)
        self.assertEqual(corr['apres']['fabtrack']['compteurs']['total']['techniques'], 1)

        # Le bouton « Appliquer » affiche le bilan après redirection.
        self.assertEqual(self.anon.get('/annuaire/regles-tri').status_code, 302)
        page = self.admin.get('/annuaire/regles-tri')
        texte = page.get_data(as_text=True)
        csrf = html_module.unescape(re.search(
            r'name="_csrf_token" value="([^"]+)"', texte).group(1))
        with patch.object(self.tri, 'recuperer_comptes_pretgo',
                          return_value=([compte], '')), patch.object(
                self.tri, 'lire_compteurs_correspondance',
                side_effect=[copy.deepcopy(avant), copy.deepcopy(apres)]):
            reponse = self.admin.post('/annuaire/regles-tri', data={
                '_csrf_token': csrf, 'action': 'appliquer'},
                follow_redirects=True)
        self.assertEqual(reponse.status_code, 200)
        texte = html_module.unescape(reponse.get_data(as_text=True))
        self.assertIn('Application terminée', texte)
        self.assertIn('Bilan de la dernière application', texte)
        self.assertIn('PretGo — compteurs de correspondance', texte)
        self.assertIn('FabTrack — compteurs de correspondance', texte)
        self.assertIn('Avant', texte)
        self.assertIn('Après', texte)
        self.assertIn('Techniques / tests', texte)
        self.assertIn('Aucun lien', texte)

    # ── Critère « ancien compte » et seuil réglable ────────────

    def test_seuil_ancien_compte_defaut_8_mois_et_reglable(self):
        self.assertEqual(self.tri.SEUIL_ANCIEN_COMPTE_MOIS_DEFAUT, 8)
        self.assertEqual(self.tri.get_seuil_ancien_compte(), 8)
        # La valeur par défaut est aussi écrite en base à l'initialisation.
        conn = self.models.get_db()
        try:
            ligne = conn.execute(
                'SELECT value FROM annuaire_meta WHERE key=?',
                ('regles_tri_seuil_ancien_compte_mois',)).fetchone()
            self.assertEqual(ligne['value'], '8')
        finally:
            conn.close()
        regle = next(r for r in self.tri.list_regles()
                     if r['action'] == 'ignorer')
        self.assertEqual(regle['conditions'][0]['champ'], 'ancien_compte')
        self.assertIn('plus de 8 mois', regle['conditions_libelle'])
        self.assertNotIn('04/03', regle['nom'])

        ok, err = self.tri.set_seuil_ancien_compte(12)
        self.assertTrue(ok, err)
        self.assertEqual(self.tri.get_seuil_ancien_compte(), 12)
        # Relu depuis la base à chaque appel : pas de redémarrage nécessaire.
        conn = self.models.get_db()
        try:
            self.assertEqual(self.tri.get_seuil_ancien_compte(conn), 12)
            self.assertEqual(self.tri.get_regle(regle['id'])['conditions_libelle'],
                             'Ancien compte : inactif, sans prêt en cours, '
                             'aucune activité depuis plus de 12 mois')
        finally:
            conn.close()
        for invalide in (0, 61, -3, 'abc', ''):
            ok, _ = self.tri.set_seuil_ancien_compte(invalide)
            self.assertFalse(ok)
        self.assertEqual(self.tri.get_seuil_ancien_compte(), 12)

        # Réglage depuis l'écran admin : POST enregistre et relance l'aperçu.
        self.assertEqual(self.anon.get('/annuaire/regles-tri').status_code, 302)
        page = self.admin.get('/annuaire/regles-tri')
        texte = html_module.unescape(page.get_data(as_text=True))
        self.assertIn('Critère « ancien compte »', texte)
        self.assertIn('Seuil en mois', texte)
        self.assertIn('Seuil en mois (défaut 8)', texte)
        self.assertIn('plus de 12 mois', texte)
        csrf = html_module.unescape(re.search(
            r'name="_csrf_token" value="([^"]+)"', texte).group(1))
        reponse = self.admin.post('/annuaire/regles-tri', data={
            '_csrf_token': csrf, 'action': 'seuil_ancien_compte',
            'seuil_mois': '9'}, follow_redirects=True)
        self.assertEqual(reponse.status_code, 200)
        texte = html_module.unescape(reponse.get_data(as_text=True))
        self.assertIn('Seuil « ancien compte » mis à jour', texte)
        self.assertIn('plus de 9 mois', texte)
        self.assertEqual(self.tri.get_seuil_ancien_compte(), 9)

    def test_ancien_compte_recalcule_a_chaque_evaluation(self):
        condition = {'champ': 'ancien_compte', 'operateur': 'est',
                     'valeur': ''}
        ancien = {'actif': False, 'pret_en_cours': False,
                  'derniere_activite': '2025-10-01'}
        self.assertTrue(self.tri.condition_correspond(
            ancien, condition, seuil_mois=8, maintenant='2026-12-23'))
        # Un compte actif n'est jamais un ancien compte.
        self.assertFalse(self.tri.condition_correspond(
            dict(ancien, actif=True), condition, seuil_mois=8,
            maintenant='2026-12-23'))
        # Un prêt en cours bloque le classement.
        self.assertFalse(self.tri.condition_correspond(
            dict(ancien, pret_en_cours=True), condition, seuil_mois=8,
            maintenant='2026-12-23'))
        # Activité récente : pas ancien à 8 mois, ancien à 6 mois.
        recent = {'actif': False, 'pret_en_cours': False,
                  'derniere_activite': '2026-06-01'}
        self.assertFalse(self.tri.condition_correspond(
            recent, condition, seuil_mois=8, maintenant='2026-12-23'))
        self.assertTrue(self.tri.condition_correspond(
            recent, condition, seuil_mois=6, maintenant='2026-12-23'))
        # Seuil plus large : le même compte n'est plus « ancien ».
        self.assertFalse(self.tri.condition_correspond(
            ancien, condition, seuil_mois=18, maintenant='2026-12-23'))
        # Date inconnue ou fiche sans compte local : non classé.
        self.assertFalse(self.tri.condition_correspond(
            dict(ancien, derniere_activite=''), condition))
        self.assertFalse(self.tri.condition_correspond(
            dict(ancien, actif=None), condition))
        # Seuil par défaut (8 mois) quand il n'est pas fourni : un compte
        # inactif depuis 8 mois moins un jour n'est pas « ancien », il le
        # devient à 7 mois.
        self.assertTrue(self.tri.condition_correspond(
            ancien, condition, maintenant='2026-12-23'))
        huit_mois = {'actif': False, 'pret_en_cours': False,
                     'derniere_activite': '2026-04-24'}
        self.assertFalse(self.tri.condition_correspond(
            huit_mois, condition, maintenant='2026-12-23'))
        self.assertTrue(self.tri.condition_correspond(
            huit_mois, condition, seuil_mois=7, maintenant='2026-12-23'))

    def test_changer_le_seuil_change_l_apercu_sans_redemarrage(self):
        regle = next(r for r in self.tri.list_regles()
                     if r['action'] == 'ignorer')
        self.tri.basculer_regle(regle['id'])
        compte = self._compte(
            nom='Ancien', actif=False, pret_en_cours=False,
            derniere_activite='2025-10-01')
        with patch.object(self.tri, 'recuperer_comptes_pretgo',
                          return_value=([compte], '')):
            self.tri.set_seuil_ancien_compte(8)
            avant = self.tri.simuler_apercu(maintenant='2026-12-23')
            self.tri.set_seuil_ancien_compte(18)
            apres = self.tri.simuler_apercu(maintenant='2026-12-23')
        self.assertEqual(avant['seuil_ancien_compte_mois'], 8)
        self.assertEqual(apres['seuil_ancien_compte_mois'], 18)
        self.assertEqual(avant['correspondances'][regle['id']], 1)
        self.assertEqual(apres['correspondances'][regle['id']], 0)

    def test_aucune_regle_ne_depend_dune_date_fixe(self):
        source = inspect.getsource(self.tri)
        self.assertNotRegex(source, r'\b\d{2}/\d{2}(/\d{2,4})?\b')
        self.assertNotRegex(source, r'\b20\d{2}-\d{2}-\d{2}\b')
        for regle in self.tri.REGLES_INITIALES:
            texte = json.dumps(regle, ensure_ascii=False)
            self.assertNotRegex(texte, r'\b\d{2}/\d{2}\b')
            self.assertNotRegex(texte, r'\b20\d{2}-\d{2}-\d{2}\b')
        regle = next(r for r in self.tri.REGLES_INITIALES
                     if r['action'] == 'ignorer')
        self.assertEqual(
            regle['conditions'],
            [{'champ': 'ancien_compte', 'operateur': 'est', 'valeur': ''}],
        )

    def test_migration_ancienne_condition_inactif_vers_ancien_compte(self):
        regle_id, err = self.tri.creer_regle(
            'Compte inactif — ignorer (déjà inactif dans PretGo)',
            [{'champ': 'compte_actif', 'operateur': 'est', 'valeur': 'non'}],
            'ignorer')
        self.assertTrue(regle_id, err)
        self.assertEqual(self.tri.migrer_ancien_compte(), 1)
        regle = self.tri.get_regle(regle_id)
        self.assertEqual(
            regle['nom'],
            'Ancien compte — ignorer (inactif, sans prêt en cours)')
        self.assertEqual(regle['conditions'][0]['champ'], 'ancien_compte')
        self.assertEqual(self.tri.migrer_ancien_compte(), 0)


if __name__ == '__main__':
    unittest.main()
