"""Tests : écran de chargement du lanceur (étapes, coches, avertissements).

Le pilote Node `tests/js/chargement_lanceur_check.js` exécute le vrai
`web/js/app.js` avec un DOM et Eel simulés. Les tests statiques vérifient le
contenu de `web/index.html`, `web/css/app.css` et `web/js/app.js`.
"""

import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HTML = ROOT / "web" / "index.html"
CSS = ROOT / "web" / "css" / "app.css"
JS = ROOT / "web" / "js" / "app.js"
DRIVER = ROOT / "tests" / "js" / "chargement_lanceur_check.js"
NODE = shutil.which("node")

LIBELLES_DEMARRAGE = [
    "Connexion au serveur…",
    "Vérification de la version…",
    "Vérifications de la suite…",
    "Ouverture de FabLab Suite…",
]


@unittest.skipUnless(NODE, "node introuvable : test de l'écran de chargement ignoré")
class ChargementLanceurJsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        proc = subprocess.run(
            [NODE, str(DRIVER), str(JS)],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=120,
        )
        if proc.returncode != 0:
            raise AssertionError(
                "le pilote JS de l'écran de chargement a échoué (code %s) :\n%s"
                % (proc.returncode, proc.stderr)
            )
        cls.mesures = json.loads(proc.stdout)["scenarios"]

    def test_demarrage_une_ligne_par_etape(self):
        ecran = self.mesures["demarrage_connexion"]
        self.assertTrue(ecran["visible"])
        self.assertTrue(ecran["inertSimple"])
        self.assertEqual(ecran["app"], "suite")
        self.assertEqual(ecran["marque"], "⚒")
        self.assertEqual(ecran["titre"], "Démarrage de la suite")
        self.assertEqual(ecran["ariaBusy"], "true")
        self.assertEqual(
            [ligne["libelle"] for ligne in ecran["lignes"]], LIBELLES_DEMARRAGE
        )
        self.assertEqual(ecran["nombreLignesListe"], 4)
        self.assertEqual(
            [ligne["etat"] for ligne in ecran["lignes"]],
            ["en-cours", "attente", "attente", "attente"],
        )
        # Attente discrète sur l'étape en cours : anneau animé, pas de texte.
        premiere = ecran["lignes"][0]
        self.assertEqual(premiere["ico"], "")
        self.assertIn("chargement-attente", premiere["icoClasse"])
        self.assertNotIn("--statique", premiere["icoClasse"])
        self.assertEqual(premiere["ariaCourant"], "step")
        self.assertEqual(premiere["etatSr"], "en cours")
        self.assertIn("chargement-etape--en-cours", premiere["ligneClasse"])
        # Étapes à venir : cercle vide, aucune coche.
        for ligne in ecran["lignes"][1:]:
            self.assertEqual(ligne["ico"], "○")
            self.assertEqual(ligne["etat"], "attente")
            self.assertEqual(ligne["etatSr"], "en attente")
            self.assertEqual(ligne["ariaCourant"], "false")

    def test_etape_passee_porte_une_coche(self):
        ecran = self.mesures["demarrage_version_en_cours"]
        self.assertTrue(ecran["visible"])
        self.assertEqual(
            [ligne["etat"] for ligne in ecran["lignes"]],
            ["ok", "en-cours", "attente", "attente"],
        )
        self.assertEqual(ecran["lignes"][0]["ico"], "✅")
        self.assertEqual(ecran["lignes"][0]["etatSr"], "terminé")
        self.assertEqual(ecran["lignes"][1]["ico"], "")
        self.assertEqual(ecran["lignes"][1]["etatSr"], "en cours")
        self.assertIn("chargement-attente", ecran["lignes"][1]["icoClasse"])
        self.assertEqual(ecran["lignes"][2]["ico"], "○")
        self.assertEqual(ecran["lignes"][3]["ico"], "○")

    def test_version_lente_devient_un_avertissement_sans_bloquer(self):
        pendant = self.mesures["demarrage_suite_en_cours"]
        self.assertEqual(pendant["lignes"][0]["ico"], "✅")
        self.assertEqual(pendant["lignes"][1]["etat"], "attention")
        self.assertEqual(pendant["lignes"][1]["ico"], "⚠️")
        self.assertIn("Version non vérifiée", pendant["lignes"][1]["detail"])
        self.assertEqual(pendant["lignes"][2]["etat"], "en-cours")
        self.assertIn("chargement-attente", pendant["lignes"][2]["icoClasse"])
        fin = self.mesures["demarrage_lent_fini"]
        self.assertFalse(fin["visible"])
        self.assertFalse(fin["inertSimple"])
        self.assertEqual(fin["ariaBusy"], "false")
        self.assertEqual(
            [ligne["etat"] for ligne in fin["lignes"]],
            ["ok", "attention", "attention", "ok"],
        )
        self.assertEqual(
            [ligne["ico"] for ligne in fin["lignes"]], ["✅", "⚠️", "⚠️", "✅"]
        )
        self.assertEqual(fin["lignes"][1]["etatSr"], "avertissement")
        self.assertIn("Vérifications non lues", fin["lignes"][2]["detail"])
        # La session reste ouverte et la ligne existante le dit.
        self.assertIn(
            "Connecté à fablab@192.168.1.50",
            self.mesures["demarrage_lent_ligne"]["ligne"],
        )
        self.assertFalse(self.mesures["demarrage_lent_ligne"]["indicateurLigne"])

    def test_verification_en_attente_ne_bloque_pas_la_suivante(self):
        reprise = self.mesures["reprise_canal"]
        self.assertEqual(reprise["appels"], 2)
        self.assertTrue(reprise["ok"])
        self.assertTrue(reprise["verrouLibre"])
        self.assertEqual(reprise["versionEtat"], "ok")

    def test_version_en_echec_reste_un_avertissement(self):
        ecran = self.mesures["version_echec"]
        self.assertFalse(ecran["visible"])
        self.assertEqual(ecran["lignes"][0]["ico"], "✅")
        self.assertEqual(ecran["lignes"][1]["etat"], "attention")
        self.assertEqual(ecran["lignes"][1]["ico"], "⚠️")
        self.assertIn("Version non vérifiée", ecran["lignes"][1]["detail"])
        self.assertEqual(
            [ligne["etat"] for ligne in ecran["lignes"]],
            ["ok", "attention", "ok", "ok"],
        )
        self.assertEqual(self.mesures["version_echec_ligne"]["versionEtat"], "attention")
        self.assertIn(
            "Connecté à fablab@192.168.1.50",
            self.mesures["version_echec_ligne"]["ligne"],
        )

    def test_demarrage_reussi_coche_toutes_les_etapes(self):
        ecran = self.mesures["demarrage_reussi"]
        self.assertFalse(ecran["visible"])
        self.assertEqual(
            [ligne["libelle"] for ligne in ecran["lignes"]], LIBELLES_DEMARRAGE
        )
        self.assertEqual(
            [ligne["etat"] for ligne in ecran["lignes"]], ["ok", "ok", "ok", "ok"]
        )
        self.assertEqual(
            [ligne["ico"] for ligne in ecran["lignes"]], ["✅", "✅", "✅", "✅"]
        )
        self.assertEqual(ecran["ariaBusy"], "false")
        mesures = self.mesures["demarrage_reussi_ligne"]
        self.assertEqual(mesures["versionEtat"], "ok")
        self.assertIn("Connecté à fablab@192.168.1.50", mesures["ligne"])
        self.assertTrue(mesures["boutonCache"])

    def test_echec_connexion_montre_un_avertissement_puis_la_phrase(self):
        ecran = self.mesures["echec_connexion"]
        self.assertFalse(ecran["visible"])
        self.assertEqual(ecran["lignes"][0]["etat"], "attention")
        self.assertEqual(ecran["lignes"][0]["ico"], "⚠️")
        self.assertEqual(ecran["lignes"][0]["detail"], "Serveur injoignable.")
        self.assertEqual(
            [ligne["etat"] for ligne in ecran["lignes"]],
            ["attention", "attente", "attente", "attente"],
        )
        mesures = self.mesures["echec_connexion_ligne"]
        self.assertIn("Serveur injoignable", mesures["ligne"])
        self.assertEqual(mesures["bouton"], "Se reconnecter")
        self.assertFalse(mesures["boutonCache"])

    def test_reconnexion_meme_ecran_et_memes_etapes(self):
        attente = self.mesures["reconnexion_attente"]
        self.assertTrue(attente["visible"])
        self.assertEqual(attente["titre"], "Reconnexion au serveur")
        self.assertEqual(attente["app"], "suite")
        self.assertEqual(
            [ligne["libelle"] for ligne in attente["lignes"]], LIBELLES_DEMARRAGE
        )
        self.assertEqual(
            [ligne["etat"] for ligne in attente["lignes"]],
            ["en-cours", "attente", "attente", "attente"],
        )
        self.assertIn("chargement-attente", attente["lignes"][0]["icoClasse"])
        self.assertEqual(self.mesures["reconnexion_appels"], 2)
        fin = self.mesures["reconnexion_finie"]
        self.assertFalse(fin["visible"])
        self.assertEqual(
            [ligne["ico"] for ligne in fin["lignes"]], ["✅", "✅", "✅", "✅"]
        )

    def test_mouvement_reduit_remplace_l_anneau_par_un_symbole_fixe(self):
        ecran = self.mesures["mouvement_reduit"]
        premiere = ecran["lignes"][0]
        self.assertEqual(premiere["etat"], "en-cours")
        self.assertEqual(premiere["ico"], "⏳")
        self.assertIn("chargement-attente--statique", premiere["icoClasse"])
        self.assertNotIn("chargement-attente ", premiere["icoClasse"] + " ")

    def test_ouverture_app_nomme_l_app_et_garde_son_identite(self):
        ecran = self.mesures["ouverture_app"]
        self.assertTrue(ecran["visible"])
        self.assertEqual(ecran["app"], "fabhome")
        self.assertEqual(ecran["marque"], "🏠")
        self.assertEqual(ecran["nom"], "FabHome")
        self.assertEqual(ecran["titre"], "Ouverture de l'application")
        self.assertEqual(
            [ligne["libelle"] for ligne in ecran["lignes"]],
            [
                "Connexion au serveur…",
                "Vérification de la version…",
                "Vérifications de la suite…",
                "Ouverture de FabHome…",
            ],
        )
        self.assertEqual(
            [ligne["etat"] for ligne in ecran["lignes"]],
            ["ok", "ok", "ok", "en-cours"],
        )
        self.assertEqual(
            self.mesures["ouverture_app_appel"], ["http://192.168.1.50:3001/"]
        )
        fin = self.mesures["ouverture_app_fin"]
        self.assertTrue(fin["visible"])
        self.assertEqual(fin["lignes"][3]["etat"], "ok")
        self.assertEqual(fin["lignes"][3]["ico"], "✅")
        self.assertFalse(self.mesures["ouverture_app_ferme"]["visible"])

    def test_ouverture_app_en_echec_affiche_un_avertissement(self):
        ecran = self.mesures["ouverture_echec"]
        self.assertTrue(ecran["visible"])
        self.assertEqual(ecran["app"], "fabtrack")
        self.assertEqual(ecran["marque"], "🛠️")
        self.assertEqual(ecran["lignes"][3]["libelle"], "Ouverture de FabTrack…")
        self.assertEqual(ecran["lignes"][3]["etat"], "attention")
        self.assertEqual(ecran["lignes"][3]["ico"], "⚠️")
        self.assertIn("navigateur", ecran["lignes"][3]["detail"])
        self.assertFalse(self.mesures["ouverture_echec_ferme"]["visible"])

    def test_mode_local_sans_ecran_de_chargement(self):
        ecran = self.mesures["mode_local"]
        self.assertFalse(ecran["visible"])
        self.assertEqual(ecran["lignes"], [])
        self.assertEqual(self.mesures["mode_local_appels"], 0)

    def test_identites_des_cinq_applications(self):
        identites = {item["nom"]: item for item in self.mesures["identites"]}
        self.assertEqual(identites["FabHome"]["emoji"], "🏠")
        self.assertEqual(identites["FabTrack"]["emoji"], "🛠️")
        self.assertEqual(identites["PretGo"]["emoji"], "📦")
        self.assertEqual(identites["FabBoard"]["emoji"], "📺")
        self.assertEqual(identites["FabInventory"]["emoji"], "💻")
        self.assertEqual(identites["FabLab Suite"]["emoji"], "⚒")
        self.assertNotIn("accent", identites["FabTrack"])
        self.assertNotIn("fort", identites["FabTrack"])
        self.assertEqual(
            self.mesures["libelles_app"][3], "Ouverture de FabTrack…"
        )


class ChargementLanceurStatiqueTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = HTML.read_text(encoding="utf-8")
        cls.css = CSS.read_text(encoding="utf-8")
        cls.js = JS.read_text(encoding="utf-8")

    def test_html_contient_l_ecran_de_chargement(self):
        for repere in (
            'id="chargementLanceur"',
            'id="chargementMarque"',
            'id="chargementApp"',
            'id="chargementTitre"',
            'id="chargementTexte"',
            'id="chargementEtapes"',
            'id="chargementCarte" tabindex="-1"',
            'role="dialog"',
            'aria-modal="true"',
            'aria-live="polite"',
            'data-app="suite"',
        ):
            self.assertIn(repere, self.html, repere)
        self.assertIn("interface v2.73", self.html)
        self.assertIn('id="sidebarVersion">v2.73<', self.html)

    def test_css_sobre_identites_et_mouvement_reduit(self):
        for repere in (
            ".chargement {",
            ".chargement-etapes {",
            ".chargement-etape--ok",
            ".chargement-etape--en-cours",
            ".chargement-etape--attention",
            ".chargement-attente {",
            '@media (prefers-reduced-motion: reduce)',
            '.chargement[data-app="fabhome"]',
            '#f9dd70',
            '#8FD9B6',
            '#75c4ed',
            '#caade5',
            '#fea087',
            "#a16207",
            "#0E7C5A",
            "#0369a1",
            "#6b21a8",
            "#9a3412",
        ):
            self.assertIn(repere, self.css, repere)
        # Une seule animation discrète, coupée si le mouvement est réduit.
        bloc = self.css.split("/* ═══ ÉCRAN DE CHARGEMENT DU LANCEUR ═══")[1].split(
            ".simple-status-action {"
        )[0]
        self.assertIn("animation: indicateur-tourne 700ms linear infinite;", bloc)
        self.assertIn("@media (prefers-reduced-motion: reduce)", bloc)
        self.assertNotIn("http://", bloc)
        self.assertNotIn("https://", bloc)

    def test_js_garde_les_quatre_etapes_et_les_avertissements(self):
        for repere in (
            "Connexion au serveur…",
            "Vérification de la version…",
            "Vérifications de la suite…",
            "Ouverture de ${nom}…",
            "Version non vérifiée. Le lanceur continue.",
            "Vérifications non lues. Le lanceur continue.",
            "Le navigateur n'a pas pu s'ouvrir.",
            "DELAI_VERIFICATION_VERSION",
            "afficherChargementLanceur(\"suite\"",
            "masquerChargementLanceur",
            "visually-hidden chargement-etape-etat",
            "rendreConteneursInertes",
            "LIBELLES_ETAT_CHARGEMENT",
        ):
            self.assertIn(repere, self.js, repere)
        self.assertIn("bloc.inert = Boolean(actif)", self.js)
        self.assertNotIn("chargementNote", self.html + self.js + self.css)
        # Aucun secret ni jeton dans l'écran de chargement.
        bloc = self.js.split("/* ─── Écran de chargement du lanceur")[1].split(
            "function tenterConnexionAuDemarrage"
        )[0]
        for interdit in ("password", "token", "secret", "Authorization"):
            self.assertNotIn(interdit, bloc)


if __name__ == "__main__":
    unittest.main()
