"""Tests du mode chaos du chasseur : pannes reproductibles et réversibles.

Le mode chaos travaille sur une base temporaire. Ces tests ne lancent pas de
navigateur : ils vérifient la liste des pannes, la sauvegarde/restauration de
la base et le verdict « écran propre ».
"""

import random
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools" / "bug_hunter"))

import chaos  # noqa: E402


class FauxHunter:
    """Assez de Hunter pour les fonctions pures du chaos."""

    def __init__(self, dossier: Path, contenu: str = "Page normale",
                 texte: str = "Page normale"):
        self.app = "pretgo"
        self.graine = 20261213
        self.server = SimpleNamespace(data_dir=str(dossier))
        self.findings = []
        self.passage = SimpleNamespace(pannes=[])
        self.page = SimpleNamespace(
            content=lambda: contenu,
            inner_text=lambda _selecteur: texte,
            viewport_size={"width": 1366},
        )

    def add(self, gravite, titre, attendu, obtenu, **options):
        self.findings.append((gravite, titre, obtenu, options))

    def note_limite(self, texte):
        self.findings.append(("limite", texte, "", {}))


class ChaosTest(unittest.TestCase):
    def setUp(self):
        self.dossier = Path(tempfile.mkdtemp())
        self.db = self.dossier / "gestion_prets.db"
        conn = sqlite3.connect(self.db)
        conn.execute("CREATE TABLE prets (id INTEGER PRIMARY KEY, nom TEXT)")
        conn.execute("INSERT INTO prets (nom) VALUES ('Garder')")
        conn.commit()
        conn.close()

    def tearDown(self):
        for fichier in self.dossier.iterdir():
            try:
                fichier.chmod(0o644)
            except OSError:
                pass
            fichier.unlink()
        self.dossier.rmdir()

    def test_liste_des_pannes_stable(self):
        self.assertEqual(
            set(chaos.PANNES),
            {"base_injoignable", "disque_plein", "donnees_manquantes",
             "cookie_invalide", "reponse_lente", "json_corrompu"},
        )

    def test_sauvegarde_puis_restauration(self):
        h = FauxHunter(self.dossier)
        sauve = chaos._copie(h)
        conn = sqlite3.connect(self.db)
        conn.execute("DELETE FROM prets")
        conn.commit()
        conn.close()
        self.db.chmod(0o444)

        chaos._restaure(h, sauve)

        conn = sqlite3.connect(self.db)
        lignes = conn.execute("SELECT nom FROM prets").fetchall()
        conn.close()
        self.assertEqual(lignes, [("Garder",)])
        self.assertEqual(self.db.stat().st_mode & 0o777, 0o644)
        self.assertFalse(sauve.exists())

    def test_ecran_amical_ne_signale_rien(self):
        h = FauxHunter(
            self.dossier,
            contenu="<html><body><h1>Erreur interne</h1>"
                    "<p>Veuillez réessayer.</p></body></html>",
            texte="Erreur interne. Veuillez réessayer.",
        )
        panne = chaos.Panne("base_injoignable")
        chaos._verdict_ecran(h, panne, SimpleNamespace(status=500), "cmd")
        self.assertEqual(panne.verdict, "propre")
        self.assertEqual(h.findings, [])

    def test_trace_technique_est_signalee(self):
        h = FauxHunter(
            self.dossier,
            contenu="<pre>Traceback (most recent call last): ...</pre>",
            texte="Traceback (most recent call last): ...",
        )
        panne = chaos.Panne("base_injoignable")
        chaos._verdict_ecran(h, panne, SimpleNamespace(status=500), "cmd")
        self.assertEqual(panne.verdict, "échec")
        self.assertEqual(h.findings[0][0], "bloquant")

    def test_commande_rejouable(self):
        h = FauxHunter(self.dossier)
        commande = chaos._commande(h, "json_corrompu")
        self.assertIn("--apps pretgo", commande)
        self.assertIn("--modes chaos", commande)
        self.assertIn("--chaos json_corrompu", commande)
        self.assertIn("--graine 20261213", commande)
        self.assertIn("--largeurs 1366", commande)

    def test_ordre_reproductible_avec_la_meme_graine(self):
        ordres = []
        for _ in range(2):
            vus = []
            originaux = dict(chaos.FONCTIONS)
            chaos.FONCTIONS = {
                nom: (lambda h, rng, nom=nom: vus.append(nom)
                      or chaos.Panne(nom))
                for nom in originaux
            }
            try:
                h = FauxHunter(self.dossier)
                chaos.passage(h, random.Random(7), list(originaux))
            finally:
                chaos.FONCTIONS = originaux
            ordres.append(vus)
        self.assertEqual(ordres[0], ordres[1])

    def test_ordre_different_avec_une_autre_graine(self):
        ordres = []
        for graine in (7, 8):
            vus = []
            originaux = dict(chaos.FONCTIONS)
            chaos.FONCTIONS = {
                nom: (lambda h, rng, nom=nom: vus.append(nom)
                      or chaos.Panne(nom))
                for nom in originaux
            }
            try:
                h = FauxHunter(self.dossier)
                chaos.passage(h, random.Random(graine), list(originaux))
            finally:
                chaos.FONCTIONS = originaux
            ordres.append(vus)
        self.assertNotEqual(ordres[0], ordres[1])


if __name__ == "__main__":
    unittest.main()
