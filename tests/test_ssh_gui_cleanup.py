"""Tests du câblage de l'onglet Nettoyage du GUI SSH."""

import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

if "eel" not in sys.modules:
    eel_stub = types.ModuleType("eel")
    eel_stub.expose = lambda fonction: fonction
    sys.modules["eel"] = eel_stub
if "paramiko" not in sys.modules:
    sys.modules["paramiko"] = types.ModuleType("paramiko")

import fabsuite_ssh_gui
import suite_cleanup


def _remote():
    return {
        "home": "/home/steven",
        "install_dir": "/home/steven/fablab-suite",
        "script_dir": "/home/steven/fabsuite-installer",
        "backup_dir": "/home/steven/backup-fabsuite",
        "dirs": {
            "/home/steven/fablab-suite": {"exists": True, "size_bytes": 10, "mtime": "1700000000"},
        },
        "files": {},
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
                "size_bytes": 1000,
                "mtime": "1700000000",
                "mountpoint": "/var/lib/docker/volumes/fabsuite_fabstock_data/_data",
                "in_use": True,
            }
        ],
        "units": [],
        "errors": [],
        "docker_error": "",
    }


class GuiNettoyageTest(unittest.TestCase):
    def setUp(self):
        self.backend = fabsuite_ssh_gui.FabSuiteBackend()
        self.backend.state["remote_dir"] = "/home/steven/fabsuite-installer"
        self.backend._show_alert = lambda titre, message: self.alertes.append((titre, message))
        self.backend._show_ssh_only_info = lambda action: self.alertes.append(("Mode local", action))
        self.backend._log = lambda message: None
        self.backend._require_connection = lambda: None
        self.backend._is_local_mode = lambda: False
        self.alertes = []

    def test_inventaire_refuse_en_mode_local(self):
        self.backend._is_local_mode = lambda: True
        resultat = self.backend.cleanup_inventory()
        self.assertIn("uniquement en mode Serveur SSH", resultat["error"])

    def test_inventaire_signale_une_connexion_absente(self):
        def absent():
            raise fabsuite_ssh_gui.NonConnecte("Non connecte : clique sur Connecter")

        self.backend._require_connection = absent
        resultat = self.backend.cleanup_inventory()
        self.assertIn("clique sur Connecter", resultat["error"])
        self.assertEqual(resultat["items"], [])

    def test_inventaire_echec_technique_reste_en_francais(self):
        def echoue():
            raise RuntimeError("ERROR: unknown argument '--inventory'")

        self.backend._cleanup_remote_facts = echoue

        resultat = self.backend.cleanup_inventory()

        message = resultat["error"]
        self.assertIn("↑ Upload fichiers", message)
        self.assertNotIn("ERROR:", message)
        self.assertNotIn("unknown argument", message)

    def test_inventaire_transmet_les_faits_et_le_journal(self):
        self.backend._cleanup_remote_facts = _remote

        ancien = fabsuite_ssh_gui.suite_cleanup

        class FauxLocal:
            collect_local_facts = staticmethod(
                lambda: {
                    "app_root": "/tmp/FabSuite",
                    "old_caches": [],
                    "releases": [],
                    "log_path": "/tmp/FabSuite/nettoyage.log",
                }
            )
            build_inventory = staticmethod(ancien.build_inventory)

        fabsuite_ssh_gui.suite_cleanup = FauxLocal
        try:
            resultat = self.backend.cleanup_inventory()
        finally:
            fabsuite_ssh_gui.suite_cleanup = ancien

        self.assertNotIn("error", resultat)
        self.assertIn("container:fabstock", {item["id"] for item in resultat["items"]})
        self.assertEqual(resultat["log_path"], "/tmp/FabSuite/nettoyage.log")

    def test_worker_supprime_le_conteneur_sans_toucher_aux_volumes(self):
        inventaire = suite_cleanup.build_inventory(_remote(), {})
        inventaire["log_path"] = str(Path(tempfile.mkdtemp()) / "nettoyage.log")
        self.backend.cleanup_inventory = lambda: inventaire
        self.backend._cleanup_remote_facts = _remote
        commandes = []
        self.backend._exec_remote_capture = lambda commande, timeout_sec=60: commandes.append(
            commande
        ) or (0, "fabstock\n")

        self.backend._cleanup_delete_worker(["container:fabstock"])

        self.assertEqual(len(commandes), 1)
        # Le GUI prefixe la commande du moteur qui sert la suite.
        self.assertIn("export DOCKER_HOST=", commandes[0])
        self.assertTrue(commandes[0].endswith("timeout 30 docker rm " + "a" * 64))
        self.assertNotIn("-v", commandes[0])
        self.assertEqual(self.alertes[-1][0], "Nettoyage terminé")
        self.assertIn("volumes conservés", self.alertes[-1][1])
        journal = Path(inventaire["log_path"]).read_text(encoding="utf-8")
        self.assertIn("docker rm sans -v", journal)
        self.assertIn("supprime", journal)

    def test_worker_refuse_un_volume_avant_toute_suppression(self):
        inventaire = suite_cleanup.build_inventory(_remote(), {})
        inventaire["log_path"] = str(Path(tempfile.mkdtemp()) / "nettoyage.log")
        self.backend.cleanup_inventory = lambda: inventaire
        appels = []
        self.backend._exec_remote_capture = lambda *args, **kwargs: appels.append(args) or (0, "")

        with self.assertRaises(RuntimeError):
            self.backend._cleanup_delete_worker(["volume:fabsuite_fabstock_data"])

        self.assertEqual(appels, [])
        self.assertEqual(self.alertes[-1][0], "Suppression refusée")
        self.assertIn("Jamais supprimé", self.alertes[-1][1])

    def test_worker_ignore_un_element_deja_absent(self):
        local = {
            "app_root": "/tmp/FabSuite",
            "downloads_dir": "/deja",
            "releases": [
                {
                    "path": "/deja/parti.zip",
                    "size_bytes": 10,
                    "mtime": 1700000000,
                    "age_days": 40,
                    "is_symlink": False,
                }
            ],
        }
        inventaire = suite_cleanup.build_inventory(_remote(), local)
        inventaire["log_path"] = str(Path(tempfile.mkdtemp()) / "nettoyage.log")
        self.backend._cleanup_last_inventory = inventaire
        self.backend.cleanup_inventory = lambda: inventaire
        self.backend._exec_remote_capture = lambda *args, **kwargs: (0, "")

        self.backend._cleanup_delete_worker(["release:/deja/parti.zip"])

        self.assertEqual(self.alertes[-1][0], "Nettoyage terminé")
        self.assertIn("Déjà absent", self.alertes[-1][1])
        self.assertIn("deja-absent", Path(inventaire["log_path"]).read_text(encoding="utf-8"))

    def test_worker_refuse_un_identifiant_jamais_inventorie(self):
        inventaire = suite_cleanup.build_inventory(_remote(), {})
        inventaire["log_path"] = str(Path(tempfile.mkdtemp()) / "nettoyage.log")
        self.backend.cleanup_inventory = lambda: inventaire
        self.backend._exec_remote_capture = lambda *args, **kwargs: (0, "")

        with self.assertRaises(RuntimeError):
            self.backend._cleanup_delete_worker(["release:/deja/parti.zip"])

        self.assertEqual(self.alertes[-1][0], "Suppression refusée")
        self.assertIn("inconnu", self.alertes[-1][1])

    def test_worker_refuse_un_conteneur_recree(self):
        inventaire = suite_cleanup.build_inventory(_remote(), {})
        inventaire["log_path"] = str(Path(tempfile.mkdtemp()) / "nettoyage.log")
        self.backend._cleanup_last_inventory = inventaire
        self.backend.cleanup_inventory = lambda: inventaire
        recree = _remote()
        recree["container"] = {**recree["container"], "id": "b" * 64}
        self.backend._cleanup_remote_facts = lambda: recree
        commandes = []
        self.backend._exec_remote_capture = lambda commande, timeout_sec=60: commandes.append(
            commande
        ) or (0, "")

        with self.assertRaises(RuntimeError):
            self.backend._cleanup_delete_worker(["container:fabstock"])

        self.assertEqual(commandes, [])
        self.assertIn("recréé", self.alertes[-1][1])

    def test_worker_refuse_si_le_conteneur_redevient_actif(self):
        inventaire = suite_cleanup.build_inventory(_remote(), {})
        inventaire["log_path"] = str(Path(tempfile.mkdtemp()) / "nettoyage.log")
        self.backend.cleanup_inventory = lambda: inventaire
        actif = _remote()
        actif["container"] = {**actif["container"], "status": "running"}
        self.backend._cleanup_remote_facts = lambda: actif
        self.backend._exec_remote_capture = lambda *args, **kwargs: (0, "")

        with self.assertRaises(RuntimeError):
            self.backend._cleanup_delete_worker(["container:fabstock"])

        self.assertIn("tourne encore", self.alertes[-1][1])

    def test_la_lecture_distante_ne_contient_aucune_suppression(self):
        commande = fabsuite_ssh_gui.FabSuiteBackend._cleanup_remote_command("/home/steven/fabsuite-installer")
        self.assertNotIn("docker rm", commande)
        self.assertNotIn("rm -rf", commande)
        self.assertNotIn("docker volume rm", commande)
        self.assertNotIn("docker system prune", commande)
        self.assertIn("'$HOME/'", commande)
        self.assertIn("working_dir", commande)


if __name__ == "__main__":
    unittest.main()
