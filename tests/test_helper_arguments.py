"""P43 — formes d'arguments acceptées par le helper, des deux côtés.

Le GUI et `fabsuite-ubuntu.sh` peuvent être désynchronisés (script en cache,
helper uploadé, ancienne copie restée sur le serveur). Ces tests figent le
contrat : le GUI envoie la forme à deux tokens, le parseur accepte aussi
`--flag=valeur`, et un argument refusé ne produit jamais de sortie brute.
"""

from __future__ import annotations

import re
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

from support_env import BASH

SCRIPT = ROOT / "fabsuite-ubuntu.sh"


def _run_parser(action, app_name, extra_args):
    """Lance le vrai parseur bash puis s'arrête sur --help, sans action."""
    commande = [BASH, str(SCRIPT), action]
    if app_name:
        commande.append(app_name)
    commande.extend(extra_args)
    commande.append("--help")
    return subprocess.run(commande, capture_output=True, text=True, timeout=30)


class GuiQuarantineArgumentsTest(unittest.TestCase):
    def setUp(self):
        self.backend = fabsuite_ssh_gui.FabSuiteBackend()
        self.backend.state["remote_dir"] = "/opt/fabsuite"
        self.backend.state["repo_url"] = fabsuite_ssh_gui.DEFAULT_MONOREPO_URL
        self.appels = []
        self.alertes = []
        self.backend._require_connection = lambda: None
        self.backend._exec_action_recente = (
            lambda action, extra_args=None, timeout_sec=None: (
                self.appels.append((action, list(extra_args or [])))
                or (0, "[quarantine] deplace=suite-2026-12-07-211238")
            )
        )
        self.backend._show_alert = lambda titre, message: self.alertes.append(
            (titre, message)
        )
        self.backend._log = lambda message: None
        for nom in (
            "_request_verify_state_refresh",
            "_request_backup_state_refresh",
            "_request_notify_state_refresh",
        ):
            setattr(self.backend, nom, lambda: None)

    def test_quarantine_envoie_deux_tokens_par_nom(self):
        self.backend._quarantine_worker(
            ["suite-2026-12-07-211238", "suite-2026-12-05-154848"]
        )

        self.assertEqual(len(self.appels), 1)
        action, extra = self.appels[0]
        self.assertEqual(action, "quarantine")
        self.assertEqual(
            extra,
            [
                "--confirm",
                "--name",
                "suite-2026-12-07-211238",
                "--name",
                "suite-2026-12-05-154848",
            ],
        )
        self.assertFalse(any("=" in jeton for jeton in extra))

    def test_quarantine_sans_nom_garde_la_forme_actuelle(self):
        self.backend._quarantine_worker([])
        self.assertEqual(self.appels[0][1], ["--confirm"])


class GuiHelperArgumentsTest(unittest.TestCase):
    """Chaque forme envoyée par le GUI est acceptée par le parseur réel."""

    # Table auditée : action, application éventuelle, arguments.
    CAS = [
        ("prepare-host", None, []),
        ("audit", None, []),
        ("cleanup-safe", None, ["--confirm"]),
        ("repair-env", None, ["--env-file", "/home/steven/fabsuite-ubuntu.env"]),
        ("check-data-safety", None, []),
        ("backup", None, []),
        ("restore", None, ["--snapshot", "/home/steven/backup-fabsuite/suite-1"]),
        (
            "restore",
            None,
            [
                "--snapshot",
                "/home/steven/backup-fabsuite/suite-1",
                "--dest",
                "/home/steven/staging",
                "--source",
                "PretGo/data",
            ],
        ),
        ("snapshots", None, []),
        ("volumes", None, ["--snapshot", "/home/steven/backup-fabsuite/suite-1"]),
        ("verify", None, ["--all", "--manual"]),
        ("copy-offsite", None, ["--dest", "/media/sauvegardes"]),
        ("drill", None, []),
        ("report", None, ["--dest", "/home/steven/backup-fabsuite"]),
        ("quarantine", None, ["--inventory"]),
        (
            "quarantine",
            None,
            [
                "--confirm",
                "--name",
                "suite-2026-12-07-211238",
                "--name",
                "suite-2026-12-05-154848",
            ],
        ),
        ("stale", None, ["--dest", "/home/steven/backup-fabsuite", "--max-age-days", "7"]),
        ("install-verify-timer", None, []),
        ("verify-timer-status", None, []),
        ("disable-verify-timer", None, []),
        ("install-backup-timer", None, []),
        ("backup-timer-status", None, []),
        ("disable-backup-timer", None, []),
        ("entretien-analyse", None, []),
        ("entretien-appliquer", None, []),
        ("install-maintenance-timer", None, []),
        ("maintenance-timer-status", None, []),
        ("clear-markers", None, []),
        (
            "notify-failure",
            None,
            ["--notify-service", "backup", "--notify-code", "2"],
        ),
        ("notify-reset", None, ["--notify-service", "backup"]),
        ("notify-status", None, []),
        ("notify-test", None, []),
        (
            # Selection affichee dans la modale, URL par stdin (secret).
            "notify-test",
            None,
            [
                "--format",
                "discord",
                "--mention",
                "none",
                "--prefix",
                "",
                "--suffix",
                "",
                "--webhook-stdin",
            ],
        ),
        ("notify-preview", None, []),
        (
            "notify-preview",
            None,
            [
                "--format=discord",
                "--mention=none",
                "--prefix=",
                "--suffix=",
            ],
        ),
        ("reset-password", None, ["--confirm", "--generate"]),
        ("reset-password", None, ["--confirm", "--password-stdin"]),
        ("reset-suite-admin", None, ["--confirm", "--generate"]),
        ("keycloak-status", None, []),
        ("keycloak-install", None, []),
        ("keycloak-reinstall", None, []),
        ("keycloak-start", None, []),
        ("keycloak-stop", None, []),
        ("keycloak-repair", None, []),
        ("keycloak-reset-password", None, []),
        ("keycloak-backup", None, []),
        ("keycloak-restore", None, []),
        ("keycloak-update", None, ["--version", "26.0"]),
        ("keycloak-logs", None, []),
        (
            "keycloak-external",
            None,
            [
                "--url", "https://kc.exemple.org",
                "--realm", "fabsuite",
                "--client-id", "fabhome",
                "--secret-stdin",
            ],
        ),
        ("install", None, []),
        ("bootstrap", None, []),
        ("update", None, []),
        ("start", None, []),
        ("stop", None, []),
        ("restart", None, []),
        ("status", None, []),
        ("logs", "Fabtrack", []),
        ("help", None, []),
    ]

    def test_toutes_les_formes_du_gui_sont_acceptees(self):
        for action, app_name, extra in self.CAS:
            with self.subTest(action=action, extra=extra):
                arguments = fabsuite_ssh_gui.helper_arguments(
                    action, app_name=app_name, extra_args=extra
                )
                resultat = _run_parser(
                    arguments[0], None, arguments[1:]
                )
                self.assertEqual(
                    resultat.returncode,
                    0,
                    f"{action} refusé : {resultat.stderr or resultat.stdout}",
                )
                self.assertNotIn("unknown argument", resultat.stderr)

    def test_les_deux_formes_sont_acceptees_par_le_parseur(self):
        # Deux noms : avec un seul `--name=`, l'ancien parseur l'avalait
        # silencieusement comme nom d'application et sortait en 0.
        for forme in (
            [
                "--confirm",
                "--name",
                "suite-2026-12-07-211238",
                "--name",
                "suite-2026-12-05-154848",
            ],
            [
                "--confirm",
                "--name=suite-2026-12-07-211238",
                "--name=suite-2026-12-05-154848",
            ],
        ):
            with self.subTest(forme=forme):
                resultat = _run_parser("quarantine", None, forme)
                self.assertEqual(resultat.returncode, 0, resultat.stderr)
                self.assertNotIn("unknown argument", resultat.stderr)

    def test_version_livree_remplace_celle_du_serveur(self):
        # Le lanceur compare HELPER_VERSION du cache a celui du serveur : la
        # version livree doit etre plus recente que la v39 restee sur le serveur
        # de Steven, pour qu'il renvoie tout seul le script corrige.
        texte = SCRIPT.read_text(encoding="utf-8")
        trouve = re.search(r'^HELPER_VERSION="([^"]+)"', texte, re.MULTILINE)
        self.assertIsNotNone(trouve)
        locale = trouve.group(1)
        comparer = fabsuite_ssh_gui.FabSuiteBackend._helper_version_obsolete

        self.assertTrue(
            comparer("2026-12-14-correctifs-agent-v39", locale),
            f"{locale} doit remplacer la v39 du serveur",
        )
        self.assertFalse(comparer(locale, locale))


class GuiExecActionRecenteTest(unittest.TestCase):
    def test_argument_inconnu_apres_relance_nomme_l_argument(self):
        backend = fabsuite_ssh_gui.FabSuiteBackend()
        backend.state["remote_dir"] = "/opt/fabsuite"
        sortie = (
            "[helper] version=2026-12-08-alertes-verifiables-v28 "
            "action=quarantine\n"
            "ERROR: unknown argument '--name=suite-2026-12-05-154848'\n"
        )
        backend._ensure_remote_helper_ready = lambda: "/opt/fabsuite"
        backend._exec_remote_capture = lambda *args, **kwargs: (1, sortie)
        backend._upload_helper_script_only = lambda *args, **kwargs: None
        backend._log = lambda message: None

        with self.assertRaises(fabsuite_ssh_gui.ArgumentHelperRefuse) as contexte:
            backend._exec_action_recente(
                "quarantine", extra_args=["--name=suite-2026-12-05-154848"]
            )

        self.assertEqual(
            contexte.exception.argument, "--name=suite-2026-12-05-154848"
        )
        message = str(contexte.exception)
        self.assertIn("mise de côté des snapshots invalides", message)
        self.assertIn("--name=suite-2026-12-05-154848", message)
        self.assertNotIn("ERROR:", message)


class GuiArgumentRefuseMessageTest(unittest.TestCase):
    def test_message_francais_nomme_action_et_argument(self):
        backend = fabsuite_ssh_gui.FabSuiteBackend()
        alertes = []
        backend._show_alert = lambda titre, message: alertes.append(
            (titre, message)
        )
        backend._run_async = lambda label, cible: cible()
        backend._require_connection = lambda: None
        backend._exec_action_recente = lambda *args, **kwargs: (_ for _ in ()).throw(
            fabsuite_ssh_gui.ArgumentHelperRefuse(
                "quarantine", "--name=suite-2026-12-05-154848"
            )
        )
        backend._log = lambda message: None

        with self.assertRaises(RuntimeError):
            backend._quarantine_worker(["suite-2026-12-05-154848"])

        self.assertTrue(alertes)
        titre, message = alertes[0]
        self.assertIn("Mise de cote", titre)
        self.assertIn("mise de côté des snapshots invalides", message)
        self.assertIn("--name=suite-2026-12-05-154848", message)
        self.assertIn("Upload fichiers", message)
        self.assertNotIn("ERROR:", message)
        self.assertIn("Rien n'a été déplacé", message)


FAKE_BACKUP = '''\
import os
import shutil
import sys


def deplacer_snapshots_invalides(*args, **kwargs):
    return []


def main():
    args = sys.argv[2:]
    dest = ""
    names = []
    confirm = False
    i = 0
    while i < len(args):
        if args[i] == "--dest" and i + 1 < len(args):
            dest = args[i + 1]
            i += 2
        elif args[i] == "--name" and i + 1 < len(args):
            names.append(args[i + 1])
            i += 2
        elif args[i] == "--confirm":
            confirm = True
            i += 1
        else:
            raise SystemExit("fake: argument inattendu " + args[i])
    if not confirm:
        raise SystemExit("fake: confirmation absente")
    invalides = os.path.join(dest, "invalides")
    os.makedirs(invalides, exist_ok=True)
    for name in names:
        source = os.path.join(dest, name)
        cible = os.path.join(invalides, name)
        if not os.path.isdir(source):
            raise SystemExit("fake: snapshot absent " + source)
        shutil.move(source, cible)
        print("[quarantine] deplace=" + name)


main()
'''


class BashQuarantineMoveTest(unittest.TestCase):
    """Le vrai parseur déplace le snapshot, avec les deux écritures."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="p43-helper-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.script = self.tmp / "fabsuite-ubuntu.sh"
        shutil.copy2(SCRIPT, self.script)
        (self.tmp / "suite_backup.py").write_text(FAKE_BACKUP, encoding="utf-8")

    NOMS = ("suite-2026-12-07-211238", "suite-2026-12-05-154848")

    def _root_avec_snapshots(self, racine_nom):
        racine = self.tmp / racine_nom
        snapshots = []
        for nom in self.NOMS:
            snapshot = racine / nom
            snapshot.mkdir(parents=True)
            (snapshot / "snapshot.ok").write_text("ok", encoding="utf-8")
            snapshots.append(snapshot)
        return racine, snapshots

    def _quarantine(self, racine, arguments):
        return subprocess.run(
            [BASH, str(self.script), "quarantine", "--dest", str(racine)]
            + list(arguments),
            capture_output=True,
            text=True,
            timeout=30,
        )

    def _verifier_deplaces(self, racine, snapshots, resultat):
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        for snapshot in snapshots:
            self.assertFalse(snapshot.exists())
            self.assertTrue((racine / "invalides" / snapshot.name).is_dir())

    def test_deux_tokens_deplacent_les_snapshots(self):
        racine, snapshots = self._root_avec_snapshots("deux-tokens")
        arguments = ["--confirm"]
        for nom in self.NOMS:
            arguments.extend(["--name", nom])
        resultat = self._quarantine(racine, arguments)
        self._verifier_deplaces(racine, snapshots, resultat)

    def test_forme_egale_deplace_les_memes_snapshots(self):
        """Reproduit l'échec réel : deux `--name=valeur` refusés avant P43."""
        racine, snapshots = self._root_avec_snapshots("forme-egale")
        resultat = self._quarantine(
            racine,
            ["--confirm"] + [f"--name={nom}" for nom in self.NOMS],
        )
        self._verifier_deplaces(racine, snapshots, resultat)

    def test_forme_egale_un_seul_nom_ne_disparait_pas_dans_l_action(self):
        """Un seul `--name=valeur` était avalé comme nom d'action, sans erreur."""
        racine, snapshots = self._root_avec_snapshots("forme-egale-un-nom")
        resultat = self._quarantine(
            racine, ["--confirm", f"--name={snapshots[0].name}"]
        )
        self._verifier_deplaces(racine, snapshots[:1], resultat)


if __name__ == "__main__":
    unittest.main()
