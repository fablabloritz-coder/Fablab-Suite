"""Mode simple du centre de controle (GUI du lanceur, dossier `web/`).

Trois familles de controles, sans navigateur :

- le balisage garde l'interface avancee entiere (sept rubriques, toutes les
  actions) et ajoute le mode simple avec deux actions seulement ;
- le pilote `tests/js/simple_mode_check.js` execute `web/js/app.js` avec un DOM
  et un `localStorage` simules : ligne d'etat, bandeau de probleme, journal de
  cinq lignes, memoire du choix et appels Eel ;
- la feuille de style isole le mode simple sans toucher aux regles existantes.

Les captures Playwright vivent dans `docs/captures/gui-mode-simple/` et sont
regenerees par `tools/gui_capture/capture_gui.py`.
"""

import html as html_module
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HTML = ROOT / "web" / "index.html"
JS = ROOT / "web" / "js" / "app.js"
CSS = ROOT / "web" / "css" / "app.css"
DRIVER = ROOT / "tests" / "js" / "simple_mode_check.js"
NODE = shutil.which("node")

VUES = ("sante", "installation", "connexion", "sauvegardes", "alertes", "entretien", "journal")
ACTIONS_GARDEES = (
    "action_update",
    "action_backup",
    "action_install",
    "action_install_beta",
    "action_back_to_stable",
    "action_restart",
    "action_cleanup_safe",
    "action_restore",
    "action_verify_snapshots",
    "action_test_restore",
    "action_delete_dir",
)


class SimpleModeMarkupTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = HTML.read_text(encoding="utf-8")
        cls.js = JS.read_text(encoding="utf-8")
        cls.css = CSS.read_text(encoding="utf-8")

    def test_le_mode_simple_est_affiche_par_defaut(self):
        self.assertIn('<body class="mode-simple">', self.html)
        self.assertIn('id="simpleShell"', self.html)
        # Le mode simple precede la coquille avancee, qui reste intacte.
        self.assertLess(self.html.index('id="simpleShell"'), self.html.index('id="appShell"'))

    def test_nom_canal_et_date_de_version(self):
        debut = self.html.index('id="simpleShell"')
        fin = self.html.index('id="appShell"', debut)
        entete = self.html[debut:fin]
        self.assertIn("FabLab Suite", entete)
        self.assertIn('id="simpleChannel"', entete)
        self.assertRegex(entete, r"interface v\d+\.\d+")
        self.assertRegex(entete, r"\d{2}/\d{2}/\d{4}")

    def test_une_seule_version_d_interface_dans_le_html(self):
        # Le lanceur lit la premiere ligne « interface vX.YY » : deux valeurs
        # differentes dans la page feraient choisir une version perimee.
        versions = set(re.findall(r"interface v(\d+\.\d+)", self.html))
        self.assertEqual(len(versions), 1, versions)

    def test_quelle_version_est_active(self):
        debut = self.html.index('id="simpleShell"')
        fin = self.html.index('id="appShell"', debut)
        bloc = self.html[debut:fin]
        # Une seule phrase affirmative, pas de tableau de versions.
        self.assertIn("Version active en ce moment", html_module.unescape(bloc))
        self.assertIn('id="simpleActiveText"', bloc)
        self.assertIn('id="simpleActiveDot"', bloc)
        self.assertIn('id="simpleCompare"', bloc)
        self.assertIn('id="simpleGap"', bloc)
        self.assertIn('id="simpleExplain"', bloc)
        self.assertNotIn("<table", bloc)
        self.assertLess(bloc.index('id="simpleCompare"'), bloc.index('id="simpleAlert"'))
        self.assertIn(".simple-version--inactive", self.css)

    def test_une_action_et_une_sauvegarde(self):
        debut = self.html.index('id="simpleShell"')
        fin = self.html.index('id="appShell"', debut)
        bloc = self.html[debut:fin]
        boutons = re.findall(r'<button[^>]*class="[^"]*action-btn[^"]*"[^>]*id="([^"]+)"', bloc)
        self.assertEqual(boutons, ["simpleBackup"])
        # Installer et mettre a jour sont un seul geste, dans la mise en route.
        self.assertIn('id="simpleInstallUpdate"', bloc)
        self.assertNotIn('id="simpleUpdate"', bloc)
        # Sauvegarder est une action serveur, comme le bouton avance : elle est
        # inactive en mode Local (classe ssh-btn).
        sauvegarde = re.search(r'<button[^>]*id="simpleBackup"', bloc).group(0)
        self.assertIn("ssh-btn", sauvegarde)
        self.assertIn('runSimpleAction("action_backup"', self.js)

    def test_journal_visible_avec_detail_a_un_clic(self):
        texte = html_module.unescape(self.html)
        self.assertIn('id="simpleJournalLines"', texte)
        self.assertIn("les 5 dernières lignes", texte)
        self.assertTrue('id="simpleJournalToggle"' in texte)
        self.assertTrue("tout afficher" in texte)
        self.assertTrue("SIMPLE_JOURNAL_PREVIEW = 5" in self.js)

    def test_case_interface_avancee_et_memoire_navigateur(self):
        self.assertIn('id="simpleAdvanced"', self.html)
        # Visible aussi dans le menu avance : on peut toujours revenir.
        self.assertIn('id="sidebarAdvanced"', self.html)
        self.assertEqual(
            self.js.count("setInterfaceMode(e.target.checked, true)"),
            2,
            "les deux cases doivent partager la meme bascule",
        )
        self.assertIn('const SIMPLE_MODE_KEY = "fabsuite.modeAvance"', self.js)
        self.assertIn('window.localStorage.setItem(SIMPLE_MODE_KEY', self.js)
        self.assertIn('setInterfaceMode(simpleStorageRead() === "1", false)', self.js)
        # Le choix est lu avant la peinture : pas d'ecran simple clignotant.
        self.assertIn('localStorage.getItem("fabsuite.modeAvance") === "1"', self.html)
        self.assertIn("html.mode-avance .simple-shell { display: none; }", self.css)

    def test_interface_avancee_entiere(self):
        for vue in VUES:
            self.assertTrue(f'data-view="{vue}"' in self.html, vue)
            self.assertTrue(f'id="view-{vue}"' in self.html, vue)
        self.assertEqual(len(re.findall(r'data-view="[a-z]+"', self.html)), 7)
        self.assertEqual(len(re.findall(r'<section class="view', self.html)), 7)
        for action in ACTIONS_GARDEES:
            self.assertTrue(f'data-action="{action}"' in self.html, action)

    def test_css_isole_le_mode_simple(self):
        self.assertIn(".mode-simple .app-shell { display: none; }", self.css)
        self.assertIn("body:not(.mode-simple) .simple-shell { display: none; }", self.css)
        self.assertIn("#75c4ed", self.css)
        self.assertIn("animation: simple-alert-in 140ms", self.css)
        self.assertIn("@media (max-width: 520px)", self.css)

    def test_le_bandeau_n_est_jamais_une_ligne_de_journal_seule(self):
        """Cause, action et journal viennent ensemble."""
        self.assertIn('controle.cause || controle.detail', self.js)
        self.assertIn('"À faire : " + simpleActionSentence(controle.action)', self.js)
        self.assertIn("simpleProblemLines()", self.js)


@unittest.skipUnless(NODE, "node introuvable : test du mode simple ignore")
class SimpleModeJsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for chemin in (JS, DRIVER):
            if not chemin.is_file():
                raise AssertionError(f"fichier introuvable : {chemin}")
        proc = subprocess.run(
            [NODE, str(DRIVER), str(JS)],
            cwd=str(ROOT),
            capture_output=True,
            text=True, encoding="utf-8",
            timeout=120,
        )
        if proc.returncode != 0:
            raise AssertionError(
                "le pilote JS a echoue (code %s) :\n%s" % (proc.returncode, proc.stderr)
            )
        cls.mesures = json.loads(proc.stdout)["scenarios"]

    def mesure(self, nom):
        self.assertIn(nom, self.mesures, f"scenario absent du pilote : {nom}")
        return self.mesures[nom]

    def test_ligne_d_etat_en_francais_simple(self):
        normal = self.mesure("normal")
        self.assertEqual(
            normal["etat"],
            "Tout va bien · 5 apps en marche · sauvegarde de 18h04 vérifiée",
        )
        self.assertEqual(normal["etatClass"], "simple-status simple-status--ok")
        self.assertEqual(normal["icone"], "✓")
        self.assertEqual(normal["canal"], "Canal bêta")
        self.assertEqual(normal["corps"], "mode-simple")
        self.assertFalse(normal["alerteVisible"], "aucun bandeau quand tout va bien")

    def test_cinq_dernieres_lignes_et_detail(self):
        normal = self.mesure("normal")
        self.assertEqual(len(normal["apercu"]), 5)
        self.assertEqual(normal["titreBoutonJournal"], "tout afficher")
        self.assertIn("log-err", normal["apercu"][-1]["className"])
        ouvert = self.mesure("journalOuvert")
        self.assertTrue(ouvert["ouvert"])
        self.assertEqual(len(ouvert["lignes"]), 9)
        self.assertEqual(ouvert["titreBoutonJournal"], "réduire")
        self.assertEqual(ouvert["aria"], "true")
        self.assertTrue(self.mesure("journalReferme")["ferme"])

    def test_version_active_et_la_plus_recente(self):
        """Stable actif : la ligne l'affirme, l'ecart est dit en clair."""
        stable = self.mesure("versionsStable")
        self.assertEqual(stable["actif"], "Stable du 12/12")
        self.assertEqual(
            stable["point"], "simple-active-dot simple-active-dot--stable"
        )
        self.assertEqual(
            stable["compare"],
            "Stable du 12/12 · Bêta du 11/12 → la plus récente : Stable",
        )
        self.assertEqual(
            stable["ecart"],
            "Le stable a 1 changement que la bêta n'a pas encore.",
        )
        self.assertEqual(
            stable["explication"],
            "Vous êtes sur le stable. C'est la version que vous gardez au lycée.",
        )
        # La version non active est plus discrete, jamais cachee.
        self.assertEqual(
            stable["classes"],
            ["simple-version simple-version--active",
             "simple-version simple-version--inactive"],
        )

    def test_beta_active_et_en_avance(self):
        beta = self.mesure("versionsBeta")
        self.assertEqual(beta["actif"], "Bêta du 12/12")
        self.assertEqual(beta["point"], "simple-active-dot simple-active-dot--beta")
        self.assertEqual(
            beta["compare"],
            "Stable du 09/12 · Bêta du 12/12 → la plus récente : Bêta",
        )
        self.assertEqual(
            beta["ecart"],
            "La bêta a 3 nouveautés que le stable n'a pas encore.",
        )
        self.assertEqual(
            beta["explication"],
            "Vous êtes sur la bêta. Elle peut casser, elle sert à tester les nouveautés.",
        )

    def test_versions_identiques_ou_beta_absente(self):
        identiques = self.mesure("versionsIdentiques")
        self.assertEqual(identiques["compare"], "Stable du 12/12 · Bêta du 12/12")
        self.assertNotIn("la plus récente", identiques["compare"])
        self.assertEqual(identiques["ecart"], "Les deux versions sont identiques.")

        sans_beta = self.mesure("versionsSansBeta")
        self.assertEqual(sans_beta["actif"], "Stable du 12/12")
        self.assertEqual(sans_beta["compare"], "Stable du 12/12 · Bêta non installée")
        self.assertEqual(sans_beta["ecart"], "La bêta n'est pas installée.")

    def test_versions_non_lues_ne_sont_pas_devinees(self):
        non_lues = self.mesure("versionsNonLues")
        self.assertEqual(non_lues["actif"], "non lue")
        self.assertEqual(
            non_lues["point"], "simple-active-dot simple-active-dot--unread"
        )
        self.assertEqual(non_lues["compare"], "Stable et bêta non lues.")
        self.assertEqual(non_lues["ecart"], "")
        self.assertEqual(
            non_lues["explication"],
            "Connectez-vous en SSH pour savoir quelle version est active.",
        )

    def test_probleme_visible_en_clair_avec_action_et_journal(self):
        probleme = self.mesure("probleme")
        self.assertEqual(probleme["etat"], "2 problèmes à régler · 4 apps en marche")
        self.assertEqual(probleme["etatClass"], "simple-status simple-status--blocked")
        self.assertTrue(probleme["alerteVisible"])
        self.assertEqual(probleme["alerteClass"], "simple-alert")
        texte = "\n".join(probleme["alerte"])
        self.assertIn("Aucun snapshot valide", texte)
        self.assertIn("fabsuite-fabtrack-1 n'est pas démarré", texte)
        # L'action est donnee en une phrase, sans le detail complet du GUI.
        self.assertIn("À faire : Clique sur « Relancer la sauvegarde ».", texte)
        self.assertNotIn("bouton dédié", texte)
        # Les dernieres lignes concernees du journal accompagnent le bandeau.
        self.assertIn("[ERREUR] fabsuite-fabtrack-1", texte)
        self.assertIn("[ERREUR] sauvegarde impossible", texte)
        self.assertIn("Voir le détail et agir dans l'interface avancée", texte)

    def test_blocage_et_avertissements_comptes_ensemble(self):
        """Un blocage ne cache plus les avertissements, et le total est coherent."""
        mixte = self.mesure("mixte")
        self.assertEqual(
            mixte["etat"],
            "1 problème à régler · 5 points à surveiller · 1 app en marche",
        )
        texte = "\n".join(mixte["alerte"])
        self.assertIn("1 problème à régler · 5 points à surveiller", texte)
        self.assertIn("Et 3 autre(s) dans l'interface avancée.", texte)
        self.assertIn("Copie hors-site", texte)

    def test_choix_d_interface_memorise(self):
        avance = self.mesure("avance")
        self.assertEqual(avance["memoire"], "1")
        self.assertEqual(avance["corps"], "")
        self.assertTrue(avance["simpleCase"] and avance["menuCase"])
        retour = self.mesure("retourSimple")
        self.assertEqual(retour["memoire"], "0")
        self.assertEqual(retour["corps"], "mode-simple")
        self.assertFalse(retour["simpleCase"] or retour["menuCase"])

    def test_la_sauvegarde_appelle_la_fonction_existante(self):
        self.assertEqual(self.mesure("sauvegarde")["appels"], ["action_backup"])


if __name__ == "__main__":
    unittest.main()
