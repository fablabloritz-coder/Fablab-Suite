"""Tests : relance manuelle d'un rappel email depuis la page Rappel Mail.

L'envoi à la demande réutilise la même sélection et les mêmes garde-fous que
le scheduler : fenêtre retard / retour < 24 h, email valide, cooldown et
plafond de tentatives.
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

os.environ['TESTING'] = '1'

import database  # noqa: E402


class MockSMTP:
    sent_messages = []

    def __init__(self, host, port, timeout=10, context=None):
        self.host = host
        self.port = port
        self.timeout = timeout
        self.context = context

    def starttls(self, context=None):
        return None

    def login(self, user=None, password=None):
        return None

    def send_message(self, msg):
        MockSMTP.sent_messages.append(msg)

    def quit(self):
        return None


class RelanceManuelleTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='pretgo-relance-')
        cls._orig_db = database.DATABASE_PATH
        cls._orig_data = database.DATA_DIR
        database.DATA_DIR = cls._tmpdir
        database.DATABASE_PATH = os.path.join(cls._tmpdir, 'test.db')
        database.init_db()

        import app as app_module
        from access_support import enable_auto_access
        enable_auto_access(app_module.app)
        app_module.app.config.update(TESTING=True, SECRET_KEY='test-relance')
        cls.client = app_module.app.test_client()

        conn = database.get_db()
        try:
            cls.personne_id = conn.execute(
                "INSERT INTO personnes (nom, prenom, email, categorie) "
                "VALUES ('Roux', 'Mila', 'mila.roux@example.org', 'eleve')"
            ).lastrowid
            cls.materiel_a = conn.execute(
                "INSERT INTO inventaire (numero_inventaire, type_materiel, etat, actif) "
                "VALUES ('REL-A', 'Informatique', 'disponible', 1)"
            ).lastrowid
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        database.DATA_DIR = cls._orig_data
        database.DATABASE_PATH = cls._orig_db
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        MockSMTP.sent_messages = []
        with self.client.session_transaction() as sess:
            sess['admin_logged_in'] = True

        conn = database.get_db()
        try:
            conn.execute('DELETE FROM reservations')
            conn.execute('DELETE FROM pret_materiels')
            conn.execute('DELETE FROM prets')
            conn.execute('DELETE FROM rappels_email_log')
            conn.execute("UPDATE inventaire SET etat = 'disponible'")
            conn.execute("UPDATE personnes SET email = 'mila.roux@example.org'")
            conn.commit()
            reglages = {
                'rappel_email_active': '1',
                'rappel_email_smtp_host': 'smtp.test.local',
                'rappel_email_smtp_port': '587',
                'rappel_email_smtp_user': 'user@test.local',
                'rappel_email_smtp_password': 'secret',
                'rappel_email_use_tls': '1',
                'rappel_email_use_ssl': '0',
                'rappel_email_from': 'pretgo@test.local',
                'rappel_email_subject': '[PretGo] Test relance',
                'rappel_email_mode': 'overdue_and_24h',
                'rappel_email_cooldown_heures': '24',
                'rappel_email_max_tentatives': '3',
                'duree_alerte_defaut': '7',
                'duree_alerte_unite': 'jours',
                'heure_fin_journee': '17:45',
            }
            for cle, valeur in reglages.items():
                database.set_setting(cle, valeur, conn=conn)
            conn.commit()
        finally:
            conn.close()

    # ── Helpers ──────────────────────────────────────────────
    def _inserer_pret(self, debut, jours=7):
        conn = database.get_db()
        try:
            pret_id = conn.execute(
                "INSERT INTO prets (personne_id, descriptif_objets, date_emprunt, "
                "duree_pret_jours, type_duree, retour_confirme) "
                "VALUES (?, 'Informatique (REL-A)', ?, ?, 'jours', 0)",
                (self.personne_id, debut.strftime('%Y-%m-%d %H:%M:%S'), jours),
            ).lastrowid
            conn.execute(
                'INSERT INTO pret_materiels (pret_id, materiel_id, description) '
                'VALUES (?, ?, ?)',
                (pret_id, self.materiel_a, 'Informatique (REL-A)'),
            )
            conn.execute("UPDATE inventaire SET etat = 'prete' WHERE id = ?", (self.materiel_a,))
            conn.commit()
            return pret_id
        finally:
            conn.close()

    def _relancer(self, pret_id):
        with mock.patch('utils.smtplib.SMTP', MockSMTP):
            return self.client.post(
                '/admin/rappel-mail',
                data={'send_one_pret_id': str(pret_id)},
                follow_redirects=True,
            ).get_data(as_text=True)

    def _logs(self, pret_id):
        conn = database.get_db()
        try:
            return [
                row['status'] for row in conn.execute(
                    'SELECT status FROM rappels_email_log WHERE pret_id = ? ORDER BY id',
                    (pret_id,),
                ).fetchall()
            ]
        finally:
            conn.close()

    # ── Envoi et garde-fous ──────────────────────────────────
    def test_envoi_manuel_puis_cooldown(self):
        pret_id = self._inserer_pret(datetime.datetime.now() - datetime.timedelta(days=10))

        texte = self._relancer(pret_id)

        self.assertIn('Rappel envoyé manuellement', texte)
        self.assertEqual(len(MockSMTP.sent_messages), 1)
        self.assertEqual(self._logs(pret_id), ['sent'])
        sujet = str(MockSMTP.sent_messages[0]['Subject'])
        self.assertIn('Test relance', sujet)

        texte = self._relancer(pret_id)

        self.assertIn('déjà envoyé récemment', texte)
        self.assertEqual(len(MockSMTP.sent_messages), 1)
        self.assertEqual(self._logs(pret_id), ['sent'])

    def test_plafond_de_tentatives_bloque(self):
        conn = database.get_db()
        try:
            database.set_setting('rappel_email_max_tentatives', '1', conn=conn)
            conn.commit()
        finally:
            conn.close()
        pret_id = self._inserer_pret(datetime.datetime.now() - datetime.timedelta(days=10))
        conn = database.get_db()
        try:
            conn.execute(
                "INSERT INTO rappels_email_log (pret_id, personne_id, email, sent_at, "
                "status, reminder_kind) VALUES (?, ?, 'mila.roux@example.org', ?, "
                "'sent', 'overdue')",
                (pret_id, self.personne_id,
                 (datetime.datetime.now() - datetime.timedelta(hours=48)).strftime('%Y-%m-%d %H:%M:%S')),
            )
            conn.commit()
        finally:
            conn.close()

        texte = self._relancer(pret_id)

        self.assertIn('Plafond de tentatives atteint', texte)
        self.assertEqual(MockSMTP.sent_messages, [])
        self.assertEqual(self._logs(pret_id), ['sent', 'blocked'])

    def test_personne_sans_email(self):
        pret_id = self._inserer_pret(datetime.datetime.now() - datetime.timedelta(days=10))
        conn = database.get_db()
        try:
            conn.execute("UPDATE personnes SET email = '' WHERE id = ?", (self.personne_id,))
            conn.commit()
        finally:
            conn.close()

        texte = self._relancer(pret_id)

        self.assertIn('Aucun email valide', texte)
        self.assertEqual(MockSMTP.sent_messages, [])
        self.assertEqual(self._logs(pret_id), [])

    def test_pret_hors_fenetre_de_rappel(self):
        pret_id = self._inserer_pret(datetime.datetime.now(), jours=7)

        texte = self._relancer(pret_id)

        self.assertIn('pas dans la fenêtre de rappel', texte)
        self.assertEqual(MockSMTP.sent_messages, [])
        self.assertEqual(self._logs(pret_id), [])


if __name__ == '__main__':
    unittest.main()
