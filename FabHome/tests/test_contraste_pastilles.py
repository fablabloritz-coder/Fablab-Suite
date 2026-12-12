"""Contraste des pastilles d'etat et des points de couleur des raccourcis.

Cible WCAG AA : 4,5:1 pour le texte des pastilles, 3:1 pour les elements
graphiques porteurs d'information (point, fleche, icone de raccourci).
Les valeurs communes viennent de ``fabsuite-tokens.css`` ; le lanceur les
applique par application.
"""

import re
import unittest
from pathlib import Path

HOME = Path(__file__).resolve().parents[1]
RACINE = HOME.parent
TOKENS = HOME / "fabsuite_core" / "static" / "fabsuite-tokens.css"
COPIES = [
    HOME / "fabsuite_core" / "static" / "fabsuite-tokens.css",
    RACINE / "Fabtrack" / "fabsuite_core" / "static" / "fabsuite-tokens.css",
    RACINE / "PretGo" / "fabsuite_core" / "static" / "fabsuite-tokens.css",
    RACINE / "FabBoard" / "fabsuite_core" / "static" / "fabsuite-tokens.css",
    RACINE / "FabInventory" / "FabInventory" / "fabsuite_core" / "static"
    / "fabsuite-tokens.css",
]
LAUNCHER_CSS = HOME / "static" / "css" / "launcher.css"

# app_id du manifeste -> variable de l'accent clair dans les jetons
APPS = {
    "fabhome": "home",
    "fabtrack": "track",
    "fabboard": "board",
    "pretgo": "pretgo",
    "fabinventory": "inventory",
}


def _rgb(valeur):
    valeur = valeur.lstrip("#")
    return tuple(int(valeur[i:i + 2], 16) for i in (0, 2, 4))


def _canal(valeur):
    valeur = valeur / 255
    if valeur <= 0.03928:
        return valeur / 12.92
    return ((valeur + 0.055) / 1.055) ** 2.4


def _luminance(couleur):
    canaux = [_canal(c) for c in _rgb(couleur)]
    return 0.2126 * canaux[0] + 0.7152 * canaux[1] + 0.0722 * canaux[2]


def _ratio(couleur_a, couleur_b):
    la, lb = _luminance(couleur_a), _luminance(couleur_b)
    fort, faible = max(la, lb), min(la, lb)
    return (fort + 0.05) / (faible + 0.05)


def _teinte(couleur, opacite):
    """Couleur rgba posee sur une carte blanche."""
    return tuple(
        round(opacite * c + (1 - opacite) * 255) for c in _rgb(couleur))


def _hex(rgb):
    return "#%02x%02x%02x" % rgb


def _jetons(chemin):
    return dict(re.findall(
        r"(--fs-app-[a-z-]+):\s*(#[0-9a-fA-F]{6});", chemin.read_text("utf-8")))


class ContrastePastillesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.jetons = _jetons(TOKENS)
        cls.css = LAUNCHER_CSS.read_text("utf-8")

    def test_chaque_pastille_atteint_4_5_sur_son_accent(self):
        for app_id, cle in APPS.items():
            with self.subTest(app=app_id):
                fond = self.jetons.get(f"--fs-app-{cle}")
                texte = self.jetons.get(f"--fs-app-{cle}-pastille")
                self.assertIsNotNone(fond, f"accent clair manquant : {app_id}")
                self.assertIsNotNone(texte, f"texte de pastille manquant : {app_id}")
                self.assertGreaterEqual(
                    _ratio(fond, texte), 4.5,
                    f"{app_id} : {texte} sur {fond} = "
                    f"{_ratio(fond, texte):.2f}:1")

    def test_copies_du_fichier_de_jetons_identiques(self):
        reference = COPIES[0].read_bytes()
        for copie in COPIES[1:]:
            with self.subTest(fichier=str(copie)):
                self.assertEqual(copie.read_bytes(), reference)

    def test_chaque_app_du_lanceur_prend_ses_jetons(self):
        for app_id, cle in APPS.items():
            with self.subTest(app=app_id):
                bloc = re.search(
                    r'\[data-suite-app-key="%s"\] \.launchpad-app-update'
                    r'\.is-update_available\s*\{(.*?)\}' % re.escape(app_id),
                    self.css, re.S)
                self.assertIsNotNone(bloc, f"regle de pastille absente : {app_id}")
                corps = bloc.group(1)
                self.assertIn(
                    f"--badge-tone: var(--fs-app-{cle}-pastille);", corps)
                self.assertIn(f"background: var(--fs-app-{cle});", corps)

    def test_points_de_raccourci_atteignent_3_sur_leur_teinte(self):
        blocs = re.findall(
            r"\.lz-sc-([a-z]+)\s*\{\s*--sc-color:\s*(#[0-9a-f]{6});"
            r"\s*--sc-color-fort:\s*(#[0-9a-f]{6});",
            self.css, re.I)
        self.assertEqual(len(blocs), 5)
        for nom, base, fort in blocs:
            with self.subTest(couleur=nom):
                fond = _hex(_teinte(base, 0.2))
                self.assertGreaterEqual(
                    _ratio(fond, fort), 3.0,
                    f"{nom} : {fort} sur {fond} = "
                    f"{_ratio(fond, fort):.2f}:1")

    def test_pastille_et_point_utilisent_le_ton_fort(self):
        self.assertIn("color: var(--sc-color-fort, var(--sc-color));", self.css)
        self.assertIn(
            "background: var(--sc-color-fort, var(--sc-color));", self.css)


if __name__ == "__main__":
    unittest.main()
