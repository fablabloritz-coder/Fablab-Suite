"""Données de démonstration Fabtrack : missions et étapes relatives au jour.

Le générateur /parametres doit créer des missions en retard, dues aujourd'hui,
à venir et une terminée, avec des étapes récentes, au lieu de rester figé sur
mars 2026. Un second clic actualise les dates sans dupliquer les missions.
"""
import os
import shutil
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

import models  # noqa: E402


class DemoMissionsDatesTest(unittest.TestCase):

    def setUp(self):
        self._orig_data_dir = models.DATA_DIR
        self._orig_db_path = models.DB_PATH
        self._tmpdir = tempfile.mkdtemp(prefix='fabtrack-demo-dates-')
        models.DATA_DIR = self._tmpdir
        models.DB_PATH = os.path.join(self._tmpdir, 'fabtrack_demo.db')
        models.init_db()

    def tearDown(self):
        models.DATA_DIR = self._orig_data_dir
        models.DB_PATH = self._orig_db_path
        shutil.rmtree(self._tmpdir, ignore_errors=True)

    def _demo_missions(self):
        db = models.get_db()
        try:
            return [dict(r) for r in db.execute(
                "SELECT * FROM missions WHERE request_token LIKE 'demo:%' ORDER BY ordre"
            ).fetchall()]
        finally:
            db.close()

    def test_missions_relatives_a_la_date_du_jour(self):
        models.generate_demo_data()
        missions = self._demo_missions()
        self.assertEqual(len(missions), 10)
        today = date.today()
        echeances = {}
        for m in missions:
            self.assertTrue(m['date_echeance'], m['titre'])
            echeances[m['titre']] = date.fromisoformat(m['date_echeance'])
            # Aucune date figée sur mars/avril 2026.
            self.assertNotIn('2026-03', m['date_echeance'])
            self.assertNotIn('2026-04', m['date_echeance'])
            self.assertLessEqual(abs((echeances[m['titre']] - today).days), 60)

        actives = [m for m in missions if m['statut'] != 'termine']
        self.assertTrue(any(echeances[m['titre']] < today for m in actives),
                        'au moins une mission active en retard')
        self.assertTrue(any(echeances[m['titre']] == today for m in actives),
                        'au moins une mission due aujourd\'hui')
        self.assertTrue(any(echeances[m['titre']] > today + timedelta(days=7)
                            for m in actives),
                        'au moins une mission à venir')
        self.assertTrue(any(m['statut'] == 'termine' for m in missions))
        self.assertTrue(any(m['statut'] == 'en_cours' for m in missions))

    def test_etapes_recentes_et_auteur(self):
        models.generate_demo_data()
        missions = self._demo_missions()
        db = models.get_db()
        try:
            for m in missions:
                steps = db.execute(
                    'SELECT texte, created_at, auteur_nom, auteur_id FROM mission_steps '
                    'WHERE mission_id = ? ORDER BY datetime(created_at) DESC',
                    (m['id'],),
                ).fetchall()
                self.assertTrue(steps, m['titre'])
                derniere = steps[0]
                cree = datetime.strptime(derniere['created_at'], '%Y-%m-%d %H:%M:%S')
                self.assertLess(abs((datetime.now() - cree).days), 9,
                                f"étape trop ancienne pour {m['titre']}")
                self.assertEqual(derniere['auteur_nom'], 'Démonstration')
                self.assertIsNone(derniere['auteur_id'])
        finally:
            db.close()

    def test_second_clic_actualise_sans_dupliquer_et_nettoie_legacy(self):
        db = models.get_db()
        try:
            # Ancienne mission de démo figée en mars 2026 (sans jeton).
            db.execute(
                "INSERT INTO missions (titre, description, statut, priorite, ordre, "
                "date_echeance) VALUES (?,?,?,?,?,?)",
                ('Réparer imprimante Ender 3',
                 "Problème d'extrusion, vérifier le hotend et nettoyer la buse.",
                 'a_faire', 2, 100, '2026-03-15'),
            )
            # Une mission utilisateur au même titre mais autre description reste.
            db.execute(
                "INSERT INTO missions (titre, description, statut, priorite, ordre, "
                "date_echeance) VALUES (?,?,?,?,?,?)",
                ('Réparer imprimante Ender 3', 'ma vraie mission', 'a_faire', 2, 100,
                 '2026-03-15'),
            )
            db.commit()
        finally:
            db.close()

        models.generate_demo_data()
        missions = self._demo_missions()
        self.assertEqual(len(missions), 10)
        # La ligne legacy sans jeton a été retirée au passage.
        db = models.get_db()
        try:
            restantes = db.execute(
                "SELECT COUNT(*) FROM missions WHERE titre = ? AND request_token IS NULL",
                ('Réparer imprimante Ender 3',),
            ).fetchone()[0]
            self.assertEqual(restantes, 1, 'seule la mission utilisateur reste')
            # On vieillit aussi une étape de démo : elle doit être réactualisée.
            db.execute(
                "UPDATE mission_steps SET created_at = '2020-01-01 00:00:00' "
                "WHERE texte = ?", ('Pièce commandée, remplacement prévu',),
            )
            # On vieillit une mission de démo puis on régénère : elle est réactualisée.
            db.execute(
                "UPDATE missions SET date_echeance = '2020-01-01' WHERE request_token = ?",
                ('demo:réparer-imprimante-ender-3',),
            )
            db.commit()
        finally:
            db.close()

        models.generate_demo_data()
        missions = self._demo_missions()
        self.assertEqual(len(missions), 10)
        reparer = next(m for m in missions if m['titre'] == 'Réparer imprimante Ender 3')
        self.assertNotEqual(reparer['date_echeance'], '2020-01-01')
        self.assertNotEqual(reparer['date_echeance'], '2026-03-15')
        attendu = (date.today() - timedelta(days=3)).isoformat()
        self.assertEqual(reparer['date_echeance'], attendu)
        db = models.get_db()
        try:
            step = db.execute(
                "SELECT created_at FROM mission_steps WHERE mission_id = ? AND texte = ?",
                (reparer['id'], 'Pièce commandée, remplacement prévu'),
            ).fetchone()
        finally:
            db.close()
        self.assertEqual(step['created_at'][:10],
                         (date.today() - timedelta(days=2)).isoformat())


if __name__ == '__main__':
    unittest.main()
