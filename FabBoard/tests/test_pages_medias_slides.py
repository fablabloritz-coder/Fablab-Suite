"""Non-régression : les pages /medias et /slides tiennent sur une base vide.

Ces deux pages n'avaient aucun test alors qu'elles sont sensibles au premier
lancement : bibliothèque de médias vide et aucune slide configurée. Les tests
ci-dessous chargent les pages avec un compte administrateur, puis appellent
toutes les API qu'elles utilisent, sur une base sans aucune slide.
"""
import io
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

# Plus petit PNG valide (1x1, transparent) pour l'upload.
PNG_1X1 = (
    b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01'
    b'\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01'
    b'\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82'
)


class PagesMediasSlidesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='fabboard-pages-medias-')
        cls._orig_db_path = getattr(models, 'DB_PATH', None)
        cls._uploads_dir = os.path.join(cls._tmpdir, 'uploads')
        os.makedirs(cls._uploads_dir, exist_ok=True)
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

        # La page /medias lit ce dossier : il doit rester hors du dépôt.
        from routes import api_media
        cls._orig_upload_dir = api_media.UPLOAD_DIR
        api_media.UPLOAD_DIR = cls._uploads_dir

    @classmethod
    def tearDownClass(cls):
        from routes import api_media
        api_media.UPLOAD_DIR = cls._orig_upload_dir
        if cls._orig_db_path is not None:
            models.DB_PATH = cls._orig_db_path
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        # Base vide : aucune slide, aucun média.
        conn = models.get_db()
        try:
            conn.execute('DELETE FROM slide_widgets')
            conn.execute('DELETE FROM slides')
            conn.commit()
        finally:
            conn.close()
        for nom in os.listdir(self._uploads_dir):
            os.remove(os.path.join(self._uploads_dir, nom))

        with self.client.session_transaction() as session:
            session['admin_logged_in'] = True
            session['admin_username'] = 'admin'
            session['admin_role'] = 'admin'
            session['session_version'] = self.app.extensions[
                'fabsuite_auth'
            ].session_version()

    # ---------- /medias ----------

    def test_page_medias_repond_sur_base_vide(self):
        reponse = self.client.get('/medias')
        self.assertEqual(reponse.status_code, 200)
        html = reponse.get_data(as_text=True)
        self.assertIn('id="mediasGrid"', html)
        self.assertIn('id="uploadImage"', html)
        self.assertIn('id="uploadVideo"', html)
        self.assertIn('/api/medias', html)

    def test_api_medias_vide(self):
        reponse = self.client.get('/api/medias')
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse.get_json(), {'success': True, 'data': []})

    def test_upload_puis_suppression_media(self):
        reponse = self.client.post(
            '/api/upload',
            data={'file': (io.BytesIO(PNG_1X1), 'test.png')},
            content_type='multipart/form-data',
        )
        self.assertEqual(reponse.status_code, 200, reponse.data)
        nom = reponse.get_json()['filename']

        liste = self.client.get('/api/medias').get_json()['data']
        self.assertEqual([m['filename'] for m in liste], [nom])
        self.assertEqual(liste[0]['type'], 'image')

        reponse = self.client.delete(f'/api/medias/{nom}')
        self.assertEqual(reponse.status_code, 200, reponse.data)
        self.assertEqual(self.client.get('/api/medias').get_json()['data'], [])

    def test_suppression_media_inconnu_repond_404(self):
        reponse = self.client.delete('/api/medias/inexistant.png')
        self.assertEqual(reponse.status_code, 404)

    # ---------- /slides ----------

    def test_page_slides_repond_sur_base_vide(self):
        reponse = self.client.get('/slides')
        self.assertEqual(reponse.status_code, 200)
        html = reponse.get_data(as_text=True)
        for identifiant in ('id="slidesList"', 'id="btnAddSlide"',
                            'id="slideModal"', 'id="layoutSelector"'):
            self.assertIn(identifiant, html)

    def test_api_slides_vide_avec_gabarits_et_widgets(self):
        slides = self.client.get('/api/slides')
        self.assertEqual(slides.status_code, 200)
        self.assertEqual(slides.get_json()['data'], [])

        layouts = self.client.get('/api/layouts')
        self.assertEqual(layouts.status_code, 200)
        self.assertGreater(len(layouts.get_json()['data']), 0)

        widgets = self.client.get('/api/widgets')
        self.assertEqual(widgets.status_code, 200)
        self.assertGreater(len(widgets.get_json()['data']), 0)

    def test_supprimer_toutes_les_slides_sur_base_vide(self):
        reponse = self.client.delete('/api/slides/all')
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(self.client.get('/api/slides').get_json()['data'], [])

    # ---------- Acces ----------

    def test_pages_protegees_sans_connexion(self):
        client = self.app.test_client()
        for chemin in ('/medias', '/slides'):
            with self.subTest(chemin=chemin):
                reponse = client.get(chemin)
                self.assertEqual(reponse.status_code, 302)
                self.assertIn('/admin/login', reponse.headers['Location'])

    # ---------- Limites et droits des uploads ----------

    def test_upload_image_vide_refuse(self):
        reponse = self.client.post(
            '/api/upload',
            data={'file': (io.BytesIO(b''), 'vide.png')},
            content_type='multipart/form-data',
        )
        self.assertEqual(reponse.status_code, 400, reponse.data)
        self.assertIn('vide', reponse.get_json()['error'].lower())
        self.assertEqual(os.listdir(self._uploads_dir), [])

    def test_upload_video_vide_refuse(self):
        reponse = self.client.post(
            '/api/upload-video',
            data={'file': (io.BytesIO(b''), 'vide.mp4')},
            content_type='multipart/form-data',
        )
        self.assertEqual(reponse.status_code, 400, reponse.data)
        self.assertIn('vide', reponse.get_json()['error'].lower())
        self.assertEqual(os.listdir(self._uploads_dir), [])

    def test_upload_extension_refusee(self):
        reponse = self.client.post(
            '/api/upload',
            data={'file': (io.BytesIO(b'<?php echo 1;'), 'script.php')},
            content_type='multipart/form-data',
        )
        self.assertEqual(reponse.status_code, 400, reponse.data)
        self.assertIn('non autoris', reponse.get_json()['error'].lower())
        self.assertEqual(os.listdir(self._uploads_dir), [])

    def test_upload_anonyme_refuse(self):
        client = self.app.test_client()
        reponse = client.post(
            '/api/upload',
            data={'file': (io.BytesIO(PNG_1X1), 'anonyme.png')},
            content_type='multipart/form-data',
        )
        self.assertEqual(reponse.status_code, 401, reponse.data)
        self.assertEqual(os.listdir(self._uploads_dir), [])

    def test_upload_nom_traversant_reste_dans_uploads(self):
        reponse = self.client.post(
            '/api/upload',
            data={'file': (io.BytesIO(PNG_1X1), '../../evasion.png')},
            content_type='multipart/form-data',
        )
        self.assertEqual(reponse.status_code, 200, reponse.data)
        nom = reponse.get_json()['filename']
        self.assertNotIn('/', nom)
        self.assertNotIn('..', nom)
        dossier = os.path.realpath(self._uploads_dir)
        chemin = os.path.realpath(os.path.join(dossier, nom))
        self.assertEqual(os.path.dirname(chemin), dossier)
        self.assertTrue(os.path.isfile(chemin))

    # ---------- Pied d'aperçu ----------

    def test_suppression_reinitialise_le_pied_dapercu(self):
        """La suppression doit vider le nom du gabarit dans le pied d'aperçu.

        Sans cela, le pied garde « Grille (3×2) · Durée : 30s » après la
        suppression de toutes les slides.
        """
        chemin = os.path.join(_APP_DIR, 'static', 'js', 'slides.js')
        with open(chemin, encoding='utf-8') as fichier:
            source = fichier.read()

        debut = source.index('function resetPreviewInfo()')
        self.assertIn("textContent = 'Aucune slide'", source[debut:debut + 400])

        # Deux chemins suppriment une slide : "supprimer celle-ci" et
        # "supprimer toutes". Les deux doivent vider le pied d'aperçu.
        self.assertEqual(
            source.count('resetPreviewInfo();'), 2,
            'les deux suppressions doivent appeler resetPreviewInfo()',
        )


if __name__ == '__main__':
    unittest.main()
