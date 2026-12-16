"""Tests : bandeau d'état manuel (message + échéance, non bloquant).

Le bandeau est un contrat serveur : l'API décide s'il est actif, avec quelle
échéance, et les pages TV / réglages l'exposent. Le rendu final est fait en
JavaScript ; ces tests couvrent l'API, les réglages et les points d'ancrage.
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


class BandeauEtatTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='fabboard-bandeau-')
        cls._orig_db_path = getattr(models, 'DB_PATH', None)
        models.DB_PATH = os.path.join(cls._tmpdir, 'fabboard.db')
        models.init_db()
        models.migrate_db()

        # Neutraliser le worker de synchronisation (threads) avant l'import d'app.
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
            conn.execute(
                "DELETE FROM parametres WHERE cle IN "
                "('status_banner_enabled', 'status_banner_message', 'status_banner_until')"
            )
            conn.commit()
        finally:
            conn.close()

    # ── Helpers ──────────────────────────────────────────────
    def _set(self, cle, valeur):
        conn = models.get_db()
        try:
            conn.execute(
                'INSERT OR REPLACE INTO parametres (cle, valeur) VALUES (?, ?)',
                (cle, valeur),
            )
            conn.commit()
        finally:
            conn.close()

    def _activer(self, message='Atelier fermé à 16 h', until=''):
        self._set('status_banner_enabled', '1')
        self._set('status_banner_message', message)
        self._set('status_banner_until', until)

    def _bandeau(self):
        response = self.client.get('/api/display/status-banner')
        self.assertEqual(response.status_code, 200)
        return response.get_json()

    def _bandeau_a(self, maintenant):
        """Appelle l'API avec l'horloge locale fixée explicitement.

        L'échéance vient d'un champ ``datetime-local`` et l'API compare des
        datetime locaux naïfs : le test fixe cette même horloge locale, sans
        conversion de fuseau implicite.
        """
        class HorlogeFixe(datetime.datetime):
            @classmethod
            def now(cls, tz=None):
                if tz is not None:
                    return maintenant.replace(tzinfo=tz)
                return maintenant

        with mock.patch('routes.api_dashboard.datetime', HorlogeFixe):
            return self._bandeau()

    # ── Activation et échéance ───────────────────────────────
    def test_inactif_par_defaut(self):
        data = self._bandeau()
        self.assertTrue(data['success'])
        self.assertFalse(data['active'])
        self.assertEqual(data['message'], '')

    def test_actif_sans_echeance(self):
        self._activer()

        data = self._bandeau()

        self.assertTrue(data['active'])
        self.assertEqual(data['message'], 'Atelier fermé à 16 h')
        self.assertIsNone(data['until'])
        self.assertEqual(data['until_label'], '')

    def test_actif_avec_echeance_future(self):
        maintenant = datetime.datetime(2026, 12, 6, 9, 0)
        fin = datetime.datetime(2026, 12, 8, 9, 0)
        self._activer(until=fin.strftime('%Y-%m-%dT%H:%M'))

        data = self._bandeau_a(maintenant)

        self.assertTrue(data['active'])
        self.assertEqual(data['until'], fin.isoformat())
        self.assertEqual(data['until_label'], "Jusqu'au 08/12 à 09:00")

    def test_echeance_aujourd_hui_affiche_l_heure(self):
        # Matin : l'échéance du même jour reste une heure seule.
        maintenant = datetime.datetime(2026, 12, 6, 9, 0)
        fin = datetime.datetime(2026, 12, 6, 11, 0)
        self._activer(until=fin.strftime('%Y-%m-%dT%H:%M'))

        data = self._bandeau_a(maintenant)

        self.assertTrue(data['active'])
        self.assertEqual(data['until_label'], "Jusqu'à 11:00")

    def test_echeance_soir_affiche_la_date(self):
        # Soir : le passage au lendemain doit afficher la date, pas une heure
        # ambiguë. C'est le cas qui cassait à 23 h UTC avec +2 h.
        maintenant = datetime.datetime(2026, 12, 6, 23, 0)
        fin = datetime.datetime(2026, 12, 7, 1, 16)
        self._activer(until=fin.strftime('%Y-%m-%dT%H:%M'))

        data = self._bandeau_a(maintenant)

        self.assertTrue(data['active'])
        self.assertEqual(data['until_label'], "Jusqu'au 07/12 à 01:16")

    def test_echeance_apres_minuit_affiche_la_date(self):
        # Passage de minuit : la date de fin est le lendemain, même à 00:05.
        maintenant = datetime.datetime(2026, 12, 6, 23, 55)
        fin = datetime.datetime(2026, 12, 7, 0, 5)
        self._activer(until=fin.strftime('%Y-%m-%dT%H:%M'))

        data = self._bandeau_a(maintenant)

        self.assertTrue(data['active'])
        self.assertEqual(data['until_label'], "Jusqu'au 07/12 à 00:05")

    def test_echeance_passee_desactive(self):
        maintenant = datetime.datetime(2026, 12, 6, 12, 0)
        fin = datetime.datetime(2026, 12, 6, 11, 55)
        self._activer(until=fin.strftime('%Y-%m-%dT%H:%M'))

        data = self._bandeau_a(maintenant)

        self.assertFalse(data['active'])
        self.assertEqual(data['message'], '')

    def test_echeance_illisible_desactive(self):
        self._activer(until='pas-une-date')

        data = self._bandeau()

        self.assertFalse(data['active'])

    def test_desactive_meme_avec_message(self):
        self._activer()
        self._set('status_banner_enabled', '0')

        self.assertFalse(self._bandeau()['active'])

    def test_message_vide_desactive(self):
        self._activer(message='   ')

        self.assertFalse(self._bandeau()['active'])

    # ── Réglages et pages ────────────────────────────────────
    def test_reglages_persistes_par_l_api(self):
        for cle, valeur in (
            ('status_banner_enabled', '1'),
            ('status_banner_message', 'Découpeuse en panne'),
            ('status_banner_until', ''),
        ):
            response = self.client.put(
                f'/api/parametres/{cle}', json={'valeur': valeur}
            )
            self.assertEqual(response.status_code, 200)

        data = self._bandeau()
        self.assertTrue(data['active'])
        self.assertEqual(data['message'], 'Découpeuse en panne')

    def test_page_parametres_expose_les_champs(self):
        page = self.client.get('/parametres').get_data(as_text=True)
        for element in (
            'param-status-banner-enabled',
            'param-status-banner-message',
            'param-status-banner-until',
            'btn-save-status-banner',
        ):
            self.assertIn(element, page)

    def test_dashboard_expose_le_bandeau(self):
        page = self.client.get('/').get_data(as_text=True)
        self.assertIn('id="status-banner"', page)
        self.assertIn('status-banner-text', page)
        self.assertIn('status-banner-until', page)


if __name__ == '__main__':
    unittest.main()
