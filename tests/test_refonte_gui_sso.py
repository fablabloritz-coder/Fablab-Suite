"""Refonte du GUI (interface v2.66) : 7 vues et mode simple en 3 étapes.

Contrôles de structure et de non-régression, sans navigateur :

- le menu avancé a exactement 7 entrées dans l'ordre validé ;
- chaque carte est dans sa vue cible (matrice de docs/REFONTE_GUI_SSO.md) ;
- une seule action par chose : un seul bouton bêta, un seul acquittement
  d'alerte, un seul bouton Domaine public, une seule sauvegarde de connexion ;
- aucune action de la matrice n'a disparu ;
- le mode simple montre trois étapes, le compte unique par défaut, sans
  jargon, et le récapitulatif Service de connexion / Applications branchées /
  Premier compte.
"""

import html as html_module
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HTML = ROOT / "web" / "index.html"
JS = ROOT / "web" / "js" / "app.js"
CSS = ROOT / "web" / "css" / "app.css"

VUES = (
    "sante",
    "installation",
    "connexion",
    "sauvegardes",
    "alertes",
    "entretien",
    "journal",
)
LIBELLES_VUES = (
    "Sant&eacute;",
    "Installation",
    "Connexion",
    "Sauvegardes",
    "Alertes",
    "Entretien",
    "Journal",
)

# Identifiants et actions de la matrice « action -> emplacement proposé »
# (docs/REFONTE_GUI_SSO.md, section 3). Un élément peut être un id HTML, un
# data-action, un data-health-action ou une méthode Eel exposée côté JS.
MATRICE = (
    # Santé et renvois vers les vues dédiées
    "healthRefresh",
    "configure-domaine",
    "backup",
    "verify",
    "quarantine",
    "pull-offsite",
    "choose-offsite-dir",
    "disable-offsite-task",
    "install-backup-timer",
    "install-verify-timer",
    "configure-notify",
    "notify-test",
    "install",
    "audit",
    "repair-env",
    "configure-oidc",
    "register-apps",
    "restart-container",
    "open-fabhome",
    "open-pretgo",
    # Installation
    "action_upload_files",
    "action_cleanup_safe",
    "action_prepare_host",
    "action_data_safety",
    "action_restart",
    "action_status",
    "action_logs_all",
    "action_logs_app",
    # Alertes
    "action_clear_markers",
    "action_notify_status",
    # Sauvegardes
    "action_backup",
    "action_restore",
    "action_verify_snapshots",
    "action_test_restore",
    "action_quarantine_invalid_snapshots",
    "action_verify_timer_status",
    "action_install_verify_timer",
    "action_disable_verify_timer",
    "action_backup_timer_status",
    "action_install_backup_timer",
    "action_disable_backup_timer",
    "timerScheduleOpen",
    "action_choose_offsite_dir",
    "action_pull_backup",
    "action_enable_offsite_task",
    "action_disable_offsite_task",
    "action_scan_dirs",
    "action_inspect_dir",
    "action_fix_permissions",
    "action_archive_dir",
    "action_delete_dir",
    "keycloakBackup",
    "keycloakRestore",
    # Connexion et comptes
    "keycloakInstall",
    "keycloakReinstall",
    "keycloakStart",
    "keycloakStop",
    "keycloakRepair",
    "keycloakResetPassword",
    "keycloakRefresh",
    "keycloakUpdate",
    "keycloakLogs",
    "keycloakAppEnv",
    "keycloakExternalSwitch",
    "keycloakConsoleReveal",
    "keycloakConsoleCopy",
    "keycloakConsoleReset",
    "pretgoResetOpen",
    "posteRefresh",
    "posteAdd",
    # Entretien
    "entretienAnalyse",
    "entretienApply",
    "entretienSave",
    "maintenanceRefresh",
    "cleanupScan",
    "cleanupDelete",
    # Journal
    "btnClear",
    "btnUnlock",
    # Mode simple
    "simpleConnectionOpen",
    "simpleInstallUpdate",
    "simpleBackup",
    "simpleCopyAddresses",
)

# Actions présentes uniquement sous forme d'appel Eel ou de bouton rendu.
ACTIONS_DYNAMIQUES = {
    "backup": "action_backup",
    "verify": "action_verify_snapshots",
    "quarantine": "action_quarantine_invalid_snapshots",
    "pull-offsite": "action_pull_backup",
    "choose-offsite-dir": "action_choose_offsite_dir",
    "disable-offsite-task": "action_disable_offsite_task",
    "install-backup-timer": "action_install_backup_timer",
    "install-verify-timer": "action_install_verify_timer",
    "configure-notify": "openHealthConfig",
    "notify-test": "sendNotifyTest",
    "install": "action_install",
    "audit": "action_audit",
    "repair-env": "action_repair_env",
    "configure-oidc": "openHealthConfig",
    "register-apps": "action_register_apps",
    "restart-container": "action_health_restart_container",
    "open-fabhome": "openHealthUrl",
    "open-pretgo": "openHealthUrl",
    "action_notify_status": "action_notify_status",
    "action_logs_all": "action_logs_all",
    "action_logs_app": "action_logs_app",
    "action_restart": "action_restart",
    "action_status": "action_status",
    "action_install": "action_install",
    "action_update": "action_update",
}


def bloc(html, debut_id, fin_id=None, inclusif=False):
    debut = html.index(f'id="{debut_id}"')
    if fin_id is None:
        return html[debut:]
    fin = html.index(fin_id, debut + (0 if inclusif else 1))
    return html[debut:fin]


class MenuEtVuesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = HTML.read_text(encoding="utf-8")
        cls.js = JS.read_text(encoding="utf-8")
        cls.texte = html_module.unescape(cls.html)

    def test_menu_avance_a_sept_entrees_dans_l_ordre(self):
        nav = self.html[
            self.html.index('id="mainNav"') : self.html.index("</nav>")
        ]
        vues = re.findall(r'data-view="([a-z]+)"', nav)
        self.assertEqual(tuple(vues), VUES)
        for libelle in LIBELLES_VUES:
            self.assertIn(libelle, nav)

    def test_sept_vues_et_plus_aucune_ancienne(self):
        vues = re.findall(r'<section class="view[^"]*" id="view-([a-z]+)"', self.html)
        self.assertEqual(tuple(vues), VUES)
        for ancienne in ("view-nettoyage", "view-beta"):
            self.assertNotIn(ancienne, self.html)
        titres = self.js[
            self.js.index("const VIEW_TITLES =") : self.js.index("let currentView")
        ]
        self.assertNotIn("nettoyage:", titres)
        self.assertNotIn("beta:", titres)
        self.assertIn("entretien: \"Entretien\"", titres)
        self.assertIn("connexion: \"Connexion\"", titres)

    def test_javascript_des_sept_vues(self):
        for vue in VUES:
            self.assertIn(f'{vue}: "', self.js)
        self.assertIn('if (name === "entretien"', self.js)
        self.assertIn('if (name === "connexion")', self.js)
        self.assertIn("refreshKeycloak();", self.js)

    def test_sante_est_une_vue_de_synthese(self):
        sante = bloc(self.html, "view-sante", 'id="view-installation"')
        self.assertNotIn("action-grid", sante)
        self.assertNotIn("healthJournalCard", sante)
        self.assertNotIn("keycloakCard", sante)
        self.assertNotIn("maintenanceCard", sante)
        self.assertNotIn("posteCard", sante)
        self.assertIn("healthRefresh", sante)
        self.assertIn("healthCard", sante)
        self.assertIn('data-view-target="installation"', sante)
        self.assertIn('data-view-target="sauvegardes"', sante)
        self.assertIn('data-view-target="connexion"', sante)
        self.assertIn('data-view-target="entretien"', sante)
        # Les contrôles détaillés renvoient vers la vue dédiée.
        self.assertIn("HEALTH_VIEW_LINKS", self.js)
        self.assertIn("bouton.dataset.viewTarget = lien[0]", self.js)
        self.assertIn("liensVus.has(lien[0])", self.js)
        self.assertIn('"Ouvrir Sauvegardes"', self.js)
        self.assertIn('"Ouvrir Installation"', self.js)
        self.assertIn('"Ouvrir Alertes"', self.js)
        self.assertIn('"Ouvrir Connexion"', self.js)

    def test_plus_de_journal_de_sante_en_double(self):
        self.assertNotIn("healthJournalCard", self.html)
        self.assertNotIn("journalToggle", self.html)

    def test_une_carte_par_vue(self):
        installation = bloc(self.html, "view-installation", 'id="view-connexion"')
        connexion = bloc(self.html, "view-connexion", 'id="view-sauvegardes"')
        sauvegardes = bloc(self.html, "view-sauvegardes", 'id="view-alertes"')
        alertes = bloc(self.html, "view-alertes", 'id="view-entretien"')
        entretien = bloc(self.html, "view-entretien", 'id="view-journal"')
        journal = bloc(self.html, "view-journal", 'id="helpText"')

        # Installation : domaine, onglet Bêta et cartes locales/SSH.
        self.assertIn('id="guiDomaineCard"', installation)
        self.assertIn('data-health-action="configure-domaine"', installation)
        self.assertIn('id="betaPane"', installation)
        self.assertIn('id="betaGoSimple"', installation)
        self.assertNotIn('data-action="action_install_beta"', installation)
        self.assertNotIn('data-action="action_back_to_stable"', installation)
        self.assertNotIn('data-health-action="configure-domaine"', connexion + sauvegardes + alertes + entretien + journal)

        # Connexion : service de connexion, comptes de secours, postes.
        for identifiant in (
            "keycloakCard",
            "suiteAdminTitleAdvanced",
            "pretgoAdminCard",
            "posteCard",
        ):
            self.assertIn(identifiant, connexion)
        self.assertIn("Service de connexion", html_module.unescape(connexion))
        self.assertIn("Comptes de secours", html_module.unescape(connexion))
        self.assertIn("Postes partagés", html_module.unescape(connexion))

        # Sauvegardes : les sauvegardes de la connexion y sont rangées.
        self.assertIn("guiKeycloakBackup", sauvegardes)
        self.assertIn("keycloakBackup", sauvegardes)
        self.assertIn("keycloakRestore", sauvegardes)

        # Alertes : l'acquittement y est, et une seule fois.
        self.assertEqual(
            self.html.count('data-action="action_clear_markers"'), 1
        )
        self.assertIn('data-action="action_clear_markers"', alertes)
        self.assertIn("Acquitter les alertes", html_module.unescape(alertes))

        # Entretien : entretien, espace, nettoyage et dossiers.
        for identifiant in (
            "entretienCard",
            "maintenanceCard",
            "cleanupCard",
            "dirsCard",
        ):
            self.assertIn(f'id="{identifiant}"', entretien)
        self.assertIn("action_scan_dirs", entretien)
        self.assertIn("Dossiers et permissions", html_module.unescape(entretien))

        # Journal : terminal complet, boutons traduits.
        self.assertIn("btnClear", journal)
        self.assertIn("&#x1F9F9; Effacer", journal)
        self.assertIn("&#x26A1; D&eacute;bloquer", journal)

    def test_un_seul_bouton_beta_et_bonne_aide(self):
        self.assertNotIn('data-action="action_install_beta"', self.html)
        self.assertNotIn('data-action="action_back_to_stable"', self.html)
        beta = bloc(self.html, "betaPane", 'id="view-connexion"')
        self.assertIn("betaGoSimple", beta)
        self.assertIn("Changer de version dans le mode simple", beta)
        self.assertIn("mode simple", beta)

    def test_boutons_uniques_pour_alertes_et_domaine(self):
        for selecteur in (
            'data-action="action_notify_status"',
            'data-health-action="configure-notify"',
            'data-health-action="notify-test"',
        ):
            self.assertEqual(self.html.count(selecteur), 1, selecteur)
        self.assertIn(
            'data-action="action_notify_status"',
            bloc(self.html, "view-alertes", 'id="view-entretien"'),
        )

    def test_cartes_phase_1_et_2_supprimees(self):
        self.assertNotIn("Phase 1", self.html)
        self.assertNotIn("Phase 2", self.html)
        self.assertNotIn("Pr&eacute;paration</small>", self.html)
        self.assertIn('id="installFlow"', self.html)
        self.assertIn("action_prepare_host", self.html)

    def test_toutes_les_actions_de_la_matrice_sont_presentes(self):
        manquantes = []
        for identifiant in MATRICE:
            present = (
                f'id="{identifiant}"' in self.html
                or f'data-action="{identifiant}"' in self.html
                or f'data-health-action="{identifiant}"' in self.html
                or f'id="{identifiant}"' in self.js
                or f'"{identifiant}"' in self.js
            )
            if not present:
                dynamique = ACTIONS_DYNAMIQUES.get(identifiant, identifiant)
                present = (
                    f'case "{identifiant}"' in self.js
                    or f"eel.{dynamique}" in self.js
                    or f'"{dynamique}"' in self.js
                )
            if not present:
                manquantes.append(identifiant)
        self.assertEqual(manquantes, [], f"actions disparues : {manquantes}")

    def test_actions_dynamiques_de_sante_et_eel(self):
        for fonction in (
            "action_register_apps",
            "action_health_restart_container",
            "action_backup",
            "action_verify_snapshots",
            "action_quarantine_invalid_snapshots",
            "action_pull_backup",
            "action_install_backup_timer",
            "action_install_verify_timer",
            "action_repair_env",
            "poste_add",
            "poste_revoke",
            "postes_list",
            "entretien_status",
            "offsite_status",
            "offsite_task_status",
        ):
            self.assertIn(fonction, self.js, fonction)
        self.assertIn("poste-revoquer", self.js)
        self.assertIn("poste-copier", self.js)

    def test_postes_et_comptes_dans_connexion(self):
        connexion = bloc(self.html, "view-connexion", 'id="view-sauvegardes"')
        self.assertIn("posteRefresh", connexion)
        self.assertIn("posteAdd", connexion)
        self.assertIn("pretgoResetOpen", connexion)
        self.assertIn("data-suite-admin", connexion)


class ModeSimpleTroisEtapesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = HTML.read_text(encoding="utf-8")
        cls.js = JS.read_text(encoding="utf-8")
        cls.css = CSS.read_text(encoding="utf-8")

    def _simple(self):
        return bloc(self.html, "simpleShell", 'id="appShell"')

    def _setup(self):
        debut = self.html.index('id="simpleSetup"')
        fin = self.html.index('id="simpleAddresses"', debut)
        return self.html[debut:fin]

    def test_trois_etapes_numerotees(self):
        setup = html_module.unescape(self._setup())
        self.assertIn("2. Comment la suite est-elle jointe ?", setup)
        self.assertIn("3. Comment se connecter ?", setup)
        self.assertIn("4. Ce que le bouton prépare", setup)
        self.assertIn("Les réglages suivants s'appliquent à :", html_module.unescape(self._simple()))

    def test_compte_unique_est_le_choix_par_defaut(self):
        setup = self._setup()
        sso = setup[setup.index('id="simpleSsoRadio"') :]
        self.assertIn("checked", sso[:40])
        self.assertNotIn("disabled", sso[:120])
        self.assertIn(
            "Un compte pour tout le monde",
            html_module.unescape(setup),
        )
        self.assertIn("recommand", html_module.unescape(setup).lower())
        self.assertIn("Compte admin local (secours)", html_module.unescape(setup))
        self.assertIn("issue de secours", html_module.unescape(setup))

    def test_recapitulatif_trois_lignes(self):
        setup = html_module.unescape(self._setup())
        self.assertIn('id="simpleReadiness"', self._setup())
        for ligne in (
            "Service de connexion",
            "Applications branchées",
            "Premier compte",
        ):
            self.assertIn(ligne, setup)
        self.assertIn("readyService", self._setup())
        self.assertIn("readyApps", self._setup())
        self.assertIn("readyAccount", self._setup())

    def test_aucun_jargon_dans_le_mode_simple(self):
        texte = " ".join(
            html_module.unescape(
                re.sub(r"<[^>]+>", " ", self._setup())
            ).split()
        )
        for mot in ("SSO", "Keycloak", "realm", "issuer", "client secret", "OIDC"):
            self.assertNotIn(mot, texte)
        self.assertIn("Un compte pour tout le monde", texte)

    def test_ordre_du_mode_simple(self):
        simple = self._simple()
        positions = [
            simple.index('id="simpleConnection"'),
            simple.index('id="simpleSetup"'),
            simple.index('id="simpleAddresses"'),
            simple.index('id="simpleBackupAlerts"'),
            simple.index('data-suite-admin aria-labelledby="suiteAdminTitleSimple"'),
            simple.index('class="simple-actions"'),
            simple.index('class="simple-journal"'),
            simple.index('class="simple-foot"'),
        ]
        self.assertEqual(positions, sorted(positions))
        self.assertIn("Quelle version veux-tu régler", simple)
        self.assertLess(
            simple.index('id="simpleSwitch"'), simple.index('id="simpleSetup"')
        )

    def test_css_de_la_refonte(self):
        for repere in (
            ".gui-view-head",
            ".gui-block-title",
            ".gui-quick-link",
            ".simple-readiness",
            ".simple-readiness-row--ok",
            ".simple-choice-cards",
            ".simple-result-account",
            "#75c4ed",
            "#292d30",
        ):
            self.assertIn(repere, self.css, repere)
        self.assertIn("interface v2.68", self.html)
        self.assertIn("21/12/2026", self.html)


if __name__ == "__main__":
    unittest.main()
