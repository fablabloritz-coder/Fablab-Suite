"""Tests du panneau « Espace & maintenance » strictement en lecture seule."""

import hashlib
import json
import os
import shlex
import shutil
import subprocess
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
from support_env import BASH, exiger_shell_posix


def _sans_moteur(commande):
    """Le GUI prefixe Docker du choix du moteur : le faux lit la commande nue."""
    debut = commande.find("fi; ")
    if commande.startswith("if [ -z ") and debut != -1:
        return commande[debut + len("fi; "):]
    return commande


class MaintenanceBackendTest(unittest.TestCase):
    def setUp(self):
        self.backend = fabsuite_ssh_gui.FabSuiteBackend()
        self.backend.state["remote_dir"] = "/opt/fabsuite"
        self.backend._require_connection = lambda: None
        self.backend._resolve_remote_dir = lambda: "/opt/fabsuite"
        self.commands = []
        self.backend._exec_remote_simple = self._exec_simple
        self.backend._exec_remote_capture = self._exec_capture
        self.backend._ensure_remote_helper_ready = self._interdit_upload

    def _interdit_upload(self):
        raise AssertionError("le panneau ne doit jamais uploader le helper")

    def _exec_simple(self, command):
        self.commands.append(command)
        return (
            "Filesystem 1024-blocks Used Available Capacity Mounted on\n"
            "/dev/sda1 1000000 400000 600000 40% /\n"
        )

    def _exec_capture(self, command, timeout_sec=180, **options):
        command = _sans_moteur(command)
        self.commands.append(command)
        if "docker system df --format" in command:
            sortie = "\n".join(
                [
                    json.dumps(
                        {
                            "Type": "Images",
                            "TotalCount": "5",
                            "Active": "2",
                            "Size": "1.2GB",
                            "Reclaimable": "800MB (66%)",
                        }
                    ),
                    json.dumps(
                        {
                            "Type": "Containers",
                            "TotalCount": "3",
                            "Active": "1",
                            "Size": "10MB",
                            "Reclaimable": "5MB (50%)",
                        }
                    ),
                ]
            )
            return 0, sortie
        if command == "docker system df":
            return 1, "format non supporte"
        if "docker ps -a" in command:
            return 0, json.dumps(
                {
                    "Names": "ancien-fabtrack",
                    "State": "exited",
                    "Status": "Exited (0) 2 days ago",
                    "Image": "fabtrack:old",
                    "Size": "12MB",
                }
            )
        if "load_env_readonly" in command:
            return 0, ""
        if "fabsuite-ubuntu.sh report" in command:
            return 0, "\n".join(
                [
                    "[report] racine: /backup",
                    "[report] snapshots: 6 (5 valide(s), 1 invalide(s))",
                    "[report] dernier valide: /backup/suite-2026-11-28-120000",
                    "[report] age: 1.25 jour(s)",
                    "[report] volume: 14.2 GiB",
                    "[report] copie hors-site: non configuree",
                    "[report] perime: 1 (seuil 7 jour(s))",
                    "[report] statut: ATTENTION",
                ]
            )
        if "du -sh" in command:
            return 0, "3.8G\t/backup/suite-2026-11-28-120000\n"
        if "journalctl --disk-usage" in command:
            return 0, "Archived and active journals take up 412.0M in the file system.\n"
        return 1, "commande inattendue: " + command

    def test_status_lit_tout_sans_uploader_ni_commandes_destructives(self):
        data = self.backend.maintenance_status()

        self.assertNotIn("error", data)
        self.assertEqual(data["backup"]["valid"], 5)
        self.assertEqual(data["backup"]["invalid"], 1)
        self.assertEqual(data["backup"]["last_size"], "3.8G")
        self.assertEqual(data["docker"]["mode"], "json")
        self.assertEqual(data["containers"]["count"], 1)
        self.assertEqual(data["disk"]["free_bytes"], 600000 * 1024)
        self.assertEqual(data["journal"]["size"], "412.0M")

        interdites = (
            "docker rm",
            "docker stop",
            "docker restart",
            "docker prune",
            "cleanup-safe",
            "restore",
            "backup ",
        )
        commandes = "\n".join(self.commands)
        for interdite in interdites:
            self.assertNotIn(interdite, commandes)
        self.assertIn("bash ./fabsuite-ubuntu.sh report", commandes)

    def test_etats_vides_et_erreurs_partielles_ne_bloquent_pas_le_statut(self):
        def capture(command, timeout_sec=180, **options):
            command = _sans_moteur(command)
            self.commands.append(command)
            if "docker system df --format" in command:
                return 1, "docker indisponible"
            if command == "docker system df":
                return 1, "docker indisponible"
            if "docker ps -a" in command:
                return 0, ""
            if "load_env_readonly" in command:
                return 0, ""
            if "fabsuite-ubuntu.sh report" in command:
                return 0, "\n".join(
                    [
                        "[report] racine: /backup",
                        "[report] snapshots: 0 (0 valide(s), 0 invalide(s))",
                        "[report] dernier valide: aucun",
                        "[report] volume: 0 o",
                        "[report] copie hors-site: non configuree",
                        "[report] perime: 1 (seuil 7 jour(s))",
                        "[report] statut: ATTENTION",
                    ]
                )
            if "journalctl --disk-usage" in command:
                return 1, "journal inaccessible"
            return 1, "commande inattendue: " + command

        self.backend._exec_remote_capture = capture
        data = self.backend.maintenance_status()

        # Un bloc indisponible ne doit jamais transformer tout le statut en
        # erreur globale : les autres blocs restent affichables.
        self.assertNotIn("error", data)
        self.assertEqual(data["docker"]["mode"], "indisponible")
        self.assertIn("docker indisponible", data["docker"]["error"])
        self.assertEqual(data["containers"], {"rows": [], "count": 0})
        self.assertEqual(data["backup"]["snapshots"], 0)
        self.assertEqual(data["backup"]["valid"], 0)
        self.assertEqual(data["backup"]["last"], "")
        self.assertIn("journal inaccessible", data["journal"]["error"])
        self.assertIn("disk", data)

    def test_conteneurs_sortie_non_json_est_une_erreur_pas_un_etat_vide(self):
        self.backend._exec_remote_capture = lambda command, timeout_sec=180, **options: (
            0,
            "CONTAINER ID   IMAGE   STATUS   NAMES\n",
        )

        data = self.backend._maintenance_stopped_containers()

        self.assertIn("error", data)
        self.assertEqual(data["rows"], [])
        self.assertEqual(data["count"], 0)

    def test_journal_vide_est_une_erreur(self):
        self.backend._exec_remote_capture = lambda command, timeout_sec=180, **options: (0, "")

        data = self.backend._maintenance_journal()

        self.assertIn("error", data)

    def test_docker_df_json_est_lu_sans_fallback(self):
        appels = []

        def capture(command, timeout_sec=180, **options):
            command = _sans_moteur(command)
            appels.append(command)
            if "docker system df --format" in command:
                return 0, json.dumps(
                    {
                        "Type": "Images",
                        "TotalCount": "2",
                        "Active": "1",
                        "Size": "1.5GB",
                        "Reclaimable": "0B",
                    }
                )
            return 0, "ne doit pas etre appele"

        self.backend._exec_remote_capture = capture
        data = self.backend._maintenance_docker_df()

        self.assertNotIn("error", data)
        self.assertEqual(data["mode"], "json")
        self.assertEqual(data["rows"][0]["type"], "Images")
        self.assertEqual(data["total_bytes"], int(1.5 * 1024 ** 3))
        self.assertEqual(data["total_label"], "1.5 Gio")
        self.assertFalse(any(cmd == "docker system df" for cmd in appels))

    def test_docker_df_tabulaire_utilise_le_fallback_compatibilite(self):
        def capture(command, timeout_sec=180, **options):
            command = _sans_moteur(command)
            self.commands.append(command)
            if "docker system df --format" in command:
                return 1, "template parsing error"
            if command == "docker system df":
                return 0, (
                    "TYPE            TOTAL     ACTIVE    SIZE      RECLAIMABLE\n"
                    "Images          5         2         1.2GB     800MB (66%)\n"
                    "Containers      3         1         10MB      5MB (50%)\n"
                    "Local Volumes   2         2         0B        0B\n"
                    "Build Cache     0         0         0B        0B\n"
                )
            return 1, "inattendue"

        self.backend._exec_remote_capture = capture
        data = self.backend._maintenance_docker_df()

        self.assertNotIn("error", data)
        self.assertEqual(data["mode"], "compatibilite")
        self.assertEqual(len(data["rows"]), 4)
        self.assertEqual(data["rows"][0]["type"], "Images")
        self.assertEqual(data["rows"][1]["type"], "Containers")
        self.assertGreater(data["total_bytes"], 0)

    def test_docker_df_sortie_illisible_reste_affichable(self):
        def capture(command, timeout_sec=180, **options):
            command = _sans_moteur(command)
            self.commands.append(command)
            if "docker system df --format" in command:
                return 1, "template parsing error"
            if command == "docker system df":
                return 0, "docker: sortie inconnue, aucun tableau exploitable\n"
            return 1, "inattendue"

        self.backend._exec_remote_capture = capture
        data = self.backend._maintenance_docker_df()

        # Le panneau recoit toujours la meme structure, avec une erreur
        # affichable, au lieu d'une exception qui casserait le rafraichissement.
        self.assertEqual(data["mode"], "indisponible")
        self.assertEqual(data["rows"], [])
        self.assertEqual(data["total_bytes"], 0)
        self.assertEqual(data["total_label"], "0 o")
        self.assertIn("sortie inconnue", data["error"])

    def test_logs_applications_utilise_docker_logs_sans_injection(self):
        resultat = self.backend.maintenance_logs("FabBoard", "apps")

        self.assertEqual(resultat["tab"], "apps")
        self.assertEqual(resultat["container"], "fabboard")
        self.assertIn(
            "docker logs --tail 60 --timestamps fabboard",
            "\n".join(self.commands),
        )
        self.assertNotIn("restart", "\n".join(self.commands).lower())
        self.assertNotIn("prune", "\n".join(self.commands).lower())

    def test_logs_timers_utilise_journalctl_passif(self):
        resultat = self.backend.maintenance_logs("Fabtrack", "timers")

        self.assertEqual(resultat["tab"], "timers")
        commande = "\n".join(self.commands)
        self.assertIn("journalctl --no-pager -n 60", commande)
        for interdit in ("--follow", "--vacuum", "--rotate", "--cursor-file"):
            self.assertNotIn(interdit, commande)
        self.assertNotIn("docker logs", commande)

    def test_mode_local_refuse_sans_appel_distant(self):
        self.backend.state["run_mode"] = "local"
        self.assertIn("error", self.backend.maintenance_status())
        self.assertEqual(self.commands, [])

    def test_parse_backup_report_absent(self):
        self.assertIsNone(self.backend._parse_backup_report("bruit\n"))

    def test_parse_backup_report_compte_les_snapshots_mis_de_cote(self):
        etat = self.backend._parse_backup_report(
            "[report] snapshots: 2 (2 valide(s), 0 invalide(s))\n"
            "[report] mis de cote: 5 snapshot(s)\n"
            "[report] ecarte: suite-2026-12-05-092427\n"
            "[report] statut: ok\n"
        )

        self.assertEqual(etat["valid"], 2)
        self.assertEqual(etat["invalid"], 0)
        self.assertEqual(etat["quarantined"], 5)
        self.assertEqual(etat["status"], "ok")


class MaintenanceHelperReadonlyTest(unittest.TestCase):
    def test_report_snapshots_et_logs_ne_modifient_pas_env_ni_arborescence(self):
        exiger_shell_posix()
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            install = tmp_path / "install"
            backups = tmp_path / "backups"
            fake_bin = tmp_path / "bin"
            install.mkdir()
            backups.mkdir()
            fake_bin.mkdir()
            shutil.copy2(ROOT / "suite_backup.py", install / "suite_backup.py")

            # `logs` charge l'env puis appelle Docker Compose. Un faux Docker
            # local permet de tester le helper sans toucher au vrai serveur.
            app_dir = install / "Fabtrack"
            app_dir.mkdir()
            (app_dir / "docker-compose.yml").write_text(
                "services:\n  fabtrack:\n    image: test\n", encoding="utf-8"
            )
            fake_docker = fake_bin / "docker"
            fake_docker.write_text(
                "#!/bin/bash\n"
                "if [[ \"$1\" == \"compose\" && \"$2\" == \"version\" ]]; then exit 0; fi\n"
                "if [[ \"$1\" == \"compose\" ]]; then echo 'fake docker log'; exit 0; fi\n"
                "exit 0\n",
                encoding="utf-8",
            )
            fake_docker.chmod(0o755)
            env_file = tmp_path / "fabsuite-ubuntu.env"
            # CRLF + placeholder : load_env les normaliserait avec sed -i.
            # Le mode lecture seule doit les tolerer en memoire sans ecrire.
            contenu = "\n".join(
                [
                    f"INSTALL_DIR={shlex.quote(str(install))}",
                    f"FABSUITE_BACKUP_DIR={shlex.quote(str(backups))}",
                    'APPS="FabHome Fabtrack PretGo FabBoard FabInventory"',
                    'GIT_REPO_URL="https://github.com/<owner>/Fablab-Suite.git"',
                ]
            ) + "\n"
            env_file.write_bytes(contenu.replace("\n", "\r\n").encode("utf-8"))

            avant_env = env_file.read_bytes()
            avant_hash = hashlib.sha256(avant_env).hexdigest()
            avant_mtime = env_file.stat().st_mtime_ns
            avant_arbre = sorted(
                str(path.relative_to(tmp_path)) for path in tmp_path.rglob("*")
            )
            environnement = os.environ.copy()
            environnement["PATH"] = str(fake_bin) + os.pathsep + environnement.get("PATH", "")

            commandes = (
                ("report", ["report"]),
                ("snapshots", ["snapshots"]),
                ("logs", ["logs", "Fabtrack"]),
            )
            for libelle, arguments in commandes:
                resultat = subprocess.run(
                    [
                        BASH,
                        str(ROOT / "fabsuite-ubuntu.sh"),
                        *arguments,
                        "--env-file",
                        str(env_file),
                    ],
                    cwd=str(ROOT),
                    capture_output=True,
                    text=True, encoding="utf-8",
                    timeout=30,
                    env=environnement,
                )
                self.assertEqual(
                    resultat.returncode,
                    0,
                    msg=f"{libelle}: {resultat.stdout}\n{resultat.stderr}",
                )
                if libelle == "logs":
                    self.assertIn("fake docker log", resultat.stdout)

                # Verification apres CHAQUE commande : hash, mtime et
                # arborescence doivent rester strictement identiques.
                apres_env = env_file.read_bytes()
                self.assertEqual(
                    hashlib.sha256(apres_env).hexdigest(),
                    avant_hash,
                    msg=f"{libelle} a modifie le contenu de fabsuite-ubuntu.env",
                )
                self.assertEqual(
                    env_file.stat().st_mtime_ns,
                    avant_mtime,
                    msg=f"{libelle} a modifie le mtime de fabsuite-ubuntu.env",
                )
                apres_arbre = sorted(
                    str(path.relative_to(tmp_path)) for path in tmp_path.rglob("*")
                )
                self.assertEqual(
                    apres_arbre,
                    avant_arbre,
                    msg=f"{libelle} a cree ou supprime un fichier",
                )

    def test_report_env_absent_ne_cree_rien(self):
        exiger_shell_posix()
        with tempfile.TemporaryDirectory() as tmp:
            env_absent = Path(tmp) / "absent.env"
            resultat = subprocess.run(
                [
                    BASH,
                    str(ROOT / "fabsuite-ubuntu.sh"),
                    "report",
                    "--env-file",
                    str(env_absent),
                ],
                cwd=str(ROOT),
                capture_output=True,
                text=True, encoding="utf-8",
                timeout=30,
            )

            self.assertNotEqual(resultat.returncode, 0)
            self.assertFalse(env_absent.exists())


class MaintenanceMarkupTest(unittest.TestCase):
    def test_carte_est_dans_entretien_et_sans_action_destructive(self):
        html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
        debut = html.index('id="maintenanceCard"')
        fin = html.index('id="cleanupCard"', debut)
        section = html[debut:fin]

        # La refonte range l'entretien et l'espace dans la vue Entretien ;
        # la carte ne vit plus sous la phase Monitoring de l'onglet SSH.
        debut_entretien = html.index('id="view-entretien"')
        self.assertLess(debut_entretien, debut)
        self.assertLess(debut, html.index('id="view-journal"'))
        self.assertLess(debut, fin)
        self.assertIn("maintenanceRefresh", section)
        self.assertIn("Applications", section)
        self.assertIn("Timers", section)
        # La carte ne contient aucun bouton d'action : seul Rafraîchir est
        # présent, et les seules commandes sont passives.
        self.assertNotIn("data-action=", section)

    def test_etats_vides_erreurs_et_refresh_sont_presents(self):
        js = (ROOT / "web" / "js" / "app.js").read_text(encoding="utf-8")

        for texte in (
            "Aucun conteneur arrêté.",
            "Aucun snapshot valide.",
            "Docker indisponible :",
            "Journal inaccessible :",
            "Logs indisponibles :",
        ):
            self.assertIn(texte, js)

        debut = js.index("async function refreshMaintenance")
        fin = js.index("/* ─── Sync form", debut)
        refresh = js[debut:fin]
        self.assertIn("finally", refresh)
        self.assertIn("bouton.disabled = false", refresh)
        self.assertIn("refreshModeUI();", refresh)


if __name__ == "__main__":
    unittest.main()
