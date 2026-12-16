"""Tests : la numérotation des slides suit l'ordre réel, sans trou.

Signalé par le chasseur de bugs : après la suppression d'un slide, la liste
affichait 1, 3 au lieu de 1, 2. Le numéro venait du champ `ordre`, que la
suppression ne recalculait pas. Il est maintenant calculé à l'affichage, et la
base est compactée pour que l'API ne renvoie pas de trou non plus.
"""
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


class SlideOrdreTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='fabboard-ordre-')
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
            conn.commit()
            self.layout_id = conn.execute(
                'SELECT id FROM layouts ORDER BY id LIMIT 1'
            ).fetchone()['id']
        finally:
            conn.close()

    # ---------- outils ----------

    def _creer(self, noms):
        ids = []
        for nom in noms:
            reponse = self.client.post('/api/slides', json={
                'nom': nom,
                'layout_id': self.layout_id,
                'temps_affichage': 20,
            })
            self.assertEqual(reponse.status_code, 201, reponse.data)
            ids.append(reponse.get_json()['data']['id'])
        return ids

    def _slides(self):
        return self.client.get('/api/slides').get_json()['data']

    def _noms(self):
        return [slide['nom'] for slide in self._slides()]

    def _ordres(self):
        return [slide['ordre'] for slide in self._slides()]

    def _supprimer(self, slide_id):
        reponse = self.client.delete(f'/api/slides/{slide_id}')
        self.assertEqual(reponse.status_code, 200, reponse.data)

    def _continus(self, nombre):
        return list(range(1, nombre + 1))

    # ---------- suppression ----------

    def test_supprimer_le_premier_renumerote(self):
        ids = self._creer(['A', 'B', 'C'])
        self._supprimer(ids[0])

        self.assertEqual(self._noms(), ['B', 'C'])
        self.assertEqual(self._ordres(), self._continus(2))

    def test_supprimer_au_milieu_renumerote(self):
        ids = self._creer(['A', 'B', 'C'])
        self._supprimer(ids[1])

        self.assertEqual(self._noms(), ['A', 'C'])
        self.assertEqual(self._ordres(), self._continus(2))

    def test_supprimer_le_dernier_renumerote(self):
        ids = self._creer(['A', 'B', 'C'])
        self._supprimer(ids[2])

        self.assertEqual(self._noms(), ['A', 'B'])
        self.assertEqual(self._ordres(), self._continus(2))

    def test_numerotation_continue_apres_plusieurs_suppressions(self):
        ids = self._creer(['A', 'B', 'C', 'D', 'E'])
        self._supprimer(ids[1])
        self._supprimer(ids[3])

        self.assertEqual(self._noms(), ['A', 'C', 'E'])
        self.assertEqual(self._ordres(), self._continus(3))

    def test_numerotation_continue_dans_l_ecran_tv(self):
        """L'API de l'écran renvoie le même ordre, sans trou."""
        ids = self._creer(['A', 'B', 'C'])
        self._supprimer(ids[1])

        reponse = self.client.get('/api/display/slides?ecran=1')
        self.assertEqual(reponse.status_code, 200, reponse.data)
        cycle = reponse.get_json()['data']
        self.assertEqual([slide['nom'] for slide in cycle], ['A', 'C'])
        self.assertEqual([slide['ordre'] for slide in cycle], self._continus(2))

    # ---------- ordre et rechargement ----------

    def test_ordre_garde_apres_rechargement(self):
        ids = self._creer(['A', 'B', 'C'])
        self._supprimer(ids[1])

        self.assertEqual(self._noms(), ['A', 'C'])
        # Une deuxième lecture, comme un rechargement de page.
        self.assertEqual(self._noms(), ['A', 'C'])
        self.assertEqual(self._ordres(), self._continus(2))

    def test_reordonner_fonctionne_apres_une_suppression(self):
        ids = self._creer(['A', 'B', 'C'])
        self._supprimer(ids[1])
        restants = [self._slides()[1]['id'], self._slides()[0]['id']]

        reponse = self.client.patch('/api/slides/reorder', json={'order': restants})
        self.assertEqual(reponse.status_code, 200, reponse.data)

        self.assertEqual(self._noms(), ['C', 'A'])
        self.assertEqual(self._ordres(), self._continus(2))

    def test_creation_suit_le_dernier_numero(self):
        ids = self._creer(['A', 'B', 'C'])
        self._supprimer(ids[1])
        self._creer(['D'])

        self.assertEqual(self._noms(), ['A', 'C', 'D'])
        self.assertEqual(self._ordres(), self._continus(3))

    # ---------- affichage ----------

    def test_le_numero_affiche_vient_de_la_position(self):
        """La liste affiche la position, pas le champ `ordre` stocké."""
        chemin = os.path.join(_APP_DIR, 'static', 'js', 'slides.js')
        with open(chemin, encoding='utf-8') as fichier:
            source = fichier.read()

        debut = source.index('const ordre =')
        bloc = source[debut:debut + 120]
        self.assertIn('index + 1', bloc)
        self.assertNotIn('slide.ordre', bloc)


if __name__ == '__main__':
    unittest.main()
