"""Tests de la routine d'entretien : analyse, menage, garde-fous.

Le test central est `test_snapshot_valide_jamais_supprime` : un snapshot valide
reste en place meme tres vieux, meme si l'age de purge vaut zero, et meme si le
dossier contient des millions d'octets. Le mode analyse, lui, ne supprime rien
du tout.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))

import suite_entretien as entretien  # noqa: E402


def _poser_snapshot(base: Path, nom: str, valide: bool, age_jours: float) -> Path:
    dossier = base / nom
    dossier.mkdir(parents=True)
    (dossier / "manifest.json").write_text("{}", encoding="utf-8")
    (dossier / "Fabtrack-data.tgz").write_bytes(b"x" * 2048)
    if valide:
        (dossier / "snapshot.ok").write_text("sha256=abc", encoding="utf-8")
    date = time.time() - age_jours * 86400
    for element in dossier.iterdir():
        os.utime(element, (date, date))
    os.utime(dossier, (date, date))
    return dossier


class InventaireTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.instant = time.time()

    def tearDown(self):
        self.tmp.cleanup()

    def test_marqueur_seul_decide_de_la_validite(self):
        _poser_snapshot(self.base, "suite-2026-12-12-035855", True, 2)
        _poser_snapshot(self.base, "suite-2026-12-06-035844", False, 8)
        (self.base / "autre-dossier").mkdir()
        entrees = entretien.inventaire_snapshots(self.base, self.instant)
        self.assertEqual(len(entrees), 2)
        valides = [e["nom"] for e in entrees if e["valide"]]
        self.assertEqual(valides, ["suite-2026-12-12-035855"])

    def test_invalide_recent_garde_et_invalide_vieux_choisi(self):
        _poser_snapshot(self.base, "suite-2026-12-06-035844", False, 30)
        _poser_snapshot(self.base, "suite-2026-12-14-034755", False, 1)
        entrees = entretien.inventaire_snapshots(self.base, self.instant)
        choisis = entretien.snapshots_a_purger(entrees, 14)
        self.assertEqual([e["nom"] for e in choisis], ["suite-2026-12-06-035844"])

    def test_snapshot_valide_jamais_supprime(self):
        # Trois ans d'age, age de purge a zero : il reste.
        valide = _poser_snapshot(self.base, "suite-2020-01-01-030000", True, 1100)
        entrees = entretien.inventaire_snapshots(self.base, self.instant)
        self.assertEqual(entretien.snapshots_a_purger(entrees, 0), [])
        rapport = entretien.executer(
            "appliquer",
            backup_dir=self.base,
            invalid_age_days=0,
            docker=lambda *a, **k: (127, "docker absent"),
            runner=lambda *a, **k: (127, "systemctl absent"),
            racine=False,
            maintenant=self.instant,
        )
        self.assertTrue(valide.is_dir())
        self.assertTrue((valide / "snapshot.ok").is_file())
        self.assertEqual(rapport["snapshots"]["purgers"], [])
        self.assertEqual(rapport["snapshots"]["valides"], 1)

    def test_suppression_directe_d_un_valide_refusee(self):
        valide = _poser_snapshot(self.base, "suite-2026-12-12-035855", True, 200)
        with self.assertRaises(RuntimeError):
            entretien.supprimer_dossier(valide, self.base)
        self.assertTrue(valide.is_dir())

    def test_suppression_hors_dossier_refusee(self):
        with tempfile.TemporaryDirectory() as dehors:
            autre = Path(dehors) / "ailleurs"
            autre.mkdir()
            with self.assertRaises(RuntimeError):
                entretien.supprimer_dossier(autre, self.base)
            self.assertTrue(autre.is_dir())


class ModeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.vieux = _poser_snapshot(self.base, "suite-2026-12-06-035844", False, 40)
        self.jeune = _poser_snapshot(self.base, "suite-2026-12-14-034755", False, 1)
        self.valide = _poser_snapshot(self.base, "suite-2026-12-13-034845", True, 40)

    def tearDown(self):
        self.tmp.cleanup()

    def test_analyse_ne_supprime_rien_par_defaut(self):
        rapport = entretien.executer(
            "analyse",
            backup_dir=self.base,
            docker=lambda *a, **k: (127, "absent"),
            runner=lambda *a, **k: (127, "absent"),
            racine=False,
        )
        self.assertEqual(rapport["mode"], "analyse")
        self.assertEqual(rapport["snapshots"]["purgers"], [])
        self.assertEqual(rapport["snapshots"]["a_purger"], ["suite-2026-12-06-035844"])
        self.assertTrue(self.vieux.is_dir())
        self.assertTrue(self.jeune.is_dir())
        self.assertTrue(self.valide.is_dir())

    def test_appliquer_supprime_le_vieux_invalide_seulement(self):
        rapport = entretien.executer(
            "appliquer",
            backup_dir=self.base,
            docker=lambda *a, **k: (127, "absent"),
            runner=lambda *a, **k: (127, "absent"),
            racine=False,
        )
        self.assertEqual(rapport["snapshots"]["purgers"], ["suite-2026-12-06-035844"])
        self.assertFalse(self.vieux.exists())
        self.assertTrue(self.jeune.is_dir())
        self.assertTrue(self.valide.is_dir())
        self.assertGreater(rapport["espace_total"], 0)
        etat = json.loads((self.base / "entretien.state").read_text(encoding="utf-8"))
        self.assertEqual(etat["mode"], "appliquer")
        journal = (self.base / "entretien.log").read_text(encoding="utf-8")
        self.assertIn("snapshot supprime: suite-2026-12-06-035844", journal)

    def test_mode_inconnu_reste_une_analyse(self):
        rapport = entretien.executer(
            "autre",
            backup_dir=self.base,
            docker=lambda *a, **k: (127, "absent"),
            runner=lambda *a, **k: (127, "absent"),
            racine=False,
        )
        self.assertEqual(rapport["mode"], "analyse")
        self.assertTrue(self.vieux.is_dir())


class ImagesTest(unittest.TestCase):
    def test_analyse_ne_lance_aucune_purge(self):
        appels = []

        def docker(commande):
            appels.append(commande)
            return 0, "abc123"

        etat = entretien.purger_images("168h", docker=docker, mode="analyse")
        self.assertFalse(etat["fait"])
        self.assertFalse(any("prune" in " ".join(a) for a in appels))

    def test_purge_avec_filtre_de_date_jamais_tout(self):
        appels = []

        def docker(commande):
            appels.append(commande)
            if "prune" in commande:
                return 0, "Deleted Images:\nTotal reclaimed space: 1.25GB"
            return 0, "sha256:abc"

        etat = entretien.purger_images("168h", docker=docker, mode="appliquer")
        purge = [a for a in appels if "prune" in a][0]
        self.assertIn("--filter", purge)
        self.assertIn("until=168h", purge)
        self.assertNotIn("-a", purge)
        self.assertNotIn("--all", purge)
        self.assertTrue(etat["fait"])
        self.assertEqual(etat["espace"], int(1.25 * 1024**3))


class PrivilegesTest(unittest.TestCase):
    def test_journaux_sans_root_refuses_sans_contournement(self):
        appels = []
        etat = entretien.purger_journaux(
            "300M", runner=lambda c: appels.append(c) or (0, ""), mode="appliquer",
            racine=False,
        )
        self.assertFalse(etat["fait"])
        self.assertEqual(etat["raison"], entretien.PRIVILEGES_REQUIS)
        self.assertEqual(appels, [])

    def test_journaux_avec_root_utilisent_vacuum_size(self):
        appels = []

        def runner(commande):
            appels.append(commande)
            return 0, "Vacuuming done, freed 800M of archived journals"

        etat = entretien.purger_journaux(
            "300M", runner=runner, mode="appliquer", racine=True
        )
        self.assertTrue(etat["fait"])
        self.assertEqual(appels, [["journalctl", "--vacuum-size=300M"]])
        self.assertEqual(etat["espace"], 800 * 1024**2)

    def test_service_en_echec_signale_puis_remis_avec_root(self):
        appels = []

        def runner(commande):
            appels.append(commande)
            if commande[:2] == ["systemctl", "is-failed"]:
                return (0, "failed") if commande[-1] == "fabsuite-backup" else (1, "active")
            return 0, ""

        refuse = entretien.reparer_services(runner=runner, mode="appliquer", racine=False)
        self.assertEqual(refuse["en_echec"], ["fabsuite-backup.service"])
        self.assertEqual(refuse["remis"], [])
        self.assertEqual(refuse["raison"], entretien.PRIVILEGES_REQUIS)
        self.assertFalse(any("reset-failed" in " ".join(a) for a in appels))

        appels.clear()
        fait = entretien.reparer_services(runner=runner, mode="appliquer", racine=True)
        self.assertEqual(fait["remis"], ["fabsuite-backup.service"])
        self.assertIn(
            ["systemctl", "reset-failed", "fabsuite-backup.service"], appels
        )


class RapportTest(unittest.TestCase):
    def test_texte_chiffre_et_sans_jargon(self):
        rapport = {
            "mode": "analyse",
            "date": "2026-12-15T00:10:00+01:00",
            "snapshots": {
                "total": 6,
                "valides": 6,
                "invalides": 0,
                "age_min_jours": 14,
                "a_purger": [],
            },
            "images": {"filtre": "168h", "images_protegees": 12, "espace": 0, "fait": False},
            "journaux": {
                "taille_max": "300M",
                "espace": 0,
                "fait": False,
                "raison": entretien.PRIVILEGES_REQUIS,
            },
            "services": {"en_echec": [], "remis": [], "raison": ""},
            "refusees": [],
            "espace_total": 0,
        }
        texte = "\n".join(entretien.rapport_texte(rapport))
        self.assertIn("6 valide(s)", texte)
        self.assertIn("mot de passe requis", texte)
        self.assertIn("Espace libere", texte)

    def test_journal_sans_dossier_leve_une_erreur_claire(self):
        with self.assertRaises(FileNotFoundError):
            entretien.executer("analyse", backup_dir=Path(tempfile.gettempdir()) / "absent-xyz")


if __name__ == "__main__":
    unittest.main()
