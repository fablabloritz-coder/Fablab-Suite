"""Alertes de sauvegarde verifiables (P46).

Payload Discord/Slack/generique, test qui n'arme pas l'anti-rebond, cible
absente, webhook en echec, mention jamais activee par defaut, calendriers des
timers et carte « Canaux d'alerte » honnete.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import fabsuite_health as health

from support_env import BASH, exiger_shell_posix


def setUpModule():
    exiger_shell_posix()


def _gui_backend():
    """Importe le backend GUI sans Eel ni paramiko (comme les autres tests)."""
    stubs = {}
    if "eel" not in sys.modules:
        eel_stub = types.ModuleType("eel")
        eel_stub.expose = lambda fonction: fonction
        stubs["eel"] = eel_stub
    if "paramiko" not in sys.modules:
        stubs["paramiko"] = types.ModuleType("paramiko")
    with mock.patch.dict(sys.modules, stubs):
        import fabsuite_ssh_gui

    return fabsuite_ssh_gui.FabSuiteBackend


class HelperAlertesTest(unittest.TestCase):
    """Le helper construit le corps attendu par Discord, Slack ou un client brut."""

    def _preparer(self, racine, lignes_env=(), http_code="204", curl_exit=0):
        installer = racine / "installer"
        installer.mkdir()
        shutil.copy2(ROOT / "fabsuite-ubuntu.sh", installer / "fabsuite-ubuntu.sh")

        faux_bin = racine / "bin"
        faux_bin.mkdir()
        payload_log = racine / "payload.log"
        (faux_bin / "curl").write_text(
            "#!/usr/bin/env bash\n"
            "corps=''\n"
            "while [[ $# -gt 0 ]]; do\n"
            "  if [[ \"$1\" == --data ]]; then corps=\"$2\"; shift 2; continue; fi\n"
            "  shift\n"
            "done\n"
            "printf '%s' \"$corps\" >> \"${FAKE_CURL_LOG}\"\n"
            "printf '%s' \"${FAKE_HTTP_CODE}\"\n"
            f"exit {curl_exit}\n",
            encoding="utf-8",
        )
        (faux_bin / "curl").chmod(0o755)

        env_file = installer / "fabsuite-ubuntu.env"
        entrees = [
            f"INSTALL_DIR={racine / 'suite'}",
            'APPS="FabHome Fabtrack PretGo FabBoard FabInventory"',
            "FLASK_SECRET_KEY=test-secret",
            f"FABSUITE_BACKUP_DIR={racine / 'backups'}",
        ]
        entrees.extend(lignes_env)
        env_file.write_text("\n".join((*entrees, "")), encoding="utf-8")

        env = os.environ.copy()
        env["PATH"] = f"{faux_bin}:{env['PATH']}"
        env["HOME"] = str(racine / "home")
        env["NON_INTERACTIVE"] = "1"
        env["FAKE_CURL_LOG"] = str(payload_log)
        env["FAKE_HTTP_CODE"] = http_code
        return installer, env_file, env, payload_log

    def _lancer(self, installer, env_file, env, action, *args):
        return subprocess.run(
            [
                BASH,
                str(installer / "fabsuite-ubuntu.sh"),
                action,
                *args,
                "--env-file",
                str(env_file),
            ],
            cwd=installer,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=90,
        )

    def test_generique_reste_le_defaut_et_garde_le_corps_historique(self):
        with tempfile.TemporaryDirectory() as tmp:
            racine = Path(tmp)
            installer, env_file, env, journal = self._preparer(
                racine,
                lignes_env=("FABSUITE_NOTIFY_WEBHOOK_URL=https://hooks.invalid/x",),
            )

            processus = self._lancer(
                installer,
                env_file,
                env,
                "notify-failure",
                "--notify-service",
                "backup",
                "--notify-code",
                "1",
            )
            sortie = processus.stdout + processus.stderr
            self.assertEqual(processus.returncode, 0, sortie)

            corps = json.loads(journal.read_text(encoding="utf-8"))
            self.assertEqual(corps["service"], "backup")
            self.assertEqual(corps["status"], "failed")
            self.assertEqual(corps["code"], 1)
            self.assertIn("planifie en echec", corps["message"])

    def test_discord_utilise_content_et_prefixe_suffixe(self):
        with tempfile.TemporaryDirectory() as tmp:
            racine = Path(tmp)
            installer, env_file, env, journal = self._preparer(
                racine,
                lignes_env=(
                    "FABSUITE_NOTIFY_WEBHOOK_URL=https://discord.com/api/webhooks/1/x",
                    "FABSUITE_NOTIFY_FORMAT=discord",
                    'FABSUITE_NOTIFY_PREFIX="[Atelier]"',
                    'FABSUITE_NOTIFY_SUFFIX="Appeler Steven."',
                    "FABSUITE_NOTIFY_MENTION=everyone",
                ),
            )

            processus = self._lancer(
                installer,
                env_file,
                env,
                "notify-failure",
                "--notify-service",
                "verify",
                "--notify-code",
                "3",
            )
            self.assertEqual(
                processus.returncode, 0, processus.stdout + processus.stderr
            )

            corps = json.loads(journal.read_text(encoding="utf-8"))
            self.assertEqual(list(corps), ["content"])
            self.assertTrue(corps["content"].startswith("@everyone [Atelier] "))
            self.assertIn("verify planifie en echec (code 3)", corps["content"])
            self.assertTrue(corps["content"].endswith(" Appeler Steven."))

    def test_slack_utilise_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            racine = Path(tmp)
            installer, env_file, env, journal = self._preparer(
                racine,
                lignes_env=(
                    "FABSUITE_NOTIFY_WEBHOOK_URL=https://hooks.slack.com/services/x",
                    "FABSUITE_NOTIFY_FORMAT=slack",
                ),
            )

            self._lancer(
                installer,
                env_file,
                env,
                "notify-failure",
                "--notify-service",
                "backup",
                "--notify-code",
                "2",
            )

            corps = json.loads(journal.read_text(encoding="utf-8"))
            self.assertEqual(list(corps), ["text"])
            self.assertIn("code 2", corps["text"])
            self.assertNotIn("@everyone", corps["text"])

    def test_slack_mentionne_avec_la_syntaxe_slack(self):
        with tempfile.TemporaryDirectory() as tmp:
            racine = Path(tmp)
            installer, env_file, env, journal = self._preparer(
                racine,
                lignes_env=(
                    "FABSUITE_NOTIFY_WEBHOOK_URL=https://hooks.slack.com/services/x",
                    "FABSUITE_NOTIFY_FORMAT=slack",
                    "FABSUITE_NOTIFY_MENTION=here",
                ),
            )
            self._lancer(
                installer,
                env_file,
                env,
                "notify-failure",
                "--notify-service",
                "backup",
                "--notify-code",
                "1",
            )
            corps = json.loads(journal.read_text(encoding="utf-8"))
            # Slack ne comprend pas @here : il exige <!here> / <!channel>.
            self.assertTrue(corps["text"].startswith("<!here> "))
            self.assertNotIn("@here", corps["text"])

    def test_generique_garde_le_json_et_ajoute_la_mention(self):
        with tempfile.TemporaryDirectory() as tmp:
            racine = Path(tmp)
            installer, env_file, env, journal = self._preparer(
                racine,
                lignes_env=(
                    "FABSUITE_NOTIFY_WEBHOOK_URL=https://hooks.invalid/x",
                    "FABSUITE_NOTIFY_MENTION=everyone",
                ),
            )
            self._lancer(
                installer,
                env_file,
                env,
                "notify-failure",
                "--notify-service",
                "backup",
                "--notify-code",
                "1",
            )
            corps = json.loads(journal.read_text(encoding="utf-8"))
            self.assertEqual(corps["service"], "backup")
            self.assertTrue(corps["message"].startswith("@everyone "))

    def test_test_envoie_un_vrai_message_sans_mention_ni_anti_rebond(self):
        with tempfile.TemporaryDirectory() as tmp:
            racine = Path(tmp)
            installer, env_file, env, journal = self._preparer(
                racine,
                lignes_env=(
                    "FABSUITE_NOTIFY_WEBHOOK_URL=https://discord.com/api/webhooks/1/x",
                    "FABSUITE_NOTIFY_FORMAT=discord",
                    "FABSUITE_NOTIFY_MENTION=everyone",
                ),
            )
            etat = racine / "backups" / "notify-backup.state"

            processus = self._lancer(installer, env_file, env, "notify-test")
            sortie = processus.stdout + processus.stderr
            self.assertEqual(processus.returncode, 0, sortie)
            self.assertIn("[notify-test] ok=1", sortie)
            self.assertIn("[notify-test] http_code=204", sortie)

            corps = journal.read_text(encoding="utf-8")
            # Un test ne doit jamais declencher de ping reel, meme configure.
            self.assertNotIn("@everyone", corps)
            self.assertIn("＠everyone", corps)
            self.assertIn("message de test", corps)
            # Et il n'arme jamais l'anti-rebond des vraies alertes.
            self.assertFalse(etat.exists())

            statut = self._lancer(installer, env_file, env, "notify-status")
            self.assertIn("[notify-status] test_ok=1", statut.stdout)
            self.assertIn("[notify-status] test_code=204", statut.stdout)

            # La vraie alerte, elle, part avec la mention configuree.
            self._lancer(
                installer,
                env_file,
                env,
                "notify-failure",
                "--notify-service",
                "backup",
                "--notify-code",
                "1",
            )
            self.assertTrue(etat.is_file())

    def test_test_sans_cible_le_dit_sans_echouer(self):
        with tempfile.TemporaryDirectory() as tmp:
            racine = Path(tmp)
            installer, env_file, env, journal = self._preparer(racine)

            processus = self._lancer(installer, env_file, env, "notify-test")
            sortie = processus.stdout + processus.stderr
            self.assertEqual(processus.returncode, 0, sortie)
            self.assertIn("[notify-test] ok=0", sortie)
            self.assertIn("Aucune cible configuree", sortie)
            self.assertFalse(journal.exists())

    def test_webhook_en_echec_donne_un_message_lisible(self):
        with tempfile.TemporaryDirectory() as tmp:
            racine = Path(tmp)
            installer, env_file, env, _journal = self._preparer(
                racine,
                lignes_env=("FABSUITE_NOTIFY_WEBHOOK_URL=https://hooks.invalid/x",),
                curl_exit=7,
            )

            processus = self._lancer(installer, env_file, env, "notify-test")
            sortie = processus.stdout + processus.stderr
            self.assertIn("[notify-test] ok=0", sortie)
            self.assertIn("curl code 7", sortie)
            self.assertIn("Impossible de joindre le webhook", sortie)

    def test_apercu_montre_la_mention_en_clair(self):
        with tempfile.TemporaryDirectory() as tmp:
            racine = Path(tmp)
            installer, env_file, env, _journal = self._preparer(
                racine,
                lignes_env=(
                    "FABSUITE_NOTIFY_WEBHOOK_URL=https://discord.com/api/webhooks/1/x",
                    "FABSUITE_NOTIFY_FORMAT=discord",
                    'FABSUITE_NOTIFY_PREFIX="[Atelier]"',
                    "FABSUITE_NOTIFY_MENTION=everyone",
                ),
            )

            processus = self._lancer(installer, env_file, env, "notify-preview")
            sortie = processus.stdout
            self.assertIn("[notify-preview] begin", sortie)
            self.assertIn("@everyone [Atelier] FabLab Suite", sortie)
            self.assertIn("[notify-preview] end", sortie)

    def test_mention_jamais_activee_par_defaut(self):
        self.assertEqual(health.normalize_notify_mention(""), "none")
        self.assertEqual(health.normalize_notify_mention("inconnue"), "none")
        self.assertEqual(health.normalize_notify_mention("everyone"), "everyone")
        self.assertEqual(health.normalize_notify_mention("@here"), "here")

        with tempfile.TemporaryDirectory() as tmp:
            racine = Path(tmp)
            installer, env_file, env, _journal = self._preparer(
                racine,
                lignes_env=("FABSUITE_NOTIFY_WEBHOOK_URL=https://hooks.invalid/x",),
            )
            statut = self._lancer(installer, env_file, env, "notify-status")
            self.assertIn("[notify-status] mention=none", statut.stdout)
            self.assertIn("[notify-status] format=generic", statut.stdout)


class CalendriersTest(unittest.TestCase):
    """Conversion et validation des heures des timers."""

    def test_format_deduit_seulement_du_vrai_hote(self):
        self.assertEqual(
            health.suggest_notify_format("https://discord.com/api/webhooks/1/x"),
            "discord",
        )
        self.assertEqual(
            health.suggest_notify_format("https://hooks.slack.com/services/x"),
            "slack",
        )
        # Un chemin qui contient le nom ne doit pas tromper le GUI.
        self.assertEqual(
            health.suggest_notify_format(
                "https://exemple.invalid/discord.com/api/webhooks/1/x"
            ),
            "generic",
        )
        self.assertEqual(
            health.suggest_notify_format("https://exemple.invalid/hooks.slack.com"),
            "generic",
        )
        self.assertEqual(health.suggest_notify_format(""), "generic")

    def test_calendrier_valide(self):
        self.assertEqual(health.calendar_for_time("03:30"), ("*-*-* 03:30:00", ""))
        self.assertEqual(health.calendar_for_time("4:05"), ("*-*-* 04:05:00", ""))
        self.assertEqual(health.calendar_for_time("23:59"), ("*-*-* 23:59:00", ""))

    def test_calendrier_invalide_refuse_en_francais(self):
        for valeur in ("", "25:00", "03:60", "3h30", "2026-12-09", "03:30:00"):
            calendrier, erreur = health.calendar_for_time(valeur)
            self.assertEqual(calendrier, "", valeur)
            self.assertIn("Heure invalide", erreur, valeur)
            self.assertIn("HH:MM", erreur, valeur)

    def test_heure_relue_et_lisible(self):
        self.assertEqual(health.time_from_calendar("*-*-* 04:30:00"), "04:30")
        self.assertEqual(health.time_from_calendar("daily"), "")
        self.assertEqual(
            health.describe_calendar("*-*-* 03:30:00"), "tous les jours à 03:30"
        )
        self.assertEqual(health.describe_calendar("daily"), "tous les jours")

    def test_prochaine_execution_systemd_humanisee(self):
        rendu = health.describe_next_run("Wed 2026-12-09 08:50:54 CET")
        self.assertIn("09/12/2026", rendu)
        self.assertIn("08:50", rendu)
        self.assertNotIn("Wed", rendu)
        self.assertEqual(health.describe_next_run(""), "")


class CarteAlertesTest(unittest.TestCase):
    """La carte « Canaux d'alerte » ne doit jamais mentir."""

    def test_discord_en_json_generique_est_signale(self):
        controle = health._check_notify(
            {
                "webhook": True,
                "email": False,
                "format": "generic",
                "webhook_kind": "discord",
                "mention": "none",
            },
            "/srv/fabsuite-ubuntu.env",
        )
        self.assertEqual(controle["state"], "attention")
        self.assertIn("Discord", controle["cause"])
        self.assertIn("400", controle["cause"])
        self.assertTrue(
            any(b.get("id") == "configure-notify" for b in controle["buttons"])
        )

    def test_dernier_test_en_echec_passe_en_attention(self):
        controle = health._check_notify(
            {
                "webhook": True,
                "email": False,
                "format": "discord",
                "webhook_kind": "discord",
                "mention": "none",
                "test_at": "2026-12-08T10:00:00",
                "test_ok": False,
                "test_code": "401",
                "test_detail": "Unauthorized",
            },
            "/srv/fabsuite-ubuntu.env",
        )
        self.assertEqual(controle["state"], "attention")
        self.assertIn("échoué", controle["cause"])
        self.assertIn("401", controle["cause"])

    def test_test_reussi_et_format_discord_est_vert(self):
        controle = health._check_notify(
            {
                "webhook": True,
                "email": True,
                "format": "discord",
                "webhook_kind": "discord",
                "mention": "here",
                "test_at": "2026-12-08T10:00:00",
                "test_ok": True,
                "test_code": "204",
            },
            "/srv/fabsuite-ubuntu.env",
        )
        self.assertEqual(controle["state"], "ok")
        self.assertIn("Discord", controle["detail"])
        self.assertIn("@here", controle["detail"])

    def test_aucune_cible_demande_une_action(self):
        controle = health._check_notify({}, "/srv/fabsuite-ubuntu.env")
        self.assertEqual(controle["state"], "attention")
        self.assertIn("Aucun canal", controle["cause"])

    def test_timer_affiche_le_calendrier_reel(self):
        controle = health._check_timer(
            "backup",
            "Sauvegarde planifiée",
            {
                "installed": True,
                "active": "active",
                "enabled": "enabled",
                "calendar": "*-*-* 04:30:00",
                "randomized": "30min",
                "next": "Wed 2026-12-09 05:00:00 CET",
            },
            "install-backup-timer",
            "Installer le timer",
            "Aucune sauvegarde automatique.",
        )
        self.assertEqual(controle["state"], "ok")
        self.assertIn("tous les jours à 04:30", controle["detail"])
        self.assertIn("30min", controle["detail"])
        self.assertNotIn("Wed", controle["detail"])


class ParseursGuiTest(unittest.TestCase):
    """Le GUI expose les nouveaux champs sans reimplementer le helper."""

    def test_notify_status_parse_format_test_et_mention(self):
        backend = _gui_backend()
        sortie = "\n".join(
            [
                "[notify-status] backup_dir=/backups",
                "[notify-status] webhook=configured",
                "[notify-status] email=absent",
                "[notify-status] format=discord",
                "[notify-status] webhook_kind=discord",
                "[notify-status] mention=everyone",
                "[notify-status] prefix=[Atelier]",
                "[notify-status] suffix=Fin",
                "[notify-status] test_at=2026-12-08T10:00:00",
                "[notify-status] test_ok=0",
                "[notify-status] test_code=400",
                "[notify-status] test_detail=Bad Request",
            ]
        )
        etat = backend._parse_notify_status(sortie)
        self.assertEqual(etat["format"], "discord")
        self.assertEqual(etat["webhook_kind"], "discord")
        self.assertEqual(etat["mention"], "everyone")
        self.assertEqual(etat["prefix"], "[Atelier]")
        self.assertFalse(etat["test_ok"])
        self.assertEqual(etat["test_code"], "400")

    def test_timer_status_parse_calendar_et_randomized(self):
        backend = _gui_backend()
        sortie = "\n".join(
            [
                "[backup-timer] installed=1",
                "[backup-timer] calendar=*-*-* 03:30:00",
                "[backup-timer] randomized=30min",
                "[backup-timer] next=Wed 2026-12-09 08:50:54 CET",
            ]
        )
        etat = backend._parse_timer_status(sortie, "[backup-timer] ")
        self.assertEqual(etat["calendar"], "*-*-* 03:30:00")
        self.assertEqual(etat["randomized"], "30min")

    def test_apercu_parse_entre_les_marqueurs(self):
        backend = _gui_backend()
        sortie = "\n".join(
            [
                "[notify-preview] format=slack",
                "[notify-preview] mention=none",
                "[notify-preview] begin",
                "FabLab Suite : la sauvegarde planifiee a echoue",
                "[notify-preview] end",
                "[notify-preview] format=ignored",
            ]
        )
        apercu = backend._parse_notify_preview(sortie)
        self.assertEqual(apercu["format"], "slack")
        self.assertEqual(apercu["mention"], "none")
        self.assertEqual(
            apercu["text"], "FabLab Suite : la sauvegarde planifiee a echoue"
        )


if __name__ == "__main__":
    unittest.main()
