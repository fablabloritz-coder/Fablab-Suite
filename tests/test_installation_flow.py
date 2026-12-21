"""Frise de la procedure dans l'onglet Installation du GUI SSH.

La frise guide sans remplacer les boutons : chaque etape pointe sur l'action
deja exposee, affiche une phrase courte et une infobulle reliee au bouton.
"""
import html as html_module
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def texte_html(fragment):
    """Texte lisible : entites decodees, apostrophe et espace insecable unifies."""
    return (html_module.unescape(fragment)
            .replace("\xa0", " ")
            .replace("\u2019", "'"))

# Ordre reel d'utilisation, avec l'action existante de chaque etape.
ETAPES = [
    ("upload", "action_upload_files", "Envoi des fichiers", False),
    ("audit", "action_audit", "Audit serveur", True),
    ("cleanup", "action_cleanup_safe", "Nettoyage Docker", False),
    ("prepare", "action_prepare_host", "Préparation de l'hôte", True),
    ("repair", "action_repair_env", "Réparation de l'environnement", False),
    ("data-safety", "action_data_safety", "Sécurité des données", True),
    ("install", "action_install", "Installation", False),
    ("update", "action_update", "Mise à jour", False),
]


class InstallationFlowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
        cls.css = (ROOT / "web" / "css" / "app.css").read_text(encoding="utf-8")
        cls.js = (ROOT / "web" / "js" / "app.js").read_text(encoding="utf-8")
        section = re.search(
            r'<section class="install-flow".*?</section>', cls.html, re.S
        )
        assert section, "frise introuvable dans web/index.html"
        cls.flow = section.group(0)
        cls.etapes = re.findall(
            r'<li class="install-step" data-step="([^"]+)" '
            r'data-action="([^"]+)" data-required="(true|false)">(.*?)</li>',
            cls.flow,
            re.S,
        )

    def test_les_huit_etapes_sont_dans_l_ordre(self):
        self.assertEqual(
            [(cle, action) for cle, action, _requis, _bloc in self.etapes],
            [(cle, action) for cle, action, _libelle, _requis in ETAPES],
        )
        for index, (_cle, _action, _requis, bloc) in enumerate(self.etapes, start=1):
            self.assertIn(
                f'<span class="install-step-num" aria-hidden="true">{index}</span>',
                bloc,
            )

    def test_les_libelles_sont_ceux_demandes(self):
        textes = [texte_html(bloc) for _c, _a, _r, bloc in self.etapes]
        for texte, (_cle, _action, libelle, _requis) in zip(textes, ETAPES):
            self.assertIn(f">{libelle}</span>", texte)

    def test_les_etapes_facultatives_disent_si_besoin(self):
        # Les etapes 7 et 8 sont au choix, pas « si besoin ».
        facultatives = {"upload", "cleanup", "repair"}
        for cle, _action, _requis, bloc in self.etapes:
            texte = texte_html(bloc)
            if cle in facultatives:
                self.assertIn("si besoin", texte, cle)
            else:
                self.assertNotIn("si besoin", texte, cle)

    def test_chaque_etape_lance_une_action_existante(self):
        for cle, action, _requis, bloc in self.etapes:
            # Le bouton de l'etape porte la meme action que le bouton d'origine,
            # et suit le garde-fou SSH existant.
            self.assertIn(f'data-action="{action}"', bloc, cle)
            self.assertIn("install-step-btn action-btn ssh-btn", bloc, cle)
            self.assertGreaterEqual(
                self.html.count(f'data-action="{action}"'), 2, action
            )

    def test_phrase_courte_visible_sous_chaque_bouton(self):
        for cle, _action, _requis, bloc in self.etapes:
            court = re.search(
                r'<p class="install-step-short">(.*?)</p>', bloc, re.S
            )
            self.assertIsNotNone(court, cle)
            texte = texte_html(court.group(1)).strip()
            self.assertTrue(texte, cle)
            self.assertLess(len(texte), 80, cle)

    def test_infobulle_detaillee_et_reliee_au_bouton(self):
        for cle, _action, _requis, bloc in self.etapes:
            lien = re.search(r'aria-describedby="(installTip[^"]+)"', bloc)
            self.assertIsNotNone(lien, cle)
            info = re.search(
                rf'<span class="install-tip" role="tooltip" id="{lien.group(1)}">(.*?)</span>',
                bloc,
                re.S,
            )
            self.assertIsNotNone(info, cle)
            texte = texte_html(info.group(1))
            for attendu in ("Touche", "Ne touche pas", "En cas d'échec"):
                self.assertIn(attendu, texte, f"{cle}: {attendu}")

    def test_la_frise_dit_ce_qui_change_selon_le_canal(self):
        texte = texte_html(self.flow)
        self.assertIn("Préparation commune", texte)
        self.assertIn("stable et à la bêta", texte)
        self.assertIn("onglet « Bêta »", texte)
        self.assertIn("canal stable", texte)

    def test_infobulle_au_clavier_et_etape_suivante(self):
        self.assertIn(".install-step:focus-within .install-tip", self.css)
        self.assertIn(".install-step:hover .install-tip", self.css)
        self.assertIn(".install-step.is-next", self.css)
        self.assertIn(".install-step.is-done", self.css)
        self.assertIn('aria-live="polite"', self.flow)

    def test_le_clic_reutilise_le_gestionnaire_existant(self):
        # Une seule voie d'appel : la frise marque l'etape, puis dispatchAction
        # lance l'action comme le bouton d'origine.
        self.assertIn("function installStepForButton(btn)", self.js)
        self.assertIn('btn.closest("#sshPane")', self.js)
        self.assertIn("beginInstallStep(etape)", self.js)
        self.assertIn("dispatchAction(action, btn)", self.js)
        # La frise ne contient aucun appel direct : seulement data-action.
        self.assertNotIn("eel.", self.flow)


NODE = shutil.which("node")
DRIVER = ROOT / "tests" / "js" / "installation_flow_check.js"


@unittest.skipUnless(NODE, "node introuvable : test JS ignoré")
class InstallationFlowJsTest(unittest.TestCase):
    """Machine d'etat des etapes : succes, echec, reprise, annulation."""

    @classmethod
    def setUpClass(cls):
        proc = subprocess.run(
            [NODE, str(DRIVER), str(ROOT / "web" / "js" / "app.js")],
            cwd=str(ROOT),
            capture_output=True,
            text=True, encoding="utf-8",
            timeout=30,
        )
        if proc.returncode != 0:
            raise AssertionError(
                "le pilote JS a echoue (code %s) :\n%s"
                % (proc.returncode, proc.stderr)
            )
        cls.scenarios = json.loads(proc.stdout)["scenarios"]

    def test_succes_coche_l_etape(self):
        self.assertEqual(
            self.scenarios["succes"], {"faite": True, "aRevoir": False}
        )

    def test_echec_apres_succes_retire_la_coche(self):
        self.assertEqual(
            self.scenarios["echec_apres_succes"],
            {"faite": False, "aRevoir": True},
        )

    def test_reprise_efface_l_erreur(self):
        self.assertEqual(
            self.scenarios["reprise"], {"faite": True, "aRevoir": False}
        )

    def test_action_annulee_ne_marque_rien(self):
        self.assertEqual(
            self.scenarios["annulation"], {"faite": False, "aRevoir": False}
        )

    def test_seul_le_tag_log_err_compte(self):
        self.assertTrue(self.scenarios["tag_erreur"])
        self.assertFalse(self.scenarios["tag_tiret"])
        self.assertFalse(self.scenarios["tag_avertissement"])
        self.assertFalse(self.scenarios["tag_sans_action"])


if __name__ == "__main__":
    unittest.main()
