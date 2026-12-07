"""Rendu navigateur des widgets FabBoard « Tournée du jour » et « Menu ».

Le pilote Node injecte un payload PretGo dans le script du template, sans
réseau, et retourne le HTML produit. Les tests couvrent le bandeau de sélection
partielle, le repli sur cache, les états indisponibles, la semaine courante,
le jour courant et les allergènes/labels.
"""
import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
DRIVER = Path(__file__).resolve().parent / "js" / "pretgo_widgets_check.js"
NODE = shutil.which("node")
_CACHE = {}


def resultats():
    if "data" not in _CACHE:
        proc = subprocess.run(
            [NODE, str(DRIVER), str(APP / "templates" / "widgets")],
            cwd=str(APP),
            capture_output=True,
            encoding="utf-8",
            timeout=120,
        )
        if proc.returncode != 0:
            raise AssertionError(
                "le pilote JS PretGo a échoué (code %s) :\n%s"
                % (proc.returncode, proc.stderr)
            )
        _CACHE["data"] = json.loads(proc.stdout)
    return _CACHE["data"]


@unittest.skipUnless(NODE, "node introuvable : rendu JS des widgets PretGo ignoré")
class PretGoWidgetsJsTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.scenarios = resultats()

    def _html(self, nom):
        return self.scenarios[nom]["html"]

    # ── Tournée ───────────────────────────────────────────────
    def test_tournee_affiche_arrets_eleves_et_compteur(self):
        scenario = self.scenarios["tournee_partielle"]
        self.assertEqual(scenario["count"], "1 / 2")
        self.assertIn("L120", scenario["html"])
        self.assertIn("DUPONT Marie", scenario["html"])
        self.assertIn("Calculatrice", scenario["html"])
        self.assertEqual(scenario["appelsFetch"], 1)

    def test_tournee_selection_partielle_est_visible(self):
        scenario = self.scenarios["tournee_partielle"]
        self.assertFalse(scenario["partialHidden"])
        self.assertIn("Sélection partielle", scenario["partialText"])
        self.assertIn("1 élève sur 2", scenario["partialText"])

    def test_tournee_horodatage_de_recuperation(self):
        scenario = self.scenarios["tournee_partielle"]
        self.assertIn("Dernière récupération", scenario["fetched"])

    def test_tournee_cache_conserve_la_donnee_et_affiche_son_age(self):
        scenario = self.scenarios["tournee_cache"]
        self.assertIn("Donnée en cache", scenario["state"])
        self.assertIn("2 min", scenario["state"])
        self.assertIn("L120", scenario["html"])
        self.assertTrue(scenario["partialHidden"])

    def test_tournee_indisponible_reste_sobre(self):
        scenario = self.scenarios["tournee_indisponible"]
        self.assertIn("Tournée indisponible", scenario["html"])
        self.assertIn("Indisponible", scenario["state"])
        self.assertIn("Aucune donnée reçue", scenario["fetched"])

    # ── Menus ─────────────────────────────────────────────────
    def test_menus_affiche_midi_soir_et_le_jour_courant(self):
        scenario = self.scenarios["menus_semaine"]
        self.assertIn("Midi", scenario["html"])
        self.assertIn("Soir", scenario["html"])
        self.assertIn("is-today", scenario["html"])
        self.assertFalse(scenario["todayHidden"])
        self.assertIn("Semaine du", scenario["week"])
        self.assertEqual(scenario["appelsFetch"], 1)

    def test_menus_affiche_allergenes_et_labels(self):
        html = self._html("menus_semaine")
        self.assertIn("Arachides", html)
        self.assertIn("Produits locaux", html)
        self.assertIn("pm-tag allergen", html)
        self.assertIn("pm-tag quality", html)

    def test_menus_ne_montre_jamais_la_semaine_suivante(self):
        html = self._html("menus_semaine")
        self.assertNotIn("2026-12-14", html)
        self.assertNotIn("14/12", html)
        self.assertNotIn("lundi 14", html)

    def test_menus_cinq_jours_complets_sans_semaine_suivante(self):
        scenario = self.scenarios["menus_semaine_longue"]
        html = scenario["html"]
        self.assertEqual(html.count('class="pm-day '), 5)
        self.assertIn("lundi", html)
        self.assertIn("vendredi", html)
        self.assertIn("Salade de lentilles vertes", html)
        self.assertIn("purée de pommes de terre maison", html)
        self.assertNotIn("NE DOIT PAS APPARAÎTRE", html)
        self.assertNotIn("2026-12-14", html)
        self.assertFalse(scenario["todayHidden"])

    def test_menus_cache_conserve_la_donnee_et_affiche_son_age(self):
        scenario = self.scenarios["menus_cache"]
        self.assertIn("Donnée en cache", scenario["state"])
        self.assertIn("5 min", scenario["state"])
        self.assertIn("Salade composée", scenario["html"])

    def test_menus_indisponible_reste_sobre(self):
        scenario = self.scenarios["menus_indisponible"]
        self.assertIn("Menus indisponibles", scenario["html"])
        self.assertIn("Jeton PretGo absent ou refusé", scenario["html"])
        self.assertIn("Indisponible", scenario["state"])

    # ── Menus : service affiché ──────────────────────────
    def test_menus_montre_le_midi_par_defaut(self):
        html = self._html("menus_defaut")
        self.assertIn("Salade composée", html)
        self.assertNotIn("Gratin", html)
        self.assertNotIn("pm-service-title", html)

    def test_menus_service_soir_seul(self):
        scenario = self.scenarios["menus_soir"]
        html = scenario["html"]
        self.assertIn("Soupe du soir", html)
        self.assertNotIn("Plat du midi", html)
        self.assertNotIn("Midi", html)
        self.assertIn('class="pm-service soir"', html)
        # Un seul service : pas de titre redondant, on gagne la place.
        self.assertNotIn("pm-service-title", html)

    # ── Menus : mode compact ─────────────────────────────
    def test_compact_masque_une_ligne_identique_tous_les_jours(self):
        scenario = self.scenarios["menus_compact"]
        html = scenario["html"]
        self.assertEqual(html.count('class="pm-row"'), 5)
        self.assertNotIn("Salade verte", html)
        self.assertNotIn("Yaourt nature", html)
        self.assertIn("Filet de poulet rôti aux herbes", html)
        self.assertIn("Hachis parmentier", html)
        self.assertFalse(scenario["compactHidden"])
        self.assertIn("2 lignes identiques masquées", scenario["compact"])

    def test_compact_garde_une_ligne_qui_differe_un_seul_jour(self):
        """Menu de Noël : l'entrée du jeudi diffère, elle reste visible partout."""
        scenario = self.scenarios["menus_noel"]
        html = scenario["html"]
        self.assertIn("Foie gras et pain brioché", html)
        self.assertEqual(html.count("Salade verte"), 4)
        self.assertEqual(html.count('class="pm-category">Entrée'), 5)
        # Le dessert, identique tous les jours, reste masqué.
        self.assertNotIn("Yaourt nature", html)
        self.assertIn("1 ligne identique masquée", scenario["compact"])

    def test_compact_semaine_entierement_speciale_garde_tout(self):
        scenario = self.scenarios["menus_special"]
        html = scenario["html"]
        self.assertEqual(html.count('class="pm-row"'), 15)
        self.assertIn("Velouté de potiron", html)
        self.assertIn("Foie gras et pain brioché", html)
        self.assertIn("Bûche de Noël", html)
        self.assertIn("Tarte aux pommes", html)
        self.assertNotIn("Menu identique chaque jour", html)
        self.assertTrue(scenario["compactHidden"])

    def test_compact_ne_vide_jamais_une_semaine_entierement_identique(self):
        scenario = self.scenarios["menus_identique"]
        html = scenario["html"]
        self.assertEqual(html.count('class="pm-row"'), 15)
        self.assertIn("Salade verte", html)
        self.assertIn("Poulet rôti", html)
        self.assertTrue(scenario["compactHidden"])

    def test_compact_garde_une_categorie_absente_un_jour(self):
        scenario = self.scenarios["menus_categorie_absente"]
        html = scenario["html"]
        self.assertEqual(html.count("Yaourt nature"), 4)
        self.assertNotIn("Salade verte", html)
        self.assertEqual(html.count('class="pm-category">Dessert'), 4)

    def test_compact_garde_un_allergene_qui_change_un_jour(self):
        scenario = self.scenarios["menus_allergene_modifie"]
        html = scenario["html"]
        self.assertEqual(html.count("Yaourt nature"), 5)
        self.assertNotIn("Salade verte", html)

    def test_compact_avec_les_deux_services_compte_par_service(self):
        scenario = self.scenarios["menus_deux_services"]
        html = scenario["html"]
        self.assertIn("pm-service-title midi", html)
        self.assertIn("pm-service-title soir", html)
        self.assertEqual(html.count("Soupe maison"), 5)
        # Cinq plats du midi (tous différents) + cinq « Soupe maison » le soir.
        self.assertEqual(html.count('class="pm-category">Plat'), 10)
        self.assertIn("2 lignes identiques masquées", scenario["compact"])

    def test_service_inconnu_revient_au_midi(self):
        html = self._html("menus_service_invalide")
        self.assertIn("Salade composée", html)
        self.assertNotIn("Gratin", html)

    def test_compact_desactive_garde_toutes_les_lignes(self):
        scenario = self.scenarios["menus_semaine_longue"]
        self.assertEqual(scenario["html"].count('class="pm-row"'), 40)
        self.assertTrue(scenario["compactHidden"])

    # ── Menus : états dégradés ───────────────────────────
    def test_jour_sans_menu_reste_lisible(self):
        html = self._html("menus_sans_menu")
        self.assertEqual(html.count("Pas de menu publié"), 1)
        self.assertEqual(html.count('class="pm-day '), 5)
        # Un jour sans menu rend la ligne « non identique » : rien n'est masqué.
        self.assertEqual(html.count("Salade verte"), 4)

    # ── Menus : emojis par mots-clés ─────────────────────
    def test_emojis_insensibles_casse_accents_et_pluriel(self):
        html = self._html("menus_emojis")
        self.assertEqual(html.count("🍟"), 1)  # FRITES
        self.assertEqual(html.count("🥚"), 1)  # Œufs
        self.assertEqual(html.count("🍝"), 1)  # Pâtes
        self.assertEqual(html.count("🥧"), 1)  # Tarte aux pommes
        self.assertEqual(html.count('class="pm-item"'), 8)
        self.assertEqual(html.count("pm-emoji"), 7)
        self.assertEqual(html.count("🥔"), 1)  # Pommes vapeur

    def test_emoji_du_plat_principal_gagne_sur_l_accompagnement(self):
        html = self._html("menus_emojis")
        # « poulet … purée de pommes de terre » : le poulet, pas la patate.
        self.assertEqual(html.count("🍗"), 1)
        self.assertNotIn("🍎", html)
        # « cabillaud … frites » : le poisson, pas les frites ; les frites
        # ne reçoivent leur emoji que dans l'article « FRITES maison ».
        self.assertEqual(html.count("🐟"), 1)
        self.assertEqual(html.count("🍟"), 1)

    def test_aucun_emoji_quand_aucun_mot_ne_correspond(self):
        html = self._html("menus_sans_emoji")
        self.assertIn("Hachis parmentier", html)
        self.assertIn("Blanquette de veau", html)
        self.assertNotIn("pm-emoji", html)


if __name__ == "__main__":
    unittest.main()
