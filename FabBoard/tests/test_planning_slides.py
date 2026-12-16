"""Tests : planning d'affichage par slide (jours, plage, priorité, repli).

La sélection est faite côté serveur (`/api/display/slides`) : ces tests
couvrent la règle pure, sa validation à l'enregistrement des slides et le
contrat des pages de réglage.
"""
import datetime
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

import models  # noqa: E402
from planning import (  # noqa: E402
    normaliser_planning, resoudre_cycle, slide_est_visible,
)


MAINTENANT = datetime.datetime(2026, 12, 7, 10, 0)  # lundi


class HorlogeFixe(datetime.datetime):
    @classmethod
    def now(cls, tz=None):
        return MAINTENANT


def _slide(id, ordre=1, actif=1, planning=None):
    return {'id': id, 'ordre': ordre, 'actif': actif, 'planning': planning or {}}


class PlanningPurTests(unittest.TestCase):
    """Règles de sélection, sans base de données."""

    def test_sans_planning_toujours_visible(self):
        maintenant = datetime.datetime(2026, 12, 7, 23, 59)  # lundi
        self.assertTrue(slide_est_visible(_slide(1), maintenant))

    def test_jours_et_plage(self):
        lundi_10h = datetime.datetime(2026, 12, 7, 10, 0)
        planning = {'jours': [1], 'debut': '08:00', 'fin': '12:00'}
        self.assertTrue(slide_est_visible(_slide(1, planning=planning), lundi_10h))

        mardi_10h = datetime.datetime(2026, 12, 8, 10, 0)
        self.assertFalse(slide_est_visible(_slide(1, planning=planning), mardi_10h))

        lundi_12h = datetime.datetime(2026, 12, 7, 12, 0)
        self.assertFalse(slide_est_visible(_slide(1, planning=planning), lundi_12h))

        lundi_8h = datetime.datetime(2026, 12, 7, 8, 0)
        self.assertTrue(slide_est_visible(_slide(1, planning=planning), lundi_8h))

    def test_plage_qui_passe_minuit(self):
        planning = {'jours': [1], 'debut': '22:00', 'fin': '06:00'}
        self.assertTrue(slide_est_visible(
            _slide(1, planning=planning), datetime.datetime(2026, 12, 7, 23, 0)
        ))
        # Mardi 05:00 appartient encore à la plage commencée lundi.
        self.assertTrue(slide_est_visible(
            _slide(1, planning=planning), datetime.datetime(2026, 12, 8, 5, 0)
        ))
        self.assertFalse(slide_est_visible(
            _slide(1, planning=planning), datetime.datetime(2026, 12, 8, 6, 0)
        ))

    def test_plage_sans_jours_tous_les_jours(self):
        planning = {'jours': [], 'debut': '09:00', 'fin': '10:00'}
        self.assertTrue(slide_est_visible(
            _slide(1, planning=planning), datetime.datetime(2026, 12, 9, 9, 30)
        ))

    def test_priorite_puis_ordre(self):
        maintenant = datetime.datetime(2026, 12, 7, 10, 0)
        slides = [
            _slide(1, ordre=1, planning={'jours': [1], 'priorite': 0}),
            _slide(2, ordre=2, planning={'jours': [1], 'priorite': 10}),
            _slide(3, ordre=3, planning={'jours': [1], 'priorite': 10}),
        ]
        cycle, repli, actif = resoudre_cycle(slides, 99, maintenant)
        self.assertTrue(actif)
        self.assertFalse(repli)
        self.assertEqual([s['id'] for s in cycle], [2, 3, 1])

    def test_repli_si_aucune_slide_ne_s_applique(self):
        demain_seulement = {'jours': [(MAINTENANT.isoweekday() % 7) + 1]}
        slides = [
            _slide(1, ordre=1, planning=demain_seulement),
            _slide(2, ordre=2),
        ]
        cycle, repli, actif = resoudre_cycle(slides, 2, MAINTENANT)
        self.assertTrue(actif)
        self.assertTrue(repli)
        self.assertEqual([s['id'] for s in cycle], [2])

    def test_sans_planning_le_cycle_historique_est_conserve(self):
        slides = [_slide(2, ordre=2), _slide(1, ordre=1)]
        cycle, repli, actif = resoudre_cycle(slides, 2, datetime.datetime(2026, 12, 7, 10, 0))
        self.assertFalse(actif)
        self.assertFalse(repli)
        self.assertEqual([s['id'] for s in cycle], [1, 2])

    def test_aucun_repli_et_aucune_slide(self):
        demain_seulement = {'jours': [(MAINTENANT.isoweekday() % 7) + 1]}
        cycle, repli, actif = resoudre_cycle(
            [_slide(1, planning=demain_seulement)], 0, MAINTENANT
        )
        self.assertTrue(actif)
        self.assertFalse(repli)
        self.assertEqual(cycle, [])

    def test_normalisation(self):
        self.assertEqual(normaliser_planning({'priorite': 5}), {})
        self.assertEqual(
            normaliser_planning({'jours': [5, 1, 5], 'debut': '8:00', 'fin': '18:30', 'priorite': 3}),
            {'jours': [1, 5], 'debut': '08:00', 'fin': '18:30', 'priorite': 3},
        )
        with self.assertRaises(ValueError):
            normaliser_planning({'debut': '08:00'})
        with self.assertRaises(ValueError):
            normaliser_planning({'jours': [8]})
        with self.assertRaises(ValueError):
            normaliser_planning({'jours': [1], 'priorite': 101})
        with self.assertRaises(ValueError):
            normaliser_planning({'debut': '08:00', 'fin': '08:00'})


class PlanningApiTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='fabboard-planning-')
        cls._orig_db_path = getattr(models, 'DB_PATH', None)
        models.DB_PATH = os.path.join(cls._tmpdir, 'fabboard.db')
        models.init_db()
        models.migrate_db()

        with mock.patch('sync_worker.start_sync_worker', return_value=None), \
             mock.patch('sync_worker.stop_sync_worker', return_value=None):
            import app as app_module
            from access_support import enable_auto_access
            enable_auto_access(app_module.app)
            app_module.app.config['TESTING'] = True
            app_module._db_initialized = True
            cls.app = app_module.app
            cls.client = app_module.app.test_client()
        with cls.client.session_transaction() as session:
            session['admin_logged_in'] = True
            session['admin_username'] = 'admin'
            session['admin_role'] = 'admin'

    @classmethod
    def tearDownClass(cls):
        if cls._orig_db_path is not None:
            models.DB_PATH = cls._orig_db_path
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        conn = models.get_db()
        try:
            conn.execute('DELETE FROM slide_widgets')
            conn.execute('DELETE FROM slides')
            conn.execute(
                "DELETE FROM parametres WHERE cle IN ('slide_repli_1', 'slide_repli_2')"
            )
            conn.commit()
            self.layout_id = conn.execute(
                'SELECT id FROM layouts ORDER BY id LIMIT 1'
            ).fetchone()['id']
        finally:
            conn.close()

    # ── Helpers ──────────────────────────────────────────────
    def _creer(self, nom, ecran=1, planning=None):
        payload = {
            'nom': nom,
            'layout_id': self.layout_id,
            'temps_affichage': 20,
            'ecran': ecran,
        }
        if planning is not None:
            payload['planning'] = planning
        return self.client.post('/api/slides', json=payload)

    def _definir_repli(self, slide_id, ecran=1):
        return self.client.put(
            f'/api/parametres/slide_repli_{ecran}', json={'valeur': str(slide_id)}
        )

    def _display(self, ecran=1):
        with mock.patch('routes.api_slides.datetime', HorlogeFixe):
            return self.client.get(f'/api/display/slides?ecran={ecran}')

    # ── Validation à l'enregistrement ────────────────────────
    def test_planning_sans_repli_refuse(self):
        response = self._creer('Matin', planning={'jours': [1]})
        self.assertEqual(response.status_code, 400)
        self.assertIn('repli', response.get_json()['error'].lower())
        self.assertEqual(len(self.client.get('/api/slides').get_json()['data']), 0)

    def test_planning_avec_repli_accepte(self):
        repli = self._creer('Repli').get_json()['data']
        self.assertEqual(self._definir_repli(repli['id']).status_code, 200)

        response = self._creer(
            'Matin',
            planning={'jours': [1, 2], 'debut': '08:00', 'fin': '12:30', 'priorite': 7},
        )
        self.assertEqual(response.status_code, 201)
        slide = response.get_json()['data']
        self.assertEqual(
            slide['planning'],
            {'jours': [1, 2], 'debut': '08:00', 'fin': '12:30', 'priorite': 7},
        )

        # La modification sans planning conserve la configuration existante.
        response = self.client.put(f"/api/slides/{slide['id']}", json={'nom': 'Matin 2'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()['data']['planning']['priorite'], 7)

    def test_planning_invalide_refuse(self):
        repli = self._creer('Repli').get_json()['data']
        self._definir_repli(repli['id'])

        for planning in (
            {'debut': '08:00'},
            {'jours': [0]},
            {'jours': [1], 'priorite': 500},
            {'jours': [1], 'debut': '25:00', 'fin': '26:00'},
        ):
            response = self._creer('Invalide', planning=planning)
            self.assertEqual(response.status_code, 400, planning)

    def test_repli_doit_etre_une_slide_active_du_bon_ecran(self):
        autre_ecran = self._creer('Écran 2', ecran=2).get_json()['data']
        self.assertEqual(self._definir_repli(autre_ecran['id'], ecran=1).status_code, 400)

        repli = self._creer('Repli').get_json()['data']
        self.client.put(f"/api/slides/{repli['id']}", json={'actif': 0})
        self.assertEqual(self._definir_repli(repli['id']).status_code, 400)

    def test_impossible_retirer_le_repli_avec_planning(self):
        repli = self._creer('Repli').get_json()['data']
        self._definir_repli(repli['id'])
        self.assertEqual(self._creer('Matin', planning={'jours': [1]}).status_code, 201)

        response = self._definir_repli(0)
        self.assertEqual(response.status_code, 400)
        self.assertIn('repli', response.get_json()['error'].lower())

    def test_impossible_supprimer_ou_desactiver_le_repli_avec_planning(self):
        repli = self._creer('Repli').get_json()['data']
        self._definir_repli(repli['id'])
        self.assertEqual(self._creer('Matin', planning={'jours': [1]}).status_code, 201)

        self.assertEqual(self.client.delete(f"/api/slides/{repli['id']}").status_code, 400)
        self.assertEqual(
            self.client.put(f"/api/slides/{repli['id']}", json={'actif': 0}).status_code,
            400,
        )

    # ── Résolution pour l'écran ──────────────────────────────
    def test_display_utilise_le_repli(self):
        aujourd_hui = MAINTENANT.isoweekday()
        demain = (aujourd_hui % 7) + 1

        repli = self._creer('Repli').get_json()['data']
        self._definir_repli(repli['id'])
        self.assertEqual(
            self._creer('Demain', planning={'jours': [demain]}).status_code, 201
        )

        data = self._display().get_json()
        self.assertTrue(data['success'])
        self.assertTrue(data['planning_actif'])
        self.assertTrue(data['repli_utilise'])
        self.assertEqual([s['id'] for s in data['data']], [repli['id']])

    def test_display_priorite_et_exclusion_du_repli(self):
        aujourd_hui = MAINTENANT.isoweekday()
        repli = self._creer('Repli').get_json()['data']
        self._definir_repli(repli['id'])
        normale = self._creer(
            'Normale', planning={'jours': [aujourd_hui], 'priorite': 1}
        ).get_json()['data']
        haute = self._creer(
            'Haute', planning={'jours': [aujourd_hui], 'priorite': 9}
        ).get_json()['data']

        data = self._display().get_json()
        self.assertFalse(data['repli_utilise'])
        self.assertEqual(
            [s['id'] for s in data['data']], [haute['id'], normale['id']]
        )
        self.assertNotIn(repli['id'], [s['id'] for s in data['data']])

    def test_display_sans_planning_garde_tout_le_cycle(self):
        premier = self._creer('Première').get_json()['data']
        second = self._creer('Seconde').get_json()['data']
        data = self._display().get_json()
        self.assertFalse(data['planning_actif'])
        self.assertEqual([s['id'] for s in data['data']], [premier['id'], second['id']])

    def test_display_filtre_les_slides_inactives(self):
        self._creer('Active')
        inactive = self._creer('Inactive').get_json()['data']
        self.client.put(f"/api/slides/{inactive['id']}", json={'actif': 0})

        data = self._display().get_json()
        self.assertEqual(len(data['data']), 1)

    def test_display_ecran_invalide(self):
        self.assertEqual(self._display(ecran=3).status_code, 400)
        self.assertEqual(self._display(ecran='abc').status_code, 400)

    def test_display_separe_les_ecrans(self):
        ecran1 = self._creer('Écran 1', ecran=1).get_json()['data']
        ecran2 = self._creer('Écran 2', ecran=2).get_json()['data']

        self.assertEqual(
            [s['id'] for s in self._display(1).get_json()['data']], [ecran1['id']]
        )
        self.assertEqual(
            [s['id'] for s in self._display(2).get_json()['data']], [ecran2['id']]
        )

    # ── Pages de réglage ─────────────────────────────────────
    def test_page_slides_expose_le_planning(self):
        page = self.client.get('/slides').get_data(as_text=True)
        for element in (
            'slidePlanningEnabled',
            'slidePlanningFields',
            'slidePlanningStart',
            'slidePlanningEnd',
            'slidePlanningPriority',
            'slidePlanningDay7',
        ):
            self.assertIn(element, page)

    def test_page_parametres_expose_le_repli(self):
        page = self.client.get('/parametres').get_data(as_text=True)
        self.assertIn('param-ecran-1-repli', page)
        self.assertIn('param-ecran-2-repli', page)


if __name__ == '__main__':
    unittest.main()
