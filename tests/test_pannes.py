"""Pannes reelles ou simulees de l'installation et de la mise a jour.

Chaque test verifie deux choses : la suite parle en francais simple et propose
une action, et la panne ne detruit aucune donnee ni ne relance une reparation
en boucle. Les cas qui demandent un vrai serveur (coupure SSH, disque plein du
serveur, redemarrage brutal) sont simules au niveau du worker ; les commandes
de reproduction sont dans docs/pannes.md.
"""

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

if "eel" not in sys.modules:
    eel_stub = types.ModuleType("eel")
    eel_stub.expose = lambda fonction: fonction
    sys.modules["eel"] = eel_stub

import fabsuite_ssh_gui
import suite_backup
from fabsuite_repairs import build_repair_report

ROOT = Path(__file__).resolve().parent.parent


def _sortie_verrou_reelle():
    """Sortie réelle de acquire_operation_lock quand un autre le tient déjà."""
    source = (ROOT / "fabsuite-ubuntu.sh").read_text(encoding="utf-8")
    debut = source.index("operation_lock_file()")
    fin = source.index("run_install()")
    fonctions = source[debut:fin]
    with tempfile.TemporaryDirectory() as tmp:
        lock = Path(tmp) / "operation.lock"
        script = Path(tmp) / "lock.sh"
        script.write_text(
            "#!/usr/bin/env bash\n"
            + fonctions
            + "\nacquire_operation_lock || exit $?\n"
            + "echo LOCK_OK\nsleep 1\n",
            encoding="utf-8",
        )
        script.chmod(0o755)
        env = dict(os.environ, FABSUITE_OPERATION_LOCK_FILE=str(lock))
        premier = subprocess.Popen(
            ["bash", str(script)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=env,
        )
        try:
            trouve = False
            while True:
                ligne = premier.stdout.readline()
                if not ligne:
                    break
                if "LOCK_OK" in ligne:
                    trouve = True
                    break
            if not trouve:
                raise AssertionError("verrou non acquis")
            second = subprocess.run(
                ["bash", str(script)],
                capture_output=True,
                text=True,
                env=env,
                timeout=10,
            )
        finally:
            premier.terminate()
            premier.communicate(timeout=5)
    return second.returncode, second.stdout


def _conteneur(app, etat="running", sante="healthy"):
    return {
        "name": f"fabsuite-{app}-1",
        "app": app,
        "state": etat,
        "status": etat,
        "health": sante,
        "restart_policy": "unless-stopped",
        "project": "fabsuite",
        "ports": [],
    }


def _observations(**surcharges):
    conteneurs = [
        _conteneur(app)
        for app in ("fabhome", "fabtrack", "pretgo", "fabboard", "fabinventory")
    ]
    apps = [
        {"id": app, "ok": True, "port": 3000}
        for app in ("fabhome", "fabtrack", "pretgo", "fabboard", "fabinventory")
    ]
    base = {
        "docker": {
            "current": "unix:///var/run/docker.sock",
            "candidates": [
                {
                    "host": "unix:///var/run/docker.sock",
                    "exists": True,
                    "reachable": True,
                    "suite_count": 5,
                    "names": [c["name"] for c in conteneurs],
                }
            ],
            "installed": True,
            "error": "",
        },
        "containers": conteneurs,
        "apps": apps,
        "disk": {"free_bytes": 50 * 1024**3, "total_bytes": 100 * 1024**3},
        "port_conflicts": [],
        "domain": {
            "configured": True,
            "domain": "fablab.example",
            "server_ip": "192.0.2.10",
            "resolved": ["192.0.2.10"],
            "resolves_here": True,
            "router_running": True,
            "router_container": "npm",
            "suite_ok": True,
            "suite_port": 3001,
        },
        "certificate": {
            "configured": True,
            "days_left": 90,
            "expired": False,
            "end_date_label": "01/01/2027",
        },
        "time": {"synchronized": True, "offset_seconds": 0.2},
        "pronote": {"unreachable": False},
        "uptime_days": 2,
    }
    base.update(surcharges)
    return base


class SimpleWorkerTest(unittest.TestCase):
    """Monte un backend minimal : le worker simple ne touche pas au reseau."""

    def setUp(self):
        self.backend = fabsuite_ssh_gui.FabSuiteBackend()
        self.backend._is_local_mode = lambda: False
        self.backend._require_connection = lambda: None
        self.backend._resolve_remote_dir = lambda: "/srv/fablab-suite"
        self.backend._health_env_path = lambda dossier: "/srv/fablab-suite/.env"
        self.backend._read_remote_text = lambda chemin: ""
        self.backend._registration_host_for_server = lambda: "192.0.2.10"
        self.backend.health_save_env = lambda valeurs: {"ok": True}
        self.backend._action_upload_files_worker = lambda: None
        self.backend._audit_worker = lambda: None
        self.backend.beta_status = lambda: {
            "beta_containers": 0,
            "stable_installed": True,
            "beta_installed": False,
            "stable_dir": "/srv/fablab-suite",
            "stable_local_seulement": 0,
            "beta_local_seulement": 0,
        }
        self.backend._install_worker = lambda: None
        self.backend._update_worker = lambda: None
        self.backend._install_beta_worker = lambda: None
        self.backend._run_operation_via_core = lambda operation: None
        self.backend._simple_enable_https_local = lambda: ("", "")
        self.backend._simple_verifier_maj = lambda *args, **kwargs: {
            "ok": True,
            "titre": "Vérification réussie",
            "message": "",
            "details": [],
            "action": "",
        }
        self.backend._log = lambda ligne: None
        self.progres = []
        self.backend._simple_progress = lambda pct, texte, etape: self.progres.append(
            (pct, texte, etape)
        )
        self.done = []
        self.backend._simple_done = (
            lambda ok, titre, message, action="", compte=None: self.done.append(
                {
                    "ok": ok,
                    "titre": titre,
                    "message": message,
                    "action": action,
                    "compte": compte,
                }
            )
        )

    def lancer(self, exposition="local-only", connexion="local"):
        with self.assertRaises(Exception):
            self.backend._simple_install_update_worker(exposition, connexion)
        self.assertTrue(self.done)
        return self.done[-1]

    def test_le_moteur_s_arrete_au_milieu_de_l_installation(self):
        def tomber():
            raise RuntimeError("port is already allocated")

        self.backend._install_worker = tomber
        self.backend.beta_status = lambda: {
            "stable_installed": False,
            "beta_installed": False,
            "stable_dir": "/srv/fablab-suite",
            "stable_local_seulement": 0,
            "beta_local_seulement": 0,
        }

        resultat = self.lancer()

        self.assertFalse(resultat["ok"])
        self.assertIn("port", resultat["message"])
        self.assertIn("change le port", resultat["action"])
        self.assertNotIn("Traceback", resultat["message"])
        self.assertNotIn("port is already allocated", resultat["message"])

    def test_une_installation_interrompue_ne_se_double_pas_au_second_essai(self):
        appels = []

        def echouer():
            appels.append("install")
            raise RuntimeError("port is already allocated")

        self.backend._install_worker = echouer
        self.backend.beta_status = lambda: {
            "stable_installed": False,
            "beta_installed": False,
            "stable_dir": "/srv/fablab-suite",
            "stable_local_seulement": 0,
            "beta_local_seulement": 0,
        }

        self.lancer()
        self.assertEqual(appels, ["install"])

        # Le serveur redemarre : la suite est maintenant vue installee et a
        # jour. Le second essai ne doit pas relancer une deuxieme installation.
        self.backend.beta_status = lambda: {
            "stable_installed": True,
            "beta_installed": False,
            "stable_dir": "/srv/fablab-suite",
            "stable_local_seulement": 0,
            "beta_local_seulement": 0,
        }
        self.done.clear()
        self.backend._simple_install_update_worker("local-only", "local")

        self.assertEqual(appels, ["install"])
        self.assertTrue(self.done[-1]["ok"])
        self.assertEqual(self.done[-1]["titre"], "C'est prêt")

    def test_le_reseau_tombe_pendant_l_upload(self):
        def tomber():
            raise fabsuite_ssh_gui.ConnexionSSHPerdue("transport inactif")

        self.backend._action_upload_files_worker = tomber

        resultat = self.lancer()

        self.assertIn("connexion", resultat["message"].lower())
        self.assertIn("réseau", resultat["action"])
        self.assertNotIn("transport inactif", resultat["message"])

    def test_la_connexion_tombe_a_chaque_etape(self):
        etapes = {
            "choix": "health_save_env",
            "fichiers": "_action_upload_files_worker",
            "audit": "_audit_worker",
            "suite": "_install_worker",
        }
        for nom, methode in etapes.items():
            with self.subTest(etape=nom):
                self.setUp()
                if methode == "health_save_env":
                    self.backend.health_save_env = lambda valeurs: (_ for _ in ()).throw(
                        fabsuite_ssh_gui.ConnexionSSHPerdue("socket ferme")
                    )
                else:
                    setattr(
                        self.backend,
                        methode,
                        lambda: (_ for _ in ()).throw(
                            fabsuite_ssh_gui.ConnexionSSHPerdue("socket ferme")
                        ),
                    )
                if nom == "suite":
                    self.backend.beta_status = lambda: {
                        "stable_installed": False,
                        "beta_installed": False,
                        "stable_dir": "/srv/fablab-suite",
                        "stable_local_seulement": 0,
                        "beta_local_seulement": 0,
                    }

                resultat = self.lancer()
                self.assertFalse(resultat["ok"])
                self.assertIn("connexion", resultat["message"].lower())
                self.assertIn("réseau", resultat["action"])

    def test_un_redemarrage_brutal_ne_dit_jamais_que_c_est_pret(self):
        self.backend._audit_worker = lambda: (_ for _ in ()).throw(
            fabsuite_ssh_gui.ConnexionSSHPerdue("Socket is closed")
        )

        resultat = self.lancer()

        self.assertFalse(resultat["ok"])
        self.assertNotIn("C'est prêt", resultat["titre"])
        self.assertEqual(self.progres[-1][0] < 100, True)

    def test_le_disque_se_remplit_a_la_fin_de_l_installation(self):
        def plein():
            raise OSError(28, "No space left on device")

        self.backend._install_worker = plein
        self.backend.beta_status = lambda: {
            "stable_installed": False,
            "beta_installed": False,
            "stable_dir": "/srv/fablab-suite",
            "stable_local_seulement": 0,
            "beta_local_seulement": 0,
        }

        resultat = self.lancer()

        self.assertIn("disque", resultat["message"].lower())
        self.assertIn("plein", resultat["message"].lower())
        self.assertIn("Entretien", resultat["action"])
        self.assertIn("Aucune donnée", resultat["action"])

    def test_l_heure_saute_et_le_certificat_est_refuse(self):
        message, action = self.backend._simple_failure(
            RuntimeError("certificate is not yet valid: current time is before")
        )

        self.assertIn("heure", message.lower())
        self.assertIn("certificat", message.lower())
        self.assertIn("Revérifier", action)
        self.assertIn("resynchroniser", action.lower())

    def test_deux_clics_ne_lancent_pas_deux_actions(self):
        alertes = []
        self.backend._action_running = True
        self.backend._refresh_actions_state = lambda: None
        self.backend._set_action_running = lambda *args: None
        self.backend._show_alert = lambda titre, texte: alertes.append((titre, texte))
        lance = []
        self.backend._run_async("Install suite", lambda: lance.append(1))

        self.assertEqual(lance, [])
        self.assertEqual(alertes[0][0], "Action en cours")
        self.assertIn("Attends", alertes[0][1])


class ConcurrenceGuiTest(unittest.TestCase):
    def _backend_resultat(self, resultat):
        backend = fabsuite_ssh_gui.FabSuiteBackend()
        backend._is_local_mode = lambda: False
        backend._log = lambda ligne: None
        alertes = []
        backend._show_alert = lambda titre, texte: alertes.append((titre, texte))
        backend._run_operation_via_core = lambda operation, **options: types.SimpleNamespace(
            stopped_early=True, results=[resultat]
        )
        return backend, alertes

    @staticmethod
    def _resultat(step_id, exit_code, stdout, stderr=""):
        return types.SimpleNamespace(
            step_id=step_id,
            label=step_id,
            exit_code=exit_code,
            stdout=stdout,
            stderr=stderr,
        )

    def test_le_verrou_serveur_est_explique_sans_code_brut(self):
        code, sortie = _sortie_verrou_reelle()
        self.assertEqual(code, 2)
        self.assertIn("[suite] OPERATION_LOCK_BUSY", sortie)
        backend, alertes = self._backend_resultat(
            self._resultat("install", code, sortie)
        )

        with self.assertRaises(RuntimeError) as erreur:
            backend._install_worker()

        self.assertIn("verrou", str(erreur.exception))
        self.assertIn("deja en cours", alertes[0][0].lower())
        self.assertIn("rien modifie", alertes[0][1])
        for texte in (alertes[0][0], alertes[0][1], str(erreur.exception)):
            self.assertNotIn("Traceback", texte)
            self.assertNotIn('File "', texte)
            self.assertNotIn("[suite]", texte)
            self.assertNotIn("OPERATION_LOCK_BUSY", texte)

    def test_update_verrou_reel_affiche_deja_en_cours(self):
        code, sortie = _sortie_verrou_reelle()
        backend, alertes = self._backend_resultat(
            self._resultat("update", code, sortie)
        )

        with self.assertRaises(RuntimeError) as erreur:
            backend._update_worker()

        self.assertIn("verrou", str(erreur.exception))
        self.assertIn("deja en cours", alertes[0][0].lower())
        self.assertNotIn("sauvegarde", alertes[0][0].lower())
        self.assertNotIn("[suite]", alertes[0][1])

    def test_echec_snapshot_avec_mots_verrou_affiche_sauvegarde_non_verifiee(self):
        sorties = (
            "[backup] verrou commun de la sauvegarde actif\n"
            "[backup] ECHEC: PermissionError: [Errno 13] Permission denied: "
            "'/app/data/admin_auth.json'\n"
            "[suite] ERROR: une autre installation ou mise a jour est deja "
            "en cours sur ce serveur.\n"
            "[suite] UPDATE_BACKUP_UNVERIFIED\n"
            "[update] ERREUR BLOQUANTE: aucun snapshot de sauvegarde valide "
            "n'a pu etre produit.\n"
            "ERROR: mise a jour annulee : aucun snapshot de sauvegarde valide.\n",
            "[backup] sauvegarde deja en cours (verrou de fichier)\n"
            "[backup] ECHEC: snapshot invalide\n"
            "[update] ERREUR BLOQUANTE: aucun snapshot de sauvegarde valide "
            "n'a pu etre produit.\n",
        )
        for sortie in sorties:
            with self.subTest(sortie=sortie[:40]):
                backend, alertes = self._backend_resultat(
                    self._resultat("update", 2, sortie)
                )

                with self.assertRaises(RuntimeError) as erreur:
                    backend._update_worker()

                self.assertIn("sauvegarde non verifiee", alertes[0][0].lower())
                self.assertIn("Relancer la sauvegarde", alertes[0][1])
                self.assertIn("sans sauvegarde verifiee", alertes[0][1])
                self.assertIn("sauvegarde non verifiee", str(erreur.exception))
                self.assertNotIn("deja en cours", str(erreur.exception).lower())
                for texte in (alertes[0][0], alertes[0][1], str(erreur.exception)):
                    self.assertNotIn("Traceback", texte)
                    self.assertNotIn('File "', texte)
                    self.assertNotIn("PermissionError", texte)
                    self.assertNotIn("/app/data", texte)
                    self.assertNotIn("[suite]", texte)

    def test_echec_donnees_avec_mots_verrou_reste_alerte_donnees(self):
        backend, alertes = self._backend_resultat(
            self._resultat(
                "data-safety",
                2,
                "verrou autre installation chemin data invalide\n",
            )
        )

        with self.assertRaises(RuntimeError) as erreur:
            backend._update_worker()

        self.assertIn("securite donnees", alertes[0][0].lower())
        self.assertNotIn("deja en cours", str(erreur.exception).lower())
        self.assertNotIn("sauvegarde", alertes[0][0].lower())

    def test_install_code_2_sans_marqueur_ne_dit_pas_deja_en_cours(self):
        backend, alertes = self._backend_resultat(
            self._resultat(
                "install",
                2,
                "[backup] verrou autre installation PermissionError\n",
            )
        )

        with self.assertRaises(RuntimeError) as erreur:
            backend._install_worker()

        self.assertEqual(alertes, [])
        self.assertNotIn("deja en cours", str(erreur.exception).lower())

    def test_simple_failure_ne_confond_pas_verrou_et_autres_pannes(self):
        classer = fabsuite_ssh_gui.FabSuiteBackend._simple_failure
        cas = (
            ("sauvegarde non verifiee: verrou", "sauvegarde"),
            ("sauvegarde non verifiee: une autre installation", "sauvegarde"),
            ("donnees invalides: verrou", "données"),
            ("donnees invalides: operation deja en cours", "données"),
            ("certificat invalide: verrou", "certificat"),
            ("certificat invalide: une autre installation", "certificat"),
        )
        for erreur, attendu in cas:
            with self.subTest(erreur=erreur):
                message, _action = classer(RuntimeError(erreur))
                self.assertIn(attendu, message.lower())
                self.assertNotIn("déjà en cours", message)
        self.assertIn(
            "déjà en cours",
            classer(
                RuntimeError(
                    "[suite] OPERATION_LOCK_BUSY une autre installation est "
                    "deja en cours: verrou"
                )
            )[0],
        )
        self.assertIn(
            "déjà en cours",
            classer(
                RuntimeError("une autre installation est deja en cours: verrou")
            )[0],
        )

    def test_la_sortie_du_helper_reste_locale_pour_nommer_la_cause(self):
        executeur = fabsuite_ssh_gui.GuiRemoteCommandExecutor(
            lambda commande, allow_failure=False, timeout_sec=180: 2,
            lambda: "[suite] ERROR: une autre installation est deja en cours",
        )
        resultat = executeur.run(
            fabsuite_ssh_gui.StepSpec("install", "Install", "./fabsuite-ubuntu.sh install")
        )

        self.assertEqual(resultat.exit_code, 2)
        self.assertIn("deja en cours", resultat.stdout)


class VerrouServeurTest(unittest.TestCase):
    """Le verrou shell est la seule protection entre deux postes."""

    def test_deux_installations_simultanees_la_seconde_est_refusee(self):
        code, sortie = _sortie_verrou_reelle()

        self.assertEqual(code, 2)
        self.assertIn("deja en cours", sortie)
        self.assertIn("Rien n'a ete modifie", sortie)
        self.assertIn("[suite] OPERATION_LOCK_BUSY", sortie)

    def test_marqueurs_verrou_et_sauvegarde_dans_les_deux_helpers(self):
        for nom in (
            "fabsuite-ubuntu.sh",
            "scripts/modeles/fabsuite-ubuntu.sh.in",
        ):
            texte = (ROOT / nom).read_text(encoding="utf-8")
            self.assertIn("[suite] OPERATION_LOCK_BUSY", texte, nom)
            self.assertIn("[suite] UPDATE_BACKUP_UNVERIFIED", texte, nom)

    def test_run_update_emet_la_marque_si_snapshot_non_verifie(self):
        source = (ROOT / "fabsuite-ubuntu.sh").read_text(encoding="utf-8")
        debut = source.index("  if ! run_update_prebackup; then")
        fin = source.index("  bootstrap_repo", debut)
        extrait = source[debut:fin]
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "update-prebackup.sh"
            script.write_text(
                "#!/usr/bin/env bash\n"
                + "run_update_prebackup() { return 1; }\n"
                + extrait
                + "\necho APRES\n",
                encoding="utf-8",
            )
            resultat = subprocess.run(
                ["bash", str(script)],
                capture_output=True,
                text=True,
                timeout=10,
            )
        self.assertEqual(resultat.returncode, 2)
        self.assertIn("[suite] UPDATE_BACKUP_UNVERIFIED", resultat.stdout)
        self.assertIn("aucun snapshot de sauvegarde valide", resultat.stdout)
        self.assertNotIn("APRES", resultat.stdout)


class BoucleApplicationTest(unittest.TestCase):
    def setUp(self):
        self.backend = fabsuite_ssh_gui.FabSuiteBackend()
        self.backend._is_local_mode = lambda: False
        self.backend._require_connection = lambda: None
        self.backend._log = lambda ligne: None
        self.appels = []

    def test_une_application_qui_retombe_n_est_pas_redemarree_en_boucle(self):
        apps = [
            {"id": app, "ok": app != "fabtrack", "port": 3000}
            for app in ("fabhome", "fabtrack", "pretgo", "fabboard", "fabinventory")
        ]
        self.backend._repair_observations = lambda: _observations(apps=apps)

        def redemarrer(nom, obs):
            self.appels.append(nom)
            return True, "Fabtrack a été redémarrée."

        self.backend._repair_restart_app = redemarrer

        premier = self.backend.simple_repair_action("restart-apps", "fabtrack")
        second = self.backend.simple_repair_action("restart-apps", "fabtrack")

        self.assertEqual(self.appels, ["fabsuite-fabtrack-1"])
        self.assertTrue(premier["main"]["exhausted"])
        self.assertTrue(second["main"]["exhausted"])
        self.assertEqual(second["main"]["confirm"], "")
        self.assertIn("mode avancé", second["main"]["action"])


class SauvegardePleineTest(unittest.TestCase):
    def _source(self, dossier):
        data = dossier / "data"
        data.mkdir()
        base = data / "fabtrack.sqlite"
        connexion = sqlite3.connect(base)
        connexion.execute("PRAGMA journal_mode=WAL")
        connexion.execute("CREATE TABLE objets (nom TEXT)")
        connexion.execute("INSERT INTO objets VALUES ('scie')")
        connexion.commit()
        connexion.close()
        (data / "note.txt").write_text("atelier", encoding="utf-8")
        return suite_backup.Source("Fabtrack", "data", data)

    def test_une_sauvegarde_pleine_ne_remplace_pas_la_derniere_bonne(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            source = self._source(tmp)
            destination = tmp / "backups"
            destination.mkdir()
            bonne = suite_backup.creer_snapshot(
                [source], destination, horodatage="2026-12-12-030000"
            )
            self.assertEqual(bonne.status, "ok")
            marqueur = bonne.directory / "snapshot.ok"
            empreinte = marqueur.read_bytes()
            manif = (bonne.directory / "manifest.json").read_bytes()

            with mock.patch(
                "suite_backup._archiver",
                side_effect=OSError(28, "No space left on device"),
            ):
                pleine = suite_backup.creer_snapshot(
                    [source], destination, horodatage="2026-12-13-030000"
                )

            self.assertEqual(pleine.status, "failed")
            self.assertTrue(pleine.errors)
            self.assertFalse((pleine.directory / "snapshot.ok").exists())
            self.assertEqual(marqueur.read_bytes(), empreinte)
            self.assertEqual((bonne.directory / "manifest.json").read_bytes(), manif)
            verification = suite_backup.verifier_snapshot(bonne.directory)
            self.assertTrue(verification.ok, verification.errors)

    def test_un_marqueur_non_ecrit_laisse_le_snapshot_invalide(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            source = self._source(tmp)
            destination = tmp / "backups"
            destination.mkdir()
            with mock.patch(
                "pathlib.Path.replace",
                side_effect=OSError(28, "No space left on device"),
            ):
                resultat = suite_backup.creer_snapshot(
                    [source], destination, horodatage="2026-12-13-040000"
                )

            self.assertEqual(resultat.status, "failed")
            self.assertFalse((resultat.directory / "snapshot.ok").exists())
            self.assertFalse((resultat.directory / ".snapshot.ok.tmp").exists())
            self.assertIn("marqueur", " ".join(resultat.errors))

    def test_une_base_au_milieu_d_une_ecriture_reste_lisible(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            source = self._source(tmp)
            base = source.path / "fabtrack.sqlite"
            # Ecriture non validee : le snapshot doit voir le dernier etat
            # valide, et la base d'origine doit rester lisible.
            autre = sqlite3.connect(base)
            autre.execute("PRAGMA journal_mode=WAL")
            autre.execute("INSERT INTO objets VALUES ('perdue')")
            resultat = suite_backup.creer_snapshot(
                [source], tmp / "backups", horodatage="2026-12-13-050000"
            )
            autre.rollback()
            controle = sqlite3.connect(base)
            try:
                self.assertEqual(
                    controle.execute("PRAGMA integrity_check").fetchone()[0], "ok"
                )
            finally:
                controle.close()
                autre.close()

            self.assertEqual(resultat.status, "ok")
            self.assertTrue(suite_backup.verifier_snapshot(resultat.directory).ok)


class TempsTest(unittest.TestCase):
    def test_une_heure_decalee_propose_de_resynchroniser(self):
        observations = _observations(
            time={"synchronized": False, "offset_seconds": 125.0}
        )
        rapport = build_repair_report(observations)

        self.assertEqual(rapport["main"]["id"], "time-drift")
        self.assertIn("125 secondes", rapport["main"]["cause"])
        self.assertIn("resynchroniser l'heure", rapport["main"]["action"].lower())


class RenduJsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        node = shutil.which("node")
        if not node:
            raise unittest.SkipTest("node introuvable")
        proc = subprocess.run(
            [node, str(ROOT / "tests" / "js" / "simple_repair_check.js"),
             str(ROOT / "web" / "js" / "app.js")],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=120,
        )
        if proc.returncode != 0:
            raise AssertionError(proc.stderr)
        cls.mesures = json.loads(proc.stdout)["scenarios"]

    def test_une_reparation_epuisee_propose_reverifier(self):
        mesure = self.mesures["epuise"]
        self.assertEqual(
            mesure["boutons"], ["Revérifier", "Voir le mode avancé"]
        )
        self.assertIn("déjà été tentée", mesure["main"].lower())
        self.assertIn("déjà été tentée", mesure["main"].lower())


if __name__ == "__main__":
    unittest.main()
