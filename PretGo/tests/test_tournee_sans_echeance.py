"""Tests : la tournée ne marque jamais « En retard » un prêt sans échéance.

La tournée reste une liste de retards : un prêt sans échéance (type « aucune »
ou longue durée) ne crée pas de ligne. Si l'élève est déjà retenu pour un vrai
retard, son matériel sans échéance s'ajoute à sa ligne, sans `retard_heures`.
"""
import datetime as dt
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

from tournee_lib import (  # noqa: E402
    RouteEntry,
    aggregate_loans,
    entries_to_dict,
    read_pretgo_loans,
)

SCHEMA = """
CREATE TABLE personnes (
    id INTEGER PRIMARY KEY, nom TEXT, prenom TEXT, classe TEXT
);
CREATE TABLE prets (
    id INTEGER PRIMARY KEY, personne_id INTEGER,
    descriptif_objets TEXT, date_emprunt TEXT,
    duree_pret_jours REAL, duree_pret_heures REAL,
    date_retour_prevue TEXT, {type_colonne}
    classe_snapshot TEXT, retour_confirme INTEGER DEFAULT 0
);
CREATE TABLE pret_materiels (
    id INTEGER PRIMARY KEY, pret_id INTEGER,
    description TEXT, retour_confirme INTEGER DEFAULT 0
);
CREATE TABLE parametres (cle TEXT PRIMARY KEY, valeur TEXT);
"""


def _il_y_a(now, **delta):
    return (now - dt.timedelta(**delta)).strftime('%Y-%m-%d %H:%M:%S')


def _creer_base(path, *, avec_type=True):
    conn = sqlite3.connect(path)
    try:
        conn.executescript(
            SCHEMA.format(type_colonne="type_duree TEXT," if avec_type else "")
        )
        for pid, nom, prenom in (
            (1, 'Desvalois', 'Edwina'),
            (2, 'Martin', 'Lucas'),
            (3, 'Bernard', 'Chloe'),
            (4, 'Petit', 'Nathan'),
            (5, 'Robert', 'Ines'),
        ):
            conn.execute(
                "INSERT INTO personnes VALUES (?, ?, ?, '5B')", (pid, nom, prenom)
            )
        now = dt.datetime(2026, 12, 7, 10, 30)
        jeux = (
            (1, 'RetardSixHeures', _il_y_a(now, hours=10), 4, None, 'heures'),
            (2, 'SansEcheanceSeul', _il_y_a(now, days=40), None, None, 'aucune'),
            (3, 'LongueDureeSeule', _il_y_a(now, days=40), None,
             '2999-12-31', 'longue_duree'),
            (4, 'PasEncoreDu', _il_y_a(now, hours=10), 24, None, 'heures'),
            (5, 'RetardEtSansEcheance', _il_y_a(now, hours=10), 4, None,
             'heures'),
            (5, 'SansEcheanceAvecRetard', _il_y_a(now, days=40), None, None,
             'aucune'),
        )
        for pid, nom, emprunt, heures, prevue, type_duree in jeux:
            if avec_type:
                conn.execute(
                    "INSERT INTO prets (personne_id, descriptif_objets, "
                    "date_emprunt, duree_pret_heures, date_retour_prevue, "
                    "type_duree, classe_snapshot, retour_confirme) "
                    "VALUES (?, ?, ?, ?, ?, ?, '5B', 0)",
                    (pid, nom, emprunt, heures, prevue, type_duree),
                )
            else:
                conn.execute(
                    "INSERT INTO prets (personne_id, descriptif_objets, "
                    "date_emprunt, duree_pret_heures, date_retour_prevue, "
                    "classe_snapshot, retour_confirme) "
                    "VALUES (?, ?, ?, ?, ?, '5B', 0)",
                    (pid, nom, emprunt, heures, prevue),
                )
        conn.commit()
    finally:
        conn.close()


class TourneeSansEcheanceTests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.mkdtemp(prefix='pretgo-tournee-sans-')
        self.addCleanup(shutil.rmtree, self._tmpdir, True)
        self.db_path = Path(self._tmpdir) / 'gestion_prets.db'
        _creer_base(self.db_path)
        self.now = dt.datetime(2026, 12, 7, 10, 30)

    def _loans(self):
        return read_pretgo_loans(self.db_path, self.now)

    def test_sans_echeance_seul_ne_cree_pas_de_retard(self):
        noms = [loan.materiel[0] for loan in self._loans()]
        self.assertIn('RetardSixHeures', noms)
        self.assertNotIn('SansEcheanceSeul', noms)
        self.assertNotIn('LongueDureeSeule', noms)
        self.assertNotIn('PasEncoreDu', noms)

    def test_materiel_sans_echeance_visible_sur_un_eleve_en_retard(self):
        loans = {
            (loan.materiel[0], loan.overdue_hours)
            for loan in self._loans()
            if loan.person_key == 'pretgo:5'
        }
        self.assertIn(('RetardEtSansEcheance', 6.0), loans)
        self.assertIn(('SansEcheanceAvecRetard', None), loans)

    def test_agregation_ne_transmet_pas_de_retard_au_pret_sans_echeance(self):
        student = next(
            item for item in aggregate_loans(self._loans())
            if item.key == 'pretgo:5'
        )
        # L'élève est en retard pour son autre prêt, pas pour celui-ci.
        self.assertEqual(student.overdue_hours, 6.0)
        self.assertIn('SansEcheanceAvecRetard', student.materiel)
        self.assertIn('RetardEtSansEcheance', student.materiel)

    def test_donnees_fabboard_sans_retard_pour_un_sans_echeance_seul(self):
        students = {
            student.key: student for student in aggregate_loans(self._loans())
        }
        self.assertNotIn('pretgo:2', students)
        self.assertNotIn('pretgo:3', students)
        entry = RouteEntry(student=students['pretgo:1'], status='retard')
        self.assertIn('retard_heures', entries_to_dict([entry])[0])

    def test_base_ancienne_sans_colonne_type_duree(self):
        ancienne = Path(self._tmpdir) / 'ancienne.db'
        _creer_base(ancienne, avec_type=False)
        noms = [loan.materiel[0] for loan in read_pretgo_loans(ancienne, self.now)]
        self.assertIn('RetardSixHeures', noms)


if __name__ == '__main__':
    unittest.main()
