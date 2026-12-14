"""Tests de la carte « Compte admin » du centre de contrôle.

Le backend ne fait que lancer `reset-suite-admin` du helper ; le travail sur
les cinq bases est fait par `suite_admin.py`. Ces tests figent le contrat :
commande exacte, mot de passe jamais journalisé, refus en mode local, et carte
présente en mode simple comme en mode avancé.
"""

import json
import sys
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

import fabsuite_ssh_gui  # noqa: E402

HTML = ROOT / "web" / "index.html"
APP_JS = ROOT / "web" / "js" / "app.js"
HELPER = ROOT / "fabsuite-ubuntu.sh"

SORTIE_OK = "\n".join(
    [
        "[suite-admin] Compte admin partagé des cinq applications",
        "[suite-admin] Les applications peuvent rester démarrées ou arrêtées.",
        "[suite-admin] {",
        '[suite-admin]   "results": [',
        "[suite-admin]     {",
        '[suite-admin]       "app": "fabhome",',
        '[suite-admin]       "session_version": 2,',
        '[suite-admin]       "password": "genere-Secret_123"',
        "[suite-admin]     },",
        "[suite-admin]     {",
        '[suite-admin]       "app": "fabtrack",',
        '[suite-admin]       "session_version": 2,',
        '[suite-admin]       "password": "genere-Secret_123"',
        "[suite-admin]     },",
        "[suite-admin]     {",
        '[suite-admin]       "app": "fabinventory",',
        '[suite-admin]       "session_version": 3,',
        '[suite-admin]       "password": "genere-Secret_123"',
        "[suite-admin]     }",
        "[suite-admin]   ],",
        '[suite-admin]   "errors": []',
        "[suite-admin] }",
    ]
)

SORTIE_ERREUR = "\n".join(
    [
        "[suite-admin] {",
        '[suite-admin]   "results": [],',
        '[suite-admin]   "errors": [',
        '[suite-admin]     {"app": "fabinventory", "error": "base introuvable"}',
        "[suite-admin]   ]",
        "[suite-admin] }",
    ]
)

SORTIE_PARTIEL = "\n".join(
    [
        "[suite-admin] {",
        '[suite-admin]   "results": [',
        '[suite-admin]     {"app": "fabhome", "session_version": 2, '
        '"password": "genere-Secret_123"},',
        '[suite-admin]     {"app": "fabtrack", "session_version": 2, '
        '"password": "genere-Secret_123"}',
        "[suite-admin]   ],",
        '[suite-admin]   "errors": [',
        '[suite-admin]     {"app": "fabboard", "error": "dossier de données non '
        'accessible en écriture (droits root) : /srv/FabBoard/data. '
        'Propriétaire : root:root (uid 0, gid 0). Action : sudo chown -R '
        'fablab:fablab /srv/FabBoard/data."}',
        "[suite-admin]   ]",
        "[suite-admin] }",
    ]
)

SORTIE_ARGUMENT_INCONNU = "\n".join(
    [
        "[suite-admin] usage: suite_admin.py [-h] {auth} ...",
        "[suite-admin] suite_admin.py: error: unrecognized arguments: "
        "--data-dirs fabhome=/srv/fabsuite/FabHome/data",
        "[suite-admin] Réinitialisation incomplète : certaines applications "
        "ont échoué.",
    ]
)

SORTIE_AUDIT = "\n".join(
    [
        "[suite-admin] {",
        '[suite-admin]   "results": [',
        '[suite-admin]     {"app": "fabhome", "session_version": 2, '
        '"password": "genere-Secret_123", "audit_error": "audit non écrit : '
        'dossier de données non accessible en écriture (droits root) : '
        '/srv/FabHome/data."}',
        "[suite-admin]   ],",
        '[suite-admin]   "errors": []',
        "[suite-admin] }",
    ]
)


class SuiteAdminBackendTest(unittest.TestCase):
    def setUp(self):
        self.backend = fabsuite_ssh_gui.FabSuiteBackend()
        self.backend.state["remote_dir"] = "/opt/fabsuite"
        self.backend.state["repo_url"] = fabsuite_ssh_gui.DEFAULT_MONOREPO_URL
        self.commandes = []
        self.logs = []
        self.sortie = SORTIE_OK
        self.code = 0
        self.backend._require_connection = lambda: None
        self.backend._is_local_mode = lambda: False
        self.backend._ensure_remote_helper_ready = lambda: None
        self.backend._ensure_remote_admin_module = lambda dossier: (
            "",
            "2026-12-13-admin-compte-v36",
        )
        self.backend._log = lambda message: self.logs.append(message)
        self.backend._exec_remote_capture = self._capture

    def _capture(self, commande, **kwargs):
        self.commandes.append((commande, kwargs))
        return self.code, self.sortie

    def test_envoie_la_commande_du_helper_et_ne_journalise_pas_la_sortie(self):
        resultat = self.backend.suite_admin_reset()

        self.assertTrue(resultat["ok"])
        self.assertEqual(len(self.commandes), 1)
        commande, kwargs = self.commandes[0]
        self.assertIn("reset-suite-admin --confirm --generate", commande)
        self.assertNotIn("--password-stdin", commande)
        self.assertFalse(kwargs["log_output"])
        self.assertEqual(kwargs["timeout_sec"], 300)
        self.assertNotIn("stdin_data", kwargs)

    def test_rend_le_mot_de_passe_une_fois_et_les_cinq_apps(self):
        resultat = self.backend.suite_admin_reset()

        self.assertEqual(resultat["password"], "genere-Secret_123")
        self.assertEqual(
            [app["app"] for app in resultat["apps"]],
            ["fabhome", "fabtrack", "fabinventory"],
        )
        self.assertEqual(resultat["error"], "")
        self.assertEqual(resultat["errors"], [])
        self.assertEqual(resultat["warnings"], [])

    def test_un_echec_partiel_garde_le_mot_de_passe_et_nomme_les_apps(self):
        self.code = 1
        self.sortie = SORTIE_PARTIEL

        resultat = self.backend.suite_admin_reset()

        self.assertFalse(resultat["ok"])
        self.assertEqual(resultat["password"], "genere-Secret_123")
        self.assertEqual(
            [app["app"] for app in resultat["apps"]], ["fabhome", "fabtrack"]
        )
        self.assertEqual(resultat["apps"][0]["version"], 2)
        self.assertEqual(resultat["errors"][0]["app"], "fabboard")
        self.assertIn("droits root", resultat["error"])
        self.assertNotIn("lis les lignes", resultat["error"])

    def test_un_audit_refuse_reste_un_succes_avec_avertissement(self):
        self.sortie = SORTIE_AUDIT

        resultat = self.backend.suite_admin_reset()

        self.assertTrue(resultat["ok"])
        self.assertEqual(resultat["errors"], [])
        self.assertEqual(resultat["warnings"][0]["app"], "fabhome")
        self.assertIn("audit non écrit", resultat["warnings"][0]["error"])
        self.assertEqual(resultat["password"], "genere-Secret_123")

    def test_le_mot_de_passe_ne_finit_pas_dans_le_journal(self):
        self.backend.suite_admin_reset()

        journal = "\n".join(self.logs)
        self.assertNotIn("genere-Secret_123", journal)
        self.assertNotIn("genere-Secret_123", repr(self.backend.state))

    def test_une_erreur_n_affiche_aucun_mot_de_passe(self):
        self.code = 1
        self.sortie = SORTIE_ERREUR

        resultat = self.backend.suite_admin_reset()

        self.assertFalse(resultat["ok"])
        self.assertEqual(resultat["password"], "")
        self.assertIn("fabinventory", resultat["error"])
        self.assertIn("base introuvable", resultat["error"])
        self.assertIn("échec", "\n".join(self.logs))

    def test_une_erreur_de_pre_vol_du_helper_est_lue(self):
        resultat = fabsuite_ssh_gui.FabSuiteBackend._parse_suite_admin_output(
            "[suite-admin] ERREUR: dossier de données absent pour fabboard.\n"
            "[suite-admin] Rien n'a été modifié.",
            1,
        )

        self.assertFalse(resultat["ok"])
        self.assertIn("dossier de données absent", resultat["error"])
        self.assertIn("fabboard", resultat["error"])

    def test_une_sortie_illisible_ne_donne_pas_de_mot_de_passe(self):
        resultat = self.backend._parse_suite_admin_output("bruit sans JSON", 0)

        self.assertFalse(resultat["ok"])
        self.assertEqual(resultat["password"], "")
        self.assertIn("sans confirmer", resultat["error"])

    def test_mode_local_refuse_sans_lancer_de_commande(self):
        self.backend._is_local_mode = lambda: True

        resultat = self.backend.suite_admin_reset()

        self.assertFalse(resultat["ok"])
        self.assertIn("SSH", resultat["error"])
        self.assertEqual(self.commandes, [])

    def test_hors_connexion_refuse_sans_lancer_de_commande(self):
        def refuse():
            raise fabsuite_ssh_gui.NonConnecte("pas de session")

        self.backend._require_connection = refuse

        resultat = self.backend.suite_admin_reset()

        self.assertFalse(resultat["ok"])
        self.assertEqual(self.commandes, [])

    def test_l_etat_dit_si_le_sso_est_actif(self):
        def capture(commande, **kwargs):
            if "api.ipify" in commande or "getent" in commande:
                return 0, ""
            return 0, "FABSUITE_OIDC_ENABLED=1\n"

        self.backend._resolve_remote_dir = lambda: "/opt/fabsuite"
        self.backend._health_env_path = lambda dossier: "/opt/fabsuite/.env"
        self.backend._exec_remote_capture = capture

        etat = self.backend.suite_admin_state()

        self.assertTrue(etat["connected"])
        self.assertTrue(etat["sso"])

    def test_une_phrase_de_suivi_apres_le_json_ne_casse_pas_le_parsing(self):
        resultat = fabsuite_ssh_gui.FabSuiteBackend._parse_suite_admin_output(
            SORTIE_OK
            + "\n[suite-admin] Réinitialisation incomplète : certaines applications ont échoué.",
            1,
        )

        # Le mot de passe déjà écrit reste rendu, même si le code sort en 1.
        self.assertEqual(resultat["password"], "genere-Secret_123")
        self.assertFalse(resultat["ok"])
        self.assertIn("code 1", resultat["error"])
        self.assertNotIn("lis les lignes", resultat["error"])

    def test_un_code_2_sans_sortie_dit_la_commande_et_le_code(self):
        # Le cas exact de Steven : code 2, aucune ligne exploitable.
        self.code = 2
        self.sortie = ""

        resultat = self.backend.suite_admin_reset()

        self.assertFalse(resultat["ok"])
        self.assertIn("code 2", resultat["error"])
        self.assertIn("Commande :", resultat["error"])
        self.assertIn("reset-suite-admin --confirm --generate", resultat["error"])
        self.assertIn("aucun texte", resultat["error"])
        self.assertIn("reconnecte", resultat["error"])
        self.assertNotEqual(resultat["error"], "La commande a échoué (code 2).")
        self.assertEqual(resultat["code"], 2)

    def test_un_code_2_argparse_dit_que_suite_admin_est_ancien(self):
        # Un suite_admin.py plus ancien refuse --data-dirs et argparse sort
        # en 2, sans ligne ERREUR.
        resultat = fabsuite_ssh_gui.FabSuiteBackend._parse_suite_admin_output(
            SORTIE_ARGUMENT_INCONNU,
            2,
            "cd /opt/fabsuite && ./fabsuite-ubuntu.sh reset-suite-admin "
            "--confirm --generate",
        )

        self.assertFalse(resultat["ok"])
        self.assertIn("plus ancien", resultat["error"])
        self.assertIn("unrecognized arguments", resultat["error"])
        self.assertIn("reset-suite-admin", resultat["error"])

    def test_le_parser_garde_les_15_dernieres_lignes(self):
        sortie = "\n".join(f"[suite-admin] ligne {i}" for i in range(1, 31))

        resultat = fabsuite_ssh_gui.FabSuiteBackend._parse_suite_admin_output(
            sortie, 2, "commande"
        )

        self.assertIn("ligne 16", resultat["error"])
        self.assertIn("ligne 30", resultat["error"])
        self.assertNotIn("ligne 15", resultat["error"])
        self.assertEqual(len(resultat["output_tail"]), 15)

    def test_la_sortie_complete_cache_le_mot_de_passe_et_le_sudo(self):
        self.backend.state["sudo_password"] = "Sudo-Secret_9"

        resultat = self.backend.suite_admin_reset()

        self.assertNotIn("genere-Secret_123", resultat["output"])
        self.assertNotIn("Sudo-Secret_9", resultat["output"])
        self.assertNotIn("Sudo-Secret_9", resultat["command"])
        self.assertIn("***", resultat["output"])

    def test_un_suite_admin_ancien_est_envoye_avant_l_appel(self):
        backend = fabsuite_ssh_gui.FabSuiteBackend()
        backend._remote_helper_state = lambda dossier: {
            "helper_version": "2026-12-13-admin-compte-v36",
            "install_dir": "/home/fablab/fablab-suite",
            "module_install": "/home/fablab/fablab-suite/suite_backup.py",
        }
        backend._exec_remote_capture = lambda commande, **kwargs: (
            0,
            "chemin=/home/fablab/fablab-suite/suite_admin.py\nadmin_ok=0\n",
        )
        envoyes = []
        backend._upload_admin_module = envoyes.append
        logs = []
        backend._log = logs.append

        note, version = backend._ensure_remote_admin_module("/opt/fabsuite")

        self.assertEqual(
            envoyes, ["/home/fablab/fablab-suite/suite_admin.py"]
        )
        self.assertEqual(version, "2026-12-13-admin-compte-v36")
        self.assertIn("mis à jour", note)
        self.assertTrue(any("suite_admin.py" in ligne for ligne in logs))

    def test_un_envoi_de_suite_admin_rate_ne_bloque_pas(self):
        backend = fabsuite_ssh_gui.FabSuiteBackend()
        backend._remote_helper_state = lambda dossier: {
            "helper_version": "2026-12-13-admin-compte-v36",
            "install_dir": "/home/fablab/fablab-suite",
            "module_install": "/home/fablab/fablab-suite/suite_backup.py",
        }
        backend._exec_remote_capture = lambda commande, **kwargs: (
            0,
            "chemin=/home/fablab/fablab-suite/suite_admin.py\nadmin_ok=0\n",
        )

        def refuse(chemin):
            raise RuntimeError("dossier en lecture seule")

        backend._upload_admin_module = refuse

        note, _version = backend._ensure_remote_admin_module("/opt/fabsuite")

        self.assertIn("n'a pas pu être mis à jour", note)
        self.assertIn("lecture seule", note)

    def test_un_suite_admin_absent_part_au_dossier_des_scripts(self):
        backend = fabsuite_ssh_gui.FabSuiteBackend()
        backend._remote_helper_state = lambda dossier: {
            "helper_version": "2026-12-13-admin-compte-v36",
            "install_dir": "/home/fablab/fablab-suite",
            "module_install": "/home/fablab/fablab-suite/suite_backup.py",
        }
        backend._exec_remote_capture = lambda commande, **kwargs: (
            0,
            "chemin=\nadmin_ok=0\n",
        )
        envoyes = []
        backend._upload_admin_module = envoyes.append
        backend._log = lambda message: None

        backend._ensure_remote_admin_module("/opt/fabsuite")

        self.assertEqual(envoyes, ["/opt/fabsuite/suite_admin.py"])

    def test_le_masquage_gere_les_guillemets(self):
        masque = fabsuite_ssh_gui.FabSuiteBackend._mask_suite_admin_secrets

        self.assertEqual(
            masque("SUDO_PASSWORD='a'\"'\"'b' ./helper"),
            "SUDO_PASSWORD=*** ./helper",
        )
        self.assertEqual(
            masque('"password": "a\\"b"'),
            '"password": "***"',
        )

    def test_une_erreur_app_par_app_garde_la_ligne_action(self):
        sortie = "\n".join(
            [
                "[suite-admin] {",
                '[suite-admin]   "results": [],',
                '[suite-admin]   "errors": [{"app": "fabhome", "error": '
                '"/data/admin_auth.json : lecture impossible '
                '(Permission denied)"}]',
                "[suite-admin] }",
                "[suite-admin] ACTION: un administrateur doit rendre ces "
                "fichiers au compte qui fait tourner les applications.",
            ]
        )

        resultat = fabsuite_ssh_gui.FabSuiteBackend._parse_suite_admin_output(
            sortie, 1
        )

        self.assertIn("fabhome", resultat["error"])
        self.assertIn("Permission denied", resultat["error"])
        self.assertIn("ACTION:", resultat["error"])

    def test_un_fichier_reste_a_root_est_un_avertissement(self):
        sortie = "\n".join(
            [
                "[suite-admin] {",
                '[suite-admin]   "results": [{"app": "fabhome", '
                '"session_version": 2, "password": "genere-Secret_123", '
                '"owner_error": "reste au proprietaire root"}],',
                '[suite-admin]   "errors": []',
                "[suite-admin] }",
            ]
        )

        resultat = fabsuite_ssh_gui.FabSuiteBackend._parse_suite_admin_output(
            sortie, 0
        )

        self.assertTrue(resultat["ok"])
        self.assertEqual(resultat["warnings"][0]["app"], "fabhome")
        self.assertIn("root", resultat["warnings"][0]["error"])

    def test_la_methode_docker_est_lue_dans_la_sortie(self):
        sortie = (
            "[suite-admin] Méthode : Docker (conteneur root jetable, image "
            "fabhome), car le compte SSH ne peut pas écrire dans les dossiers "
            "de données.\n" + SORTIE_OK
        )

        resultat = fabsuite_ssh_gui.FabSuiteBackend._parse_suite_admin_output(
            sortie, 0
        )

        self.assertTrue(resultat["ok"])
        self.assertIn("Docker", resultat["method"])
        self.assertEqual(resultat["password"], "genere-Secret_123")

    def test_un_docker_absent_est_nomme_sans_code_nu(self):
        resultat = fabsuite_ssh_gui.FabSuiteBackend._parse_suite_admin_output(
            "[suite-admin] ERREUR: le compte SSH ne peut pas écrire dans les "
            "dossiers de données, et docker est absent.\n"
            "[suite-admin] ACTION: un administrateur doit lancer « sudo chown "
            "-R steven:steven <dossier> ». Rien n'a été modifié.",
            1,
        )

        self.assertFalse(resultat["ok"])
        self.assertIn("docker est absent", resultat["error"])
        self.assertIn("sudo chown", resultat["error"])
        self.assertNotIn("La commande a échoué (code 1).", resultat["error"])

    def test_une_erreur_de_droits_nomme_le_chown(self):
        cause = fabsuite_ssh_gui.FabSuiteBackend._suite_admin_cause(
            "Permission denied: /srv/FabHome/data/admin_auth.json"
        )

        self.assertIn("Docker", cause)
        self.assertIn("sudo chown", cause)

    def test_un_suite_admin_a_jour_n_est_pas_renvoye(self):
        backend = fabsuite_ssh_gui.FabSuiteBackend()
        backend._remote_helper_state = lambda dossier: {
            "helper_version": "2026-12-13-admin-compte-v36",
            "install_dir": "/home/fablab/fablab-suite",
            "module_install": "/home/fablab/fablab-suite/suite_backup.py",
        }
        backend._exec_remote_capture = lambda commande, **kwargs: (
            0,
            "chemin=/home/fablab/fablab-suite/suite_admin.py\nadmin_ok=1\n",
        )
        envoyes = []
        backend._upload_admin_module = envoyes.append

        note, _version = backend._ensure_remote_admin_module("/opt/fabsuite")

        self.assertEqual(note, "")
        self.assertEqual(envoyes, [])

    def test_deux_clics_ne_lancent_qu_un_seul_reset(self):
        self.backend._suite_admin_en_cours = True

        resultat = self.backend.suite_admin_reset()

        self.assertFalse(resultat["ok"])
        self.assertIn("déjà en cours", resultat["error"])
        self.assertEqual(self.commandes, [])

    def test_l_etat_sans_sso_reste_faux(self):
        self.backend._resolve_remote_dir = lambda: "/opt/fabsuite"
        self.backend._health_env_path = lambda dossier: "/opt/fabsuite/.env"
        self.backend._exec_remote_capture = lambda commande, **kwargs: (
            0,
            "FABSUITE_DOMAINE=fablab.example\n",
        )

        etat = self.backend.suite_admin_state()

        self.assertTrue(etat["connected"])
        self.assertFalse(etat["sso"])


class SuiteAdminMarkupTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = HTML.read_text(encoding="utf-8")
        cls.js = APP_JS.read_text(encoding="utf-8")
        cls.helper = HELPER.read_text(encoding="utf-8")

    def test_la_carte_est_dans_les_deux_modes(self):
        self.assertEqual(self.html.count("data-suite-admin "), 2)
        simple = self.html[
            self.html.index('id="simpleShell"') : self.html.index('id="appShell"')
        ]
        avance = self.html[self.html.index('id="appShell"') :]
        self.assertIn("data-suite-admin", simple)
        self.assertIn("data-suite-admin", avance)

    def test_le_mot_de_passe_est_dans_une_zone_selectionnable(self):
        self.assertEqual(self.html.count("data-suite-admin-value"), 2)
        self.assertIn("readonly", self.html)
        self.assertIn("Ctrl+C", self.html)
        # Aucun presse-papiers JavaScript dans la carte : le bloqueur de
        # Steven le refuse. Les autres cartes du GUI ne sont pas concernees.
        debut = self.js.index("Compte admin partage des cinq applications")
        fin = self.js.index("document.addEventListener(\"DOMContentLoaded\"")
        carte = self.js[debut:fin]
        self.assertNotIn("navigator.clipboard", carte)
        self.assertNotIn("execCommand", carte)

    def test_le_texte_dit_le_sso_et_la_deconnexion(self):
        self.assertIn("compte de secours local", self.js)
        self.assertIn("compte partagé des cinq applications", self.js)
        self.assertIn("Les sessions ouvertes sont fermées", self.js)
        self.assertIn(
            "Les données, les prêts et les autres comptes ne changent pas", self.js
        )

    def test_le_helper_porte_l_action_des_cinq_apps(self):
        self.assertIn("reset-suite-admin)", self.helper)
        self.assertIn("run_reset_suite_admin", self.helper)
        self.assertIn("--app all", self.helper)
        self.assertIn("--data-dirs", self.helper)
        self.assertIn("FABINVENTORY_DB_PATH", self.helper)

    def test_le_mot_de_passe_garde_un_symbole_et_une_couleur(self):
        self.assertIn("suite-admin-password-title", self.html)
        self.assertIn("&#x2713;", self.html)
        self.assertIn(
            ".suite-admin-status--ok",
            (ROOT / "web/css/app.css").read_text(encoding="utf-8"),
        )

    def test_la_sortie_complete_est_accessibles_dans_les_deux_cartes(self):
        self.assertEqual(self.html.count("data-suite-admin-output-value"), 2)
        self.assertEqual(self.html.count("data-suite-admin-output-toggle"), 2)
        self.assertIn("Afficher la sortie compl", self.html)
        self.assertIn("Ctrl+C pour le copier", self.html)
        # La sortie complete ne s'affiche que sur un echec.
        self.assertIn("!reponse.ok && texteSortie.trim()", self.js)
        self.assertIn("suiteAdminOutputText", self.js)
        self.assertIn("data-suite-admin-output-value", self.js)
        # Le message du backend ne doit pas etre remplace par l'en-tete du
        # helper quand aucune app n'est nommee.
        self.assertIn(
            "if (!reussies.length && !echecs.length && !audits.length)",
            self.js,
        )

    def test_l_erreur_et_le_succes_ont_un_symbole(self):
        self.assertIn('"✓ "', self.js)
        self.assertIn('"! "', self.js)
        self.assertIn("suiteAdminResultText", self.js)
        self.assertIn("Mot de passe changé pour", self.js)
        self.assertIn("Échec pour", self.js)
        self.assertIn("audit non écrit", self.js)


if __name__ == "__main__":
    unittest.main()
