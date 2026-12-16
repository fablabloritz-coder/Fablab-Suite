"""Tests : rappel de réservation J-1 (séparé des rappels de prêt)."""
import datetime
import os
import shutil
import sys
import tempfile
import unittest

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

os.environ['TESTING'] = '1'

import database  # noqa: E402
import utils  # noqa: E402


class MockSMTP:
    sent_messages = []

    def __init__(self, host, port, timeout=10, context=None):
        self.host = host
        self.port = port

    def starttls(self, context=None):
        return None

    def login(self, user=None, password=None):
        return None

    def send_message(self, msg):
        MockSMTP.sent_messages.append(msg)

    def quit(self):
        return None


class MockSMTPFail(MockSMTP):
    def send_message(self, msg):
        raise OSError('SMTP indisponible')


class RappelReservationTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='pretgo-reservation-')
        cls._orig_db = database.DATABASE_PATH
        cls._orig_data = database.DATA_DIR
        database.DATA_DIR = cls._tmpdir
        database.DATABASE_PATH = os.path.join(cls._tmpdir, 'test.db')
        database.init_db()

        import app as app_module
        from access_support import enable_auto_access
        enable_auto_access(app_module.app)
        app_module.app.config.update(TESTING=True, SECRET_KEY='test-reservation')
        cls.client = app_module.app.test_client()

        conn = database.get_db()
        try:
            cls.personne_id = conn.execute(
                "INSERT INTO personnes (nom, prenom, email, categorie) "
                "VALUES ('Roux', 'Mila', 'mila.roux@example.org', 'eleve')"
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
        self.now = datetime.datetime(2026, 12, 5, 9, 0)
        self.demain = '2026-12-06 10:00:00'

        conn = database.get_db()
        try:
            conn.execute('DELETE FROM reservations_rappels_log')
            conn.execute('DELETE FROM reservations')
            conn.execute('DELETE FROM rappels_email_log')
            conn.execute('DELETE FROM prets')
            conn.execute("UPDATE personnes SET email = 'mila.roux@example.org'")
            conn.commit()
            reglages = {
                'reservation_rappel_active': '1',
                'reservation_rappel_subject': '[PretGo] Votre réservation de demain',
                'reservation_rappel_template': (
                    'Bonjour {nom} {prenom},\n\n'
                    'Réservation: {objets}\n'
                    'Retrait: {date_reservation}\n'
                    'Note: {notes}\n'
                ),
                'rappel_email_smtp_host': 'smtp.test.local',
                'rappel_email_smtp_port': '587',
                'rappel_email_smtp_user': 'user@test.local',
                'rappel_email_smtp_password': 'secret',
                'rappel_email_use_tls': '1',
                'rappel_email_use_ssl': '0',
                'rappel_email_from': 'pretgo@test.local',
                'rappel_email_html_active': '0',
            }
            for cle, valeur in reglages.items():
                database.set_setting(cle, valeur, conn=conn)
            conn.commit()
        finally:
            conn.close()

    # ── Helpers ──────────────────────────────────────────────
    def _reserver(self, date_reservation=None, statut='confirmee', pret_id=None,
                  items_json='[{"description": "Perceuse", "materiel_id": null}]'):
        conn = database.get_db()
        try:
            reservation_id = conn.execute(
                'INSERT INTO reservations (personne_id, materiel_id, date_reservation, '
                'date_fin_reservation, statut, pret_id, notes, items_json) '
                'VALUES (?, NULL, ?, ?, ?, ?, ?, ?)',
                (
                    self.personne_id,
                    date_reservation or self.demain,
                    date_reservation or self.demain,
                    statut,
                    pret_id,
                    'Retrait au comptoir',
                    items_json,
                ),
            ).lastrowid
            conn.commit()
            return reservation_id
        finally:
            conn.close()

    def _envoyer(self, now=None, smtp_factory=MockSMTP):
        conn = database.get_db()
        try:
            stats = utils.envoyer_rappels_reservations_email(
                conn, smtp_factory=smtp_factory, now=now or self.now
            )
            conn.commit()
            return stats
        finally:
            conn.close()

    def _logs(self):
        conn = database.get_db()
        try:
            return [dict(row) for row in conn.execute(
                'SELECT status, error_message FROM reservations_rappels_log ORDER BY id'
            ).fetchall()]
        finally:
            conn.close()

    # ── Sélection et envoi ───────────────────────────────────
    def test_desactive_par_defaut(self):
        conn = database.get_db()
        try:
            conn.execute(
                "DELETE FROM parametres WHERE cle = 'reservation_rappel_active'"
            )
            conn.commit()
            self.assertEqual(
                database.get_setting('reservation_rappel_active', '0', conn=conn), '0'
            )
        finally:
            conn.close()

    def test_interrupteur_dedie(self):
        conn = database.get_db()
        try:
            database.set_setting('reservation_rappel_active', '0', conn=conn)
            conn.commit()
        finally:
            conn.close()
        self._reserver()

        stats = self._envoyer()

        self.assertIn('désactivés', stats['error'])
        self.assertEqual(MockSMTP.sent_messages, [])

    def test_envoi_j1(self):
        reservation_id = self._reserver()

        stats = self._envoyer()

        self.assertEqual(stats['total'], 1)
        self.assertEqual(stats['envoyes'], 1)
        self.assertEqual(stats['echecs'], 0)
        self.assertEqual(len(MockSMTP.sent_messages), 1)

        message = MockSMTP.sent_messages[0]
        self.assertEqual(str(message['To']), 'mila.roux@example.org')
        self.assertIn('réservation de demain', str(message['Subject']))
        corps = message.get_body(preferencelist=('plain',)).get_content()
        self.assertIn('Mila', corps)
        self.assertIn('Perceuse', corps)
        self.assertIn('06/12/2026 à 10:00', corps)
        self.assertEqual(len(self._logs()), 1)
        self.assertEqual(self._logs()[0]['status'], 'sent')

        conn = database.get_db()
        try:
            ligne = conn.execute(
                'SELECT reservation_id FROM reservations_rappels_log'
            ).fetchone()
            self.assertEqual(ligne['reservation_id'], reservation_id)
            self.assertEqual(
                conn.execute('SELECT COUNT(*) FROM rappels_email_log').fetchone()[0], 0
            )
        finally:
            conn.close()

    def test_idempotent_sur_deux_passages(self):
        self._reserver()

        self._envoyer()
        stats = self._envoyer()

        self.assertEqual(stats['envoyes'], 0)
        self.assertEqual(stats['deja_envoyes'], 1)
        self.assertEqual(len(MockSMTP.sent_messages), 1)
        self.assertEqual(len(self._logs()), 1)

    def test_exclut_statuts_et_reservations_converties(self):
        self._reserver(statut='annulee')
        self._reserver(statut='demande')
        self._reserver(statut='expiree')

        conn = database.get_db()
        try:
            pret_id = conn.execute(
                "INSERT INTO prets (personne_id, descriptif_objets, date_emprunt, retour_confirme) "
                "VALUES (?, 'Perceuse', '2026-12-05 08:00:00', 0)",
                (self.personne_id,),
            ).lastrowid
            conn.commit()
        finally:
            conn.close()
        self._reserver(pret_id=pret_id)

        stats = self._envoyer()

        self.assertEqual(stats['total'], 0)
        self.assertEqual(MockSMTP.sent_messages, [])
        self.assertEqual(self._logs(), [])

    def test_exclut_autres_dates(self):
        self._reserver(date_reservation='2026-12-05 10:00:00')  # aujourd'hui
        self._reserver(date_reservation='2026-12-07 10:00:00')  # après-demain

        stats = self._envoyer()

        self.assertEqual(stats['total'], 0)
        self.assertEqual(MockSMTP.sent_messages, [])

    def test_personne_sans_email(self):
        self._reserver()
        conn = database.get_db()
        try:
            conn.execute("UPDATE personnes SET email = '' WHERE id = ?", (self.personne_id,))
            conn.commit()
        finally:
            conn.close()

        stats = self._envoyer()

        self.assertEqual(stats['ignores_sans_email'], 1)
        self.assertEqual(stats['envoyes'], 0)
        self.assertEqual(MockSMTP.sent_messages, [])
        self.assertEqual(self._logs(), [])

    def test_echec_est_journalise_sans_retentative(self):
        self._reserver()

        stats = self._envoyer(smtp_factory=MockSMTPFail)

        self.assertEqual(stats['echecs'], 1)
        self.assertEqual(self._logs()[0]['status'], 'failed')
        self.assertIn('SMTP indisponible', self._logs()[0]['error_message'])

        stats = self._envoyer()
        self.assertEqual(stats['deja_envoyes'], 1)
        self.assertEqual(stats['envoyes'], 0)
        self.assertEqual(len(self._logs()), 1)
        self.assertEqual(MockSMTP.sent_messages, [])

    def test_categories_dans_le_corps(self):
        self._reserver(items_json='[]')
        conn = database.get_db()
        try:
            conn.execute(
                'UPDATE reservations SET demande_categories_json = ?',
                ('[{"category": "Informatique", "quantity": 2}]',),
            )
            conn.commit()
        finally:
            conn.close()

        self._envoyer()

        corps = MockSMTP.sent_messages[0].get_body(
            preferencelist=('plain',)
        ).get_content()
        self.assertIn('2×Informatique', corps)

    # ── Réglages ─────────────────────────────────────────────
    def test_page_reglages_expose_le_rappel(self):
        with self.client.session_transaction() as sess:
            sess['admin_logged_in'] = True

        page = self.client.get('/admin/reglages').get_data(as_text=True)

        self.assertIn('reservation_rappel_active', page)
        self.assertIn('reservation_rappel_subject', page)
        self.assertIn('reservation_rappel_template', page)
        self.assertIn('Rappel de réservation', page)

    def test_enregistrement_du_reglage(self):
        with self.client.session_transaction() as sess:
            sess['admin_logged_in'] = True

        response = self.client.post(
            '/admin/reglages',
            data={
                'action': 'reservation_rappel_settings',
                'reservation_rappel_active': 'on',
                'reservation_rappel_subject': '[PretGo] Demain',
                'reservation_rappel_template': 'Bonjour {nom}',
            },
        )

        self.assertEqual(response.status_code, 302)
        conn = database.get_db()
        try:
            self.assertEqual(
                database.get_setting('reservation_rappel_active', '', conn=conn), '1'
            )
            self.assertEqual(
                database.get_setting('reservation_rappel_subject', '', conn=conn),
                '[PretGo] Demain',
            )
        finally:
            conn.close()


if __name__ == '__main__':
    unittest.main()
