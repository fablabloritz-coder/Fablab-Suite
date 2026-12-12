"""Moteur de verification et de reparation du mode simple.

Deux familles de tests :

- le module pur `fabsuite_repairs` : detection, ordre, message, et la regle
  « une reparation n'est jamais faite deux fois de suite » ;
- le backend `simple_repair_scan` : une reparation qui echoue ou qui laisse le
  probleme en place n'est pas relancee, et une reparation qui reussit est dite.
"""

import json
import shutil
import subprocess
import sys
import types
import unittest
from pathlib import Path

# Le backend expose des fonctions Eel : un stub evite le doublon quand le
# module de test cree plusieurs backends dans le meme processus.
if "eel" not in sys.modules:
    eel_stub = types.ModuleType("eel")
    eel_stub.expose = lambda fonction: fonction
    sys.modules["eel"] = eel_stub

import fabsuite_repairs
import fabsuite_ssh_gui
from fabsuite_repairs import build_repair_report


def _conteneur(app, etat="running", sante="healthy", politique="unless-stopped"):
    return {
        "name": f"fabsuite-{app}-1",
        "app": app,
        "state": etat,
        "status": etat,
        "health": sante,
        "restart_policy": politique,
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
            "error": "",
        },
        "containers": conteneurs,
        "apps": apps,
        "disk": {"free_bytes": 50 * 1024**3, "total_bytes": 100 * 1024**3},
        "ports": [],
        "uptime_days": 2,
    }
    base.update(surcharges)
    return base


class DetectionTest(unittest.TestCase):
    def test_tout_va_bien(self):
        rapport = build_repair_report(_observations())

        self.assertEqual(rapport["state"], "ok")
        self.assertIsNone(rapport["main"])
        self.assertEqual(rapport["problems"], [])
        self.assertEqual(rapport["auto_actions"], [])

    def test_docker_arrete_est_auto_et_ne_se_repete_pas(self):
        docker = {
            "current": "unix:///var/run/docker.sock",
            "candidates": [
                {
                    "host": "unix:///var/run/docker.sock",
                    "exists": True,
                    "reachable": False,
                    "suite_count": 0,
                    "names": [],
                }
            ],
            "error": "",
        }
        rapport = build_repair_report(_observations(docker=docker))

        principal = rapport["main"]
        self.assertEqual(principal["id"], "docker-engine")
        self.assertTrue(principal["auto"])
        self.assertEqual(principal["repair"], "start-docker")
        self.assertIn("Docker", principal["cause"])
        self.assertEqual(rapport["auto_actions"][0]["action"], "start-docker")

        deja = build_repair_report(
            _observations(docker=docker), attempted={"docker-engine"}
        )
        self.assertFalse(deja["main"]["auto"])
        self.assertTrue(deja["main"]["exhausted"])
        self.assertIn("déjà été tentée", deja["main"]["action"])
        self.assertEqual(deja["auto_actions"], [])

    def test_mauvais_moteur_change_d_adresse(self):
        docker = {
            "current": "unix:///var/run/docker.sock",
            "candidates": [
                {
                    "host": "unix:///var/run/docker.sock",
                    "exists": True,
                    "reachable": True,
                    "suite_count": 0,
                    "names": [],
                },
                {
                    "host": "unix:///run/snap.docker/docker.sock",
                    "exists": True,
                    "reachable": True,
                    "suite_count": 5,
                    "names": ["fabhome"],
                },
            ],
            "error": "",
        }
        rapport = build_repair_report(_observations(docker=docker))

        principal = rapport["main"]
        self.assertEqual(principal["id"], "docker-engine-wrong")
        self.assertTrue(principal["auto"])
        self.assertEqual(principal["repair"], "switch-docker")
        self.assertIn("unix:///run/snap.docker/docker.sock", " ".join(principal["details"]))

    def test_application_arretee_redemarree_une_fois(self):
        conteneurs = [
            _conteneur(app) for app in ("fabhome", "pretgo", "fabboard", "fabinventory")
        ]
        conteneurs.append(_conteneur("fabtrack", etat="exited"))
        rapport = build_repair_report(_observations(containers=conteneurs))

        principal = rapport["main"]
        self.assertEqual(principal["id"], "app-stopped-fabtrack")
        self.assertTrue(principal["auto"])
        self.assertEqual(principal["repair"], "restart-app")
        self.assertEqual(principal["app"], "fabtrack")

        deja = build_repair_report(
            _observations(containers=conteneurs),
            attempted={"app-stopped-fabtrack"},
        )
        self.assertFalse(deja["main"]["auto"])
        self.assertTrue(deja["main"]["exhausted"])
        self.assertIn("déjà été tenté", deja["main"]["action"])

    def test_application_qui_ne_repond_pas_demande_accord(self):
        apps = [
            {"id": app, "ok": app != "fabtrack", "port": 3000}
            for app in ("fabhome", "fabtrack", "pretgo", "fabboard", "fabinventory")
        ]
        rapport = build_repair_report(_observations(apps=apps))

        principal = rapport["main"]
        self.assertEqual(principal["id"], "app-unresponsive-fabtrack")
        self.assertFalse(principal["auto"])
        self.assertEqual(
            principal["confirm"], "Redémarrer les applications ? Ça prend une minute."
        )
        self.assertEqual(len(rapport["needs_confirmation"]), 1)

    def test_disque_plein_ne_supprime_rien(self):
        disque = {"free_bytes": 1 * 1024**3, "total_bytes": 100 * 1024**3}
        rapport = build_repair_report(_observations(disk=disque))

        principal = rapport["main"]
        self.assertEqual(principal["id"], "disk-full")
        self.assertFalse(principal["auto"])
        self.assertIn("1 Go", principal["cause"])
        self.assertIn("Nettoyage", principal["action"])
        self.assertIn("ne supprime rien", principal["action"])

    def test_redemarrage_au_boot_corrige(self):
        conteneurs = [
            _conteneur(app, politique="no")
            for app in ("fabhome", "fabtrack", "pretgo", "fabboard", "fabinventory")
        ]
        rapport = build_repair_report(
            _observations(containers=conteneurs, uptime_days=154)
        )

        principal = rapport["main"]
        self.assertEqual(principal["id"], "boot-restart")
        self.assertTrue(principal["auto"])
        self.assertEqual(principal["repair"], "fix-restart-policy")
        self.assertIn("154", principal["cause"])
        self.assertIn("Aucune application n'est redémarrée", principal["action"])

    def test_ports_partages_sont_dits_sans_toucher(self):
        ports = [
            {
                "port": "3001",
                "containers": [
                    {"name": "fabhome", "project": "fabsuite", "state": "running"},
                    {"name": "fabhome-beta", "project": "fabsuite-beta", "state": "running"},
                ],
            }
        ]
        rapport = build_repair_report(_observations(ports=ports))

        principal = rapport["main"]
        self.assertEqual(principal["id"], "ports-conflict")
        self.assertFalse(principal["auto"])
        self.assertIn("fabhome", " ".join(principal["details"]))
        self.assertIn("fabsuite-beta", " ".join(principal["details"]))
        self.assertIn("Je ne touche à rien", principal["action"])

    def test_un_seul_probleme_principal_et_les_autres_en_ligne(self):
        docker = {
            "current": "unix:///var/run/docker.sock",
            "candidates": [
                {
                    "host": "unix:///var/run/docker.sock",
                    "exists": True,
                    "reachable": False,
                    "suite_count": 0,
                    "names": [],
                }
            ],
            "error": "",
        }
        conteneurs = [
            _conteneur(app) for app in ("fabhome", "pretgo", "fabboard", "fabinventory")
        ]
        conteneurs.append(_conteneur("fabtrack", etat="exited"))
        disque = {"free_bytes": 1 * 1024**3, "total_bytes": 100 * 1024**3}
        ports = [
            {
                "port": "3001",
                "containers": [
                    {"name": "fabhome", "project": "fabsuite", "state": "running"},
                    {"name": "fabhome-beta", "project": "fabsuite-beta", "state": "running"},
                ],
            }
        ]
        rapport = build_repair_report(
            _observations(
                docker=docker, containers=conteneurs, disk=disque, ports=ports
            )
        )

        self.assertEqual(rapport["main"]["id"], "docker-engine")
        self.assertEqual(len(rapport["others"]), 3)
        self.assertEqual(rapport["others"][0]["id"], "app-stopped-fabtrack")
        self.assertEqual(rapport["others"][1]["id"], "disk-full")
        self.assertEqual(rapport["others"][2]["id"], "ports-conflict")
        self.assertEqual(rapport["counts"]["blocked"], 3)
        self.assertEqual(rapport["counts"]["attention"], 1)


class BackendRepairTest(unittest.TestCase):
    def setUp(self):
        self.backend = fabsuite_ssh_gui.FabSuiteBackend()
        self.backend._is_local_mode = lambda: False
        self.backend._require_connection = lambda: None
        self.logs = []
        self.backend._log = self.logs.append
        self.appels = []

    def _docker_arrete(self):
        return _observations(
            docker={
                "current": "unix:///var/run/docker.sock",
                "candidates": [
                    {
                        "host": "unix:///var/run/docker.sock",
                        "exists": True,
                        "reachable": False,
                        "suite_count": 0,
                        "names": [],
                    }
                ],
                "error": "",
            },
            containers=[],
            apps=[],
        )

    def test_une_reparation_echouee_n_est_pas_relancee(self):
        observations = self._docker_arrete()
        self.backend._repair_observations = lambda: observations

        def echouer(action, obs):
            self.appels.append(action["problem_id"])
            return False, "Le moteur ne répond toujours pas."

        self.backend._executer_reparation = echouer
        rapport = self.backend.simple_repair_scan()

        self.assertEqual(self.appels, ["docker-engine"])
        self.assertEqual(rapport["main"]["id"], "docker-engine")
        self.assertFalse(rapport["main"]["auto"])
        self.assertTrue(rapport["main"]["exhausted"])
        self.assertEqual(rapport["repaired"], [])
        self.assertTrue(any("réparation" in ligne for ligne in self.logs))

    def test_une_reparation_reussie_qui_reste_en_panne_n_est_pas_relancee(self):
        observations = self._docker_arrete()
        self.backend._repair_observations = lambda: observations

        def reussir(action, obs):
            self.appels.append(action["problem_id"])
            return True, "Le moteur des applications a été relancé."

        self.backend._executer_reparation = reussir
        rapport = self.backend.simple_repair_scan()

        self.assertEqual(self.appels, ["docker-engine"])
        self.assertFalse(rapport["main"]["auto"])
        self.assertTrue(rapport["main"]["exhausted"])
        self.assertEqual(rapport["repaired"], [])

    def test_une_reparation_reussie_qui_disparait_est_dite(self):
        avant = self._docker_arrete()
        apres = _observations()
        lectures = iter([avant, apres, apres, apres])
        self.backend._repair_observations = lambda: next(lectures)

        def reussir(action, obs):
            self.appels.append(action["problem_id"])
            return True, "Le moteur des applications a été relancé."

        self.backend._executer_reparation = reussir
        rapport = self.backend.simple_repair_scan()

        self.assertEqual(self.appels, ["docker-engine"])
        self.assertEqual(rapport["state"], "ok")
        self.assertEqual(len(rapport["repaired"]), 1)
        self.assertIn("relancé", rapport["repaired"][0]["message"])

    def test_confirmation_redemarre_une_application(self):
        apps = [
            {"id": app, "ok": app != "fabtrack", "port": 3000}
            for app in ("fabhome", "fabtrack", "pretgo", "fabboard", "fabinventory")
        ]
        avant = _observations(apps=apps)
        apres = _observations()
        lectures = iter([avant, apres, apres])
        self.backend._repair_observations = lambda: next(lectures)

        def redemarrer(nom, obs):
            self.appels.append(nom)
            return True, "Fabtrack a été redémarrée."

        self.backend._repair_restart_app = redemarrer
        rapport = self.backend.simple_repair_action("restart-apps", "fabtrack")

        self.assertEqual(self.appels, ["fabsuite-fabtrack-1"])
        self.assertEqual(rapport["state"], "ok")
        self.assertEqual(rapport["problems"], [])


ROOT = Path(__file__).resolve().parent.parent
DRIVER = ROOT / "tests" / "js" / "simple_repair_check.js"
NODE = shutil.which("node")


@unittest.skipUnless(NODE, "node introuvable : test du rendu ignore")
class RenduRepairJsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        proc = subprocess.run(
            [NODE, str(DRIVER), str(ROOT / "web" / "js" / "app.js")],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=120,
        )
        if proc.returncode != 0:
            raise AssertionError(
                "le pilote JS a echoue (code %s) :\n%s"
                % (proc.returncode, proc.stderr)
            )
        cls.mesures = json.loads(proc.stdout)["scenarios"]

    def test_un_probleme_repare_tout_seul_est_dit(self):
        mesure = self.mesures["repare"]
        self.assertTrue(mesure["visible"])
        self.assertIn("simple-repair--ok", mesure["classe"])
        self.assertEqual(mesure["badge"], "Réparé tout seul")
        self.assertIn("Le problème est réglé", mesure["main"])
        self.assertIn("Le moteur des applications a été relancé", mesure["repare"])

    def test_un_probleme_qui_demande_une_decision_mene_au_mode_avance(self):
        mesure = self.mesures["decision"]
        self.assertEqual(mesure["badge"], "1 problème à régler")
        self.assertIn("disque", mesure["main"])
        self.assertIn("Nettoyage", mesure["main"])
        self.assertEqual(mesure["boutons"], ["Voir le mode avancé"])

    def test_plusieurs_problemes_un_en_grand_les_autres_en_ligne(self):
        mesure = self.mesures["plusieurs"]
        self.assertEqual(
            mesure["badge"], "2 problèmes à régler · 1 point à surveiller"
        )
        self.assertEqual(mesure["compte"], "+ 2 autres")
        self.assertEqual(len(mesure["autres"]), 2)
        self.assertIn("disque", mesure["autres"][0])
        self.assertIn("port", mesure["autres"][1])

    def test_une_application_qui_ne_repond_pas_demande_l_accord(self):
        mesure = self.mesures["confirmation"]
        self.assertIn("Redémarrer les applications ? Ça prend une minute.", mesure["main"])
        self.assertEqual(
            mesure["boutons"], ["Redémarrer les applications", "Pas maintenant"]
        )


if __name__ == "__main__":
    unittest.main()
