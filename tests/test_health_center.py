"""Tests du journal de sante (centre de controle) et de ses actions.

Chaque cas de blocage verifie trois choses : la cause est nommee, l'action
exacte est proposee, et un bouton permet de la declencher depuis le GUI. Un
etat sain rend « ok » et n'affiche aucun blocage.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unicodedata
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

import fabsuite_fiche
import fabsuite_ssh_gui
from fabsuite_health import (
    APP_CONTAINERS,
    build_health_report,
    parse_env,
)


def _normalise(texte):
    """Compare les messages sans dependre des accents."""
    decompose = unicodedata.normalize("NFKD", str(texte or "").lower())
    return "".join(c for c in decompose if not unicodedata.combining(c))


def _conteneur(nom, etat="running", statut="Up 2 hours (healthy)"):
    return {"name": nom, "state": etat, "status": statut, "image": nom + ":latest"}


def _conteneurs_sains():
    return [
        _conteneur("fabhome"),
        _conteneur("fabtrack"),
        _conteneur("pretgo"),
        _conteneur("fabboard"),
        _conteneur("fabinventory"),
    ]


def _fiche_saine():
    return fabsuite_fiche.construire_fiche(
        {"DOCKER_HOST": "unix:///run/snap.docker/docker.sock"},
        "/opt/fabsuite",
        "stable",
        maintenant="2026-12-26T20:00:00+00:00",
    )


def _backup_sain():
    return {
        "snapshots": 3,
        "valid": 3,
        "invalid": 0,
        "last": "/backup/suite-2026-12-07-120000",
        "age_days": 0.2,
        "stale": "0",
    }


def _timer(installe=True, etat="active (waiting)", active=True):
    return {
        "installed": installe,
        "active": etat if active else "inactive (dead)",
        "enabled": "enabled" if installe else "disabled",
        "next": "lun. 2026-12-08 03:00:00 CET" if active else "",
        "marker": "",
    }


def _notify(webhook=True, email=False):
    return {
        "backup_dir": "/backup",
        "webhook": webhook,
        "email": email,
        "backup": {"state": "", "present": False, "symlink": False, "alert_at": ""},
        "verify": {"state": "", "present": False, "symlink": False, "alert_at": ""},
    }


def _apps_sains():
    # Reponse reelle de FabHome : il heberge les sources mais ne s'enregistre
    # pas lui-meme, donc quatre entrees seulement.
    return [
        {"app_id": "fabtrack", "name": "Fabtrack", "url": "http://srv:5555", "status": "running"},
        {"app_id": "pretgo", "name": "PretGo", "url": "http://srv:5000", "status": "running"},
        {"app_id": "fabboard", "name": "FabBoard", "url": "http://srv:5580", "status": "running"},
        {"app_id": "fabinventory", "name": "FabInventory", "url": "http://srv:5590", "status": "running"},
    ]


def _rapport(**surcharges):
    arguments = dict(
        env_text="FABSUITE_OIDC_ENABLED=0\n",
        env_file="/opt/fabsuite/fabsuite-ubuntu.env",
        containers=_conteneurs_sains(),
        backup=_backup_sain(),
        backup_timer=_timer(),
        verify_timer=_timer(),
        notify=_notify(),
        apps=_apps_sains(),
        pretgo_logs="pretgo demarre, aucun refus",
        icons_count=8,
    )
    arguments.update(surcharges)
    return build_health_report(**arguments)


def _controle(rapport, ident):
    return next(c for c in rapport["checks"] if c["id"] == ident)


class OffsiteHealthTest(unittest.TestCase):
    """« le serveur sauvegarde » et « une copie existe hors du serveur » sont
    deux controles distincts : la carte Sante doit le montrer."""

    def _offsite(self, state, jours=None, at="2026-12-05T10:00:00+01:00"):
        return {
            "dest": "E:\\\\copies",
            "snapshot": "suite-2026-12-05-100000",
            "freshness": {
                "state": state,
                "jours": jours,
                "at": at,
                "snapshot": "suite-2026-12-05-100000" if at else "",
            },
            "task": {"available": True, "installed": True},
        }

    def test_copie_recente_verte_et_controle_distinct(self):
        rapport = _rapport(offsite=self._offsite("ok", jours=3))
        controle = _controle(rapport, "offsite")
        self.assertEqual(controle["state"], "ok")
        self.assertEqual(controle["label"], "Copie hors-site")
        self.assertIn("suite-2026-12-05-100000", controle["detail"])
        # La sauvegarde du serveur reste un controle a part, toujours vert ici.
        self.assertEqual(_controle(rapport, "backup")["state"], "ok")

    def test_copie_ancienne_jaune_avec_bouton(self):
        rapport = _rapport(offsite=self._offsite("attention", jours=12))
        controle = _controle(rapport, "offsite")
        self.assertEqual(controle["state"], "attention")
        self.assertIn("le serveur sauvegarde", controle["cause"].lower())
        boutons = [bouton["id"] for bouton in controle["buttons"]]
        self.assertIn("pull-offsite", boutons)

    def test_absence_de_copie_orange_sans_blocage(self):
        rapport = _rapport(
            offsite={"dest": "", "freshness": {"state": "blocked", "at": ""}}
        )
        controle = _controle(rapport, "offsite")
        self.assertEqual(controle["state"], "attention")
        self.assertIn("rien n'a encore quitte le serveur", _normalise(controle["cause"]))
        self.assertIn("Copie hors-site", controle["action"])
        boutons = [bouton["id"] for bouton in controle["buttons"]]
        self.assertIn("pull-offsite", boutons)
        self.assertIn("choose-offsite-dir", boutons)
        self.assertIn("disable-offsite-task", boutons)
        self.assert_in_la_carte(controle)
        # La copie hors-site ne doit jamais bloquer la mise a jour.
        self.assertNotEqual(rapport["state"], "blocked")
        self.assertIn("aucun blocage", rapport["summary"])

    def test_trop_ancienne_orange_sans_blocage(self):
        rapport = _rapport(offsite=self._offsite("blocked", jours=45))
        controle = _controle(rapport, "offsite")
        self.assertEqual(controle["state"], "attention")
        self.assertIn("45", controle["cause"])
        self.assert_in_la_carte(controle)
        self.assertNotEqual(rapport["state"], "blocked")

    def assert_in_la_carte(self, controle):
        texte = _normalise(controle["cause"] + " " + controle["action"])
        self.assertIn("n'empeche ni la mise a jour ni l'installation", texte)
        self.assertIn("seule la securite des donnees", texte)

    def test_sans_lecture_locale_pas_de_controle_ajoute(self):
        rapport = _rapport()
        self.assertNotIn("offsite", [c["id"] for c in rapport["checks"]])


class HealthReportCasesTest(unittest.TestCase):
    def assert_blocage(self, controle, cause, action, bouton):
        self.assertEqual(controle["state"], "blocked", controle)
        self.assertIn(_normalise(cause), _normalise(controle["cause"]))
        self.assertIn(_normalise(action), _normalise(controle["action"]))
        self.assertTrue(controle["buttons"], "un blocage doit proposer un bouton")
        self.assertIn(bouton, [b["id"] for b in controle["buttons"]])

    def test_etat_sain_affiche_ok(self):
        rapport = _rapport()

        self.assertEqual(rapport["state"], "ok")
        self.assertIn("ok", rapport["summary"].lower())
        for controle in rapport["checks"]:
            self.assertIn(controle["state"], ("ok", "info"), controle)
            if controle["state"] == "blocked":
                self.fail(f"aucun blocage attendu : {controle['id']}")

    def test_sauvegarde_invalide_propose_relancer_et_derogation(self):
        rapport = _rapport(
            backup={
                "snapshots": 0,
                "valid": 0,
                "invalid": 0,
                "last": "",
                "age_days": None,
                "stale": "",
            }
        )
        controle = _controle(rapport, "backup")

        self.assert_blocage(
            controle,
            "Aucun snapshot valide",
            "Relancer la sauvegarde",
            "backup",
        )
        self.assertIn("update-no-backup", [b["id"] for b in controle["buttons"]])
        derogation = next(b for b in controle["buttons"] if b["id"] == "update-no-backup")
        self.assertTrue(derogation["danger"])
        self.assertIn("confirmation", derogation["confirm"].lower())
        self.assertIn("jamais", derogation["confirm"].lower())
        self.assertEqual(rapport["state"], "blocked")

    def test_sauvegarde_illisible_dit_cause_et_verification(self):
        controle = _controle(_rapport(backup={"error": "helper ancien"}), "backup")

        self.assert_blocage(
            controle,
            "rapport de sauvegarde",
            "Verifier les snapshots",
            "verify",
        )
        self.assertIn("refresh", [b["id"] for b in controle["buttons"]])

    def test_conteneur_arrete_nomme_lequel_et_propose_relancer(self):
        conteneurs = _conteneurs_sains()
        conteneurs[1] = _conteneur("fabsuite-fabtrack-1", "exited", "Exited (1) 5 minutes ago")
        controle = _controle(_rapport(containers=conteneurs), "container-fabtrack")

        self.assert_blocage(controle, "fabtrack", "Redémarrer", "restart-container")
        bouton = next(b for b in controle["buttons"] if b["id"] == "restart-container")
        self.assertEqual(bouton["arg"], "fabsuite-fabtrack-1")
        self.assertIn("n'est pas demarre", _normalise(controle["cause"]))

    def test_conteneur_unhealthy_propose_relancer(self):
        conteneurs = _conteneurs_sains()
        conteneurs[2] = _conteneur("pretgo", "running", "Up 3 minutes (unhealthy)")
        controle = _controle(_rapport(containers=conteneurs), "container-pretgo")

        self.assert_blocage(controle, "unhealthy", "Redémarrer", "restart-container")

    def test_conteneurs_illisibles_ne_deviennent_pas_absents(self):
        controle = _controle(
            _rapport(containers=[], containers_error="docker ps a echoue"), "containers"
        )

        self.assertEqual(controle["state"], "blocked")
        self.assertIn("docker", controle["cause"].lower())
        self.assertIn("audit serveur", [b["label"].lower() for b in controle["buttons"]])

    def test_configuration_oidc_manquante_nomme_la_variable_et_ou_la_mettre(self):
        env = "FABSUITE_OIDC_ENABLED=1\nFABSUITE_OIDC_ISSUER=https://auth.exemple.org\n"
        controle = _controle(_rapport(env_text=env), "config-oidc")

        self.assert_blocage(
            controle,
            "FABHOME_OIDC_CLIENT_SECRET",
            "fabsuite-ubuntu.env",
            "configure-oidc",
        )
        self.assertIn("section SSO", controle["action"])

    def test_configuration_oidc_illisible_propose_reparer(self):
        controle = _controle(
            _rapport(env_text="", env_error="Permission denied"), "config-oidc"
        )

        self.assertEqual(controle["state"], "attention")
        self.assertIn("Permission denied", controle["cause"])
        self.assertIn("reparer l'environnement", [b["label"].lower() for b in controle["buttons"]])

    def test_droits_pronote_nomment_le_droit_et_qui_le_donne(self):
        import os
        from unittest import mock
        # Ligne reellement ecrite par PretGo (le message d'interface, lui,
        # n'est jamais journalise).
        logs = (
            "2026-12-07 08:12:03 [WARN] Annuaire Pronote : lecture des classes "
            "refusée : HTTP 403 Forbidden"
        )
        controle = _controle(
            _rapport(
                env_text=(
                    "FABSUITE_OIDC_ENABLED=0\n"
                    "FABSUITE_PRONOTE_ENABLED=1\n"
                ),
                pretgo_logs=logs,
            ),
            "rights",
        )

        self.assert_blocage(
            controle,
            "droit",
            "administrateur Pronote",
            "open-pretgo",
        )
        self.assertIn("consultation des eleves", _normalise(controle["cause"]))

    def test_pronote_masque_par_defaut_dans_le_journal_de_sante(self):
        from unittest import mock
        with mock.patch.dict(os.environ, {"FABSUITE_PRONOTE_ENABLED": "0"}):
            rapport = _rapport(
                pretgo_logs=(
                    "Annuaire Pronote : lecture des classes refusée : HTTP 403 "
                    "Pronote n'est pas configure"
                )
            )
        self.assertNotIn("pronote", json.dumps(rapport["checks"]).lower())

    def test_pronote_suit_le_fichier_env_du_serveur(self):
        from unittest import mock
        with mock.patch.dict(os.environ, {"FABSUITE_PRONOTE_ENABLED": "1"}):
            rapport = _rapport(
                env_text=(
                    "FABSUITE_OIDC_ENABLED=0\n"
                    "FABSUITE_PRONOTE_ENABLED=0\n"
                ),
                pretgo_logs="Annuaire Pronote : lecture des classes refusée",
            )
        self.assertNotIn("pronote", json.dumps(rapport["checks"]).lower())

    def test_pronote_non_configure_dit_ou_le_renseigner(self):
        controle = _controle(
            _rapport(
                env_text=(
                    "FABSUITE_OIDC_ENABLED=0\n"
                    "FABSUITE_PRONOTE_ENABLED=1\n"
                ),
                pretgo_logs="Pronote n'est pas configure dans PretGo.",
            ),
            "rights",
        )

        self.assert_blocage(controle, "n'est pas configure", "Ouvrir la connexion Pronote", "open-pretgo")

    def test_timer_absent_dit_la_consequence_et_propose_installation(self):
        controle = _controle(_rapport(backup_timer=_timer(installe=False, active=False)), "timer-backup")

        self.assertEqual(controle["state"], "attention")
        self.assertIn("aucun timer installe", _normalise(controle["cause"]))
        self.assertIn("sauvegarde automatique", controle["cause"].lower())
        self.assertIn("Installer le timer de sauvegarde", controle["action"])
        self.assertEqual(controle["buttons"][0]["id"], "install-backup-timer")

    def test_timer_desactive_au_demarrage_propose_reactiver(self):
        timer = _timer()
        timer["enabled"] = "disabled"
        controle = _controle(_rapport(verify_timer=timer), "timer-verify")

        self.assertEqual(controle["state"], "attention")
        self.assertIn("desactive au demarrage", _normalise(controle["cause"]))
        self.assertEqual(controle["buttons"][0]["label"], "Réactiver le timer")

    def test_aucun_canal_alerte_dit_silence_et_propose_configuration(self):
        controle = _controle(_rapport(notify=_notify(webhook=False, email=False)), "notify")

        self.assertEqual(controle["state"], "attention")
        self.assertIn("aucun canal d'alerte", controle["cause"].lower())
        self.assertIn("silencieux", controle["cause"].lower())
        self.assertIn("Configurer", controle["action"])
        self.assertEqual(controle["buttons"][0]["id"], "configure-notify")

    def test_sources_vides_nomme_les_absentes_et_reenregistre(self):
        controle = _controle(_rapport(apps=[], apps_error=""), "sources")

        self.assert_blocage(controle, "FabBoard", "Réenregistrer", "register-apps")
        self.assertIn("open-fabhome", [b["id"] for b in controle["buttons"]])

    def test_quatre_sources_reelles_suffisent_pour_etre_ok(self):
        # FabHome n'est pas une source de lui-meme : l'exiger rendrait tout
        # serveur sain definitivement bloquant.
        controle = _controle(_rapport(apps=_apps_sains()), "sources")

        self.assertEqual(controle["state"], "ok", controle)

    def test_source_absente_parmi_plusieurs_est_nommee(self):
        apps = [a for a in _apps_sains() if a["app_id"] != "fabboard"]
        controle = _controle(_rapport(apps=apps), "sources")

        self.assert_blocage(controle, "FabBoard", "Réenregistrer", "register-apps")
        self.assertNotIn("Fabtrack", controle["cause"])
        self.assertNotIn("FabTrack", controle["cause"])

    def test_timer_installe_mais_inactif_n_est_pas_ok(self):
        timer = _timer()
        timer["active"] = "inactive (dead)"
        controle = _controle(_rapport(backup_timer=timer), "timer-backup")

        self.assertEqual(controle["state"], "attention")
        self.assertIn("inactif", _normalise(controle["cause"]))
        self.assertEqual(controle["buttons"][0]["id"], "install-backup-timer")

    def test_snapshots_invalides_restent_une_attention_avec_les_deux_issues(self):
        backup = _backup_sain()
        backup["invalid"] = 1
        backup["valid"] = 2
        backup["status"] = "ATTENTION"
        controle = _controle(_rapport(backup=backup), "backup")

        self.assertEqual(controle["state"], "attention")
        ids = [b["id"] for b in controle["buttons"]]
        self.assertIn("quarantine", ids)
        self.assertIn("backup", ids)
        self.assertIn("verify", ids)
        self.assertIn("update-no-backup", ids)
        self.assertIn("Mettre de côté", controle["action"])

    def test_snapshots_mis_de_cote_ne_degradent_plus_la_sante(self):
        backup = _backup_sain()
        backup["invalid"] = 0
        backup["valid"] = 2
        backup["quarantined"] = 5
        controle = _controle(_rapport(backup=backup), "backup")

        self.assertEqual(controle["state"], "ok")
        self.assertIn("mis de côté", controle["detail"])

    def test_sauvegardes_en_echec_bloquent_et_proposent_les_deux_issues(self):
        backup = _backup_sain()
        backup["broken_since"] = "2026-12-06T03:00:00"
        backup["status"] = "ATTENTION"
        controle = _controle(_rapport(backup=backup), "backup")

        self.assertEqual(controle["state"], "blocked")
        self.assertIn("2026-12-06", controle["cause"])
        ids = [b["id"] for b in controle["buttons"]]
        self.assertIn("backup", ids)
        self.assertIn("update-no-backup", ids)
        self.assertTrue(
            next(b for b in controle["buttons"] if b["id"] == "update-no-backup")[
                "danger"
            ]
        )

    def test_sources_injoignables_nommees(self):
        apps = _apps_sains()
        apps[0]["status"] = "error"
        controle = _controle(_rapport(apps=apps), "sources")

        self.assertEqual(controle["state"], "attention")
        self.assertIn("FabTrack", controle["cause"])

    def test_icones_vides_sont_une_information_pas_une_panne(self):
        rapport = _rapport(icons_count=0)
        controle = _controle(rapport, "resources")

        self.assertEqual(controle["state"], "info")
        self.assertIn("pas une panne", controle["detail"])
        self.assertFalse(controle["buttons"])
        self.assertNotEqual(rapport["state"], "blocked")

    def test_tous_les_blocages_ont_un_bouton(self):
        rapport = _rapport(
            backup={"error": "illisible"},
            backup_timer=_timer(installe=False, active=False),
            notify=_notify(webhook=False, email=False),
            env_text="FABSUITE_OIDC_ENABLED=1\n",
            apps=[],
            pretgo_logs="droits insuffisants",
            containers=[],
        )
        bloques = [c for c in rapport["checks"] if c["state"] == "blocked"]
        self.assertTrue(bloques)
        for controle in bloques:
            self.assertTrue(controle["buttons"], controle["id"])
            self.assertTrue(controle["cause"], controle["id"])
            self.assertTrue(controle["action"], controle["id"])


class HealthBackendTest(unittest.TestCase):
    ENV = "\n".join(
        [
            "FABSUITE_OIDC_ENABLED=1",
            "FABSUITE_OIDC_ISSUER=https://auth.exemple.org",
            "FABSUITE_NOTIFY_WEBHOOK_URL=https://hooks.exemple.org/fabsuite",
        ]
    )

    def setUp(self):
        self.backend = fabsuite_ssh_gui.FabSuiteBackend()
        self.backend.state["remote_dir"] = "/opt/fabsuite"
        self.backend.state["repo_url"] = (
            "https://github.com/fablabloritz-coder/Fablab-Suite.git"
        )
        self.backend._require_connection = lambda: None
        self.backend._resolve_remote_dir = lambda: "/opt/fabsuite"
        self.backend._ensure_remote_helper_ready = self._interdit_upload
        self.backend._maintenance_backup = lambda remote_dir: _backup_sain()
        self.commandes = []
        self.backend._exec_remote_capture = self._exec

    def _interdit_upload(self):
        raise AssertionError("le journal de sante ne doit jamais uploader le helper")

    def _exec(self, command, timeout_sec=180, stdin_data=None, log_output=True):
        self.commandes.append(command)
        if command.startswith("cat ") and "fabsuite-active-channel" in command:
            return 0, "stable\n"
        if command.startswith("cat ") and "fabsuite-install-state.json" in command:
            return 0, json.dumps(_fiche_saine())
        if command.startswith("cat "):
            return 0, self.ENV
        if "fabsuite_fiche.py" in command and "grep -q" in command:
            return 0, "ok\n"
        if "fabsuite_fiche.py" in command and "regenerer" in command:
            return 0, json.dumps(_fiche_saine())
        if "docker ps -a" in command:
            return 0, "\n".join(json.dumps(c) for c in _conteneurs_sains())
        if "backup-timer-status" in command:
            return 0, (
                "[backup-timer] installed=1\n[backup-timer] active=active (waiting)\n"
                "[backup-timer] enabled=enabled\n[backup-timer] next=lun. 03:00\n"
            )
        if "verify-timer-status" in command:
            return 0, (
                "[verify-timer] installed=1\n[verify-timer] active=active (waiting)\n"
                "[verify-timer] enabled=enabled\n"
            )
        if "notify-status" in command:
            return 0, (
                "[notify-status] backup_dir=/backup\n"
                "[notify-status] webhook=configured\n"
                "[notify-status] email=absent\n"
                "[notify-status] backup_state_present=0\n"
                "[notify-status] verify_state_present=0\n"
            )
        if "api/suite/apps" in command:
            return 0, json.dumps(_apps_sains())
        if "fabsuite_demarrage.py" in command and "--json" in command:
            return 0, json.dumps(
                {
                    "state": "ok",
                    "summary": "Les cinq applications répondent avec la bonne version.",
                    "channels": [],
                }
            )
        if "fabsuite_demarrage.py" in command and "test -r" in command:
            return 0, "ok\n"
        if "docker logs" in command:
            return 0, "aucun refus"
        if "docker exec" in command:
            return 0, "7\n"
        return 1, "commande inattendue: " + command

    def test_health_report_assemble_les_lectures(self):
        rapport = self.backend.health_report()

        self.assertNotIn("error", rapport)
        self.assertEqual(rapport["state"], "blocked")  # SSO active mais incomplet
        self.assertEqual(rapport["remote_dir"], "/opt/fabsuite")
        self.assertEqual(rapport["env_file"], "/opt/fabsuite/fabsuite-ubuntu.env")
        config = _controle(rapport, "config-oidc")
        self.assertIn("FABHOME_OIDC_CLIENT_SECRET", config["cause"])
        # Aucune commande d'ecriture n'a ete lancee par une simple lecture.
        for commande in self.commandes:
            self.assertNotIn("docker restart", commande)
            self.assertNotIn("docker start", commande)

    def test_health_report_lit_la_fiche_et_utilise_ses_adresses(self):
        fiche = _fiche_saine()
        fiche["apps"]["fabhome"]["local_url"] = "http://127.0.0.1:3999"
        fiche["apps"]["fabhome"]["port"] = 3999
        def faux_conteneurs(fiche=None):
            code, sortie = self._exec(self._cmd_docker(fiche))
            if code != 0:
                return [], sortie
            return [
                json.loads(ligne)
                for ligne in sortie.splitlines()
                if ligne.strip()
            ], ""

        self.backend._health_containers = faux_conteneurs
        self.backend._health_fiche = lambda *args: (fiche, "")
        rapport = self.backend.health_report()
        self.assertNotIn("error", rapport)
        self.assertEqual(rapport["channel"], "stable")
        self.assertTrue(
            any(
                "http://127.0.0.1:3999/api/suite/apps" in c
                for c in self.commandes
            ),
            self.commandes,
        )
        self.assertTrue(
            any(
                "--fiche /opt/fabsuite/fabsuite-install-state.json" in c
                for c in self.commandes
            ),
            self.commandes,
        )

    def test_fiche_absente_dit_etat_inconnu_sans_inventer_de_panne(self):
        self.backend._exec_remote_capture = lambda command, **kwargs: (
            (1, "absent")
            if "cat " in command and "fabsuite-install-state.json" in command
            else (1, "impossible")
            if "fabsuite_fiche.py" in command and "regenerer" in command
            else self._exec(command, **kwargs)
        )
        rapport = self.backend.health_report()
        self.assertNotIn("error", rapport)
        fiche = _controle(rapport, "etat-installation")
        self.assertEqual(fiche["state"], "blocked")
        self.assertIn("État inconnu", fiche["cause"])
        demarrage = _controle(rapport, "demarrage")
        self.assertIn("état inconnu", demarrage["cause"].lower())

    def test_fiche_regeneree_est_signalee_dans_le_gui(self):
        etat = {"fiche": False}
        def exec_regen(command, **kwargs):
            self.commandes.append(command)
            if command.startswith("cat ") and "fabsuite-install-state.json" in command:
                if etat["fiche"]:
                    return 0, json.dumps(_fiche_saine())
                return 1, "absent"
            if "fabsuite_fiche.py" in command and "regenerer" in command:
                etat["fiche"] = True
                return 0, json.dumps(_fiche_saine())
            return self._exec(command, **kwargs)
        self.backend._exec_remote_capture = exec_regen
        rapport = self.backend.health_report()
        fiche = _controle(rapport, "etat-installation")
        self.assertEqual(fiche["state"], "attention")
        self.assertIn("régénérée", fiche["cause"])
        self.assertTrue(
            any("--channel stable" in c for c in self.commandes), self.commandes
        )

    def test_beta_dormante_et_canal_stable_aucune_erreur_beta(self):
        rapport = self.backend.health_report()
        self.assertNotIn("error", rapport)
        textes = " ".join(
            str(c.get("cause") or "") + " " + str(c.get("detail") or "")
            for c in rapport["checks"]
            if c["id"] in ("etat-installation", "container-fabhome", "demarrage")
        )
        self.assertNotIn("beta", _normalise(textes))
        self.assertNotIn("bêta", _normalise(textes))

    @staticmethod
    def _cmd_docker(fiche):
        moteur = (fiche or {}).get("docker_host") or ""
        if moteur:
            return f"docker -H {moteur} ps -a --format '{{{{json .}}}}'"
        return "docker ps -a --format '{{json .}}'"

    def test_health_report_met_a_jour_un_module_de_demarrage_ancien(self):
        evenements = []

        def exec_avec_module_ancien(command, **kwargs):
            if "fabsuite_demarrage.py" in command and "grep -q" in command:
                evenements.append("sonde_module")
                return 1, ""
            if "fabsuite_demarrage.py" in command and "--json" in command:
                evenements.append("controle")
                return 0, json.dumps(
                    {
                        "state": "ok",
                        "summary": "Les cinq applications répondent.",
                        "channels": [],
                    }
                )
            return self._exec(command, **kwargs)

        self.backend._exec_remote_capture = exec_avec_module_ancien
        self.backend._upload_module = (
            lambda filename, remote_path, label: evenements.append(
                f"envoi:{filename}:{remote_path}"
            )
        )

        rapport = self.backend.health_report()

        self.assertNotIn("error", rapport)
        self.assertIn(
            "envoi:fabsuite_demarrage.py:/opt/fabsuite/fabsuite_demarrage.py",
            evenements,
        )
        self.assertLess(
            evenements.index("sonde_module"), evenements.index("controle")
        )
        self.assertLess(
            evenements.index(
                "envoi:fabsuite_demarrage.py:/opt/fabsuite/fabsuite_demarrage.py"
            ),
            evenements.index("controle"),
        )

    def test_relance_refuse_un_conteneur_non_fabsuite(self):
        self.backend._show_alert = lambda titre, message: None
        with self.assertRaises(RuntimeError):
            self.backend._health_restart_worker("postgres-client")
        self.assertFalse(
            any("docker restart" in c or "docker start" in c for c in self.commandes)
        )

    def test_save_env_refuse_une_cle_hors_liste(self):
        resultat = self.backend.health_save_env({"PATH": "/tmp"})

        self.assertIn("error", resultat)

    def test_save_env_remplace_et_ajoute_sans_toucher_aux_commentaires(self):
        contenu = (
            "# Configuration FabSuite\n"
            "FABSUITE_NOTIFY_EMAIL=ancien@exemple.org\n"
            "AUTRE_VALEUR=gardee\n"
        )
        ecrit = {}
        # La relecture de controle doit voir ce qui vient d'etre ecrit.
        self.backend._read_remote_text = lambda path: ecrit.get("texte", contenu)
        self.backend._write_remote_env = lambda path, texte: ecrit.update(
            {"path": path, "texte": texte}
        )

        resultat = self.backend.health_save_env(
            {
                "FABSUITE_NOTIFY_EMAIL": "nouveau@exemple.org",
                "FABSUITE_NOTIFY_WEBHOOK_URL": "https://hooks.exemple.org/x",
            }
        )

        self.assertTrue(resultat.get("ok"), resultat)
        self.assertIn("# Configuration FabSuite", ecrit["texte"])
        self.assertIn("AUTRE_VALEUR=gardee", ecrit["texte"])
        self.assertIn("FABSUITE_NOTIFY_EMAIL='nouveau@exemple.org'", ecrit["texte"])
        self.assertIn("FABSUITE_NOTIFY_WEBHOOK_URL='https://hooks.exemple.org/x'", ecrit["texte"])
        self.assertNotIn("ancien@exemple.org", ecrit["texte"])
        self.assertEqual(
            sorted(resultat["changed"]),
            ["FABSUITE_NOTIFY_EMAIL", "FABSUITE_NOTIFY_WEBHOOK_URL"],
        )
        # La valeur relue est renvoyee au GUI : il affiche ce qui a pris.
        self.assertEqual(
            resultat["saved"]["FABSUITE_NOTIFY_WEBHOOK_URL"],
            "https://hooks.exemple.org/x",
        )

    def test_save_env_signale_une_valeur_qui_n_a_pas_pris(self):
        """Une ecriture acceptee mais sans effet ne doit jamais dire « enregistre »."""
        contenu = "FABSUITE_NOTIFY_FORMAT=generic\n"
        self.backend._read_remote_text = lambda path: contenu
        self.backend._write_remote_env = lambda path, texte: None

        resultat = self.backend.health_save_env(
            {"FABSUITE_NOTIFY_FORMAT": "discord"}
        )

        self.assertIn("error", resultat, resultat)
        self.assertIn("FABSUITE_NOTIFY_FORMAT", resultat["error"])
        self.assertIn("n'a pas ete enregistre", resultat["error"])
        self.assertNotIn("ok", resultat)

    def _backend_fichier_reel(self, dossier, contenu):
        """Branche le backend sur un vrai fichier temporaire."""
        chemin = Path(dossier) / "fabsuite-ubuntu.env"
        chemin.write_text(contenu, encoding="utf-8")
        self.backend._health_env_path = lambda remote_dir: str(chemin)
        self.backend._read_remote_text = lambda path: Path(path).read_text(
            encoding="utf-8"
        )
        self.backend._write_remote_env = lambda path, texte: Path(path).write_text(
            texte, encoding="utf-8"
        )
        return chemin

    def test_save_env_ecrit_le_domaine_et_preserve_les_autres_lignes(self):
        contenu = (
            "# Configuration FabSuite\n"
            "FABSUITE_NOTIFY_EMAIL=ancien@exemple.org\n"
            "\n"
            "# Domaine laisse vide tant que les DNS n'existent pas\n"
            "AUTRE_VALEUR=gardee\n"
        )
        with tempfile.TemporaryDirectory() as dossier:
            chemin = self._backend_fichier_reel(dossier, contenu)

            resultat = self.backend.health_save_env(
                {"FABSUITE_DOMAINE": "mawheart.fr"}
            )

            self.assertTrue(resultat.get("ok"), resultat)
            ecrit = chemin.read_text(encoding="utf-8")
        self.assertIn("# Configuration FabSuite", ecrit)
        self.assertIn("# Domaine laisse vide tant que les DNS n'existent pas", ecrit)
        self.assertIn("FABSUITE_NOTIFY_EMAIL=ancien@exemple.org", ecrit)
        self.assertIn("AUTRE_VALEUR=gardee", ecrit)
        self.assertIn("FABSUITE_DOMAINE='mawheart.fr'", ecrit)
        self.assertEqual(resultat["saved"]["FABSUITE_DOMAINE"], "mawheart.fr")

    def test_save_env_vide_revient_aux_adresses_locales(self):
        contenu = "FABSUITE_DOMAINE='mawheart.fr'\nAUTRE_VALEUR=gardee\n"
        with tempfile.TemporaryDirectory() as dossier:
            chemin = self._backend_fichier_reel(dossier, contenu)

            resultat = self.backend.health_save_env({"FABSUITE_DOMAINE": ""})

            self.assertTrue(resultat.get("ok"), resultat)
            ecrit = chemin.read_text(encoding="utf-8")
        self.assertEqual(resultat["saved"]["FABSUITE_DOMAINE"], "")
        self.assertIn("FABSUITE_DOMAINE=''", ecrit)
        self.assertIn("AUTRE_VALEUR=gardee", ecrit)
        self.assertNotIn("mawheart.fr", ecrit)

    def test_save_env_refuse_un_domaine_avec_schema_chemin_ou_espace(self):
        for valeur in (
            "https://mawheart.fr",
            "http://mawheart.fr",
            "mawheart.fr/accueil",
            "maw heart.fr",
            "mawheart.fr:3001",
        ):
            with self.subTest(valeur=valeur):
                resultat = self.backend.health_save_env({"FABSUITE_DOMAINE": valeur})
                self.assertIn("error", resultat, valeur)
                self.assertFalse(resultat.get("ok"), valeur)

    def test_le_domaine_enregistre_est_relu_pour_le_formulaire(self):
        rapport = build_health_report(env_text="FABSUITE_DOMAINE=mawheart.fr\n")
        self.assertEqual(rapport["domaine"], "mawheart.fr")
        self.assertEqual(rapport["env_error"], "")

        # Une valeur invalide reste visible : elle doit pouvoir etre corrigee.
        rapport = build_health_report(env_text="FABSUITE_DOMAINE=192.168.1.10\n")
        self.assertEqual(rapport["domaine"], "192.168.1.10")

        # Fichier illisible : aucune valeur inventee.
        rapport = build_health_report(
            env_text="", env_error="fabsuite-ubuntu.env illisible"
        )
        self.assertEqual(rapport["domaine"], "")
        self.assertEqual(rapport["env_error"], "fabsuite-ubuntu.env illisible")

    def test_health_apps_utilise_le_port_configure(self):
        self.backend._health_apps("FABHOME_PORT=3999\n")
        self.assertTrue(
            any("127.0.0.1:3999/api/suite/apps" in c for c in self.commandes)
        )

    def test_save_env_accepte_les_reglages_entretien_et_ajoute_les_cles(self):
        contenu = "FABSUITE_NOTIFY_EMAIL=ancien@exemple.org\n"
        ecrit = {}
        self.backend._read_remote_text = lambda path: ecrit.get("texte", contenu)
        self.backend._write_remote_env = lambda path, texte: ecrit.update(
            {"texte": texte}
        )

        resultat = self.backend.health_save_env(
            {
                "FABSUITE_MAINTENANCE_INVALID_AGE_DAYS": "21",
                "FABSUITE_MAINTENANCE_JOURNAL_MAX": "500M",
                "FABSUITE_MAINTENANCE_ON_CALENDAR": "Sun *-*-* 05:30:00",
            }
        )

        self.assertTrue(resultat.get("ok"), resultat)
        for attendu in (
            "FABSUITE_MAINTENANCE_INVALID_AGE_DAYS='21'",
            "FABSUITE_MAINTENANCE_JOURNAL_MAX='500M'",
            "FABSUITE_MAINTENANCE_ON_CALENDAR='Sun *-*-* 05:30:00'",
        ):
            self.assertIn(attendu, ecrit["texte"])
        self.assertIn("FABSUITE_NOTIFY_EMAIL=ancien@exemple.org", ecrit["texte"])

    def test_save_env_refuse_les_reglages_entretien_invalides(self):
        for valeur in (
            {"FABSUITE_MAINTENANCE_INVALID_AGE_DAYS": "beaucoup"},
            {"FABSUITE_MAINTENANCE_JOURNAL_MAX": "300 Mo"},
            {"FABSUITE_MAINTENANCE_ON_CALENDAR": "daily"},
            {"FABSUITE_MAINTENANCE_ON_CALENDAR": "Sun *-*-* 04:00:00; id"},
        ):
            with self.subTest(valeur=valeur):
                resultat = self.backend.health_save_env(valeur)
                self.assertIn("error", resultat)

    def test_save_env_refuse_un_saut_de_ligne(self):
        resultat = self.backend.health_save_env(
            {"FABSUITE_NOTIFY_EMAIL": "a@b.c\nFABSUITE_OIDC_ENABLED=0"}
        )

        self.assertIn("error", resultat)

    def test_save_env_produit_un_fichier_sur_a_sourcer(self):
        """Le helper `source` le fichier : une valeur hostile reste une valeur."""
        contenu = "FABSUITE_NOTIFY_EMAIL=ancien@exemple.org\n"
        ecrit = {}
        self.backend._read_remote_text = lambda path: contenu
        self.backend._write_remote_env = lambda path, texte: ecrit.update(
            {"texte": texte}
        )
        hostile = (
            "https://hooks.exemple.org/x?a=1&b=2;$(touch PWNED)\n"
            "apostrophe' et antislash \\ fin"
        )

        resultat = self.backend.health_save_env(
            {"FABSUITE_NOTIFY_WEBHOOK_URL": " ".join(hostile.split())}
        )

        self.assertTrue(resultat.get("ok"), resultat)
        with tempfile.TemporaryDirectory() as dossier:
            chemin = Path(dossier) / "env"
            chemin.write_text(ecrit["texte"], encoding="utf-8")
            proc = subprocess.run(
                [
                    "bash",
                    "-c",
                    'set -a; source "$1"; printf "%s" "$FABSUITE_NOTIFY_WEBHOOK_URL"',
                    "_",
                    str(chemin),
                ],
                cwd=dossier,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(
                proc.stdout, " ".join(hostile.split())
            )
            self.assertFalse((Path(dossier) / "PWNED").exists())


NODE = shutil.which("node")
DRIVER = ROOT / "tests" / "js" / "health_check.js"


@unittest.skipUnless(NODE, "node introuvable : rendu JS de la sante ignore")
class HealthRenderTest(unittest.TestCase):
    """Le rendu reel cree un bouton par action et l'appelle au clic."""

    @classmethod
    def setUpClass(cls):
        dossier = tempfile.TemporaryDirectory()
        cls.addClassCleanup(dossier.cleanup)
        conteneurs = _conteneurs_sains()
        conteneurs[1] = _conteneur(
            "fabsuite-fabtrack-1", "exited", "Exited (1) 5 minutes ago"
        )
        rapport = _rapport(
            backup={
                "snapshots": 0,
                "valid": 0,
                "invalid": 0,
                "last": "",
                "age_days": None,
                "stale": "",
            },
            containers=conteneurs,
            backup_timer=_timer(installe=False),
            icons_count=0,
        )
        fixture = Path(dossier.name) / "health.json"
        fixture.write_text(json.dumps(rapport), encoding="utf-8")
        proc = subprocess.run(
            [NODE, str(DRIVER), str(ROOT / "web" / "js" / "app.js"), str(fixture)],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=120,
        )
        if proc.returncode != 0:
            raise AssertionError(
                "le pilote JS a echoue (code %s) :\n%s" % (proc.returncode, proc.stderr)
            )
        cls.rendu = json.loads(proc.stdout)
        cls.lignes = {ligne["check"]: ligne for ligne in cls.rendu["lignes"]}

    def test_le_resume_dit_bloque(self):
        self.assertEqual(self.rendu["resume"], "Bloqué")
        self.assertIn("health-summary--blocked", self.rendu["resumeClass"])
        self.assertIn("corriger", self.rendu["dernier"])

    def test_chaque_blocage_a_son_bouton_dans_le_rendu(self):
        sauvegarde = self.lignes["backup"]
        self.assertIn("health-row--blocked", sauvegarde["className"])
        actions = [b.get("action") for b in sauvegarde["buttons"]]
        # Santé renvoie vers Sauvegardes au lieu de dupliquer l'action.
        self.assertNotIn("backup", actions)
        self.assertIn("sauvegardes", [b["vue"] for b in sauvegarde["buttons"]])
        self.assertIn("update-no-backup", actions)
        derogation = next(b for b in sauvegarde["buttons"] if b.get("action") == "update-no-backup")
        self.assertTrue(derogation["danger"])
        self.assertIn("confirmation", derogation["confirm"].lower())

        conteneur = self.lignes["container-fabtrack"]
        bouton = conteneur["buttons"][0]
        self.assertEqual(bouton["action"], "restart-container")
        self.assertEqual(bouton["arg"], "fabsuite-fabtrack-1")

    def test_attention_a_aussi_son_bouton(self):
        self.assertIn("health-row--attention", self.lignes["timer-backup"]["className"])
        self.assertEqual(
            self.lignes["timer-backup"]["buttons"][0]["vue"],
            "sauvegardes",
        )
        self.assertIsNone(self.lignes["timer-backup"]["buttons"][0].get("action"))

    def test_information_n_a_pas_de_bouton(self):
        self.assertIn("health-row--info", self.lignes["resources"]["className"])
        self.assertFalse(self.lignes["resources"]["buttons"])

    def test_le_clic_appelle_l_action_eel(self):
        noms = [appel["nom"] for appel in self.rendu["appels"]]
        self.assertIn("action_backup", noms)


class HealthUiSourceTest(unittest.TestCase):
    """Le bouton rendu par le front est bien relie a une action."""

    def setUp(self):
        self.html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
        self.js = (ROOT / "web" / "js" / "app.js").read_text(encoding="utf-8")

    def test_la_carte_et_la_liste_existent(self):
        self.assertIn('id="healthChecks"', self.html)
        self.assertIn('id="healthSummary"', self.html)
        self.assertIn('id="healthRefresh"', self.html)
        self.assertIn('id="healthConfigModal"', self.html)

    def test_les_boutons_portent_leur_action(self):
        self.assertTrue("dataset.healthAction = def.id" in self.js)
        self.assertTrue('closest("[data-health-action]")' in self.js)
        for action in (
            "backup",
            "update-no-backup",
            "restart-container",
            "install-backup-timer",
            "configure-notify",
            "configure-oidc",
            "open-fabhome",
            "open-pretgo",
            "register-apps",
        ):
            self.assertIn(f'case "{action}"', self.js, action)

    def test_register_apps_est_une_action_reelle_du_helper(self):
        # Sans cette entree dans la liste d'actions, le helper afficherait
        # l'usage avec un code 0 et le bouton mentirait.
        script = (ROOT / "fabsuite-ubuntu.sh").read_text(encoding="utf-8")
        self.assertRegex(
            script,
            r"prepare-host\|audit\|cleanup-safe\|repair-env\|register-apps\|",
        )
        self.assertIn("autoregister_suite_apps 1", script)
        self.assertIn("autoregister_suite_apps() {", script)
        self.assertIn('return "$rc"', script)

    def test_aucune_ligne_de_commande_dans_les_actions_proposees(self):
        # Les actions du journal passent par Eel, jamais par une commande a
        # taper : aucun bouton ne doit etre un simple texte de commande.
        self.assertNotIn("fabsuite-ubuntu.sh backup", self.js)
        self.assertIn("eel.action_backup()", self.js)


if __name__ == "__main__":
    unittest.main()


class MoteurDockerGuiTest(unittest.TestCase):
    """Les lectures Docker du GUI nomment le moteur qui sert la suite.

    Sans prefixe, chaque lecture ecrivait « failed to connect to the docker API
    at unix:///var/run/docker.sock » alors que la commande rendait 0.
    """

    def setUp(self):
        self.backend = fabsuite_ssh_gui.FabSuiteBackend()
        self.backend.state["remote_dir"] = "/opt/fabsuite"
        self.backend._require_connection = lambda: None
        self.backend._resolve_remote_dir = lambda: "/opt/fabsuite"
        self.commandes = []
        self.backend._exec_remote_capture = self._exec

    def _exec(self, command, timeout_sec=180, stdin_data=None, log_output=True):
        self.commandes.append(command)
        return 0, ""

    def test_lecture_des_conteneurs_vise_le_moteur_de_la_suite(self):
        self.backend._health_containers()

        self.assertEqual(len(self.commandes), 1)
        commande = self.commandes[0]
        self.assertIn("export DOCKER_HOST=", commande)
        self.assertIn("/run/snap.docker/docker.sock", commande)
        self.assertIn("docker ps -a", commande)

    def test_occupation_et_conteneurs_arretes_visent_le_meme_moteur(self):
        self.backend._maintenance_docker_df()
        self.backend._maintenance_stopped_containers()

        self.assertTrue(self.commandes)
        for commande in self.commandes:
            self.assertIn("export DOCKER_HOST=", commande)

    def test_relance_d_un_conteneur_vise_le_moteur_de_la_suite(self):
        prefixe = self.backend._docker_distant("docker restart fabhome")

        self.assertTrue(prefixe.endswith("docker restart fabhome"))
        self.assertIn("/run/snap.docker/docker.sock", prefixe)


class BoutonDomainePublicTest(unittest.TestCase):
    """Le bouton « Domaine public » vit dans Installation et ouvre le champ."""

    @classmethod
    def setUpClass(cls):
        cls.html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
        cls.js = (ROOT / "web" / "js" / "app.js").read_text(encoding="utf-8")

    def test_bouton_dans_la_vue_installation(self):
        debut = self.html.index('id="view-installation"')
        corps = self.html[debut : self.html.index('id="view-connexion"')]

        self.assertIn('data-health-action="configure-domaine"', corps)
        self.assertIn("Domaine public", corps)
        self.assertIn('id="guiDomaineCard"', corps)
        # Une seule action par chose : le bouton n'est plus duplique dans Sante.
        sante = self.html[
            self.html.index('id="view-sante"') : self.html.index('id="view-installation"')
        ]
        self.assertNotIn('data-health-action="configure-domaine"', sante)

    def test_le_clic_ouvre_la_fenetre_sur_le_champ(self):
        debut = self.js.index('case "configure-domaine":')
        corps = self.js[debut : self.js.index("break;", debut)]

        # Meme fenetre, ouverte directement sur le mode « Nom de domaine ».
        self.assertIn('openHealthConfig("oidc", { exposition: "domaine"', corps)
        self.assertIn("focusDomaine: true", corps)
        fonction = self.js[self.js.index("function focusDomainField") :]
        self.assertIn("healthConfig-FABSUITE_DOMAINE", fonction)
