"""Garde-fous de l'agencement Missions Pundus (30/12/2026).

La refonte ajoute une feuille dédiée, chargée après les animations Pundus,
et un panneau de détail en rotation dans le gabarit du widget. Ces tests
vérifient que la feuille reste limitée au skin Pundus et au widget Missions,
que le repli coupe la liste sans réduire le texte et que la rotation ne
s'active que dans la vue à deux panneaux.
"""

import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def lire(relpath):
    with open(os.path.join(ROOT, relpath), encoding='utf-8') as handle:
        return handle.read()


class PundusMissionsLayoutTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dashboard = lire('templates/dashboard.html')
        cls.template = lire('templates/widgets/fabtrack_missions.html')
        cls.css = lire('static/css/pundus-missions.css')

    def test_feuille_chargee_apres_pundus_et_animations(self):
        liens = re.findall(r'href="[^"]*css/([a-z-]+\.css)', self.dashboard)
        self.assertIn('pundus.css', liens)
        self.assertIn('pundus-animations.css', liens)
        self.assertIn('pundus-missions.css', liens)
        self.assertGreater(
            liens.index('pundus-missions.css'),
            liens.index('pundus-animations.css'),
        )
        self.assertEqual(liens[-1], 'pundus-missions.css')

    def test_feuille_limitee_au_skin_pundus_et_a_missions(self):
        css = re.sub(r'/\*.*?\*/', '', self.css, flags=re.S)
        for prelude in re.findall(r'([^{}]+)\{', css):
            selecteur = prelude.strip()
            if not selecteur or selecteur.startswith('@'):
                continue
            if selecteur in ('from', 'to') or selecteur.endswith('%'):
                continue
            for morceau in selecteur.split(','):
                morceau = morceau.strip()
                self.assertIn('body.dashboard-tv.pundus', morceau)
                if 'data-widget-code="fabtrack_missions"' in morceau:
                    continue
                # Charte commune du tableau de bord mural : uniquement la
                # slide murale Pundus (jamais les autres slides ni Classique).
                self.assertIn(
                    '#dashboard-container.slide-mural-pundus', morceau,
                    f'Sélecteur trop large : {morceau}',
                )

    def test_panneau_detail_et_bandeau_de_compteurs_presents(self):
        for marqueur in (
            'missions-bandeau-compteurs',
            'missions-bandeau-badge',
            'js-missions-detail',
            'missions-contenu',
            'js-missions-liste',
            'missions-deux-panneaux',
            'missions-repli',
            'DUREE_DETAIL_MS = 9000',
            'est-mise-en-avant',
            'est-coupee',
            'missionsDetailOrdre',
            'retirerMiseEnAvant',
        ):
            self.assertIn(marqueur, self.template)

    def test_aucun_bouton_ni_invite_de_selection(self):
        self.assertNotIn('Voir détails', self.template)
        self.assertNotIn('Voir les détails', self.template)
        self.assertNotIn('Sélectionnez une mission', self.template)
        detail = self.template.split('function detailHtml(m, index, total)')[1]
        detail = detail.split('// Héros figé')[0]
        self.assertNotIn('<button', detail)
        self.assertNotIn('<a ', detail)

    def test_detail_affiche_mission_complete(self):
        detail = self.template.split('function detailHtml(m, index, total)')[1]
        detail = detail.split('// Héros figé')[0]
        for marqueur in (
            'm.description',
            'derniere_etape_texte',
            'derniere_etape_auteur_nom',
            'pillCategorie(m)',
            'pillEtat(m)',
            'm.titre',
            'missions-detail-barre',
        ):
            self.assertIn(marqueur, detail)

    def test_repli_coupe_sans_reduire_le_texte_et_arrete_la_rotation(self):
        self.assertIn(
            "if (!detail || !root.classList || !root.classList.contains('missions-deux-panneaux')) {",
            self.template,
        )
        self.assertIn('clearTimeout(minuteurDetail);', self.template)
        self.assertIn("root.classList.contains('missions-repli')", self.template)
        self.assertIn('missions-deux-panneaux .missions-detail', self.css)
        self.assertIn('missions-repli .missions-detail', self.css)
        self.assertIn('largeur >= 900 && hauteur >= 520', self.template)
        self.assertIn('--detail-fit', self.css)
        self.assertIn('ajusterDetail(detail)', self.template)
        self.assertIn('display: none !important;', self.css)
        self.assertIn('est-coupee.est-coupee', self.css)
        # Les tailles du repli montent au lieu de diminuer.
        repli = self.css.split('/* ---------- Repli : détail masqué')[1]
        self.assertIn('clamp(15px, 3.6cqh, 25px)', repli)
        self.assertIn('clamp(34px, 7.5cqh, 64px)', repli)

    def test_curseur_echelle_agit_sur_l_interieur(self):
        self.assertIn('var(--ws, 1)', self.css)
        self.assertIn('--m-titre: calc(clamp(', self.css)
        self.assertIn('--m-detail-titre: calc(clamp(', self.css)
        self.assertIn('font-size: calc(clamp(15px, 3.6cqh, 25px) * var(--ws, 1))', self.css)

    def test_rotation_detail_conserve_sa_position_et_son_rythme(self):
        # Le detail garde la mission courante, son rang et l'echeance du
        # prochain passage dans une memoire par widget (page, donnees, slide) :
        # un rafraichissement ne repart pas sur la premiere mission.
        for marqueur in (
            'chargerMemoireRotation',
            'enregistrerMemoireRotation',
            'CLE_MEMOIRE_ROTATION',
            'memo.detail',
            'prochaineValide',
            'rangCourantRotation(ids, detailMissionId, detailRang)',
            'rangSuivantRotation(ids, detailMissionId, detailRang)',
            'detailProchain = Date.now() + DUREE_DETAIL_MS',
        ):
            self.assertIn(marqueur, self.template)
        # Ancien retour force sur la premiere mission supprime.
        self.assertNotIn('if (index < 0) index = 0;', self.template)
        self.assertNotIn('if (rang < 0) rang = -1;', self.template)
        # Un refresh ne recree pas le minuteur en cours.
        self.assertIn('if (minuteurDetail === null) programmerDetail();', self.template)
        configurer = self.template.split('function configurerDetail() {')[1]
        configurer = configurer.split('function ajusterListe()')[0]
        self.assertNotIn('clearTimeout(minuteurDetail);', configurer)
        self.assertNotIn('setInterval(', configurer)
        # Les bandeaux chauds et le defilement Classique reprennent aussi leur
        # position au lieu de revenir a la premiere mission.
        self.assertIn('memo.bannieres[cle]', self.template)
        self.assertIn('memo.banniereProchaine', self.template)
        self.assertIn('indexInitial: parseInt(etatListe.rang, 10) || 0', self.template)
        self.assertIn('delaiInitialMs: delaiListe', self.template)
        self.assertIn('memo.liste = { rang: rang, prochaine: Number(prochaine) || 0 }', self.template)
        self.assertIn('onChangement: function (rang, prochaine)', self.template)
        auto_scroll = lire('static/js/auto_scroll.js')
        self.assertIn('options.indexInitial', auto_scroll)
        self.assertIn('options.delaiInitialMs', auto_scroll)
        self.assertIn('if (index >= pages.length) index = pages.length - 1;', auto_scroll)
        self.assertIn('clearTimeout(minuteur);', auto_scroll)
        self.assertIn('minuteur = setTimeout(passer, attente);', auto_scroll)
        self.assertIn('echeance = Date.now() + attente;', auto_scroll)
        self.assertIn('signaler();', auto_scroll)
        # Échéance en retard acceptée dans la fenêtre d'un intervalle : le
        # passage est rattrapé aussitôt au lieu d'être perdu.
        self.assertIn('if (t < maintenant - DUREE_DETAIL_MS || t > maintenant + DUREE_DETAIL_MS) return 0;', self.template)

    def test_notes_coupent_aux_espaces_uniquement(self):
        for bloc in re.findall(r'overflow-wrap:\s*([^;]+);', self.css):
            self.assertEqual(bloc.replace('!important', '').strip(), 'break-word')
        self.assertNotIn('anywhere', self.css)
        self.assertIn('word-break: normal !important;', self.css)
        self.assertIn('hyphens: none !important;', self.css)


if __name__ == '__main__':
    unittest.main()
