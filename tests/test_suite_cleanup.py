"""Tests de l'inventaire et des refus du nettoyage FabLab Suite (P38)."""

import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import suite_cleanup


def _remote(**overrides):
    base = {
        "home": "/home/steven",
        "install_dir": "/home/steven/fablab-suite",
        "script_dir": "/home/steven/fabsuite-installer",
        "backup_dir": "/home/steven/backup-fabsuite",
        "dirs": {
            "/home/steven/fabsuite": {"exists": True, "size_bytes": 4096, "mtime": "1700000000"},
            "/home/steven/fablab-suite": {"exists": True, "size_bytes": 9000, "mtime": "1700000100"},
            "/home/steven/fabsuite-installer": {"exists": True, "size_bytes": 1000, "mtime": "1700000200"},
            "/home/steven/backup-fabsuite": {"exists": True, "size_bytes": 500000, "mtime": "1700000300"},
        },
        "files": {
            "/home/steven/fablab-suite/fabsuite-ubuntu.sh": {
                "exists": True,
                "size_bytes": 100,
                "mtime": "1700000100",
                "sha256": "aaa",
            },
            "/home/steven/fabsuite-installer/fabsuite-ubuntu.sh": {
                "exists": True,
                "size_bytes": 100,
                "mtime": "1700000200",
                "sha256": "aaa",
            },
            "/home/steven/fablab-suite/suite_backup.py": {
                "exists": True,
                "size_bytes": 200,
                "mtime": "1700000100",
                "sha256": "bbb",
            },
            "/home/steven/fabsuite-installer/suite_backup.py": {
                "exists": True,
                "size_bytes": 200,
                "mtime": "1700000200",
                "sha256": "bbb",
            },
        },
        "container": {
            "id": "a" * 64,
            "name": "fabstock",
            "project": "fabsuite",
            "working_dir": "/home/steven/fabsuite",
            "status": "exited",
            "exit_code": "128",
            "finished_at": "2026-12-01T10:00:00Z",
            "volumes": ["fabsuite_fabstock_data"],
        },
        "volumes": [
            {
                "name": "fabsuite_fabstock_data",
                "size_bytes": 123456,
                "mtime": "1700000400",
                "mountpoint": "/var/lib/docker/volumes/fabsuite_fabstock_data/_data",
                "in_use": True,
            }
        ],
        "units": [
            {
                "path": "/etc/systemd/system/fabsuite-backup.service",
                "lines": ["WorkingDirectory=/home/steven/fablab-suite"],
            }
        ],
        "errors": [],
        "docker_error": "",
    }
    base.update(overrides)
    return base


def _local(tmp: Path, now: datetime):
    app_root = tmp / "FabSuite"
    active = app_root / "ssh-gui"
    old = app_root / "ssh-gui-v1"
    downloads = tmp / "Downloads"
    active.mkdir(parents=True)
    old.mkdir(parents=True)
    downloads.mkdir()
    (active / "fabsuite_ssh_gui.py").write_text("actif", encoding="utf-8")
    (old / "fabsuite_ssh_gui.py").write_text("vieux", encoding="utf-8")
    vieille = downloads / "fablab-suite-main.zip"
    vieille.write_bytes(b"x" * 20)
    recente = downloads / "fabsuite-1.28.0.zip"
    recente.write_bytes(b"y" * 10)
    age = now.timestamp() - 40 * 86400
    os.utime(old, (age, age))
    os.utime(vieille, (age, age))
    return suite_cleanup.collect_local_facts(local_appdata=str(tmp), home=str(tmp), now=now)


class InventaireTest(unittest.TestCase):
    def test_inventaire_classe_legacy_sain_et_protege(self):
        inventaire = suite_cleanup.build_inventory(_remote(), {})
        par_id = {item["id"]: item for item in inventaire["items"]}

        conteneur = par_id["container:fabstock"]
        self.assertTrue(conteneur["deletable"])
        self.assertEqual(conteneur["state"], "legacy")
        self.assertEqual(conteneur["last_used_at"], "2026-12-01T10:00:00Z")

        volume = par_id["volume:fabsuite_fabstock_data"]
        self.assertFalse(volume["deletable"])
        self.assertEqual(volume["state"], "a_conserver")

        legacy = par_id["dir:/home/steven/fabsuite"]
        self.assertFalse(legacy["deletable"])
        self.assertEqual(legacy["state"], "a_verifier")
        self.assertEqual(legacy["size_bytes"], 4096)

        actuel = par_id["dir:/home/steven/fablab-suite"]
        self.assertEqual(actuel["state"], "sain")
        self.assertEqual(inventaire["source_of_truth"]["install_dir"], "/home/steven/fablab-suite")

    def test_les_deux_copies_utilisees_ne_sont_jamais_proposees(self):
        inventaire = suite_cleanup.build_inventory(_remote(), {})
        copies = [item for item in inventaire["items"] if item["type"] in ("Copie utilisée", "Copie de secours")]
        self.assertEqual(len(copies), 4)
        self.assertTrue(all(not item["deletable"] for item in copies))
        self.assertTrue(any("timers" in item["reason"] for item in copies))

    def test_un_ancien_chemin_systemd_est_signale_sans_suppression(self):
        remote = _remote()
        remote["units"] = [
            {
                "path": "/etc/systemd/system/fabsuite-verify.service",
                "lines": ["ExecStart=/bin/bash -c 'cd /home/steven/fabsuite && ./fabsuite-ubuntu.sh verify'"],
            }
        ]
        inventaire = suite_cleanup.build_inventory(remote, {})
        ligne = next(item for item in inventaire["items"] if item["id"].startswith("systemd:"))
        self.assertEqual(ligne["state"], "a_verifier")
        self.assertFalse(ligne["deletable"])
        self.assertIn("Réinstalle les timers", ligne["recommendation"])

    def test_elements_absents_ne_sont_pas_des_erreurs(self):
        remote = _remote(
            container=None,
            volumes=[],
            units=[],
            dirs={
                "/home/steven/fabsuite": {"exists": False},
                "/home/steven/fablab-suite": {"exists": True, "size_bytes": 1, "mtime": "1700000000"},
            },
            files={},
        )
        inventaire = suite_cleanup.build_inventory(remote, {})
        par_id = {item["id"]: item for item in inventaire["items"]}
        self.assertEqual(par_id["container:absent"]["state"], "sain")
        self.assertEqual(par_id["dir:/home/steven/fabsuite"]["state"], "sain")
        self.assertFalse(par_id["container:absent"]["deletable"])
        self.assertEqual(inventaire["errors"], [])

    def test_conteneur_en_cours_ou_autre_projet_refuse(self):
        for modification in (
            {"status": "running"},
            {"project": "autre"},
            {"name": "fabstock-old"},
            {"working_dir": "/home/steven/fablab-suite"},
            {"working_dir": ""},
            {"id": "pas-un-identifiant"},
        ):
            remote = _remote()
            remote["container"] = {**remote["container"], **modification}
            inventaire = suite_cleanup.build_inventory(remote, {})
            conteneur = next(item for item in inventaire["items"] if item["id"].startswith("container:"))
            self.assertFalse(conteneur["deletable"])
            self.assertEqual(conteneur["state"], "a_verifier")

    def test_parse_la_sortie_distante(self):
        sortie = "\n".join(
            [
                "BASE|/home/steven|/home/steven/fablab-suite|/home/steven/fabsuite-installer|/home/steven/backup-fabsuite",
                "DIR|/home/steven/fabsuite|4096|1700000000|0",
                "FILE|/home/steven/fablab-suite/suite_backup.py|200|1700000100|abc|0",
                "CONTAINER|id|/fabstock|exited|128|fabsuite|/home/steven/fabsuite|2026-01-01T00:00:00Z|2026-12-01T10:00:00Z",
                "VOLUME|fabsuite_fabstock_data|123456|1700000400|/var/lib/docker/volumes/x|1",
                "UNIT|/etc/systemd/system/fabsuite-backup.service|WorkingDirectory=/home/steven/fablab-suite",
                "DOCKER|absent",
            ]
        )
        faits = suite_cleanup.parse_remote_facts(sortie)
        self.assertEqual(faits["install_dir"], "/home/steven/fablab-suite")
        self.assertEqual(faits["container"]["name"], "fabstock")
        self.assertEqual(faits["container"]["working_dir"], "/home/steven/fabsuite")
        self.assertEqual(faits["container"]["volumes"], ["fabsuite_fabstock_data"])
        self.assertEqual(faits["volumes"][0]["size_bytes"], 123456)
        self.assertEqual(faits["files"]["/home/steven/fablab-suite/suite_backup.py"]["size_bytes"], 200)
        self.assertEqual(faits["docker_error"], "Docker n'est pas disponible sur le serveur.")


class LocalTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.now = datetime(2026, 12, 8, tzinfo=timezone.utc)

    def tearDown(self):
        self.tmp.cleanup()

    def test_vieux_cache_et_vieille_release_sont_proposables(self):
        local = _local(self.root, self.now)
        inventaire = suite_cleanup.build_inventory(_remote(), local)
        par_id = {item["id"]: item for item in inventaire["items"]}
        vieux_cache = par_id[f"local-cache:{self.root / 'FabSuite' / 'ssh-gui-v1'}"]
        vieille_release = par_id[
            f"release:{self.root / 'Downloads' / 'fablab-suite-main.zip'}"
        ]
        cache_actif = par_id[f"local-cache:{self.root / 'FabSuite' / 'ssh-gui'}"]
        release_recente = par_id[f"release:{self.root / 'Downloads' / 'fabsuite-1.28.0.zip'}"]

        self.assertTrue(vieux_cache["deletable"])
        self.assertEqual(vieux_cache["size_bytes"], 5)
        self.assertTrue(vieille_release["deletable"])
        self.assertFalse(cache_actif["deletable"])
        self.assertFalse(release_recente["deletable"])

    def test_suppression_release_est_journalisee(self):
        local = _local(self.root, self.now)
        inventaire = suite_cleanup.build_inventory(_remote(), local)
        item = next(
            element
            for element in inventaire["items"]
            if element["id"] == f"release:{self.root / 'Downloads' / 'fablab-suite-main.zip'}"
        )
        journal = self.root / "journal" / "nettoyage.log"
        resultat = suite_cleanup.remove_local_item(item, log_path=journal)
        self.assertEqual(resultat["resultat"], "supprime")
        self.assertFalse((self.root / "Downloads" / "fablab-suite-main.zip").exists())
        texte = journal.read_text(encoding="utf-8")
        self.assertIn("debut-suppression", texte)
        self.assertIn("supprime", texte)
        self.assertIn("fablab-suite-main.zip", texte)

    def test_element_deja_absent_est_un_succes(self):
        local = _local(self.root, self.now)
        inventaire = suite_cleanup.build_inventory(_remote(), local)
        item = next(
            element
            for element in inventaire["items"]
            if element["id"] == f"release:{self.root / 'Downloads' / 'fablab-suite-main.zip'}"
        )
        (self.root / "Downloads" / "fablab-suite-main.zip").unlink()
        journal = self.root / "nettoyage.log"
        resultat = suite_cleanup.remove_local_item(item, log_path=journal)
        self.assertEqual(resultat["resultat"], "deja_absent")
        self.assertIn("deja-absent", journal.read_text(encoding="utf-8"))

    def test_volume_et_dossier_de_donnees_sont_refuses(self):
        item = {
            "id": "volume:x",
            "path": str(self.root / "data"),
            "delete": {"kind": "docker_volume", "path": str(self.root / "data"), "root": str(self.root)},
        }
        with self.assertRaises(suite_cleanup.CleanupRefused):
            suite_cleanup.remove_local_item(item, log_path=self.root / "log.txt")

    def test_chemin_hors_racine_est_refuse(self):
        dehors = self.root.parent / "hors-racine.zip"
        dehors.write_text("x", encoding="utf-8")
        item = {
            "id": "release:hors",
            "path": str(dehors),
            "delete": {
                "kind": "local_release",
                "path": str(dehors),
                "root": str(self.root / "Downloads"),
            },
        }
        with self.assertRaises(suite_cleanup.CleanupRefused):
            suite_cleanup.remove_local_item(item, log_path=self.root / "log.txt")
        self.assertTrue(dehors.exists())

    def test_lien_symbolique_dans_un_cache_est_refuse_sans_suppression(self):
        cache = self.root / "FabSuite" / "ssh-gui-v1"
        cache.mkdir(parents=True)
        dehors = self.root / "secret.txt"
        dehors.write_text("secret", encoding="utf-8")
        (cache / "lien").symlink_to(dehors)
        age = self.now.timestamp() - 40 * 86400
        os.utime(cache, (age, age))
        item = {
            "id": f"local-cache:{cache}",
            "path": str(cache),
            "delete": {
                "kind": "local_cache",
                "path": str(cache),
                "root": str(self.root / "FabSuite"),
            },
        }
        with self.assertRaises(suite_cleanup.CleanupRefused):
            suite_cleanup.remove_local_item(item, log_path=self.root / "log.txt")
        self.assertTrue(cache.exists())
        self.assertTrue(dehors.exists())

    def test_release_modifiee_depuis_l_analyse_est_refusee(self):
        downloads = self.root / "Downloads"
        downloads.mkdir(parents=True)
        archive = downloads / "fablab-suite-main.zip"
        archive.write_bytes(b"nouvelle")
        item = {
            "id": f"release:{archive}",
            "path": str(archive),
            "delete": {
                "kind": "local_release",
                "path": str(archive),
                "root": str(downloads),
            },
        }
        with self.assertRaises(suite_cleanup.CleanupRefused) as refus:
            suite_cleanup.remove_local_item(item, log_path=self.root / "log.txt")
        self.assertIn("modifiée depuis l'analyse", str(refus.exception))
        self.assertTrue(archive.exists())

    def test_selection_refuse_un_element_protege(self):
        inventaire = suite_cleanup.build_inventory(_remote(), {})
        with self.assertRaises(suite_cleanup.CleanupRefused):
            suite_cleanup.selection(inventaire, ["volume:fabsuite_fabstock_data"])

    def test_selection_refuse_un_identifiant_inconnu(self):
        inventaire = suite_cleanup.build_inventory(_remote(), {})
        with self.assertRaises(suite_cleanup.CleanupRefused) as refus:
            suite_cleanup.selection(inventaire, ["release:/deja/parti.zip"])
        self.assertIn("inconnu", str(refus.exception))

    def test_motifs_locaux_stricts(self):
        downloads = self.root / "Downloads"
        downloads.mkdir(parents=True)
        notes = downloads / "fabsuite-notes.zip"
        notes.write_bytes(b"notes")
        cache_notes = self.root / "FabSuite" / "ssh-gui-important"
        cache_notes.mkdir(parents=True)
        age = self.now.timestamp() - 60 * 86400
        os.utime(notes, (age, age))
        os.utime(cache_notes, (age, age))
        faits = suite_cleanup.collect_local_facts(local_appdata=str(self.root), home=str(self.root), now=self.now)
        ids = {item["id"] for item in suite_cleanup.build_inventory(_remote(), faits)["items"]}
        self.assertFalse(any("fabsuite-notes.zip" in identifiant for identifiant in ids))
        self.assertFalse(any("ssh-gui-important" in identifiant for identifiant in ids))

    def test_selection_accepte_un_conteneur_legacy_valide(self):
        inventaire = suite_cleanup.build_inventory(_remote(), {})
        elements, absents = suite_cleanup.selection(inventaire, ["container:fabstock"])
        self.assertEqual(absents, [])
        self.assertEqual(len(elements), 1)
        self.assertTrue(suite_cleanup.container_delete_allowed(elements[0]))


if __name__ == "__main__":
    unittest.main()
