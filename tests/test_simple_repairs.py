"""Moteur de verification et de reparation du mode simple.

Deux familles de tests :

- le module pur `fabsuite_repairs` : detection, ordre, message, et la regle
  « une reparation n'est jamais faite deux fois de suite » ;
- le backend `simple_repair_scan` : une reparation qui echoue ou qui laisse le
  probleme en place n'est pas relancee, et une reparation qui reussit est dite.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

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
            "public_ip": "192.0.2.10",
            "public_ip_known": True,
            "resolves_public": True,
            "reaches_server": True,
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

    def test_une_suite_qui_tourne_n_est_jamais_arretee(self):
        # Meme un rapport ancien qui parle d'« ancienne installation » ne doit
        # plus proposer d'arreter une suite en marche.
        conflits = [
            {
                "app": "fabhome",
                "port": "3001",
                "kind": "old-suite",
                "name": "fabhome-beta",
                "project": "fabsuite-beta",
                "container": "fabhome-beta",
                "working_dir": "/home/fablab/fablab-suite-beta",
                "free_port": 0,
                "details": ["Conteneur : fabhome-beta (projet fabsuite-beta)."],
            }
        ]
        rapport = build_repair_report(_observations(port_conflicts=conflits))

        principal = rapport["main"]
        self.assertEqual(principal["id"], "port-suite-running")
        self.assertEqual(principal["repair"], "update-suite")
        self.assertNotIn("ancienne installation", principal["title"])
        self.assertNotIn("Arrêter", principal["action"])
        self.assertIn("fabhome-beta", " ".join(principal["details"]))
        self.assertIn("fablab-suite-beta", principal["cause"])
        self.assertEqual(rapport["counts"]["blocked"], 0)

    def test_autre_logiciel_propose_un_port_libre(self):
        conflits = [
            {
                "app": "fabhome",
                "port": "3001",
                "kind": "other",
                "name": "Apache",
                "project": "fabsuite",
                "container": "",
                "free_port": 4001,
                "details": ["Programme : Apache (pid 123)."],
            }
        ]
        rapport = build_repair_report(_observations(port_conflicts=conflits))

        principal = rapport["main"]
        self.assertEqual(principal["id"], "port-other-fabhome")
        self.assertFalse(principal["auto"])
        self.assertEqual(principal["repair"], "change-port")
        self.assertIn("Apache", principal["title"])
        self.assertIn("4001", principal["action"])
        self.assertIn("Les adresses changeront", principal["confirm"])

    def test_port_inconnu_ne_touche_a_rien(self):
        conflits = [
            {
                "app": "fabhome",
                "port": "3001",
                "kind": "unknown",
                "name": "",
                "project": "fabsuite",
                "container": "",
                "free_port": 0,
                "details": [
                    "Le programme qui tient le port 3001 n'a pas pu être identifié."
                ],
            }
        ]
        rapport = build_repair_report(_observations(port_conflicts=conflits))

        principal = rapport["main"]
        self.assertEqual(principal["id"], "port-unknown-fabhome")
        self.assertFalse(principal["auto"])
        self.assertEqual(principal["repair"], "")
        self.assertEqual(principal["confirm"], "")
        self.assertIn("Je ne touche à rien", principal["action"])

    def test_moteur_absent_installe_et_donne_la_ligne_si_droits_manquent(self):
        docker = {
            "installed": False,
            "candidates": [],
            "install_command": (
                "cd /srv/fablab-suite && NON_INTERACTIVE=1 "
                "./fabsuite-ubuntu.sh prepare-host"
            ),
            "error": "",
        }
        rapport = build_repair_report(_observations(docker=docker))

        principal = rapport["main"]
        self.assertEqual(principal["id"], "docker-missing")
        self.assertTrue(principal["auto"])
        self.assertEqual(principal["repair"], "install-docker")
        self.assertIn("deux minutes", principal["action"])
        self.assertIn("prepare-host", principal["command"])

        deja = build_repair_report(
            _observations(docker=docker), attempted={"docker-missing"}
        )
        self.assertFalse(deja["main"]["auto"])
        self.assertTrue(deja["main"]["exhausted"])
        self.assertIn("ligne affichée", deja["main"]["action"])
        self.assertIn("prepare-host", deja["main"]["command"])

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
        conflits = [
            {
                "app": "fabhome",
                "port": "3001",
                "kind": "old-suite",
                "name": "fabhome-beta",
                "project": "fabsuite-beta",
                "container": "fabhome-beta",
                "free_port": 0,
                "details": ["Conteneur : fabhome-beta (projet fabsuite-beta)."],
            }
        ]
        rapport = build_repair_report(
            _observations(
                docker=docker,
                containers=conteneurs,
                disk=disque,
                port_conflicts=conflits,
            )
        )

        self.assertEqual(rapport["main"]["id"], "docker-engine")
        self.assertEqual(len(rapport["others"]), 3)
        self.assertEqual(rapport["others"][0]["id"], "app-stopped-fabtrack")
        self.assertEqual(rapport["others"][1]["id"], "disk-full")
        self.assertEqual(rapport["others"][2]["id"], "port-suite-running")
        self.assertEqual(rapport["counts"]["blocked"], 3)
        self.assertEqual(rapport["counts"]["attention"], 0)


class MemeInstallationPortTest(unittest.TestCase):
    """Un port tenu par la suite inspectee n'est pas une ancienne installation."""

    def setUp(self):
        self.backend = fabsuite_ssh_gui.FabSuiteBackend()

    @staticmethod
    def _env():
        return {
            "FABHOME_PORT": "3001",
            "FABTRACK_PORT": "5555",
            "PRETGO_PORT": "5000",
            "FABBOARD_PORT": "5580",
            "FABINVENTORY_PORT": "5590",
            "COMPOSE_PROJECT_NAME": "fabsuite",
        }

    @staticmethod
    def _occupant(port, nom, projet="fabsuite", dossier=""):
        return {
            "port": port,
            "name": nom,
            "project": projet,
            "working_dir": dossier,
            "state": "running",
        }

    def test_conteneurs_en_projets_separes_dans_le_meme_dossier_sont_silencieux(self):
        env = self._env()
        env.pop("COMPOSE_PROJECT_NAME", None)
        apps = {
            "fabhome": ("3001", "FabHome"),
            "fabtrack": ("5555", "Fabtrack"),
            "pretgo": ("5000", "PretGo"),
            "fabboard": ("5580", "FabBoard"),
            "fabinventory": ("5590", "FabInventory"),
        }
        details = [
            {
                "name": app,
                "app": app,
                "state": "running",
                "status": "running",
                "health": "healthy",
                "project": app,
                "working_dir": f"/home/steven/fablab-suite/{dossier}",
                "ports": [port],
            }
            for app, (port, dossier) in apps.items()
        ]
        all_ports = [
            {"port": port, "name": app, "project": app, "state": "running"}
            for app, (port, _dossier) in apps.items()
        ]
        listeners = [
            {"port": port, "process": "docker-proxy", "pid": "1"}
            for port, _dossier in apps.values()
        ]

        conflits = self.backend._repair_port_conflicts(
            env,
            details,
            all_ports,
            listeners,
            remote_dir="/home/steven/fablab-suite",
        )

        self.assertEqual(conflits, [])

    def test_sonde_fabinventory_utilise_admin_login(self):
        commandes = []
        self.backend._exec_remote_capture = lambda commande, **kwargs: (
            commandes.append(commande)
            or (
                0,
                "APP|fabhome|1\nAPP|fabtrack|1\nAPP|pretgo|1\n"
                "APP|fabboard|1\nAPP|fabinventory|1\n",
            )
        )
        env = {
            "FABHOME_PORT": "3001",
            "FABTRACK_PORT": "5555",
            "PRETGO_PORT": "5000",
            "FABBOARD_PORT": "5580",
            "FABINVENTORY_PORT": "5590",
        }
        details = [
            {"app": app, "state": "running"}
            for app in ("fabhome", "fabtrack", "pretgo", "fabboard", "fabinventory")
        ]

        resultat = self.backend._repair_app_health(env, details)

        self.assertTrue(resultat and all(app["ok"] for app in resultat), resultat)
        self.assertIn("fabinventory:5590:/admin/login", commandes[0])
        # Un 401 ou une redirection (302) prouve aussi que l'app repond.
        self.assertIn("2??|3??|401", commandes[0])

    def test_meme_dossier_est_reconnu_comme_la_meme_installation(self):
        occupant = self._occupant(
            "3001", "fabhome", dossier="/home/fablab/fablab-suite/"
        )

        conflits = self.backend._repair_port_conflicts(
            self._env(),
            [],
            [occupant],
            [],
            remote_dir="/home/fablab/fablab-suite",
        )

        self.assertEqual(len(conflits), 1)
        self.assertEqual(conflits[0]["kind"], "running-suite")
        self.assertTrue(conflits[0]["same_installation"])
        self.assertEqual(conflits[0]["free_port"], 0)

    def test_meme_projet_est_reconnu_comme_la_meme_installation(self):
        occupant = self._occupant("5555", "fabtrack")

        conflits = self.backend._repair_port_conflicts(
            self._env(), [], [occupant], [], remote_dir="/srv/ailleurs"
        )

        self.assertEqual([c["kind"] for c in conflits], ["running-suite"])

    def test_meme_projet_autre_dossier_reste_la_meme_installation(self):
        # Choix assume : deux stacks qui portent le meme nom de projet compose
        # sont la meme suite. Seul un autre projet ou un autre dossier prouve
        # une autre installation.
        occupant = self._occupant(
            "3001", "fabhome", projet="fabsuite", dossier="/srv/autre"
        )

        conflits = self.backend._repair_port_conflicts(
            self._env(),
            [],
            [occupant],
            [],
            remote_dir="/home/fablab/fablab-suite",
        )

        self.assertEqual([c["kind"] for c in conflits], ["running-suite"])
        self.assertTrue(conflits[0]["same_installation"])

    def test_sans_identite_on_ne_parle_pas_d_ancienne_installation(self):
        occupant = self._occupant("3001", "fabhome-1", projet="", dossier="")

        conflits = self.backend._repair_port_conflicts(
            self._env(), [], [occupant], [], remote_dir="/home/fablab/fablab-suite"
        )

        self.assertEqual([c["kind"] for c in conflits], ["running-suite"])
        self.assertFalse(conflits[0]["same_installation"])

    def test_autre_projet_et_autre_dossier_reste_la_suite_en_marche(self):
        # Stable et beta sont deux installations de FabLab Suite. Un dossier
        # different ne prouve pas une « ancienne installation ».
        occupant = self._occupant(
            "3001",
            "fabhome-beta",
            projet="fabsuite-beta",
            dossier="/home/fablab/fablab-suite-beta",
        )

        conflits = self.backend._repair_port_conflicts(
            self._env(),
            [],
            [occupant],
            [],
            remote_dir="/home/fablab/fablab-suite",
        )

        self.assertEqual([c["kind"] for c in conflits], ["running-suite"])
        self.assertFalse(conflits[0]["same_installation"])
        self.assertIn("fabsuite-beta", " ".join(conflits[0]["details"]))

    def test_suite_stable_dans_autre_dossier_n_est_pas_une_ancienne_installation(self):
        """Les quatre applications du stable, vues depuis le dossier beta."""
        ports = (("fabhome", "3001"), ("fabtrack", "5555"), ("fabboard", "5580"), ("fabinventory", "5590"))
        occupants = [
            self._occupant(
                port,
                f"fablab-suite-{app}-1",
                projet="fablab-suite",
                dossier="/home/fablab/fablab-suite",
            )
            for app, port in ports
        ]

        conflits = self.backend._repair_port_conflicts(
            self._env(),
            [],
            occupants,
            [],
            remote_dir="/home/fablab/fablab-suite-beta",
        )

        self.assertEqual([c["kind"] for c in conflits], ["running-suite"] * 4)
        rapport = build_repair_report(_observations(port_conflicts=conflits))
        texte = json.dumps(rapport, ensure_ascii=False).lower()
        self.assertNotIn("ancienne installation", texte)
        self.assertNotIn("arrêter", texte)
        self.assertEqual(rapport["main"]["id"], "port-suite-running")
        self.assertEqual(rapport["main"]["repair"], "update-suite")
        self.assertIn("/home/fablab/fablab-suite", rapport["main"]["cause"])
        self.assertIn("3001", rapport["main"]["title"])
        self.assertIn("5590", rapport["main"]["title"])

    def test_application_en_marche_est_silencieuse_meme_via_le_proxy(self):
        details = [
            {
                "name": "fabsuite-fabhome-1",
                "app": "fabhome",
                "state": "running",
                "status": "running",
                "health": "healthy",
                "restart_policy": "unless-stopped",
                "project": "fabsuite",
                "working_dir": "/home/fablab/fablab-suite",
                "ports": ["3001"],
            }
        ]
        ecoute = [{"port": "3001", "process": "docker-proxy", "pid": "99"}]

        conflits = self.backend._repair_port_conflicts(
            self._env(),
            details,
            [],
            ecoute,
            remote_dir="/home/fablab/fablab-suite",
        )

        self.assertEqual(conflits, [])

    def test_autre_programme_sur_le_port_reste_une_occupation(self):
        occupant = self._occupant("3001", "apache", projet="", dossier="")
        ecoute = [{"port": "3001", "process": "apache2", "pid": "123"}]

        conflits = self.backend._repair_port_conflicts(
            self._env(), [], [occupant], ecoute, remote_dir="/srv/fabsuite"
        )

        self.assertEqual([c["kind"] for c in conflits], ["other"])
        self.assertNotEqual(conflits[0]["free_port"], 0)

    def test_la_suite_en_marche_donne_une_information_et_la_mise_a_jour(self):
        conflits = [
            {
                "app": "fabhome" if port == "3001" else "fabtrack",
                "port": port,
                "kind": "running-suite",
                "name": f"fabsuite-{port}-1",
                "project": "fabsuite",
                "container": f"fabsuite-{port}-1",
                "free_port": 0,
                "same_installation": True,
                "details": ["Conteneur : fabsuite-" + port + "-1 (projet fabsuite)."],
            }
            for port in ("3001", "5555", "5580", "5590")
        ]
        rapport = build_repair_report(_observations(port_conflicts=conflits))

        self.assertEqual(rapport["state"], "ok")
        self.assertEqual(len(rapport["problems"]), 1)
        principal = rapport["main"]
        self.assertEqual(principal["id"], "port-suite-running")
        self.assertEqual(principal["severity"], "info")
        self.assertEqual(principal["repair"], "update-suite")
        self.assertEqual(principal["confirm"], "")
        self.assertIn("déjà en marche", principal["title"])
        self.assertIn("3001", principal["title"])
        self.assertIn("5590", principal["title"])
        self.assertNotIn("ancienne", principal["title"])
        self.assertIn("Mettre à jour la suite", principal["action"])
        self.assertIn("-Update", principal["command"])
        self.assertNotIn("Arrêter", principal["action"])
        self.assertEqual(rapport["counts"]["blocked"], 0)


class AccesEtHeureTest(unittest.TestCase):
    def _domaine(self, **surcharges):
        base = {
            "configured": True,
            "domain": "fablab.example",
            "server_ip": "192.0.2.10",
            "resolved": ["198.51.100.7"],
            "resolves_here": False,
            "public_ip": "198.51.100.7",
            "public_ip_known": True,
            "router_running": True,
            "router_container": "npm",
            "suite_ok": True,
            "suite_port": 3001,
        }
        base.update(surcharges)
        # Meme regle que le backend : le domaine public doit pointer vers
        # l'adresse publique. Sans adresse publique, on ne conclut pas.
        adresses = base.get("resolved") or []
        public = base.get("public_ip") or ""
        base["resolves_public"] = bool(public and public in adresses)
        base["reaches_server"] = base["resolves_public"] if public else None
        return base

    def test_domaine_non_regle_renvoie_au_champ_du_centre_de_controle(self):
        rapport = build_repair_report(
            _observations(
                domain={"configured": False}, certificate={"configured": False}
            )
        )

        ids = [p["id"] for p in rapport["problems"]]
        self.assertIn("domain-not-set", ids)
        self.assertIn("cert-none", ids)
        principal = rapport["main"]
        self.assertEqual(principal["id"], "domain-not-set")
        self.assertEqual(principal["repair"], "")
        self.assertIn("centre de contrôle", principal["action"])
        self.assertIn("pas de certificat", " ".join(
            p["cause"] for p in rapport["problems"] if p["id"] == "cert-none"
        ))

    def test_domaine_vers_une_autre_adresse_est_ecrit_et_rien_n_est_touche(self):
        rapport = build_repair_report(
            _observations(
                domain=self._domaine(
                    resolved=["203.0.113.9"], resolves_here=False
                )
            )
        )

        principal = rapport["main"]
        self.assertEqual(principal["id"], "domain-other-address")
        self.assertIn("203.0.113.9", principal["cause"])
        # La comparaison utile est l'adresse publique : derriere une box,
        # l'adresse locale n'est jamais celle de l'enregistrement A.
        self.assertIn("198.51.100.7", principal["cause"])
        self.assertNotIn("192.0.2.10", principal["cause"])
        self.assertIn("hébergeur", principal["action"])
        self.assertIn("adresse publique", principal["action"])
        self.assertIn("Adresse locale du serveur : 192.0.2.10.", principal["details"])
        self.assertIn(
            "Adresse publique du serveur : 198.51.100.7.", principal["details"]
        )
        self.assertIn(
            "Adresse du domaine fablab.example : 203.0.113.9.", principal["details"]
        )
        self.assertEqual(principal["repair"], "")
        self.assertEqual(rapport["auto_actions"], [])

    def test_domaine_derriere_la_box_n_est_pas_une_alerte(self):
        """Le domaine resout vers l'adresse publique : montage normal."""
        rapport = build_repair_report(
            _observations(
                domain=self._domaine(
                    resolved=["198.51.100.7"], resolves_here=False
                )
            )
        )

        self.assertEqual(rapport["problems"], [])
        self.assertEqual(rapport["state"], "ok")
        self.assertIsNone(rapport["main"])

    def test_serveur_sans_internet_ne_bloque_rien(self):
        """Sans adresse publique lue, on ne peut rien affirmer."""
        rapport = build_repair_report(
            _observations(
                domain=self._domaine(
                    resolved=["203.0.113.9"],
                    resolves_here=False,
                    public_ip="",
                    public_ip_known=False,
                )
            )
        )

        self.assertEqual([p["id"] for p in rapport["problems"]], [
            "domain-address-unknown"
        ])
        principal = rapport["main"]
        self.assertEqual(principal["severity"], "info")
        self.assertNotIn("hébergeur", principal["action"])
        self.assertIn("pas répondu sur Internet", principal["cause"])
        self.assertEqual(principal["repair"], "")

    def test_sous_domaine_des_applications_signale_quand_il_mene_ailleurs(self):
        rapport = build_repair_report(
            _observations(
                domain=self._domaine(
                    subdomain="fabhome.fablab.example",
                    subdomain_resolved=["203.0.113.9"],
                    subdomain_reaches_server=False,
                )
            )
        )

        problemes = [p for p in rapport["problems"] if p["id"] == "subdomain-other-address"]
        self.assertEqual(len(problemes), 1)
        self.assertEqual(problemes[0]["severity"], "attention")
        self.assertIn("fabhome.fablab.example", problemes[0]["cause"])
        self.assertIn("203.0.113.9", problemes[0]["cause"])
        self.assertIn("198.51.100.7", problemes[0]["cause"])

    def test_sous_domaine_derriere_la_box_n_est_pas_une_alerte(self):
        rapport = build_repair_report(
            _observations(
                domain=self._domaine(
                    subdomain="fabhome.fablab.example",
                    subdomain_resolved=["198.51.100.7"],
                    subdomain_reaches_server=True,
                )
            )
        )

        self.assertEqual(rapport["problems"], [])

    def test_routeur_arrete_demande_l_accord_et_ne_se_repete_pas(self):
        observations = _observations(
            domain=self._domaine(router_running=False)
        )
        rapport = build_repair_report(observations)

        principal = rapport["main"]
        self.assertEqual(principal["id"], "router-stopped")
        self.assertEqual(principal["repair"], "restart-router")
        self.assertFalse(principal["auto"])
        self.assertIn("Relancer le routeur", principal["confirm"])

        deja = build_repair_report(observations, attempted={"router-stopped"})
        self.assertTrue(deja["main"]["exhausted"])
        self.assertEqual(deja["main"]["confirm"], "")
        self.assertIn("déjà été tentée", deja["main"]["action"])

    def test_routeur_tourne_mais_suite_absente_est_dit(self):
        rapport = build_repair_report(
            _observations(domain=self._domaine(suite_ok=False))
        )

        principal = rapport["main"]
        self.assertEqual(principal["id"], "router-suite-missing")
        self.assertIn("3001", principal["cause"])
        self.assertEqual(principal["repair"], "")

    def test_certificat_bientot_perime_propose_le_renouvellement(self):
        observations = _observations(
            certificate={
                "configured": True,
                "days_left": 5,
                "expired": False,
                "end_date_label": "17/12/2026",
            }
        )
        rapport = build_repair_report(observations)

        principal = rapport["main"]
        self.assertEqual(principal["id"], "cert-soon")
        self.assertEqual(principal["repair"], "renew-cert")
        self.assertIn("5 jours", principal["cause"])
        self.assertIn("routeur le renouvelle seul", principal["action"])
        self.assertIn("Aucune clé privée", " ".join(principal["details"]))

        deja = build_repair_report(observations, attempted={"cert-soon"})
        self.assertTrue(deja["main"]["exhausted"])
        self.assertEqual(deja["main"]["confirm"], "")

    def test_certificat_local_bientot_perime_dit_le_serveur(self):
        observations = _observations(
            certificate={
                "configured": True,
                "local": True,
                "days_left": 5,
                "expired": False,
                "end_date_label": "17/12/2026",
            }
        )
        rapport = build_repair_report(observations)
        principal = rapport["main"]
        self.assertEqual(principal["id"], "cert-soon")
        self.assertIn("serveur le renouvelle seul", principal["action"])
        self.assertIn("Caddy", principal["confirm"])
        self.assertNotIn("routeur", principal["confirm"].lower())

    def test_certificat_expire_explique_que_ce_n_est_pas_une_attaque(self):
        rapport = build_repair_report(
            _observations(
                certificate={
                    "configured": True,
                    "days_left": 0,
                    "expired": True,
                    "end_date_label": "01/12/2026",
                }
            )
        )

        principal = rapport["main"]
        self.assertEqual(principal["id"], "cert-expired")
        self.assertEqual(principal["repair"], "renew-cert")
        self.assertIn("pas une attaque", principal["consequence"])
        self.assertIn("Renouveler le certificat", principal["confirm"])

    def test_heure_decalee_dit_l_ecart_et_propose_la_resynchronisation(self):
        observations = _observations(
            time={"synchronized": False, "offset_seconds": 125}
        )
        rapport = build_repair_report(observations)

        principal = rapport["main"]
        self.assertEqual(principal["id"], "time-drift")
        self.assertEqual(principal["repair"], "resync-time")
        self.assertIn("2 minutes", principal["cause"])
        self.assertIn("125 secondes", principal["cause"])
        self.assertIn("certificats", principal["consequence"])
        self.assertIn("Resynchroniser l'heure", principal["confirm"])

        deja = build_repair_report(observations, attempted={"time-drift"})
        self.assertTrue(deja["main"]["exhausted"])
        self.assertEqual(deja["main"]["confirm"], "")

    def test_heure_non_synchronisee_est_signalee(self):
        rapport = build_repair_report(
            _observations(time={"synchronized": False, "offset_seconds": None})
        )

        self.assertEqual(rapport["main"]["id"], "time-unsynced")
        self.assertEqual(rapport["main"]["repair"], "resync-time")

    def test_pronote_masque_par_defaut_dans_les_problemes(self):
        rapport = build_repair_report(
            _observations(pronote={"unreachable": True, "last_state": "injoignable"})
        )
        self.assertNotIn("pronote", json.dumps(rapport["problems"]).lower())

    def test_pronote_suit_le_fichier_env_du_serveur(self):
        with mock.patch.dict(os.environ, {"FABSUITE_PRONOTE_ENABLED": "1"}):
            rapport = build_repair_report(
                _observations(
                    env={"FABSUITE_PRONOTE_ENABLED": "0"},
                    pronote={"unreachable": True, "last_state": "injoignable"},
                )
            )
        self.assertNotIn("pronote", json.dumps(rapport["problems"]).lower())

    def test_pronote_injoignable_est_une_information_pas_une_panne(self):
        rapport = build_repair_report(
            _observations(
                env={"FABSUITE_PRONOTE_ENABLED": "1"},
                pronote={"unreachable": True, "last_state": "injoignable"},
            )
        )

        principal = rapport["main"]
        self.assertEqual(principal["id"], "pronote-unreachable")
        self.assertEqual(principal["severity"], "info")
        self.assertIn("ce n'est pas votre installation", principal["cause"])
        self.assertIn("Rien à faire sur le serveur", principal["action"])
        self.assertEqual(rapport["auto_actions"], [])

    def test_sauvegarde_en_echec_passe_avant_un_disque_plein(self):
        rapport = build_repair_report(
            _observations(
                backup={
                    "snapshots": 3,
                    "valid": 3,
                    "invalid": 0,
                    "last": "/home/fablab/backups/suite-2026-12-10-033000",
                    "age_days": 2,
                    "failed": {
                        "date": "2026-12-12T03:30:00",
                        "code": "1",
                        "detail": "dossier de sauvegarde inaccessible",
                    },
                },
                disk={"free_bytes": 1 * 1024**3, "total_bytes": 100 * 1024**3},
            )
        )

        self.assertEqual(rapport["main"]["id"], "backup-failed")
        self.assertEqual(rapport["main"]["severity"], "blocked")
        self.assertIn("12/12/2026", rapport["main"]["cause"])
        self.assertIn("dossier de sauvegarde", rapport["main"]["cause"])
        self.assertIn("disk-full", [p["id"] for p in rapport["others"]])

    def test_un_acces_casse_passe_avant_une_sauvegarde_en_echec(self):
        rapport = build_repair_report(
            _observations(
                domain=self._domaine(
                    resolved=["203.0.113.9"], resolves_here=False
                ),
                backup={
                    "snapshots": 3,
                    "valid": 3,
                    "invalid": 0,
                    "failed": {
                        "date": "2026-12-12T03:30:00",
                        "code": "1",
                        "detail": "snapshot invalide",
                    },
                },
            )
        )

        self.assertEqual(rapport["main"]["id"], "domain-other-address")
        self.assertIn("backup-failed", [p["id"] for p in rapport["others"]])

    def test_sauvegarde_trop_vieille_dit_la_date_et_le_seuil(self):
        rapport = build_repair_report(
            _observations(
                backup={
                    "snapshots": 3,
                    "valid": 3,
                    "invalid": 0,
                    "last": "/home/fablab/backups/suite-2026-12-03-033000",
                    "last_name": "suite-2026-12-03-033000",
                    "age_days": 9,
                    "max_age_days": 7,
                }
            )
        )

        principal = rapport["main"]
        self.assertEqual(principal["id"], "backup-stale")
        self.assertEqual(principal["severity"], "attention")
        self.assertIn("03/12/2026", principal["cause"])
        self.assertIn("9 jours", principal["cause"])
        self.assertIn("7 jours", principal["consequence"])
        self.assertEqual(principal["repair"], "run-backup")

    def test_aucune_sauvegarde_est_une_information_avec_une_proposition(self):
        rapport = build_repair_report(
            _observations(
                backup={"snapshots": 0, "valid": 0, "invalid": 0, "last": ""}
            )
        )

        principal = rapport["main"]
        self.assertEqual(principal["id"], "backup-none")
        self.assertEqual(principal["severity"], "info")
        self.assertIn("pas une panne", principal["consequence"])
        self.assertEqual(principal["repair"], "run-backup")
        self.assertIn("première sauvegarde", principal["confirm"])

    def test_sauvegarde_cassee_renvoie_au_mode_avance_sans_action(self):
        rapport = build_repair_report(
            _observations(
                backup={
                    "snapshots": 3,
                    "valid": 2,
                    "invalid": 1,
                    "last": "/home/fablab/backups/suite-2026-12-10-033000",
                    "age_days": 2,
                }
            )
        )

        principal = rapport["main"]
        self.assertEqual(principal["id"], "backup-broken")
        self.assertEqual(principal["repair"], "")
        self.assertIn("mode avancé", principal["action"])
        self.assertIn("Je ne supprime rien", principal["action"])

    def test_une_alerte_deja_vue_ne_revient_pas(self):
        backup = {
            "snapshots": 3,
            "valid": 3,
            "invalid": 0,
            "failed": {
                "date": "2026-12-12T03:30:00",
                "code": "1",
                "detail": "dossier de sauvegarde inaccessible",
            },
            "acknowledged": True,
        }
        rapport = build_repair_report(_observations(backup=backup))

        self.assertEqual(rapport["problems"], [])

    def test_le_detail_technique_n_est_jamais_recopie(self):
        rapport = build_repair_report(
            _observations(
                backup={
                    "snapshots": 3,
                    "valid": 3,
                    "invalid": 0,
                    "failed": {
                        "date": "2026-12-12T03:30:00",
                        "code": "1",
                        "detail": "password=secret token=abc /srv/interne",
                    },
                }
            )
        )

        texte = json.dumps(rapport, ensure_ascii=False)
        self.assertNotIn("secret", texte)
        self.assertNotIn("token=abc", texte)
        self.assertNotIn("/srv/interne", texte)

    def test_un_acces_casse_passe_avant_un_disque_plein(self):
        rapport = build_repair_report(
            _observations(
                domain=self._domaine(
                    resolved=["203.0.113.9"], resolves_here=False
                ),
                disk={"free_bytes": 1 * 1024**3, "total_bytes": 100 * 1024**3},
            )
        )

        self.assertEqual(rapport["main"]["id"], "domain-other-address")
        self.assertIn("disk-full", [p["id"] for p in rapport["others"]])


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

    def test_lecture_du_marqueur_de_sauvegarde_en_echec(self):
        self.backend._maintenance_backup = lambda remote_dir: {
            "snapshots": 3,
            "valid": 3,
            "invalid": 0,
            "root": "/home/fablab/backups",
            "last": "/home/fablab/backups/suite-2026-12-10-033000",
            "age_days": 2,
        }
        self.backend._exec_remote_capture = lambda *args, **kwargs: (
            0,
            "ECHEC 2026-12-12T03:30:00+01:00 code 1 - dossier de sauvegarde inaccessible\n",
        )

        etat = self.backend._repair_backup("/home/fablab/fablab-suite", {})

        self.assertEqual(etat["failed"]["date"], "2026-12-12T03:30:00+01:00")
        self.assertEqual(etat["failed"]["code"], "1")
        self.assertIn("dossier de sauvegarde", etat["failed"]["detail"])
        self.assertEqual(etat["max_age_days"], 7)

    def test_relance_de_sauvegarde_reussie_est_journalisee(self):
        appels = []
        self.backend._run_helper_action_capture = lambda action: (
            appels.append(action) or (0, "[backup] snapshot valide")
        )

        ok, message = self.backend._repair_run_backup({})

        self.assertTrue(ok)
        self.assertEqual(appels, ["backup"])
        self.assertIn("créée et vérifiée", message)
        self.assertTrue(any("[réparation]" in ligne for ligne in self.logs))

    def test_relance_de_sauvegarde_echouee_ne_boucle_pas(self):
        appels = []
        self.backend._run_helper_action_capture = lambda action: (
            appels.append(action) or (1, "[backup] ERREUR: disque plein")
        )

        ok, message = self.backend._repair_run_backup({})

        self.assertFalse(ok)
        self.assertEqual(appels, ["backup"])
        self.assertIn("disque plein", message)

    def test_action_run_backup_est_acceptee(self):
        avant = _observations(
            backup={"snapshots": 0, "valid": 0, "invalid": 0, "last": ""}
        )
        apres = _observations(
            backup={
                "snapshots": 1,
                "valid": 1,
                "invalid": 0,
                "last": "/home/fablab/backups/suite-2026-12-12-033000",
                "age_days": 0,
            }
        )
        lectures = iter([avant, apres, apres])
        self.backend._repair_observations = lambda: next(lectures)
        self.backend._repair_run_backup = lambda obs: (
            True,
            "La sauvegarde a été créée et vérifiée.",
        )

        rapport = self.backend.simple_repair_action("run-backup")

        self.assertEqual(rapport["state"], "ok")
        self.assertEqual(rapport["repaired"][0]["kind"], "backup")

    def test_enregistrement_sans_alerte_efface_les_cibles(self):
        enregistre = []
        self.backend.health_save_env = lambda valeurs: (
            enregistre.append(valeurs) or {"ok": True, "saved": valeurs}
        )
        self.backend.health_set_timer = lambda service, heure: {
            "ok": True,
            "calendar": f"*-*-* {heure}:00",
        }

        resultat = self.backend.simple_save_backup_settings(
            {
                "enabled": False,
                "channel": "discord",
                "webhook": "https://discord.com/api/webhooks/123/secret",
                "backup_time": "03:30",
                "verify_time": "04:30",
            }
        )

        self.assertTrue(resultat["ok"])
        self.assertEqual(enregistre[0]["FABSUITE_NOTIFY_WEBHOOK_URL"], "")
        self.assertEqual(enregistre[0]["FABSUITE_NOTIFY_EMAIL"], "")
        self.assertEqual(enregistre[0]["FABSUITE_NOTIFY_FORMAT"], "generic")

    def test_webhook_discord_deja_enregistre_est_garde_si_le_champ_est_vide(self):
        enregistre = []
        self.backend.notify_status = lambda: {
            "webhook": True,
            "email": False,
            "format": "discord",
        }
        self.backend.health_save_env = lambda valeurs: (
            enregistre.append(valeurs) or {"ok": True, "saved": valeurs}
        )
        self.backend.health_set_timer = lambda service, heure: {
            "ok": True,
            "calendar": f"*-*-* {heure}:00",
        }

        resultat = self.backend.simple_save_backup_settings(
            {
                "enabled": True,
                "channel": "discord",
                "webhook": "",
                "backup_time": "03:30",
                "verify_time": "04:30",
            }
        )

        self.assertTrue(resultat["ok"])
        self.assertNotIn("FABSUITE_NOTIFY_WEBHOOK_URL", enregistre[0])
        self.assertEqual(enregistre[0]["FABSUITE_NOTIFY_FORMAT"], "discord")

    def test_enregistrement_ne_journalise_aucun_secret(self):
        self.backend.notify_status = lambda: {
            "webhook": True,
            "email": False,
            "format": "discord",
        }
        self.backend.health_save_env = lambda valeurs: {"ok": True, "saved": valeurs}
        self.backend.health_set_timer = lambda service, heure: {
            "ok": True,
            "calendar": f"*-*-* {heure}:00",
        }

        self.backend.simple_save_backup_settings(
            {
                "enabled": True,
                "channel": "discord",
                "webhook": "https://discord.com/api/webhooks/123/secret",
                "backup_time": "03:30",
                "verify_time": "04:30",
            }
        )

        journal = " ".join(self.logs)
        self.assertNotIn("discord.com", journal)
        self.assertNotIn("secret", journal)

    def test_timer_en_echec_dit_ce_qui_est_garde_sur_le_serveur(self):
        enregistre = []
        self.backend.health_save_env = lambda valeurs: (
            enregistre.append(valeurs) or {"ok": True, "saved": valeurs}
        )
        self.backend.health_set_timer = lambda service, heure: {
            "error": "sudo absent sur le serveur"
        }

        resultat = self.backend.simple_save_backup_settings(
            {
                "enabled": True,
                "channel": "discord",
                "webhook": "https://discord.com/api/webhooks/123/secret",
                "backup_time": "03:30",
                "verify_time": "04:30",
            }
        )

        # Le webhook est ecrit avant les timers : le resultat doit le dire,
        # sinon l'ecran annonce une perte qui n'a pas eu lieu.
        self.assertTrue(resultat.get("saved"), resultat)
        self.assertFalse(resultat.get("ok"))
        self.assertEqual(resultat.get("timer_service"), "backup")
        self.assertIn("sudo absent", resultat.get("timer_error", ""))
        self.assertEqual(
            enregistre[0]["FABSUITE_NOTIFY_WEBHOOK_URL"],
            "https://discord.com/api/webhooks/123/secret",
        )

    def test_webhook_invalide_est_refuse_avant_toute_ecriture(self):
        enregistre = []
        self.backend.health_save_env = lambda valeurs: (
            enregistre.append(valeurs) or {"ok": True}
        )

        resultat = self.backend.simple_save_backup_settings(
            {
                "enabled": True,
                "channel": "discord",
                "webhook": "pas une adresse",
                "backup_time": "03:30",
                "verify_time": "04:30",
            }
        )

        self.assertIn("URL de webhook invalide", resultat["error"])
        self.assertEqual(enregistre, [])

    def test_heure_invalide_ne_modifie_rien(self):
        enregistre = []
        self.backend.health_save_env = lambda valeurs: (
            enregistre.append(valeurs) or {"ok": True}
        )

        resultat = self.backend.simple_save_backup_settings(
            {
                "enabled": False,
                "channel": "none",
                "backup_time": "25:00",
                "verify_time": "04:30",
            }
        )

        self.assertIn("Heure de sauvegarde invalide", resultat["error"])
        self.assertEqual(enregistre, [])

    def test_lecture_du_routeur_du_domaine(self):
        self.backend._exec_remote_capture = lambda *args, **kwargs: (
            0,
            "fabsuite-fabhome-1\nnginx-proxy-manager-app-1\n",
        )

        nom = self.backend._repair_router_container()

        self.assertEqual(nom, "nginx-proxy-manager-app-1")

    def test_lecture_du_certificat_ne_lit_ni_ne_montre_la_cle_privee(self):
        sortie = (
            "notAfter=Dec 20 12:00:00 2099 GMT\n"
            "-----BEGIN PRIVATE KEY-----\nsecret\n-----END PRIVATE KEY-----\n"
        )
        self.backend._exec_remote_capture = lambda *args, **kwargs: (0, sortie)
        domaine = {
            "configured": True,
            "domain": "fablab.example",
            "resolves_here": True,
            "router_running": True,
        }

        cert = self.backend._repair_certificate({}, domaine)

        self.assertGreater(cert["days_left"], 0)
        self.assertNotIn("PRIVATE", json.dumps(cert))
        self.assertNotIn("secret", json.dumps(cert))

    def test_lecture_de_l_heure_donne_l_ecart_en_secondes(self):
        self.backend._exec_remote_capture = lambda *args, **kwargs: (
            0,
            "TIME|yes|90000000\n",
        )

        temps = self.backend._repair_time_offset()

        self.assertTrue(temps["synchronized"])
        self.assertEqual(temps["offset_seconds"], 90.0)

    def test_lecture_de_pronote_ne_recopie_pas_les_journaux(self):
        self.backend._health_pretgo_logs = lambda conteneurs: (
            "login=secret password=secret Pronote injoignable"
        )

        with mock.patch.dict(os.environ, {"FABSUITE_PRONOTE_ENABLED": "1"}):
            pronote = self.backend._repair_pronote(
                [], {"FABSUITE_PRONOTE_ENABLED": "1"}
            )

        self.assertTrue(pronote["unreachable"])

    def test_lecture_pronote_coupee_ne_lit_pas_les_journaux(self):
        logs = mock.Mock(side_effect=AssertionError("ne pas lire les logs"))
        self.backend._health_pretgo_logs = logs
        with mock.patch.dict(os.environ, {"FABSUITE_PRONOTE_ENABLED": "0"}):
            pronote = self.backend._repair_pronote([])
        self.assertFalse(pronote["unreachable"])
        logs.assert_not_called()
        self.assertNotIn("secret", json.dumps(pronote))

    def test_relance_du_routeur_echouee_ne_se_relance_pas(self):
        observations = _observations(
            domain={
                "configured": True,
                "domain": "fablab.example",
                "server_ip": "192.0.2.10",
                "resolved": ["192.0.2.10"],
                "resolves_here": True,
                "router_running": False,
                "router_container": "npm",
                "suite_ok": True,
                "suite_port": 3001,
            }
        )
        self.backend._repair_observations = lambda: observations
        self.backend._repair_restart_router = lambda obs: (
            False,
            "Le routeur ne répond pas encore.",
        )

        rapport = self.backend.simple_repair_action(
            "restart-router", problem_id="router-stopped"
        )

        self.assertIn("router-stopped", self.backend._repair_attempted)
        self.assertEqual(rapport["main"]["id"], "router-stopped")
        self.assertTrue(rapport["main"]["exhausted"])
        self.assertEqual(rapport["auto_actions"], [])

    def test_renouvellement_ne_journalise_aucun_secret(self):
        observations = _observations(
            certificate={
                "configured": True,
                "days_left": 0,
                "expired": True,
                "end_date_label": "01/12/2026",
            }
        )
        self.backend._repair_observations = lambda: observations
        self.backend._repair_router_container = lambda: "npm"
        self.backend._exec_remote_capture = lambda *args, **kwargs: (
            0,
            "PRIVATE KEY password=secret",
        )

        self.backend.simple_repair_action("renew-cert", problem_id="cert-expired")

        journal = " ".join(self.logs)
        self.assertIn("certificat", journal)
        self.assertNotIn("PRIVATE", journal)
        self.assertNotIn("secret", journal)

    def test_resynchronisation_affiche_le_nouvel_ecart(self):
        self.backend._exec_remote_capture = lambda *args, **kwargs: (0, "")
        self.backend._repair_time_offset = lambda: {"offset_seconds": 12}

        with mock.patch.object(fabsuite_ssh_gui.time, "sleep", lambda _: None):
            ok, message = self.backend._repair_resync_time({})

        self.assertTrue(ok)
        self.assertIn("12 secondes", message)

    def test_lecture_d_un_serveur_sans_docker(self):
        self.backend._exec_remote_capture = lambda *args, **kwargs: (0, "DOCKER|0\n")

        docker = self.backend._repair_docker_candidates({})

        self.assertFalse(docker["installed"])
        self.assertFalse(any(c["reachable"] for c in docker["candidates"]))

    def test_lecture_des_ports_de_tous_les_conteneurs(self):
        sortie = (
            '{"Names":"apache","Ports":"0.0.0.0:3001->80/tcp, '
            ':::3001->80/tcp","State":"running",'
            '"Labels":"com.docker.compose.project=web"}\n'
        )
        self.backend._exec_remote_capture = lambda *args, **kwargs: (0, sortie)

        ports = self.backend._repair_all_container_ports()

        self.assertEqual(len(ports), 2)
        self.assertEqual(ports[0]["port"], "3001")
        self.assertEqual(ports[0]["name"], "apache")
        self.assertEqual(ports[0]["project"], "web")

    def test_lecture_du_programme_qui_tient_le_port(self):
        sortie = (
            'LISTEN 0 4096 0.0.0.0:3001 0.0.0.0:* '
            'users:(("apache2",pid=123,fd=4))\n'
        )
        self.backend._exec_remote_capture = lambda *args, **kwargs: (0, sortie)

        ports = self.backend._repair_listening_ports()

        self.assertEqual(
            ports, [{"port": "3001", "process": "apache2", "pid": "123"}]
        )

    def test_port_libre_choisi_n_est_jamais_deja_pris(self):
        used = {3001, 4001, 4002, 5000, 5555, 5580, 5590}
        choix = self.backend._repair_choisir_port_libre(3001, used)

        self.assertNotIn(choix, used)
        self.assertGreater(choix, 1023)

    def test_conflit_autre_logiciel_choisit_un_port_libre(self):
        env = {
            "FABHOME_PORT": "3001",
            "FABTRACK_PORT": "5555",
            "PRETGO_PORT": "5000",
            "FABBOARD_PORT": "5580",
            "FABINVENTORY_PORT": "5590",
        }
        details = [_conteneur("fabhome", etat="exited")]
        all_ports = [
            {"port": "3001", "name": "apache", "project": "", "state": "running"}
        ]
        listeners = [
            {"port": "3001", "process": "apache2", "pid": "123"},
            {"port": "4001", "process": "nginx", "pid": "456"},
        ]

        conflits = self.backend._repair_port_conflicts(
            env, details, all_ports, listeners
        )

        self.assertEqual(len(conflits), 1)
        self.assertEqual(conflits[0]["kind"], "other")
        self.assertEqual(conflits[0]["name"], "apache")
        self.assertNotIn(conflits[0]["free_port"], {3001, 4001, 5000, 5555, 5580, 5590})

    def test_conteneur_arrete_ne_bloque_pas_son_ancien_port(self):
        env = {
            "FABHOME_PORT": "3001",
            "FABTRACK_PORT": "5555",
            "PRETGO_PORT": "5000",
            "FABBOARD_PORT": "5580",
            "FABINVENTORY_PORT": "5590",
        }
        details = [_conteneur("fabhome", etat="exited")]
        all_ports = [
            {
                "port": "3001",
                "name": "fabsuite-fabhome-1",
                "project": "fabsuite",
                "state": "exited",
            }
        ]

        conflits = self.backend._repair_port_conflicts(env, details, all_ports, [])

        self.assertEqual(conflits, [])

    def test_port_du_routeur_du_domaine_est_dit(self):
        env = {
            "FABHOME_PORT": "80",
            "FABTRACK_PORT": "5555",
            "PRETGO_PORT": "5000",
            "FABBOARD_PORT": "5580",
            "FABINVENTORY_PORT": "5590",
            "FABSUITE_DOMAINE": "fablab.example",
            "TLS_HTTP_PORT": "80",
        }
        details = [_conteneur("fabhome", etat="exited")]
        all_ports = [
            {"port": "80", "name": "caddy", "project": "", "state": "running"}
        ]
        listeners = [{"port": "80", "process": "caddy", "pid": "10"}]

        conflits = self.backend._repair_port_conflicts(
            env, details, all_ports, listeners
        )

        self.assertEqual(len(conflits), 1)
        self.assertIn("routeur du domaine", " ".join(conflits[0]["details"]))

    def test_arret_ancienne_installation_ne_supprime_rien(self):
        commandes = []
        self.backend._docker_distant = lambda commande: commande
        self.backend._exec_remote_capture = lambda commande, **kwargs: (
            commandes.append(commande) or (0, "")
        )

        ok, message = self.backend._repair_stop_old_suite(["fabhome-beta"])

        self.assertTrue(ok)
        self.assertIn("données restent en place", message)
        self.assertEqual(len(commandes), 1)
        self.assertIn("docker stop fabhome-beta", commandes[0])
        self.assertNotIn("rm", commandes[0])
        self.assertNotIn("down", commandes[0])

    def test_changement_de_port_ecrit_le_port_et_recree_sans_supprimer(self):
        ecritures = []
        commandes = []
        self.backend._resolve_remote_dir = lambda: "/srv/fabsuite"
        self.backend._docker_distant = lambda commande: commande
        self.backend._write_remote_env = lambda chemin, contenu: ecritures.append(
            (chemin, contenu)
        )

        def capture(commande, **kwargs):
            commandes.append(commande)
            if commande.startswith("cat "):
                return 0, "FABHOME_PORT=3001\nFABTRACK_PORT=5555\n"
            return 0, ""

        self.backend._exec_remote_capture = capture

        ok, message = self.backend._repair_change_port("fabhome", 4001, "fabsuite")

        self.assertTrue(ok)
        self.assertIn("4001", message)
        self.assertEqual(len(ecritures), 1)
        self.assertIn("FABHOME_PORT=4001", ecritures[0][1])
        self.assertIn("FABTRACK_PORT=5555", ecritures[0][1])
        self.assertTrue(any("up -d --no-build fabhome" in c for c in commandes))
        self.assertFalse(any("rm " in c or "down" in c for c in commandes))

    def test_scan_installe_le_moteur_une_seule_fois(self):
        avant = _observations(
            docker={
                "installed": False,
                "candidates": [],
                "install_command": "cd /srv/fabsuite && ./fabsuite-ubuntu.sh prepare-host",
                "error": "",
            },
            containers=[],
            apps=[],
        )
        apres = _observations()
        lectures = iter([avant, apres, apres])
        self.backend._repair_observations = lambda: next(lectures)

        def installer(action, obs):
            self.appels.append(action["problem_id"])
            return True, "Le moteur des applications est installé."

        self.backend._executer_reparation = installer
        rapport = self.backend.simple_repair_scan()

        self.assertEqual(self.appels, ["docker-missing"])
        self.assertEqual(rapport["state"], "ok")
        self.assertEqual(rapport["repaired"][0]["id"], "docker-missing")

    def test_installation_echouee_n_est_pas_relancee_sans_demande(self):
        observations = _observations(
            docker={
                "installed": False,
                "candidates": [],
                "install_command": "cd /srv/fabsuite && ./fabsuite-ubuntu.sh prepare-host",
                "error": "",
            },
            containers=[],
            apps=[],
        )
        self.backend._repair_observations = lambda: observations

        def echouer(action, obs):
            self.appels.append(action["problem_id"])
            return False, "L'installation n'a pas abouti."

        self.backend._executer_reparation = echouer
        premier = self.backend.simple_repair_scan()
        second = self.backend.simple_repair_scan()

        self.assertEqual(self.appels, ["docker-missing"])
        self.assertTrue(premier["main"]["exhausted"])
        self.assertIn("prepare-host", premier["main"]["command"])
        self.assertTrue(second["main"]["exhausted"])

    def test_relance_manuelle_apres_installation_est_permise(self):
        observations = _observations(
            docker={
                "installed": False,
                "candidates": [],
                "install_command": "cd /srv/fabsuite && ./fabsuite-ubuntu.sh prepare-host",
                "error": "",
            },
            containers=[],
            apps=[],
        )
        self.backend._repair_observations = lambda: observations
        self.backend._repair_attempted = {"docker-missing"}

        def echouer(action, obs):
            self.appels.append(action["problem_id"])
            return False, "L'installation n'a pas abouti."

        self.backend._executer_reparation = echouer
        self.backend.simple_repair_scan(force=True)

        self.assertEqual(self.appels, ["docker-missing"])

    def test_aucune_action_d_arret_pour_une_suite_en_marche(self):
        conflits = [
            {
                "app": "fabhome",
                "port": "3001",
                "kind": "running-suite",
                "name": "fabhome",
                "project": "fabsuite",
                "container": "fabhome",
                "working_dir": "/home/fablab/fablab-suite",
                "free_port": 0,
                "same_installation": True,
                "details": ["Conteneur : fabhome (projet fabsuite)."],
            }
        ]
        rapport = build_repair_report(
            _observations(port_conflicts=conflits)
        )

        self.assertEqual(rapport["needs_confirmation"], [])
        self.assertEqual(rapport["main"]["repair"], "update-suite")
        self.assertEqual(
            [a for a in rapport["auto_actions"] if a["action"] == "stop-old-suite"],
            [],
        )

    def test_action_change_le_port_apres_accord(self):
        conflits = [
            {
                "app": "fabhome",
                "port": "3001",
                "kind": "other",
                "name": "Apache",
                "project": "fabsuite",
                "container": "",
                "free_port": 4001,
                "details": ["Programme : Apache (pid 123)."],
            }
        ]
        avant = _observations(port_conflicts=conflits)
        apres = _observations()
        lectures = iter([avant, apres, apres])
        self.backend._repair_observations = lambda: next(lectures)

        def changer(app_id, port, project):
            self.appels.append((app_id, port, project))
            return True, "Le port de FabHome est maintenant 4001."

        self.backend._repair_change_port = changer
        rapport = self.backend.simple_repair_action("change-port", "fabhome")

        self.assertEqual(self.appels, [("fabhome", 4001, "fabsuite")])
        self.assertEqual(rapport["state"], "ok")
        self.assertEqual(rapport["repaired"][0]["kind"], "port")


ROOT = Path(__file__).resolve().parent.parent
DRIVER = ROOT / "tests" / "js" / "simple_repair_check.js"
BACKUP_DRIVER = ROOT / "tests" / "js" / "simple_backup_check.js"
HTML = ROOT / "web" / "index.html"
CSS = ROOT / "web" / "css" / "app.css"
NODE = shutil.which("node")


class AlertesSauvegardeMarkupTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = HTML.read_text(encoding="utf-8")
        cls.css = CSS.read_text(encoding="utf-8")

    def test_section_avec_case_decochee_et_trois_choix(self):
        debut = self.html.index('id="simpleBackupAlerts"')
        fin = self.html.index('</section>', debut)
        bloc = self.html[debut:fin]

        self.assertIn('id="simpleNotifyEnabled"', bloc)
        self.assertNotIn('id="simpleNotifyEnabled" checked', bloc)
        self.assertEqual(
            re.findall(r'name="simpleNotifyChannel" value="([^"]+)"', bloc),
            ["discord", "email", "none"],
        )
        self.assertIn('id="simpleNotifyPreview"', bloc)
        self.assertIn('id="simpleNotifyTest"', bloc)
        self.assertIn('id="simpleBackupTime"', bloc)
        self.assertIn('id="simpleVerifyTime"', bloc)
        self.assertIn('id="simpleBackupSave"', bloc)

    def test_css_de_la_section(self):
        self.assertIn(".simple-backup-alerts {", self.css)
        self.assertIn(".simple-backup-preview", self.css)
        self.assertIn(".simple-backup-hours-row", self.css)

    def test_connexion_visible_en_mode_simple(self):
        debut = self.html.index('id="simpleConnection"')
        fin = self.html.index('</section>', debut)
        bloc = self.html[debut:fin]
        self.assertIn('id="simpleConnectionHost"', bloc)
        self.assertIn('id="simpleConnectionKey"', bloc)
        self.assertIn('id="simpleConnectionOpen"', bloc)
        self.assertIn("Se connecter", bloc)
        self.assertIn(".simple-conn {", self.css)
        js = (ROOT / "web" / "js" / "app.js").read_text(encoding="utf-8")
        self.assertIn('getElementById("simpleConnectionOpen")', js)
        self.assertIn("function ouvrirConnexionSimple", js)


@unittest.skipUnless(NODE, "node introuvable : test des alertes ignore")
class AlertesSauvegardeJsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        proc = subprocess.run(
            [NODE, str(BACKUP_DRIVER), str(ROOT / "web" / "js" / "app.js")],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=120,
        )
        if proc.returncode != 0:
            raise AssertionError(
                "le pilote JS des alertes a echoue (code %s) :\n%s"
                % (proc.returncode, proc.stderr)
            )
        cls.mesures = json.loads(proc.stdout)["scenarios"]

    def test_case_decochee_par_defaut(self):
        mesure = self.mesures["defaut"]
        self.assertFalse(mesure["cochee"])
        self.assertEqual(mesure["canal"], "none")
        # Les trois choix restent visibles pour que l'utilisateur sache ce
        # qu'il pourra choisir ; seule la case est decochee.
        self.assertFalse(mesure["champsCaches"])
        self.assertEqual(mesure["heureBackup"], "03:30")
        self.assertEqual(mesure["heureVerify"], "04:30")

    def test_webhook_discord_existant_est_affiche_avec_apercu(self):
        mesure = self.mesures["discord"]
        self.assertTrue(mesure["cochee"])
        self.assertTrue(mesure["discord"])
        self.assertTrue(mesure["champsVisibles"])
        self.assertIn("déjà enregistré", mesure["placeholder"])
        self.assertIn("la sauvegarde planifiee a echoue", mesure["apercu"])

    def test_essai_reussi_dit_le_resultat(self):
        mesure = self.mesures["essai_reussi"]
        self.assertEqual(mesure["appels"], 1)
        self.assertIn("envoyé", mesure["resultat"])
        self.assertIn("HTTP 204", mesure["resultat"])
        self.assertEqual(mesure["selection"]["FABSUITE_NOTIFY_FORMAT"], "discord")

    def test_essai_refuse_dit_la_raison(self):
        mesure = self.mesures["essai_refuse"]
        self.assertIn("refusé", mesure["resultat"])
        self.assertIn("HTTP 404", mesure["resultat"])
        self.assertIn("webhook", mesure["resultat"].lower())

    def test_aucun_envoi_quand_la_case_est_decochee(self):
        mesure = self.mesures["sans_envoi"]
        self.assertEqual(mesure["appels"], 0)
        self.assertIn("rien n'a été envoyé", mesure["resultat"])

    def test_enregistrement_sans_alerte_envoie_le_choix_none(self):
        mesure = self.mesures["enregistrement_sans_alerte"]
        self.assertFalse(mesure["payload"]["enabled"])
        self.assertEqual(mesure["payload"]["channel"], "none")
        self.assertIn("Aucune alerte", mesure["resultat"])

    def test_heure_invalide_ne_part_pas_au_serveur(self):
        mesure = self.mesures["heure_invalide"]
        self.assertEqual(mesure["appels"], 0)
        self.assertIn("invalide", mesure["resultat"])

    def test_connexion_avant_lecture_de_l_etat_montre_le_webhook(self):
        """La valeur est sur le serveur : l'ecran la montre malgre l'ordre."""
        mesure = self.mesures["connexion_avant_etat"]
        self.assertIn("Webhook Discord enregistré sur le serveur", mesure["resultat"])
        self.assertTrue(mesure["cochee"])
        self.assertTrue(mesure["discord"])

    def test_enregistrement_partiel_dit_ce_qui_est_garde(self):
        mesure = self.mesures["enregistrement_partiel"]
        self.assertIn("gardées sur le serveur", mesure["resultat"])
        self.assertIn("heure de sauvegarde", mesure["resultat"])
        self.assertNotIn("impossible", mesure["resultat"].lower())

    def test_lecture_ratee_ne_decoche_pas_la_case(self):
        mesure = self.mesures["lecture_ratee"]
        self.assertTrue(mesure["cochee"])
        self.assertTrue(mesure["discord"])
        self.assertIn("non lue", mesure["resultat"])
        self.assertIn("Connexion perdue", mesure["resultat"])

    def test_fenetre_avancee_montre_l_etat_sans_l_adresse(self):
        mesure = self.mesures["avance_etat"]
        self.assertEqual(
            mesure["texte"], "✓ Webhook Discord enregistré sur le serveur."
        )
        self.assertIn("déjà enregistré", mesure["placeholder"])
        self.assertNotIn("discord.com", mesure["texte"])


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

    def test_fiche_regeneree_est_affichee_meme_sans_probleme(self):
        mesure = self.mesures["fiche"]
        self.assertTrue(mesure["visible"])
        self.assertTrue(mesure["ficheVisible"])
        self.assertIn("régénérée", mesure["fiche"])
        self.assertEqual(mesure["badge"], "Tout va bien.")
        vide = self.mesures["ficheVide"]
        self.assertFalse(vide["visible"])
        self.assertFalse(vide["ficheVisible"])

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

    def test_moteur_absent_sans_droits_affiche_la_ligne_et_reverifie(self):
        mesure = self.mesures["moteur_sans_droits"]
        self.assertIn("prepare-host", mesure["commande"])
        self.assertEqual(
            mesure["boutons"],
            ["J'ai lancé la ligne, revérifier", "Voir le mode avancé"],
        )

    def test_port_autre_logiciel_propose_un_port_libre(self):
        mesure = self.mesures["port_autre"]
        self.assertIn("Apache", mesure["main"])
        self.assertIn("4001", mesure["main"])
        self.assertEqual(
            mesure["boutons"], ["Choisir un port libre", "Pas maintenant"]
        )

    def test_port_inconnu_ne_propose_aucune_action_dangereuse(self):
        mesure = self.mesures["port_inconnu"]
        self.assertIn("Je ne touche à rien", mesure["main"])
        self.assertEqual(mesure["boutons"], ["Voir le mode avancé"])

    def test_port_de_la_suite_en_marche_propose_la_mise_a_jour(self):
        mesure = self.mesures["port_suite"]
        self.assertEqual(mesure["badge"], "✓ Information")
        self.assertIn("déjà en marche", mesure["main"])
        self.assertIn("3001", mesure["main"])
        self.assertEqual(
            mesure["boutons"],
            ["Mettre à jour la suite", "Voir le mode avancé"],
        )
        self.assertNotIn("Arrêter", " ".join(mesure["boutons"]))

    def test_domaine_non_regle_renvoie_au_centre_de_controle(self):
        mesure = self.mesures["domaine_non_regle"]
        self.assertIn("centre de contrôle", mesure["main"])
        self.assertIn("Pas de certificat à surveiller", " ".join(mesure["autres"]))
        self.assertEqual(mesure["boutons"], ["Voir le mode avancé"])

    def test_domaine_autre_adresse_est_ecrit_sans_action(self):
        mesure = self.mesures["domaine_autre"]
        self.assertIn("203.0.113.9", mesure["main"])
        self.assertIn("192.0.2.10", mesure["main"])
        self.assertEqual(mesure["boutons"], ["Voir le mode avancé"])

    def test_routeur_arrete_demande_l_accord(self):
        mesure = self.mesures["routeur_arrete"]
        self.assertIn("routeur du domaine", mesure["main"])
        self.assertEqual(
            mesure["boutons"], ["Relancer le routeur", "Pas maintenant"]
        )

    def test_certificat_bientot_perime_demande_l_accord(self):
        mesure = self.mesures["cert_bientot"]
        self.assertIn("5 jours", mesure["main"])
        self.assertEqual(
            mesure["boutons"], ["Renouveler le certificat", "Pas maintenant"]
        )

    def test_certificat_expire_explique_et_demande_l_accord(self):
        mesure = self.mesures["cert_expire"]
        self.assertIn("pas une attaque", mesure["main"])
        self.assertEqual(
            mesure["boutons"], ["Renouveler le certificat", "Pas maintenant"]
        )

    def test_heure_decalee_dit_l_ecart_et_demande_l_accord(self):
        mesure = self.mesures["heure_decalee"]
        self.assertIn("125 secondes", mesure["main"])
        self.assertEqual(
            mesure["boutons"], ["Resynchroniser l'heure", "Pas maintenant"]
        )

    def test_pronote_injoignable_est_une_information(self):
        mesure = self.mesures["pronote"]
        self.assertEqual(mesure["badge"], "✓ Information")
        self.assertIn("ce n'est pas votre installation", mesure["main"])
        self.assertEqual(mesure["boutons"], ["Voir le mode avancé"])

    def test_une_information_ne_peint_pas_l_encart_en_rouge(self):
        mesure = self.mesures["encartInfo"]
        self.assertIn("simple-status--ok", mesure["className"])
        self.assertNotIn("simple-status--blocked", mesure["className"])
        self.assertEqual(mesure["icone"], "✓")
        self.assertEqual(mesure["texte"], "Tout va bien.")


class DomaineResolutionTest(unittest.TestCase):
    """Le backend lit l'adresse publique et verifie aussi le sous-domaine."""

    def setUp(self):
        self.backend = fabsuite_ssh_gui.FabSuiteBackend()
        self.backend._repair_server_ip = lambda: "192.168.1.65"
        self.backend._repair_router_container = lambda: "npm"
        self.backend._repair_app_ports = lambda env: {"fabhome": 3001}
        self.public = "31.37.43.104"
        self.dns = {
            "mawheart.fr": ["31.37.43.104"],
            "fabhome.mawheart.fr": ["31.37.43.104"],
        }

    def _exec(self, commande, **kwargs):
        if "api.ipify.org" in commande:
            return (0, self.public + "\n") if self.public else (1, "")
        if "127.0.0.1:81" in commande:
            return 0, "200"
        if "api/fabsuite/health" in commande:
            return 0, ""
        if "getent" in commande:
            lignes = []
            for nom, adresses in self.dns.items():
                lignes.append(f"== {nom}")
                lignes.extend(adresses)
            return 0, "\n".join(lignes) + "\n"
        return 0, ""

    def test_le_domaine_est_compare_aux_adresses_locale_et_publique(self):
        self.backend._exec_remote_capture = self._exec

        domaine = self.backend._repair_domain({"FABSUITE_DOMAINE": "mawheart.fr"})

        self.assertEqual(domaine["server_ip"], "192.168.1.65")
        self.assertEqual(domaine["public_ip"], "31.37.43.104")
        self.assertEqual(domaine["resolved"], ["31.37.43.104"])
        self.assertFalse(domaine["resolves_here"])
        self.assertTrue(domaine["reaches_server"])
        self.assertEqual(domaine["subdomain"], "fabhome.mawheart.fr")
        self.assertTrue(domaine["subdomain_reaches_server"])
        self.assertEqual(
            [ligne["name"] for ligne in domaine["checked"]],
            ["mawheart.fr", "fabhome.mawheart.fr"],
        )

    def test_sans_internet_l_adresse_publique_reste_vide(self):
        self.public = ""
        self.backend._exec_remote_capture = self._exec

        domaine = self.backend._repair_domain({"FABSUITE_DOMAINE": "mawheart.fr"})

        self.assertEqual(domaine["public_ip"], "")
        self.assertFalse(domaine["resolves_public"])
        # None = « je ne conclus pas », pas « le domaine est ailleurs ».
        self.assertIsNone(domaine["reaches_server"])

    def test_adresse_publique_est_lue_une_seule_fois(self):
        appels = []

        def exec_avec_compteur(commande, **kwargs):
            if "api.ipify.org" in commande:
                appels.append(commande)
            return self._exec(commande, **kwargs)

        self.backend._exec_remote_capture = exec_avec_compteur
        self.assertEqual(self.backend._repair_public_ip(), self.public)
        self.assertEqual(self.backend._repair_public_ip(), self.public)
        self.assertEqual(len(appels), 1)


if __name__ == "__main__":
    unittest.main()
