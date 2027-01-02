"""Tests du widget « Missions Fabtrack » (disposition G) et de ses réglages.

Le widget affiche en haut un bandeau « Missions chaudes » de 1 à 3 grosses
cartes, puis le reste en tableau compact (Mission, Catégorie, État, Dernière
étape, Retard). Le critère par défaut est « Épinglées + Mix » : les missions
épinglées passent en tête (triées par le mix), puis le mix complète ; les
missions terminées sont exclues du bandeau et une mission sans échéance ni
urgence a un score 0 (elle reste au tableau).

Le rendu se fait dans le script du template : les tests exécutent ce script
sous Node avec un DOM minimal (`FabBoard/tests/js/missions_widget_check.js`)
et vérifient le HTML produit. Un second contrôle lit les définitions du
formulaire dans `static/js/slides.js`, le template et `widgets-theme.css`.
"""
import json
import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
TEMPLATE = APP / 'templates' / 'widgets' / 'fabtrack_missions.html'
THEME_CSS = APP / 'static' / 'css' / 'widgets-theme.css'
DASHBOARD_HTML = APP / 'templates' / 'dashboard.html'
SLIDES_HTML = APP / 'templates' / 'slides.html'
SLIDES_JS = APP / 'static' / 'js' / 'slides.js'
DRIVER = Path(__file__).resolve().parent / 'js' / 'missions_widget_check.js'
NODE = shutil.which('node')

_CACHE = {}


def resultat_pilote():
    """Execute le pilote Node une seule fois et met le resultat en cache."""
    if 'scenarios' not in _CACHE:
        for chemin in (TEMPLATE, DRIVER):
            if not chemin.is_file():
                raise AssertionError(f'fichier introuvable : {chemin}')
        proc = subprocess.run(
            [NODE, str(DRIVER), str(TEMPLATE)],
            cwd=str(APP),
            capture_output=True,
            encoding='utf-8',
            timeout=120,
        )
        if proc.returncode != 0:
            raise AssertionError(
                'le pilote JS a echoue (code %s) :\n%s' % (proc.returncode, proc.stderr)
            )
        _CACHE['scenarios'] = json.loads(proc.stdout)['scenarios']
    return _CACHE['scenarios']


def bloc_definition(source, code):
    """Retourne le bloc `code: { ... }` des definitions de widgets de slides.js.

    Le dernier bloc du dictionnaire se termine sans virgule (`}` puis `};`).
    """
    marqueur = f'\n    {code}: {{'
    debut = source.index(marqueur)
    fins = [
        position
        for position in (source.find('\n    },', debut), source.find('\n    }\n', debut))
        if position != -1
    ]
    return source[debut:min(fins)]


def titre_chauds(html):
    return re.findall(r'<div class="mission-titre">([^<]*)</div>', html)


def titres_table(html):
    return re.findall(r'<span class="titre">([^<]*)</span>', html)


def lignes_table(html):
    return re.findall(r'<tr data-id="([^"]+)"[^>]*>(.*?)</tr>', html, re.S)


def resume(html):
    return html.split('<!--CORPS-->')[0]


def filtres(html):
    return html.split('<!--FILTRES-->')[1].split('<!--BANNIERES-->')[0]


def bannieres(html):
    """État des bandeaux chauds par groupe après les ticks simulés (pilote Node)."""
    return json.loads(html.split('<!--BANNIERES-->')[1])


@unittest.skipUnless(NODE, 'node introuvable : rendu JS du widget ignore')
class MissionsWidgetDispositionGTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.scenarios = resultat_pilote()

    def _html(self, nom):
        return self.scenarios[nom]

    # ── Comportement historique : filtre des dépendances ──────
    def test_par_defaut_toutes_les_missions_sont_affichees(self):
        html = self._html('defaut')
        self.assertIn('Rapport CMIL', html)
        self.assertIn('Atelier interne', html)
        self.assertIn('Brochure Rectorat', html)
        # Aucune échéance ni urgence : aucune mission chaude, tout au tableau.
        self.assertEqual(titre_chauds(html), [])
        self.assertEqual(
            titres_table(html),
            ['Rapport CMIL', 'Atelier interne', 'Brochure Rectorat'],
        )
        self.assertIn('À faire 2', resume(html))
        self.assertIn('En cours 1', resume(html))

    def test_option_activee_inchangee(self):
        self.assertEqual(self._html('option_activee'), self._html('defaut'))

    def test_option_desactivee_masque_les_missions_de_service(self):
        html = self._html('option_desactivee')
        self.assertIn('Atelier interne', html)
        self.assertNotIn('Rapport CMIL', html)
        self.assertNotIn('Brochure Rectorat', html)
        self.assertEqual(titres_table(html), ['Atelier interne'])
        self.assertIn('À faire 1', resume(html))
        self.assertIn('En cours 0', resume(html))

    def test_option_en_chaine_zero_desactive_aussi(self):
        self.assertEqual(self._html('option_chaine_zero'), self._html('option_desactivee'))

    def test_option_en_chaine_false_desactive_aussi(self):
        self.assertEqual(self._html('option_false_chaine'), self._html('option_desactivee'))

    def test_service_supprime_detecte_par_service_id(self):
        html = self._html('service_id_sans_nom')
        self.assertNotIn('Service supprimé', html)
        self.assertIn('Sans service', html)

    def test_filtre_applique_aux_missions_terminees(self):
        html = self._html('termine')
        self.assertIn('Archive interne', html)
        self.assertNotIn('Archive CMIL', html)
        self.assertIn('Terminé', html)
        self.assertEqual(titre_chauds(html), [])

    # ── Filtre « missions avec service externe » ───────────────
    def test_filtre_externes_groupe_par_service(self):
        html = self._html('filtre_externes')
        self.assertNotIn('Atelier interne', html)
        self.assertIn('Rapport CMIL', html)
        self.assertIn('Relance CMIL', html)
        self.assertIn('Brochure Rectorat', html)
        self.assertIn('missions-groupe', html)
        self.assertIn('data-service="CMIL"', html)
        self.assertIn('data-service="Rectorat"', html)
        # Ordre des services : ordre de la liste Fabtrack, service CMIL d'abord.
        self.assertLess(
            html.index('data-service="CMIL"'),
            html.index('data-service="Rectorat"'),
        )
        self.assertIn('--service-color:#75c4ed', html)
        self.assertIn('--service-color:#fea087', html)
        # Chaque groupe garde missions chaudes + tableau compact.
        self.assertEqual(titre_chauds(html), ['Rapport CMIL'])
        self.assertEqual(
            sorted(titres_table(html)),
            sorted(['Relance CMIL', 'Brochure Rectorat']),
        )
        self.assertIn('À faire 2', resume(html))
        self.assertIn('En cours 1', resume(html))

    def test_filtre_sans_externe_masque_les_services(self):
        html = self._html('filtre_sans_externe')
        self.assertEqual(html, self._html('option_desactivee'))

    def test_filtre_externes_vide_message_dedie(self):
        html = self._html('filtre_externes_vide')
        self.assertIn('missions-empty', html)
        self.assertIn("Aucune mission dépendante d'un service externe", html)
        self.assertNotIn('missions-groupe', html)

    # ── Régression 17/12 : mission de service épinglée dans les filtres ──
    def test_regression_mission_service_epinglee_dans_banniere_externes(self):
        html = self._html('regression_service_epinglee_externes')
        # La mission de service épinglée reste une mission chaude, avec son
        # épingle, et la mission interne est exclue du widget « externes ».
        self.assertEqual(
            titre_chauds(html),
            ['CMIL convention épinglée', 'CMIL affiche urgente', 'Rectorat courrier épinglé'],
        )
        self.assertIn('mission-epingle--grande', html)
        self.assertIn('data-service="CMIL"', html)
        self.assertIn('data-service="Rectorat"', html)
        self.assertNotIn('Interne épinglée', html)
        self.assertNotIn('Interne simple', html)
        groupes = bannieres(html)
        self.assertEqual([g['service'] for g in groupes], ['CMIL', 'Rectorat'])
        cmil, rectorat = groupes
        self.assertEqual(cmil['compteur'], '1 / 2')
        self.assertEqual(
            [(b['titre'], b['actif'], b['epingle']) for b in cmil['bannieres']],
            [('CMIL convention épinglée', True, True), ('CMIL affiche urgente', False, False)],
        )
        self.assertEqual(
            [(b['titre'], b['actif'], b['epingle']) for b in rectorat['bannieres']],
            [('Rectorat courrier épinglé', True, True)],
        )

    def test_regression_rotation_par_groupe_ne_masque_pas_le_service_voisin(self):
        html = self._html('regression_service_epinglee_externes_rotation')
        cmil, rectorat = bannieres(html)
        # Le groupe CMIL tourne pour lui-même (2 / 2)…
        self.assertEqual(cmil['compteur'], '2 / 2')
        self.assertEqual(
            [(b['titre'], b['actif']) for b in cmil['bannieres']],
            [('CMIL convention épinglée', False), ('CMIL affiche urgente', True)],
        )
        # …sans masquer la mission épinglée du groupe Rectorat, qui n'a qu'une
        # bannière et doit rester active.
        self.assertTrue(rectorat['bannieres'][0]['actif'])
        self.assertTrue(rectorat['bannieres'][0]['epingle'])
        self.assertEqual(rectorat['bannieres'][0]['titre'], 'Rectorat courrier épinglé')

    def test_regression_mission_service_epinglee_absente_sans_externe(self):
        html = self._html('regression_service_epinglee_sans_externe')
        for titre in ('CMIL convention épinglée', 'CMIL affiche urgente', 'Rectorat courrier épinglé'):
            self.assertNotIn(titre, html)
        self.assertEqual(titre_chauds(html), ['Interne épinglée'])
        self.assertIn('mission-epingle--grande', html)
        self.assertEqual(titres_table(html), ['Interne simple'])
        groupes = bannieres(html)
        self.assertEqual(len(groupes), 1)
        self.assertIsNone(groupes[0]['service'])
        self.assertEqual(
            [(b['titre'], b['actif'], b['epingle']) for b in groupes[0]['bannieres']],
            [('Interne épinglée', True, True)],
        )

    def test_regression_mission_service_epinglee_visible_en_toutes(self):
        html = self._html('regression_service_epinglee_toutes')
        self.assertEqual(
            titre_chauds(html),
            ['CMIL convention épinglée', 'Rectorat courrier épinglé', 'Interne épinglée'],
        )
        self.assertEqual(titres_table(html), ['CMIL affiche urgente', 'Interne simple'])
        self.assertIn('mission-epingle--grande', html)

    # ── Détails de mission affichés dans tous les filtres ─────
    def _verifier_details(self, html, titres, description, etape, auteur):
        """Vérifie qu'une mission garde tous ses champs dans le filtre testé."""
        for titre in titres:
            self.assertIn(titre, html)
        self.assertIn(description, html)
        self.assertIn(etape, html)
        self.assertIn(auteur, html)
        self.assertIn('mission-epingle', html)
        self.assertIn('En retard', html)

    def test_details_presents_filtre_toutes(self):
        html = self._html('details_toutes')
        self._verifier_details(
            html,
            ['CMIL détail épinglé', 'Interne détail épinglé', 'Interne simple détail'],
            'Commentaire CMIL à afficher',
            'Note CMIL à afficher',
            'Ada Lovelace',
        )
        self.assertIn('Commentaire interne à afficher', html)
        self.assertIn('Note interne à afficher', html)
        self.assertIn('Linus Torvalds', html)
        self.assertIn('Commentaire simple à afficher', html)
        self.assertIn('Note simple à afficher', html)

    def test_details_presents_filtre_externes_groupe_par_service(self):
        html = self._html('details_externes')
        self._verifier_details(
            html,
            ['CMIL détail épinglé', 'Rectorat détail'],
            'Commentaire CMIL à afficher',
            'Note CMIL à afficher',
            'Ada Lovelace',
        )
        self.assertIn('data-service="CMIL"', html)
        self.assertIn('data-service="Rectorat"', html)
        self.assertIn('Commentaire Rectorat à afficher', html)
        self.assertIn('Note Rectorat à afficher', html)
        self.assertIn('Grace Hopper', html)
        self.assertIn('mission-epingle--grande', html)
        # La mission interne n'apparaît pas dans le filtre externe.
        self.assertNotIn('Interne détail épinglé', html)
        self.assertNotIn('Interne simple détail', html)

    def test_details_presents_filtre_sans_externe(self):
        html = self._html('details_sans_externe')
        self._verifier_details(
            html,
            ['Interne détail épinglé', 'Interne simple détail'],
            'Commentaire interne à afficher',
            'Note interne à afficher',
            'Linus Torvalds',
        )
        self.assertIn('Commentaire simple à afficher', html)
        self.assertIn('Note simple à afficher', html)
        self.assertNotIn('CMIL détail épinglé', html)
        self.assertNotIn('Rectorat détail', html)

    def test_details_presents_mission_en_retard(self):
        html = self._html('details_retard')
        self._verifier_details(
            html,
            ['CMIL détail épinglé'],
            'Commentaire CMIL à afficher',
            'Note CMIL à afficher',
            'Ada Lovelace',
        )
        self.assertIn('En retard 3 j', html)
        # Le reste des missions garde aussi ses champs au tableau.
        self.assertIn('Commentaire Rectorat à afficher', html)
        self.assertIn('Note Rectorat à afficher', html)
        self.assertIn('Grace Hopper', html)

    def test_details_presents_filtre_service_actif(self):
        html = self._html('details_filtre_service')
        self._verifier_details(
            html,
            ['CMIL détail épinglé'],
            'Commentaire CMIL à afficher',
            'Note CMIL à afficher',
            'Ada Lovelace',
        )
        self.assertNotIn('Rectorat détail', html)
        self.assertNotIn('Interne détail épinglé', html)
        self.assertNotIn('Interne simple détail', html)
        self.assertIn('aria-pressed="true"', filtres(html))

    def test_regression_rotation_continue_sur_slide_fixe(self):
        html = self._html('regression_banniere_rotation_slide_fixe')
        cmil, rectorat = bannieres(html)
        self.assertEqual(cmil['compteur'], '2 / 2')
        self.assertEqual(
            [(b['titre'], b['actif']) for b in cmil['bannieres']],
            [('CMIL convention épinglée', False), ('CMIL affiche urgente', True)],
        )
        self.assertTrue(rectorat['bannieres'][0]['actif'])

    def test_regression_detection_service_imbrique(self):
        html = self._html('regression_service_imbrique_externes')
        self.assertEqual(titre_chauds(html), ['Collectivité imbriquée'])
        self.assertIn('data-service="Collectivité"', html)
        self.assertIn('mission-epingle--grande', html)
        self.assertIn('--service-color:#fea087', html)
        self.assertNotIn('Interne simple', html)

    def test_filtre_externes_prioritaire_sur_ancienne_option(self):
        html = self._html('filtre_externes_prioritaire_sur_legacy')
        self.assertIn('Rapport CMIL', html)
        self.assertIn('Brochure Rectorat', html)
        self.assertNotIn('Atelier interne', html)
        self.assertIn('data-service="CMIL"', html)
        self.assertIn('data-service="Rectorat"', html)

    def test_filtre_inconnu_retombe_sur_toutes(self):
        self.assertEqual(
            self._html('filtre_inconnu_retombe_sur_toutes'),
            self._html('defaut'),
        )

    def test_filtre_externes_respecte_nombre_max_global(self):
        html = self._html('filtre_externes_nombre_max')
        self.assertEqual(titres_table(html), ['CMIL un'])
        self.assertIn('data-service="Rectorat"', html)

    # ── Bandeau des missions chaudes (Épinglées + Mix) ────────
    def test_epinglees_en_tete_puis_mix_complete(self):
        html = self._html('epinglees_prioritaires_mix')
        self.assertEqual(
            titre_chauds(html),
            ['Épinglée forte', 'Épinglée faible', 'Mix premier non épinglée'],
        )
        self.assertEqual(
            titres_table(html),
            ['Mix deuxième non épinglée', 'Sans échéance ni urgence'],
        )
        # Jamais de doublon entre le bandeau et le tableau.
        self.assertFalse(set(titre_chauds(html)) & set(titres_table(html)))
        self.assertEqual(html.count('mission--grande'), 3)
        self.assertIn('missions-chaudes--3', html)
        # L'icône épingle est visible sur les cartes épinglées.
        self.assertIn('mission-epingle mission-epingle--grande', html)
        self.assertIn('bi-pin-angle-fill', html)
        # Une seule mission active en retard dans ce jeu.
        self.assertIn('En retard 1', resume(html))

    def test_mix_seul_sans_epingle(self):
        html = self._html('mix_sans_epingle_3')
        self.assertEqual(
            titre_chauds(html),
            ['Mix A retard urgent', 'Mix B haute', 'Mix C dans 7 jours'],
        )
        self.assertEqual(titres_table(html), ['Mix D score zéro'])
        self.assertEqual(html.count('mission--grande'), 3)
        # Aucune épingle dans ce jeu : aucune icône épingle.
        self.assertNotIn('mission-epingle', html)

    def test_quatre_epinglees_trois_cartes_et_la_quatrieme_au_tableau(self):
        html = self._html('quatre_epinglees')
        self.assertEqual(
            titre_chauds(html),
            ['Épingle proche', 'Épingle urgence', 'Épingle haute'],
        )
        self.assertEqual(titres_table(html), ['Épingle neutre'])
        self.assertEqual(html.count('mission--grande'), 3)
        # L'épingle restée au tableau garde son icône en ligne.
        lignes = dict(lignes_table(html))
        self.assertIn('mission-epingle--ligne', lignes['3'])

    def test_une_seule_carte_chaude_pleine_largeur(self):
        html = self._html('une_carte_chaude')
        self.assertEqual(titre_chauds(html), ['Seule chaude'])
        self.assertEqual(titres_table(html), ['Reste neutre'])
        self.assertEqual(html.count('mission--grande'), 1)
        self.assertIn('missions-chaudes--1', html)
        self.assertNotIn('missions-chaudes--3', html)
        self.assertNotIn('missions-chaud-vide', html)

    def test_score_zero_ne_complete_pas_le_bandeau(self):
        html = self._html('score_zero_ne_complete_pas')
        self.assertEqual(titre_chauds(html), ['Unique chaude'])
        self.assertEqual(titres_table(html), ['Neutre sans échéance'])
        self.assertEqual(html.count('mission--grande'), 1)

    def test_aucune_mission_chaude_possible(self):
        html = self._html('aucune_mission_chaude')
        self.assertEqual(titre_chauds(html), [])
        self.assertEqual(html.count('mission--grande'), 0)
        self.assertEqual(html.count('<article'), 0)
        self.assertIn('missions-chaud-vide', html)
        self.assertIn("Aucune mission chaude pour l&#39;instant.", html.replace("'", '&#39;'))
        self.assertEqual(titres_table(html), ['Neutre un', 'Neutre deux'])

    def test_aucune_mission_a_afficher(self):
        html = self._html('aucune_mission')
        self.assertIn('missions-empty', html)
        self.assertIn('Aucune mission à afficher', html)
        self.assertNotIn('<table', html)
        self.assertNotIn('mission--grande', html)

    def test_missions_terminees_exclues_du_bandeau(self):
        html = self._html('terminees_exclues')
        self.assertEqual(titre_chauds(html), ['Active chaude'])
        self.assertEqual(
            sorted(titres_table(html)),
            sorted(['Terminée épinglée', 'Active neutre']),
        )
        lignes = dict(lignes_table(html))
        self.assertIn('Terminé', lignes['1'])
        self.assertNotIn('En retard (', lignes['1'])
        self.assertIn('bi-calendar-check', lignes['1'])
        # La mission terminée en retard ne compte pas dans le résumé.
        self.assertIn('En retard 0', resume(html))

    def test_egalite_departagee_par_ordre_de_liste(self):
        html = self._html('egalites_ordre_liste')
        self.assertEqual(
            titre_chauds(html),
            ['Tie liste première', 'Tie liste seconde'],
        )

    def test_egalite_departagee_par_plus_en_retard(self):
        html = self._html('egalites_retard')
        self.assertEqual(
            titre_chauds(html),
            ['Plus en retard', 'Moins en retard', 'Échéance proche'],
        )

    def test_egalite_departagee_par_plus_urgent(self):
        html = self._html('egalites_urgence')
        self.assertEqual(
            titre_chauds(html),
            ['Haute moins proche', 'Normale plus proche'],
        )
        self.assertEqual(html.count('mission--grande'), 2)
        self.assertIn('missions-chaudes--2', html)
        self.assertNotIn('missions-chaudes--3', html)

    def test_urgence_et_badges_echeance_sur_les_cartes_et_le_tableau(self):
        html = self._html('epinglees_prioritaires_mix')
        # Urgence dans la carte chaude et dans la colonne État du tableau.
        self.assertIn('Urgente', html)
        self.assertIn('Haute', html)
        # Échéances : retard, dans 7 jours et date neutre au-delà.
        self.assertIn('En retard (2 j)', html)
        self.assertIn('Dans 1 j', html)
        self.assertIn('Dans 5 j', html)

    # ── Colonnes, statuts et limites ───────────────────────────
    def test_colonnes_du_tableau_compact(self):
        html = self._html('defaut')
        for entete in ('Mission', 'Catégorie', 'État', 'Dernière étape', 'Retard'):
            self.assertIn(f'<th scope="col"', html)
            self.assertRegex(html, r'<th[^>]*>\s*' + re.escape(entete) + r'\s*</th>')

    def test_filtre_des_statuts(self):
        html = self._html('filtre_statuts')
        self.assertIn('Visible à faire', html)
        self.assertNotIn('Masquée en cours', html)
        self.assertEqual(titre_chauds(html), ['Visible à faire'])
        self.assertNotIn('En cours', resume(html))

    def test_nombre_max_limite_le_tableau(self):
        html = self._html('nombre_max_table')
        self.assertEqual(titres_table(html), ['Table un', 'Table deux'])

    def test_categories_en_pastille_et_point(self):
        html = self._html('categories')
        self.assertIn('cat-maintenance', html)
        self.assertIn('mission-category-dot', html)
        self.assertIn('#f9dd70', html)
        self.assertIn('Maintenance', html)
        self.assertIn('cat-neutre', html)

    # ── Auteur de la dernière étape ───────────────────────────
    def test_auteur_etape_affiche_initiales_sans_nom_complet(self):
        html = self._html('auteur_etape')
        self.assertIn('mission--grande', html)
        self.assertIn('mission-avatar', html)
        self.assertIn('>AL<', html)
        self.assertNotIn('etape-auteur', html)
        self.assertNotIn('— Ada Lovelace', html)
        self.assertIn('title="Ajoutée par Ada Lovelace"', html)
        self.assertIn('Relancé le service', html)

    def test_photo_avatar_hote_docker_remplace_par_hote_page(self):
        html = self._html('etape_photo_hote_docker')
        self.assertIn(
            'src="http://192.168.1.65:5655/static/uploads/ada.png"', html
        )
        self.assertNotIn('host.docker.internal', html)

    def test_photo_avatar_localhost_remplace_par_hote_page(self):
        html = self._html('etape_photo_localhost')
        self.assertIn(
            'src="http://192.168.1.65:5555/static/uploads/ada.png"', html
        )
        self.assertNotIn('localhost:5555', html)

    def test_photo_avatar_relative_prefixee_par_fabtrack(self):
        html = self._html('etape_photo_avatar')
        self.assertIn(
            'src="http://fabtrack.local:5555/static/uploads/ada.png"', html
        )
        self.assertIn('mission-avatar-initiales', html)
        self.assertIn('>AL<', html)
        self.assertIn("classList.add('has-image')", html)
        self.assertIn('onerror="this.remove()"', html)
        self.assertNotIn('loading="lazy"', html)

    def test_photo_avatar_utilise_url_de_la_source_choisie(self):
        html = self._html('etape_photo_source')
        self.assertIn(
            'src="http://10.0.0.5:5555/static/uploads/ada.png"', html
        )
        self.assertNotIn('autre-source.local', html)

    def test_photo_absolue_inchangee(self):
        html = self._html('etape_photo_absolue')
        self.assertIn('src="https://cdn.example.org/ada.png"', html)
        self.assertNotIn('fabtrack.local', html)

    def test_photo_absente_repli_initiales(self):
        html = self._html('etape_sans_photo')
        self.assertNotIn('<img', html)
        self.assertIn('mission-avatar', html)
        self.assertIn('>AL<', html)

    def test_texte_long_conserve_entier_avec_infobulle(self):
        html = self._html('etape_texte_long')
        self.assertIn('Prévoir une copie du courrier au recteur', html)
        self.assertIn('avant la fin de la semaine prochaine', html)
        self.assertIn('class="etape-texte" title="Prévoir une copie', html)

    def test_etape_sans_auteur_garde_l_affichage_historique(self):
        self.assertNotIn('mission-avatar', self._html('defaut'))

    def test_auteur_avec_guillemets_ne_casse_pas_l_attribut(self):
        html = self._html('auteur_etape_caracteres_speciaux')
        self.assertIn('title="Ajoutée par Ada &quot;AL&quot; Lovelace"', html)
        self.assertNotIn('title="Ajoutée par Ada "AL" Lovelace"', html)

    # ── Propositions du 17/12 : bannière unique, nombre chaud, filtre service ──
    def test_une_seule_banniere_chaude_active_a_la_fois(self):
        html = self._html('quatre_epinglees')
        self.assertEqual(html.count('mission-chaud-banniere est-active'), 1)
        self.assertEqual(html.count('mission-chaud-banniere'), 3)
        self.assertIn('js-missions-chaud-compteur', html)
        self.assertIn('1 / 3', html)

    def test_banniere_chaude_affiche_service_auteur_et_retard(self):
        html = self._html('epinglees_prioritaires_mix')
        self.assertIn('mission-chaud-service', html)
        self.assertIn('En retard 2 j', html)
        # Ancien format conservé en infobulle pour compatibilité d'affichage.
        self.assertIn('title="En retard (2 j)"', html)
        auteur = self._html('auteur_etape')
        self.assertIn('mission-chaud-auteur', auteur)
        self.assertIn('Ada Lovelace', auteur)

    def test_nombre_chaudes_reglable_de_1_a_3(self):
        un = self._html('nombre_chaudes_1')
        self.assertEqual(un.count('mission--grande'), 1)
        self.assertEqual(len(titres_table(un)), 3)
        self.assertIn('missions-chaudes--1', un)

        deux = self._html('nombre_chaudes_2')
        self.assertEqual(deux.count('mission--grande'), 2)
        self.assertEqual(len(titres_table(deux)), 2)
        self.assertIn('missions-chaudes--2', deux)

        borne = self._html('nombre_chaudes_borne')
        self.assertEqual(borne.count('mission--grande'), 3)
        self.assertEqual(len(titres_table(borne)), 1)

    def test_pastilles_filtre_service_avec_compteurs(self):
        html = self._html('pastilles_services')
        bloc = filtres(html)
        self.assertIn('missions-filtre-pastille', bloc)
        self.assertIn('data-service-filtre="all"', bloc)
        self.assertIn('data-service-filtre="id:7"', bloc)
        self.assertIn('data-service-filtre="id:8"', bloc)
        self.assertIn('data-service-filtre="sans_service"', bloc)
        self.assertIn('aria-pressed="true"', bloc)
        self.assertIn('class="missions-filtre-count">2</span>', bloc)
        self.assertIn('>CMIL<', bloc)
        self.assertIn('>Rectorat<', bloc)
        self.assertIn('>Sans service<', bloc)
        self.assertLess(bloc.index('>CMIL<'), bloc.index('>Rectorat<'))
        # Un seul choix effectif : le filtre est masqué (pas de pastilles inutiles).
        self.assertEqual(filtres(self._html('option_desactivee')), '')


class MissionsWidgetConfigurationTest(unittest.TestCase):
    """Options du formulaire, thème clair/sombre et feuille dédiée."""

    @classmethod
    def setUpClass(cls):
        cls.source = SLIDES_JS.read_text(encoding='utf-8')
        cls.template = TEMPLATE.read_text(encoding='utf-8')
        cls.theme_css = THEME_CSS.read_text(encoding='utf-8')
        cls.dashboard = DASHBOARD_HTML.read_text(encoding='utf-8')
        cls.slides = SLIDES_HTML.read_text(encoding='utf-8')

    def _lignes_option(self, code, cle):
        bloc = bloc_definition(self.source, code)
        return [
            ligne.strip()
            for ligne in bloc.splitlines()
            if f"key: '{cle}'" in ligne
        ]

    def test_option_filtre_dependances_presente_pour_les_deux_codes(self):
        bloc = self.source.split('    fabtrack_missions: {', 1)[1].split('    },', 1)[0]
        self.assertRegex(bloc, r"key: 'filtre_dependances'[^\n]*type: 'select'")
        for valeur in ("value: 'toutes'", "value: 'externes'", "value: 'sans_externe'"):
            self.assertIn(valeur, bloc)
        self.assertIn("default: 'toutes'", bloc)
        self.assertNotIn("key: 'afficher_dependances'", bloc)
        # Alias historique : même définition que le widget canonique.
        self.assertIn('WIDGET_CONFIG_DEFINITIONS.missions = WIDGET_CONFIG_DEFINITIONS.fabtrack_missions', self.source)

    def test_option_theme_presente_pour_les_deux_codes(self):
        bloc = self.source.split('const THEME_FIELD = {', 1)[1].split('};', 1)[0]
        self.assertIn("key: 'theme'", bloc)
        self.assertIn("type: 'select'", bloc)
        self.assertIn("value: 'clair'", bloc)
        self.assertIn("value: 'sombre'", bloc)
        self.assertIn("default: 'clair'", bloc)
        self.assertIn("label: 'Affichage'", bloc)
        self.assertIn('champsCommunsWidget(def)', self.source)

    def test_template_lit_le_theme_et_pose_la_classe_attendue(self):
        self.assertIn('config.afficher_dependances', self.template)
        self.assertIn('config.filtre_dependances', self.template)
        self.assertIn("config.get('theme') in ('sombre', 'dark') else 'clair'", self.template)
        self.assertIn('fs-widget-theme-{{ theme }}', self.template)
        self.assertIn('data-widget-theme="{{ theme }}"', self.template)

    def test_theme_par_defaut_sombre_et_tokens_de_contraste(self):
        # Refonte 3.49.0 : défaut clair pour un nouveau widget.
        self.assertIn("else 'clair'", self.template)
        self.assertIn('.fs-widget-theme-clair {', self.theme_css)
        self.assertIn('.fs-widget-theme-sombre {', self.theme_css)
        # Contrastes du thème sombre de la maquette G.
        for couleur in ('#101318', '#191d24', '#262c37', '#f2f3f5', '#a3aab8', '#2b313b'):
            self.assertIn(couleur, self.theme_css)
        # Le thème clair garde la charte Suite.
        for couleur in ('#ffffff', '#f6f7f9', '#292d30', '#565d6b', '#e3e5ea'):
            self.assertIn(couleur, self.theme_css)

    def test_feuille_de_theme_chargee_sur_le_dashboard_et_les_slides(self):
        for page in (self.dashboard, self.slides):
            self.assertIn("css/widgets-theme.css", page)

    def test_tous_les_widgets_posent_la_classe_de_theme(self):
        # Décision du 17/12 : chaque widget propose Sombre (défaut) / Clair.
        widgets = TEMPLATE.parent
        manquants = []
        for chemin in sorted(widgets.glob('*.html')):
            texte = chemin.read_text(encoding='utf-8')
            if chemin.name == '_carte.html':
                ok = 'fs-widget-theme-{{ theme }}' in texte
            else:
                ok = 'fs-widget-theme-' in texte or 'widgets/_carte.html' in texte
            if not ok:
                manquants.append(chemin.name)
        self.assertEqual(manquants, [])

    def test_template_utilise_les_jetons_du_theme(self):
        self.assertIn('var(--fs-w-surface)', self.template)
        self.assertIn('var(--fs-w-text)', self.template)
        self.assertIn('--fs-w-pill-red-fg:', self.theme_css)
        self.assertIn('var(--fs-w-pill-red-fg)', self.template)
        # Aucune couleur de fond codée en dur dans le CSS du widget Missions.
        style = self.template.split('<style>')[1].split('</style>')[0]
        self.assertNotRegex(style, r'background(?:-color)?:\s*#[0-9a-fA-F]{3,6}')

    def test_aucun_champ_de_mission_n_est_masque_par_le_filtre(self):
        # Le rendu JS passe toujours par les mêmes cartes et lignes de tableau :
        # les filtres coupent la liste, jamais les commentaires, notes, étapes,
        # auteurs ni l'épingle.
        scenarios = resultat_pilote()
        for nom in ('details_toutes', 'details_externes', 'details_sans_externe',
                    'details_retard', 'details_filtre_service'):
            html = scenarios[nom]
            self.assertIn('mission-desc', html, nom)
            self.assertIn('mission-etape', html, nom)
            self.assertIn('mission-chaud-pied', html, nom)
            self.assertIn('mission-chaud-auteur', html, nom)
        for fonction in ('function carteChaude(m, index)', 'function ligneTable(m)'):
            self.assertIn(fonction, self.template)

    def test_colonne_etape_accepte_le_retour_a_la_ligne(self):
        style = self.template.split('<style>')[1].split('</style>')[0]
        bloc = style.split('.widget-fabtrack-missions .missions-table .etape {')[1]
        bloc = bloc.split('}')[0]
        self.assertIn('white-space: normal', bloc)
        self.assertNotIn('white-space: nowrap', bloc)
        self.assertIn('-webkit-line-clamp: 3', style)
        self.assertIn('overflow-wrap: anywhere', style)
        self.assertIn('.missions-table .etape .etape-texte', style)

    def test_avatar_photo_et_repli_initiales(self):
        self.assertIn('.mission-avatar img', self.template)
        self.assertIn('.mission-avatar.has-image img', self.template)
        self.assertIn(
            '.mission-avatar.has-image .mission-avatar-initiales', self.template
        )
        self.assertIn("has-image", self.template)
        self.assertIn("classList.add(", self.template)
        self.assertIn('onerror="this.remove()"', self.template)
        self.assertNotIn('etape-auteur', self.template)

    def test_styles_regroupement_par_service(self):
        for selecteur in (
            '.missions-groupe {',
            '.missions-groupe-entete {',
            '.mission-service-dot {',
        ):
            self.assertIn(selecteur, self.template)
        self.assertIn('pill-service', self.template)

    def test_option_nombre_chaudes_presente_pour_les_deux_codes(self):
        bloc = self.source.split('    fabtrack_missions: {', 1)[1].split('    },', 1)[0]
        self.assertRegex(
            bloc,
            r"key: 'nombre_chaudes'[^\n]*type: 'number'[^\n]*default: 3[^\n]*min: 1[^\n]*max: 3",
        )

    def test_pleine_page_sans_colonne_ni_libelle_service(self):
        style = self.template.split('<style>')[1].split('</style>')[0]
        refonte = (APP / 'static' / 'css' / 'refonte.css').read_text(encoding='utf-8')
        for source in (style, refonte):
            self.assertIn('.missions-pleine-page .missions-table th.service-head', source)
            self.assertIn('.missions-pleine-page .missions-table td.service-cell', source)
            self.assertIn('.missions-pleine-page .mission-chaud-service', source)
            self.assertIn('.missions-pleine-page .missions-detail-service', source)
        detail = self.template.split('function detailHtml(m, index, total)', 1)[1]
        detail = detail.split('// Héros figé')[0]
        self.assertNotIn('missions-detail-service', detail)
        self.assertNotIn('service-chip', detail)
        # Les colonnes utiles restent : Mission, État, Retard (et Catégorie /
        # Dernière étape hors pleine page).
        for entete in ('Mission', 'État', 'Retard'):
            self.assertIn(entete, self.template)

    def test_pleine_page_quelle_que_la_largeur_et_liste_a_defilement_propre(self):
        # Le cadre étroit (1280 de large, ~860 px utiles) reste en pleine
        # page : Service retiré, volet détails dès 760 px de large.
        self.assertIn('const pleinePage = largeur >= 600 && hauteur >= 520;', self.template)
        self.assertIn('const avecDetail = largeur >= 760 && hauteur >= 520;', self.template)
        self.assertIn("classList.toggle('missions-pleine-page', pleinePage)", self.template)
        self.assertIn("classList.toggle('missions-avec-detail', avecDetail)", self.template)
        # Repli de la liste : masque de défilement et défilement interne quand
        # le défilement automatique est coupé ; marge basse pour la dernière
        # ligne et son badge.
        self.assertIn('mask-image: linear-gradient(to bottom', self.template)
        self.assertIn('.missions-avec-detail.sans-defilement .missions-liste-scroll', self.template)
        self.assertIn('overflow-y: auto;', self.template.split(
            '.missions-avec-detail.sans-defilement .missions-liste-scroll', 1)[1].split('}', 1)[0])
        bloc_marge = self.template.split('Marge basse de la piste', 1)[1].split('}', 1)[0]
        self.assertIn('padding-bottom: calc(1.25rem * var(--ws, 1));', bloc_marge)

    def test_compteurs_dans_une_zone_qui_se_replie(self):
        self.assertIn('class="missions-compteurs-zone"', self.template)
        self.assertIn('js-missions-resume', self.template)
        # Le résumé n'est plus dans l'en-tête : il vit dans sa propre zone.
        entete = self.template.split('<header', 1)[1].split('</header>', 1)[0]
        self.assertNotIn('js-missions-resume', entete)
        style = self.template.split('<style>')[1].split('</style>')[0]
        bloc = style.split('.widget.widget-fabtrack-missions .missions-resume {', 1)[1].split('}', 1)[0]
        self.assertIn('flex-wrap: wrap;', bloc)
        self.assertIn('min-width: 0;', bloc)
        self.assertIn('max-width: 100%;', bloc)
        self.assertIn('.missions-compteurs-zone {', style)
        self.assertNotIn('margin-left: auto;', bloc)
        refonte = (APP / 'static' / 'css' / 'refonte.css').read_text(encoding='utf-8')
        self.assertIn('@container fb-carte (max-width: 380px)', refonte)
        self.assertIn('.missions-resume .fs-pill', refonte)
        # Le héros ne répète plus les compteurs : une seule zone de compteurs.
        hero = self.template.split('function heroHtml(retenues)', 1)[1].split('\n    }', 1)[0]
        self.assertNotIn('hero-tag', hero)
        self.assertNotIn('c.enRetard', hero)
        self.assertNotIn('morceaux', hero)

    def test_pastilles_pales_avec_point_et_couleurs_detat_fixes(self):
        style = self.template.split('<style>')[1].split('</style>')[0]
        self.assertIn('--pill-dot: var(--fs-w-pill-blue-dot)', style)
        self.assertIn('--pill-dot: var(--fs-w-pill-coral-dot)', style)
        self.assertIn('--pill-dot: var(--fs-w-pill-red-dot)', style)
        self.assertIn('.fs-pill:not(.pill-cat):not(.pill-service)::before', style)
        refonte = (APP / 'static' / 'css' / 'refonte.css').read_text(encoding='utf-8')
        for jeton in ('--fb-etat-faire-bg: #d7eefb;', '--fb-etat-cours-bg: #fde3cc;',
                      '--fb-etat-retard-bg: #fbd9d6;'):
            self.assertIn(jeton, refonte)

    def test_styles_banniere_unique_et_pastilles(self):
        style = self.template.split('<style>')[1].split('</style>')[0]
        self.assertIn('.mission-chaud-banniere {', style)
        self.assertIn('.mission-chaud-banniere.est-active {', style)
        bloc = style.split('.mission-chaud-banniere {')[1].split('}')[0]
        self.assertIn('display: none;', bloc)
        bloc_actif = style.split('.mission-chaud-banniere.est-active {')[1].split('}')[0]
        self.assertIn('display: flex;', bloc_actif)
        self.assertIn('.missions-filtres-services {', style)
        self.assertIn('overflow-x: auto;', style)
        self.assertIn('.missions-filtre-pastille {', style)
        self.assertIn('.widget.fs-widget-theme-clair.widget-fabtrack-missions .mission-chaud-banniere', self.theme_css)


if __name__ == '__main__':
    unittest.main()
