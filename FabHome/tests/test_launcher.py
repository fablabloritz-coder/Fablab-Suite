"""Tests FabHome : lanceur (accueil), bandeau PretGo et raccourcis.

La base SQLite est redirigée vers un dossier temporaire avant l'import de
``models`` puis de ``app``, comme dans les autres suites FabHome. PretGo est
simulé par un transport injecté : aucun appel réseau réel.
"""

import html
import io
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)


def _toggle_classes(body):
    """Classes du bouton d'édition, quel que soit leur ordre."""
    match = re.search(r'class="([^"]*)"[^>]*data-lz-edit-toggle', body)
    return set(match.group(1).split()) if match else set()


def _pretgo_client(total=0, status=200):
    """Client PretGo dont le transport ne fait aucun appel réseau."""
    def transport(url, headers, timeout):
        if status != 200:
            return status, {'error': 'PretGo indisponible'}, f'HTTP {status}'
        return 200, {
            'date': '2026-12-06',
            'at': '08:00',
            'count': total,
            'total': total,
            'tournee_count': total,
            'stops': [],
        }, ''

    from fabsuite_core.pretgo_client import PretGoClient

    return PretGoClient(
        'http://pretgo.test', 'jeton-de-test', timeout=0.5,
        cache_ttl=0, stale_ttl=0, transport=transport)


class FabHomeLauncherTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='fabhome-launcher-')
        cls._old_db = os.environ.get('FABHOME_DB')
        cls._old_data = os.environ.get('FABHOME_DATA')
        os.environ['FABHOME_DB'] = os.path.join(
            cls._tmpdir, 'fabhome_launcher.db')
        os.environ['FABHOME_DATA'] = cls._tmpdir

        import models as fabhome_models

        fabhome_models.DB_PATH = os.environ['FABHOME_DB']
        fabhome_models.init_db()
        cls.models = fabhome_models

        import app as app_module
        from access_support import enable_auto_access
        enable_auto_access(app_module.app)

        app_module.app.config['TESTING'] = True
        cls.app = app_module.app
        cls.client = app_module.app.test_client()
        cls.admin = app_module.app.test_client()
        with cls.admin.session_transaction() as session:
            session['admin_logged_in'] = True
            session['admin_username'] = 'admin'
            session['admin_role'] = 'admin'

    @classmethod
    def tearDownClass(cls):
        for key, value in (('FABHOME_DB', cls._old_db),
                           ('FABHOME_DATA', cls._old_data)):
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    # ── Helpers ───────────────────────────────────────────

    def _home(self, total=0, status=200, client=None, configured=True):
        with patch('routes.launcher.get_pretgo_client') as factory:
            if configured:
                factory.return_value = _pretgo_client(total, status)
            else:
                from fabsuite_core.pretgo_client import PretGoClient
                factory.return_value = PretGoClient('', '')
            response = (client or self.client).get('/')
        self.assertEqual(response.status_code, 200)
        # Les apostrophes du texte sont échappées dans le HTML : les assertions
        # portent sur le texte affiché par le navigateur.
        return html.unescape(response.get_data(as_text=True))

    def test_logo_combo_servi_et_affiche_dans_l_entete(self):
        """Le logo combo de Steven est servi et remplace l'ancien carré."""
        response = self.client.get('/static/img/logo-home.png')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, 'image/png')
        self.assertTrue(response.data.startswith(b'\x89PNG'))

        body = self._home()
        self.assertIn('src="/static/img/logo-home.png"', body)
        self.assertIn('alt="FabHome"', body)
        # Le logo contient déjà le nom : pas de marque texte à côté.
        self.assertNotIn("Loritz'Labs</span>", body)

    def test_connexion_utilise_le_logo_combo(self):
        """La page de connexion reprend le combo, pas l'ancien carre FL."""
        html = self.client.get('/admin/login').get_data(as_text=True)
        self.assertIn('src="/static/img/logo-home.png"', html)
        self.assertNotIn('>FL<', html)
        self.assertIn('height:40px', html)
        self.assertIn('height:34px', html)

    def test_logo_et_entete_aux_tailles_communes(self):
        """Logo 40 px, en-tete 64 px, logo 34 px sous 700 px (regles 1.1 a 1.5)."""
        with open(os.path.join(_APP_DIR, 'static', 'css', 'launcher.css'),
                  encoding='utf-8') as stream:
            css = stream.read()
        logo = re.search(r'\.lz-logo\s*\{([^}]*)\}', css)
        self.assertIsNotNone(logo)
        self.assertIn('height: 40px', logo.group(1))
        self.assertIn('width: auto', logo.group(1))
        entete = re.search(r'\.lz-top\s*\{([^}]*)\}', css)
        self.assertIsNotNone(entete)
        self.assertIn('min-height: 64px', entete.group(1))
        self.assertIn(
            'border-bottom: 5px solid var(--lz-brand-accent)',
            entete.group(1))
        mobile = css[css.index('@media (max-width: 700px)'):]
        logo_mobile = re.search(r'\.lz-logo\s*\{([^}]*)\}', mobile)
        self.assertIsNotNone(logo_mobile)
        self.assertIn('height: 34px', logo_mobile.group(1))

    def test_page_animations_publique_et_noindex(self):
        """Page temporaire : huit essais, aucune connexion, aucun indexage."""
        response = self.client.get('/animations')
        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        self.assertIn('noindex, nofollow', body)
        self.assertIn('fabsuite-tokens.css', body)
        self.assertIn('fabsuite-anim.css', body)
        self.assertEqual(body.count('<section class="fs-bloc"'), 8)
        # Huitieme essai : le fond de l'onglet actif glisse.
        self.assertIn('fs-onglets', body)
        self.assertIn('fabsuite-anim.js', body)
        for classe in (
                'fs-anim-bouton', 'fs-anim-carte', 'fs-anim-menu',
                'fs-anim-pastille', 'fs-anim-notif', 'fs-anim-page'):
            self.assertIn(classe, body)
        self.assertIn("event.key === 'Escape'", body)
        self.assertIn('event.stopPropagation()', body)

    def test_feuille_animations_commune(self):
        path = os.path.join(
            _APP_DIR, 'fabsuite_core', 'static', 'fabsuite-anim.css')
        with open(path, encoding='utf-8') as stream:
            css = stream.read()
        self.assertIn('@media (prefers-reduced-motion: reduce)', css)
        self.assertNotIn('infinite', css.lower())
        self.assertIn('visibility: hidden', css)
        self.assertIn('visibility: visible', css)
        for classe in (
                'fs-anim-bouton', 'fs-anim-carte', 'fs-anim-menu',
                'fs-anim-chevron', 'fs-anim-pastille', 'fs-anim-onde',
                'fs-anim-notif', 'fs-anim-page',
                'fs-onglets', 'fs-onglets-fond'):
            self.assertIn(f'.{classe}', css)
        onglets = css.split('.fs-onglets-fond {', 1)[1].split('}', 1)[0]
        self.assertIn('var(--fs-motion, 140ms)', onglets)
        self.assertIn('transform', onglets)

    def test_panneau_installer_donne_la_commande_du_gui(self):
        """H3 : la commande du GUI est sur la page, identique au README."""
        from html import unescape

        body = self.client.get('/installer').get_data(as_text=True)
        self.assertIn('data-copy-gui', body)
        self.assertIn('data-gui-command', body)
        commande = unescape(
            body.split('data-gui-command>', 1)[1].split('</code>', 1)[0])
        self.assertTrue(commande.startswith(
            'powershell -NoProfile -ExecutionPolicy Bypass -Command'))
        self.assertIn('run_fabsuite_ssh.ps1', commande)
        readme = os.path.join(
            os.path.dirname(_APP_DIR), 'README.md')
        with open(readme, encoding='utf-8') as stream:
            texte = stream.read()
        # La commande affichee est celle du depot, recopiee telle quelle.
        self.assertIn(commande, texte)

    def _delete_by_name(self, name):
        for shortcut in self.models.get_shortcuts():
            if shortcut['name'] == name:
                self.models.delete_shortcut(shortcut['id'])

    # ── Rendu de la page ─────────────────────────────────

    def test_accueil_affiche_le_lanceur(self):
        body = self._home()
        self.assertIn('<h1 class="lz-greet" id="lz-greet">Bonjour</h1>', body)
        self.assertNotIn('Steven', body)
        self.assertIn("Loritz'Labs", body)
        self.assertIn("TES OUTILS", body)
        for name, description in (
                ('PretGo', 'Gestion des prêts de matériel pour établissements'),
                ('FabTrack', 'Suivi des consommations machines et matériaux du FabLab'),
                ('FabBoard', 'Dashboard TV temps réel pour le FabLab'),
                ('FabInventory', "Gestionnaire d'inventaire de masters informatique")):
            self.assertIn(name, body)
            self.assertIn(description, body)
        self.assertNotIn("Fabtrack", body)
        self.assertIn("MES RACCOURCIS", body)

    def test_accueil_compte_local_affiche_le_nom_du_compte(self):
        client = self.app.test_client()
        with client.session_transaction() as session:
            session['admin_logged_in'] = True
            session['admin_username'] = 'Alice'
            session['admin_role'] = 'admin'
        body = self._home(client=client)
        self.assertIn(
            '<h1 class="lz-greet" id="lz-greet">Bonjour Alice</h1>', body)

    def test_accueil_compte_local_sans_nom_en_session_lit_le_compte(self):
        client = self.app.test_client()
        with client.session_transaction() as session:
            session['admin_logged_in'] = True
            session['admin_role'] = 'admin'
            session.pop('admin_username', None)
        store = self.app.extensions['fabsuite_auth']
        with patch.object(store, 'username', return_value='Alice'):
            body = self._home(client=client)
        self.assertIn(
            '<h1 class="lz-greet" id="lz-greet">Bonjour Alice</h1>', body)

    def test_accueil_compte_keycloak_sans_fiche_affiche_le_nom_affiche(self):
        client = self.app.test_client()
        with client.session_transaction() as session:
            session['admin_logged_in'] = True
            session['admin_username'] = 'Alice Fablab'
            session['admin_role'] = 'user'
            session['oidc_sub'] = 'sub-accueil-sans-fiche'
            session['oidc_username'] = 'alice'
        body = self._home(client=client)
        self.assertIn(
            '<h1 class="lz-greet" id="lz-greet">Bonjour Alice</h1>', body)
        self.assertNotIn('Fablab</h1>', body)

    def test_accueil_compte_keycloak_lie_a_une_fiche_affiche_le_prenom(self):
        import annuaire

        human_id, errors = annuaire.create_humain({
            'nom': 'Martin',
            'prenom': 'Chloé',
            'courriel': 'chloe@example.org',
            'type': 'enseignant',
            'acces': 'sso',
            'statut': 'actif',
        })
        self.assertFalse(errors)
        self.assertEqual(
            annuaire.set_human_compte_keycloak(
                human_id, 'sub-accueil-fiche', 'cmartin'), '')
        client = self.app.test_client()
        with client.session_transaction() as session:
            session['admin_logged_in'] = True
            session['admin_username'] = 'Compte Keycloak'
            session['admin_role'] = 'user'
            session['oidc_sub'] = 'sub-accueil-fiche'
            session['oidc_fiche_id'] = human_id
            session['oidc_username'] = 'cmartin'
        body = self._home(client=client)
        self.assertIn(
            '<h1 class="lz-greet" id="lz-greet">Bonjour Chloé</h1>', body)
        self.assertNotIn('Bonjour Compte', body)

    def test_accueil_repli_sur_le_compte_si_la_fiche_est_illisible(self):
        client = self.app.test_client()
        with client.session_transaction() as session:
            session['admin_logged_in'] = True
            session['admin_username'] = 'Alice Fablab'
            session['admin_role'] = 'user'
            session['oidc_sub'] = 'sub-accueil-fiche-cassee'
            session['oidc_fiche_id'] = 'h-inexistant'
        with patch('annuaire.get_humain', side_effect=RuntimeError('base')):
            body = self._home(client=client)
        self.assertIn(
            '<h1 class="lz-greet" id="lz-greet">Bonjour Alice</h1>', body)

    def test_accueil_compte_admin_partage_affiche_bonjour_seul(self):
        client = self.app.test_client()
        with client.session_transaction() as session:
            session['admin_logged_in'] = True
            session['admin_username'] = 'Compte admin FabLab Suite'
            session['admin_role'] = 'admin'
            session['oidc_sub'] = 'sub-admin-partage'
            session['oidc_username'] = 'admin'
        with patch('keycloak_comptes.est_admin_partage_session',
                   return_value=True):
            body = self._home(client=client)
        self.assertIn('<h1 class="lz-greet" id="lz-greet">Bonjour</h1>', body)

    def test_accueil_affiche_la_date_du_jour(self):
        body = self._home()
        self.assertRegex(body, r'<(?:span|p)[^>]*class="lz-date"[^>]*>[^<]+</')

    def test_raccourcis_par_defaut_installes(self):
        names = [s['name'] for s in self.models.get_shortcuts()]
        for attendu in (
                'Mon Bureau Numérique', 'GitHub FabLab', 'FabDesk',
                'pc21.fr', 'Messagerie académique'):
            self.assertIn(attendu, names)
        # Intégration Pronote coupée par défaut : aucun raccourci Pronote.
        self.assertNotIn('Pronote vie scolaire', names)
        body = self._home()
        self.assertNotIn('Pronote vie scolaire', body)

    def test_raccourci_pronote_masque_mais_conserve_en_base(self):
        created = self.models.create_shortcut(
            'Pronote vie scolaire', 'https://www.pronote.com',
            'bi-calendar-check', '', None)
        try:
            with patch.dict(os.environ, {'FABSUITE_PRONOTE_ENABLED': '0'}):
                body = self._home()
                self.assertNotIn('Pronote vie scolaire', body)
                admin_page = self.admin.get('/raccourcis').get_data(as_text=True)
                self.assertNotIn('Pronote vie scolaire', admin_page)
            with patch.dict(os.environ, {'FABSUITE_PRONOTE_ENABLED': '1'}):
                body = self._home()
                self.assertIn('Pronote vie scolaire', body)
        finally:
            self.models.delete_shortcut(created)

    def test_raccourcis_par_defaut_reactive_avec_pronote(self):
        with patch.dict(os.environ, {'FABSUITE_PRONOTE_ENABLED': '1'}):
            names = [item[0] for item in self.models.default_shortcuts()]
        self.assertIn('Pronote vie scolaire', names)

    # ── Pied de page et mises à jour ─────────────────────

    def test_pied_de_page_une_marque_et_une_version(self):
        """Deux zones : la marque à gauche, la version et Nouveautés à droite."""
        from routes import APP_VERSION
        body = self._home()
        pied = re.search(
            r'<footer class="lz-foot">.*?</footer>', body, re.DOTALL)
        self.assertIsNotNone(pied)
        pied = pied.group(0)
        self.assertEqual(pied.count('lz-foot-marque'), 1)
        self.assertIn("L'INCUBATEUR Loritz'Labs", pied)
        self.assertIn(f'v{APP_VERSION}', pied)
        self.assertEqual(pied.count('Nouveautés'), 1)
        # Le lien lit les notes de FabHome, jamais celles d'une autre app.
        self.assertNotIn('fabtrack', pied.lower())
        self.assertIn('static/release-notes.json', body)
        self.assertNotIn('fabtrack/static/release-notes.json', body)

    def test_pastille_de_mise_a_jour_attend_la_verification(self):
        body = self._home()
        badge = re.search(r'<a class="lz-update[^"]*".*?</a>', body, re.DOTALL)
        self.assertIsNotNone(badge)
        self.assertIn('data-lz-update', badge.group(0))
        self.assertIn('data-lz-update-label>Vérification', badge.group(0))
        self.assertNotIn(' hidden>', badge.group(0))
        self.assertIn(
            'href="https://github.com/fablabloritz-coder/'
            'Fablab-Suite/releases"', badge.group(0))

    def test_entete_se_replie_sans_masquer_en_ligne(self):
        """La barre se replie ; « En ligne » reste visible sur telephone."""
        with open(os.path.join(_APP_DIR, 'static', 'css', 'launcher.css'),
                  encoding='utf-8') as stream:
            css = stream.read()
        topright = re.search(r'\.lz-topright\s*\{([^}]*)\}', css)
        self.assertIsNotNone(topright)
        self.assertIn('flex-wrap: wrap', topright.group(1))
        mobile = css[css.index('@media (max-width: 700px)'):]
        self.assertNotIn('.lz-online', mobile)

    def test_version_dune_app_annoncee_remplace_le_tiret(self):
        """La version annoncée s'affiche sur la carte, au lieu de « — »."""
        self.models.create_suite_app('https://pretgo.test', {
            'app': 'pretgo', 'name': 'PretGo', 'version': '1.26.0',
            'suite_version': '1.0.0', 'description': 'Prêts',
        })
        try:
            body = self._home()
        finally:
            for app in self.models.get_suite_apps():
                if (app.get('app_id') or '') == 'pretgo':
                    self.models.delete_suite_app(app['id'])
        self.assertRegex(
            body,
            r'launchpad-app-version">v1\.26\.0</span>')

    def test_lien_pretgo_traduit_le_nom_de_service_docker(self):
        # En Docker, PRETGO_URL pointe le service `pretgo` : le navigateur ne
        # peut pas le résoudre, le lien doit viser le port publié.
        self.app.config['PRETGO_URL'] = 'http://pretgo:5000'
        try:
            body = self._home()
        finally:
            self.app.config.pop('PRETGO_URL', None)
        self.assertIn('href="http://localhost:5000"', body)
        self.assertNotIn('href="http://pretgo:5000"', body)

    def test_tableau_de_bord_toujours_accessible(self):
        response = self.client.get('/tableau-de-bord')
        self.assertEqual(response.status_code, 200)

    # ── Bandeau du jour ──────────────────────────────────

    def test_bandeau_coupe_par_defaut_sans_appel_pretgo(self):
        with patch('routes.launcher.get_pretgo_client') as factory:
            body = self._home(total=3)
        factory.assert_not_called()
        self.assertNotIn('lz-alert-text', body)

    def test_bandeau_affiche_les_prets_en_retard_si_pronote_reactive(self):
        with patch.dict(os.environ, {'FABSUITE_PRONOTE_ENABLED': '1'}):
            body = self._home(total=3)
        self.assertIn("3 prêts en retard à relancer aujourd'hui", body)
        self.assertIn('Ouvrir PretGo', body)

    def test_bandeau_au_singulier(self):
        with patch.dict(os.environ, {'FABSUITE_PRONOTE_ENABLED': '1'}):
            body = self._home(total=1)
        self.assertIn("1 prêt en retard à relancer aujourd'hui", body)

    def test_bandeau_absent_sans_pret_en_retard(self):
        body = self._home(total=0)
        self.assertNotIn('prêt en retard', body)
        self.assertNotIn('lz-alert-text', body)

    def test_bandeau_absent_quand_pretgo_est_injoignable(self):
        with patch.dict(os.environ, {'FABSUITE_PRONOTE_ENABLED': '1'}):
            body = self._home(status=503)
        self.assertNotIn('lz-alert-text', body)
        # Aucune erreur visible : la page reste le lanceur.
        self.assertNotIn('PretGo indisponible', body)
        self.assertNotIn('tournee_unavailable', body)
        self.assertIn('TES OUTILS', body)

    def test_bandeau_absent_quand_l_api_n_est_pas_configuree(self):
        with patch.dict(os.environ, {'FABSUITE_PRONOTE_ENABLED': '1'}):
            body = self._home(configured=False)
        self.assertNotIn('lz-alert-text', body)
        self.assertIn('TES OUTILS', body)

    def test_bandeau_absent_si_pretgo_leve(self):
        with patch.dict(os.environ, {'FABSUITE_PRONOTE_ENABLED': '1'}), patch(
                'routes.launcher.get_pretgo_client',
                side_effect=RuntimeError('panne')):
            response = self.client.get('/')
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('lz-alert-text', response.get_data(as_text=True))

    # ── Raccourcis : administration ──────────────────────

    def test_tuile_ajouter_visible_pour_l_admin_seulement(self):
        self.assertIn('Ajouter un raccourci', self._home(client=self.admin))
        self.assertNotIn('Ajouter un raccourci', self._home(client=self.client))

    def test_ajout_d_un_raccourci(self):
        nom = 'Intranet atelier'
        self._delete_by_name(nom)
        try:
            response = self.admin.post(
                '/raccourcis/ajouter',
                data={'name': nom, 'url': 'https://intranet.test/atelier',
                      'icon': 'bi-tools'})
            self.assertEqual(response.status_code, 302)
            raccourci = next(
                (s for s in self.models.get_shortcuts()
                 if s['name'] == nom), None)
            self.assertIsNotNone(raccourci)
            self.assertEqual(raccourci['url'], 'https://intranet.test/atelier')
            self.assertEqual(raccourci['icon'], 'bi-tools')
            self.assertIn(nom, self._home())
        finally:
            self._delete_by_name(nom)

    def test_renommage_et_changement_d_url(self):
        raccourci_id = self.models.create_shortcut(
            'Temporaire', 'https://avant.test')
        try:
            response = self.admin.post(
                f'/raccourcis/{raccourci_id}/modifier',
                data={'name': 'Renommé', 'url': 'https://apres.test',
                      'icon': 'bi-globe'})
            self.assertEqual(response.status_code, 302)
            raccourci = self.models.get_shortcut(raccourci_id)
            self.assertEqual(raccourci['name'], 'Renommé')
            self.assertEqual(raccourci['url'], 'https://apres.test')
        finally:
            self.models.delete_shortcut(raccourci_id)

    def test_suppression_d_un_raccourci(self):
        raccourci_id = self.models.create_shortcut(
            'À supprimer', 'https://supprimer.test')
        response = self.admin.post(f'/raccourcis/{raccourci_id}/supprimer')
        self.assertEqual(response.status_code, 302)
        self.assertIsNone(self.models.get_shortcut(raccourci_id))

    def test_reordonnancement_des_raccourcis(self):
        premier = self.models.create_shortcut('Ordre A', 'https://a.test')
        second = self.models.create_shortcut('Ordre B', 'https://b.test')
        try:
            # Le second remonte au-dessus du premier.
            response = self.admin.post(
                f'/raccourcis/{second}/deplacer',
                data={'direction': 'up'}, follow_redirects=False)
            self.assertEqual(response.status_code, 302)
            ids = [s['id'] for s in self.models.get_shortcuts()]
            self.assertLess(ids.index(second), ids.index(premier))

            self.admin.post(
                f'/raccourcis/{second}/deplacer', data={'direction': 'down'})
            ids = [s['id'] for s in self.models.get_shortcuts()]
            self.assertLess(ids.index(premier), ids.index(second))
        finally:
            self.models.delete_shortcut(premier)
            self.models.delete_shortcut(second)

    def test_url_non_http_refusee(self):
        avant = len(self.models.get_shortcuts())
        response = self.admin.post(
            '/raccourcis/ajouter',
            data={'name': 'Dangereux', 'url': 'javascript:alert(1)'})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(len(self.models.get_shortcuts()), avant)
        self.assertNotIn(
            'Dangereux',
            [s['name'] for s in self.models.get_shortcuts()])

    def test_nom_vide_refuse(self):
        avant = len(self.models.get_shortcuts())
        self.admin.post(
            '/raccourcis/ajouter',
            data={'name': '   ', 'url': 'https://vide.test'})
        self.assertEqual(len(self.models.get_shortcuts()), avant)

    def test_raccourcis_reserves_a_l_admin(self):
        anonyme = self.app.test_client()
        response = anonyme.get('/raccourcis')
        self.assertEqual(response.status_code, 302)
        self.assertIn('/admin/login', response.headers['Location'])

        avant = len(self.models.get_shortcuts())
        response = anonyme.post(
            '/raccourcis/ajouter',
            data={'name': 'Anonyme', 'url': 'https://anonyme.test'})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(len(self.models.get_shortcuts()), avant)
        self.assertNotIn(
            'Anonyme',
            [s['name'] for s in self.models.get_shortcuts()])

    def test_ecran_d_edition_affiche_les_raccourcis(self):
        raccourci = self.models.get_shortcuts()[0]
        body = self.admin.get('/raccourcis').get_data(as_text=True)
        self.assertIn('Ajouter un raccourci', body)
        self.assertIn(raccourci['name'], body)
        self.assertIn('Groupes de raccourcis', body)
        self.assertIn('name="group_id"', body)
        self.assertIn('Ajouter', body)

        body = self.admin.get(
            f"/raccourcis?edit={raccourci['id']}").get_data(as_text=True)
        self.assertIn('Modifier le raccourci', body)
        self.assertIn(raccourci['url'], body)
        self.assertIn('data-shortcut-library', body)
        self.assertIn('data-shortcut-favicon', body)
        self.assertIn('data-shortcut-icon', body)

    def test_ecran_d_edition_a_un_retour_vers_l_accueil(self):
        for url in ('/raccourcis', '/raccourcis?edit=1'):
            with self.subTest(url=url):
                body = self.admin.get(url).get_data(as_text=True)
                self.assertIn('id="shortcutReturn"', body)
                self.assertIn('class="lz-back lz-return"', body)
                self.assertIn('href="/"', body)
                self.assertIn('&larr; Retour', body)

    def test_le_retour_protege_les_modifications_non_enregistrees(self):
        body = self.admin.get('/raccourcis').get_data(as_text=True)
        self.assertIn("#shortcutReturn, [data-return-home]", body)
        self.assertIn('data-return-home', body)
        self.assertIn('new FormData(', body)
        self.assertIn('window.confirm(', body)
        self.assertIn('evenement.preventDefault()', body)
        self.assertIn('Des modifications ne sont pas enregistrées', body)

    def test_style_du_retour_reste_visible_et_discret(self):
        chemin = os.path.join(
            os.path.dirname(__file__), '..', 'static', 'css', 'launcher.css')
        with open(chemin, encoding='utf-8') as fichier:
            css = fichier.read()
        bloc = css.split('.lz-return {', 1)[1].split('}', 1)[0]
        self.assertIn('position: sticky', bloc)
        self.assertIn('top: 0', bloc)
        self.assertIn('border-radius: 999px', bloc)

    # ── Groupes de raccourcis ────────────────────────────

    def test_migration_cree_le_groupe_par_defaut_et_rattache_les_raccourcis(self):
        tmpdir = tempfile.mkdtemp(prefix='fabhome-group-migration-')
        path = os.path.join(tmpdir, 'legacy-groupes.db')
        conn = sqlite3.connect(path)
        conn.execute(
            "CREATE TABLE shortcuts (id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "name TEXT NOT NULL, url TEXT NOT NULL, "
            "icon TEXT NOT NULL DEFAULT 'bi-link-45deg', "
            "sort_order INTEGER NOT NULL DEFAULT 0, "
            "created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)")
        conn.executemany(
            "INSERT INTO shortcuts (name, url) VALUES (?, ?)",
            [('Ancien A', 'https://a.test'), ('Ancien B', 'https://b.test')])
        conn.commit()
        conn.close()
        old_path = self.models.DB_PATH
        try:
            self.models.DB_PATH = path
            self.models.init_db()
            groups = self.models.get_shortcut_groups()
            shortcuts = self.models.get_shortcuts()
        finally:
            self.models.DB_PATH = old_path
            shutil.rmtree(tmpdir, ignore_errors=True)
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0]['name'], 'Mes raccourcis')
        self.assertTrue(groups[0]['is_default'])
        self.assertTrue(groups[0]['visible'])
        self.assertEqual({s['name'] for s in shortcuts},
                         {'Ancien A', 'Ancien B'})
        self.assertTrue(all(
            s['group_id'] == groups[0]['id'] for s in shortcuts))

    def test_affichage_conditionnel_des_groupes(self):
        visible = self.models.create_shortcut_group('Groupe visible test')
        hidden = self.models.create_shortcut_group(
            'Groupe masque test', visible=False)
        empty = self.models.create_shortcut_group('Groupe vide test')
        raccourci_visible = self.models.create_shortcut(
            'Raccourci groupe visible', 'https://visible.test',
            group_id=visible)
        raccourci_masque = self.models.create_shortcut(
            'Raccourci groupe masque', 'https://masque.test',
            group_id=hidden)
        try:
            body = self._home()
            self.assertIn('GROUPE VISIBLE TEST', body)
            self.assertIn('Raccourci groupe visible', body)
            self.assertNotIn('GROUPE MASQUE TEST', body)
            self.assertNotIn('Raccourci groupe masque', body)
            self.assertNotIn('GROUPE VIDE TEST', body)
        finally:
            self.models.delete_shortcut(raccourci_visible)
            self.models.delete_shortcut(raccourci_masque)
            self.models.delete_shortcut_group(visible)
            self.models.delete_shortcut_group(hidden)
            self.models.delete_shortcut_group(empty)

    def test_gestion_des_groupes_reservee_a_l_admin(self):
        nom = 'Groupe admin test'
        anonyme = self.app.test_client()
        avant = self.models.get_shortcut_groups()
        response = anonyme.post(
            '/raccourcis/groupes/ajouter', data={'name': nom})
        self.assertEqual(response.status_code, 302)
        self.assertIn('/admin/login', response.headers['Location'])
        self.assertEqual(len(self.models.get_shortcut_groups()), len(avant))

        response = self.admin.post(
            '/raccourcis/groupes/ajouter',
            data={'name': nom, 'visible': '1'})
        self.assertEqual(response.status_code, 302)
        groupe = next(
            (g for g in self.models.get_shortcut_groups()
             if g['name'] == nom), None)
        self.assertIsNotNone(groupe)
        body = self.admin.get('/raccourcis').get_data(as_text=True)
        self.assertIn(nom, body)
        self.assertIn('Groupes de raccourcis', body)

        avant_doublon = len(self.models.get_shortcut_groups())
        self.admin.post(
            '/raccourcis/groupes/ajouter',
            data={'name': nom.upper(), 'visible': '1'})
        self.assertEqual(
            len(self.models.get_shortcut_groups()), avant_doublon)
        self.models.delete_shortcut_group(groupe['id'])

    def test_visibilite_et_ordre_des_groupes(self):
        premier = self.models.create_shortcut_group('Ordre groupe A')
        second = self.models.create_shortcut_group('Ordre groupe B')
        raccourci = self.models.create_shortcut(
            'Raccourci ordre groupe', 'https://ordre.test', group_id=premier)
        raccourci_b = self.models.create_shortcut(
            'Tuile ordre groupe B', 'https://ordre-b.test', group_id=second)
        try:
            self.admin.post(
                f'/raccourcis/groupes/{premier}/modifier',
                data={'name': 'Ordre groupe A'})
            self.assertNotIn('Raccourci ordre groupe', self._home())
            self.assertEqual(
                next(g for g in self.models.get_shortcut_groups()
                     if g['id'] == premier)['visible'], 0)

            self.admin.post(
                f'/raccourcis/groupes/{premier}/modifier',
                data={'name': 'Ordre groupe A', 'visible': '1'})
            self.assertIn('Raccourci ordre groupe', self._home())

            self.admin.post(
                f'/raccourcis/groupes/{second}/deplacer',
                data={'direction': 'up'})
            ids = [g['id'] for g in self.models.get_shortcut_groups()]
            self.assertLess(ids.index(second), ids.index(premier))
            body = self._home()
            self.assertLess(body.index('ORDRE GROUPE B'),
                            body.index('ORDRE GROUPE A'))
        finally:
            self.models.delete_shortcut(raccourci)
            self.models.delete_shortcut(raccourci_b)
            self.models.delete_shortcut_group(premier)
            self.models.delete_shortcut_group(second)

    def test_init_db_est_idempotent_pour_les_groupes(self):
        avant_groupes = self.models.get_shortcut_groups()
        avant_raccourcis = self.models.get_shortcuts()
        self.models.init_db()
        apres_groupes = self.models.get_shortcut_groups()
        apres_raccourcis = self.models.get_shortcuts()
        self.assertEqual(
            [(g['id'], g['name'], g['sort_order'], g['visible'])
             for g in avant_groupes],
            [(g['id'], g['name'], g['sort_order'], g['visible'])
             for g in apres_groupes])
        self.assertEqual(
            [(s['id'], s['name'], s['group_id'], s['sort_order'])
             for s in avant_raccourcis],
            [(s['id'], s['name'], s['group_id'], s['sort_order'])
             for s in apres_raccourcis])

    def test_suppression_d_un_groupe_reaffecte_ses_raccourcis(self):
        default = next(g for g in self.models.get_shortcut_groups()
                       if g['is_default'])
        groupe = self.models.create_shortcut_group('Groupe à supprimer')
        raccourci = self.models.create_shortcut(
            'Raccourci à conserver', 'https://conserver.test',
            group_id=groupe)
        try:
            self.admin.post(f'/raccourcis/groupes/{groupe}/supprimer')
            self.assertIsNone(self.models.get_shortcut_group(groupe))
            conserve = self.models.get_shortcut(raccourci)
            self.assertIsNotNone(conserve)
            self.assertEqual(conserve['group_id'], default['id'])

            self.admin.post(f'/raccourcis/groupes/{default["id"]}/supprimer')
            self.assertIsNotNone(self.models.get_shortcut_group(default['id']))
        finally:
            self.models.delete_shortcut(raccourci)
            if self.models.get_shortcut_group(groupe):
                self.models.delete_shortcut_group(groupe)

    # ── Thème et icônes ──────────────────────────────────

    def test_lanceur_suit_le_theme_clair(self):
        self.models.update_setting('theme', 'light', 1)
        try:
            body = self._home()
        finally:
            self.models.update_setting('theme', 'dark', 1)
        self.assertIn('lz-theme-light', body)
        self.assertIn('data-bs-theme="light"', body)

    def test_lanceur_suit_le_theme_sombre(self):
        self.models.update_setting('theme', 'nord', 1)
        try:
            body = self._home()
        finally:
            self.models.update_setting('theme', 'dark', 1)
        self.assertIn('lz-theme-dark', body)
        self.assertIn('data-bs-theme="dark"', body)

    def _write_library_icon(self, name):
        """Crée un fichier dans la bibliothèque d'icônes du dossier de test."""
        folder = os.path.join(self._tmpdir, 'uploads', 'icons')
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, name)
        with open(path, 'wb') as handle:
            handle.write(b'\x89PNG\r\n\x1a\n')
        self.addCleanup(lambda: os.remove(path) if os.path.exists(path) else None)

    def test_raccourci_avec_icone_de_la_bibliotheque(self):
        nom = 'Serveur atelier'
        self._delete_by_name(nom)
        self._write_library_icon('atelier.png')
        try:
            self.admin.post(
                '/raccourcis/ajouter',
                data={'name': nom, 'url': 'https://atelier.test',
                      'icon': '/uploads/icons/atelier.png'})
            body = self._home()
            self.assertIn('class="lz-shortcut-icon lz-shortcut-image"', body)
            self.assertIn('src="/uploads/icons/atelier.png"', body)
        finally:
            self._delete_by_name(nom)

    def test_icone_de_bibliotheque_absente_ne_casse_pas_l_image(self):
        """Fichier d'icône perdu : l'icône générique remplace l'image cassée."""
        nom = 'Icône disparue'
        self._delete_by_name(nom)
        try:
            self.admin.post(
                '/raccourcis/ajouter',
                data={'name': nom, 'url': 'https://atelier.test',
                      'icon': '/uploads/icons/disparue.png'})
            body = self._home()
            self.assertNotIn('/uploads/icons/disparue.png', body)
            self.assertIn('bi-link-45deg lz-shortcut-icon', body)
        finally:
            self._delete_by_name(nom)

    def test_icone_externe_acceptee(self):
        nom = 'Icône distante'
        self._delete_by_name(nom)
        try:
            self.admin.post(
                '/raccourcis/ajouter',
                data={'name': nom, 'url': 'https://atelier.test',
                      'icon': 'https://cdn.test/icone.png'})
            raccourci = next(
                (s for s in self.models.get_shortcuts() if s['name'] == nom),
                None)
            self.assertIsNotNone(raccourci)
            self.assertEqual(raccourci['icon'], 'https://cdn.test/icone.png')
        finally:
            self._delete_by_name(nom)

    def test_icone_invalide_refusee(self):
        nom = 'Icône cassée'
        self._delete_by_name(nom)
        response = self.admin.post(
            '/raccourcis/ajouter',
            data={'name': nom, 'url': 'https://atelier.test',
                  'icon': 'javascript:alert(1)'},
            follow_redirects=True)
        self.assertIn('Icône invalide', response.get_data(as_text=True))
        self.assertIsNone(next(
            (s for s in self.models.get_shortcuts() if s['name'] == nom), None))

    # ── Couleur des raccourcis ───────────────────────────

    def _shortcut_by_name(self, name):
        return next(
            (s for s in self.models.get_shortcuts() if s['name'] == name),
            None)

    def test_couleur_enregistree_et_affichee(self):
        nom = 'Raccourci bleu'
        self._delete_by_name(nom)
        try:
            self.admin.post(
                '/raccourcis/ajouter',
                data={'name': nom, 'url': 'https://bleu.test',
                      'icon': 'bi-globe', 'color': 'bleu'})
            shortcut = self._shortcut_by_name(nom)
            self.assertIsNotNone(shortcut)
            self.assertEqual(shortcut['color'], 'bleu')
            body = self._home()
            self.assertIn('lz-shortcut lz-sc-bleu', body)
            self.assertIn('lz-shortcut-pill', body)
            self.assertIn('--sc-tint: rgba(47, 95, 224, 0.2)', body)
            self.assertIn('--sc-tint-dark: rgba(47, 95, 224, 0.32)', body)
            self.assertIn('--sc-icon-dark: #86a2ed', body)
        finally:
            self._delete_by_name(nom)

    def test_couleur_sur_icone_image(self):
        nom = 'Raccourci image vert'
        self._delete_by_name(nom)
        self._write_library_icon('atelier.png')
        try:
            self.admin.post(
                '/raccourcis/ajouter',
                data={'name': nom, 'url': 'https://image.test',
                      'icon': '/uploads/icons/atelier.png',
                      'color': 'vert'})
            body = self._home()
            self.assertIn('lz-sc-vert', body)
            self.assertIn('lz-shortcut-pill', body)
            self.assertIn('src="/uploads/icons/atelier.png"', body)
        finally:
            self._delete_by_name(nom)

    def test_raccourci_sans_couleur_garde_le_rendu_actuel(self):
        nom = 'Raccourci sans couleur'
        self._delete_by_name(nom)
        try:
            self.admin.post(
                '/raccourcis/ajouter',
                data={'name': nom, 'url': 'https://sanscouleur.test',
                      'icon': 'bi-globe'})
            shortcut = self._shortcut_by_name(nom)
            self.assertIsNone(shortcut['color'])
            body = self._home()
            self.assertIn(
                '<a class="lz-shortcut" href="https://sanscouleur.test" '
                'target="_blank" rel="noopener noreferrer">',
                body)
            self.assertNotIn(
                'href="https://sanscouleur.test" target="_blank" '
                'rel="noopener noreferrer" style="--sc-tint',
                body)
        finally:
            self._delete_by_name(nom)

    def test_couleur_inconnue_refusee(self):
        nom = 'Couleur libre'
        self._delete_by_name(nom)
        for couleur in ('rouge', '#ff0000'):
            with self.subTest(couleur=couleur):
                response = self.admin.post(
                    '/raccourcis/ajouter',
                    data={'name': nom, 'url': 'https://couleur.test',
                          'icon': 'bi-globe', 'color': couleur},
                    follow_redirects=True)
                self.assertIn('Couleur inconnue', response.get_data(as_text=True))
                self.assertIsNone(self._shortcut_by_name(nom))

    def test_palette_de_couleurs_dans_le_formulaire(self):
        body = self.admin.get('/raccourcis').get_data(as_text=True)
        self.assertIn('name="color"', body)
        tints = {
            'bleu': 'rgba(47, 95, 224, 0.2)',
            'vert': 'rgba(31, 157, 85, 0.2)',
            'violet': 'rgba(124, 92, 214, 0.2)',
            'orange': 'rgba(224, 122, 31, 0.2)',
            'cyan': 'rgba(14, 154, 167, 0.2)',
        }
        for key, label in (('bleu', 'Bleu'), ('vert', 'Vert'),
                           ('violet', 'Violet'), ('orange', 'Orange'),
                           ('cyan', 'Cyan')):
            self.assertIn(f'value="{key}"', body)
            self.assertIn(f'lz-sc-{key}', body)
            self.assertIn(f'data-tint="{tints[key]}"', body)
            self.assertIn(label, body)
        self.assertIn('Aucune couleur', body)
        from models import SHORTCUT_COLORS
        from routes.launcher import SHORTCUT_COLOR_HEX, SHORTCUT_COLOR_LABELS
        self.assertEqual(set(SHORTCUT_COLORS), set(SHORTCUT_COLOR_HEX))
        self.assertEqual(
            set(SHORTCUT_COLORS), {key for key, _ in SHORTCUT_COLOR_LABELS})
        with open(os.path.join(_APP_DIR, 'static', 'css', 'launcher.css'),
                  encoding='utf-8') as stream:
            css = stream.read()
        self.assertNotIn('color-mix(in srgb, var(--sc-color)', css)
        self.assertIn('data-shortcut-tile', body)
        self.assertRegex(
            body, r'id="sc-color-none"[^>]*checked')

    def test_palette_une_seule_source_python_css(self):
        """Les hex ne vivent que dans models.SHORTCUT_PALETTE."""
        from models import SHORTCUT_PALETTE
        from routes.launcher import SHORTCUT_COLOR_HEX, SHORTCUT_COLOR_LABELS

        expected = [(key, hex_value)
                    for key, _label, hex_value in SHORTCUT_PALETTE]
        self.assertEqual(
            list(SHORTCUT_COLOR_HEX.items()), expected)
        self.assertEqual(
            list(SHORTCUT_COLOR_LABELS),
            [(key, label) for key, label, _hex in SHORTCUT_PALETTE])

        with open(os.path.join(_APP_DIR, 'static', 'css', 'launcher.css'),
                  encoding='utf-8') as stream:
            css = stream.read()
        self.assertEqual(
            re.findall(
                r'\.lz-sc-([a-z]+)\s*\{\s*--sc-color:\s*(#[0-9a-f]{6});'
                r'(?:\s*--sc-color-fort:\s*#[0-9a-f]{6};)?\s*\}',
                css),
            expected,
            'la palette CSS a divergé de models.SHORTCUT_PALETTE')

        with open(os.path.join(_APP_DIR, 'static', 'js', 'launcher.js'),
                  encoding='utf-8') as stream:
            script = stream.read().lower()
        for _key, hex_value in expected:
            self.assertNotIn(
                hex_value, script,
                'couleur dupliquée dans launcher.js')

    def test_pied_de_page_deux_zones_se_replie_en_mobile(self):
        """Une marque, une version, un filet d'accent : rien de plus."""
        with open(os.path.join(_APP_DIR, 'static', 'css', 'launcher.css'),
                  encoding='utf-8') as stream:
            css = stream.read()

        base = re.search(r'\n\.lz-foot\s*\{([^}]*)\}', css)
        self.assertIsNotNone(base)
        self.assertIn('flex-wrap: wrap', base.group(1))
        self.assertIn('min-height: 44px', base.group(1))
        self.assertIn('border-top: 1px solid var(--lz-border)', base.group(1))

        mobile = css[css.index('@media (max-width: 700px)'):]
        mobile_foot = re.search(r'\.lz-foot\s*\{([^}]*)\}', mobile)
        self.assertIsNotNone(mobile_foot)
        self.assertIn('flex-direction: column', mobile_foot.group(1))

        body = self.client.get('/').get_data(as_text=True)
        pied = body.split('<footer class="lz-foot">', 1)[1]
        pied = pied.split('</footer>', 1)[0]
        self.assertEqual(pied.count('lz-foot-marque'), 1)
        self.assertEqual(pied.count('Nouveautés'), 1)
        self.assertNotIn('lz-ver', pied)
        self.assertNotIn('lz-sep', pied)

    def test_couleur_preselectionnee_a_la_modification(self):
        raccourci = self.models.create_shortcut(
            'Couleur édition', 'https://edition.test', 'bi-globe', 'violet')
        try:
            body = self.admin.get(
                f'/raccourcis?edit={raccourci}').get_data(as_text=True)
            self.assertIn('id="sc-color-violet"', body)
            self.assertRegex(
                body, r'id="sc-color-violet"[^>]*checked')
            self.assertIn('data-color="violet"', body)
            self.assertIn('--sc-tint: rgba(124, 92, 214, 0.2)', body)
            self.assertIn('--sc-icon-dark: #b3a0e7', body)
        finally:
            self.models.delete_shortcut(raccourci)

    def test_migration_ajoute_la_colonne_couleur(self):
        import sqlite3
        tmpdir = tempfile.mkdtemp(prefix='fabhome-migration-')
        path = os.path.join(tmpdir, 'legacy.db')
        conn = sqlite3.connect(path)
        conn.execute(
            "CREATE TABLE shortcuts (id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "name TEXT NOT NULL, url TEXT NOT NULL, "
            "icon TEXT NOT NULL DEFAULT 'bi-link-45deg', "
            "sort_order INTEGER NOT NULL DEFAULT 0, "
            "created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)")
        conn.execute(
            "INSERT INTO shortcuts (name, url) "
            "VALUES ('Ancien', 'https://ancien.test')")
        conn.commit()
        conn.close()
        old_path = self.models.DB_PATH
        try:
            self.models.DB_PATH = path
            self.models.init_db()
            conn = sqlite3.connect(path)
            conn.row_factory = sqlite3.Row
            cols = [r[1] for r in conn.execute(
                'PRAGMA table_info(shortcuts)').fetchall()]
            rows = [dict(r) for r in conn.execute(
                'SELECT * FROM shortcuts').fetchall()]
            conn.close()
            self.assertIn('color', cols)
            ancien = next(r for r in rows if r['name'] == 'Ancien')
            self.assertIsNone(ancien['color'])
        finally:
            self.models.DB_PATH = old_path
            shutil.rmtree(tmpdir, ignore_errors=True)

    def test_export_import_conserve_la_couleur(self):
        import sqlite3
        tmpdir = tempfile.mkdtemp(prefix='fabhome-export-')
        path = os.path.join(tmpdir, 'export.db')
        old_path = self.models.DB_PATH
        try:
            self.models.DB_PATH = path
            self.models.init_db()
            self.models.create_shortcut(
                'Export couleur', 'https://export.test', 'bi-globe', 'orange')
            data = self.models.export_all()
            exporte = next(
                s for s in data['shortcuts'] if s['name'] == 'Export couleur')
            self.assertEqual(exporte['color'], 'orange')
            self.models.delete_shortcut(exporte['id'])
            self.models.import_all(data)
            revenu = next(
                s for s in self.models.get_shortcuts()
                if s['name'] == 'Export couleur')
            self.assertEqual(revenu['color'], 'orange')
        finally:
            self.models.DB_PATH = old_path
            shutil.rmtree(tmpdir, ignore_errors=True)

    def test_export_import_conserve_les_groupes(self):
        tmpdir = tempfile.mkdtemp(prefix='fabhome-export-groupes-')
        path = os.path.join(tmpdir, 'export-groupes.db')
        old_path = self.models.DB_PATH
        try:
            self.models.DB_PATH = path
            self.models.init_db()
            groupe = self.models.create_shortcut_group('Export groupe')
            raccourci = self.models.create_shortcut(
                'Export groupe lien', 'https://groupe.test',
                group_id=groupe)
            data = self.models.export_all()
            self.models.delete_shortcut_group(groupe)
            self.models.import_all(data)
            revenu = next(
                g for g in self.models.get_shortcut_groups()
                if g['name'] == 'Export groupe')
            lien = self.models.get_shortcut(raccourci)
            self.assertEqual(lien['group_id'], revenu['id'])
        finally:
            self.models.DB_PATH = old_path
            shutil.rmtree(tmpdir, ignore_errors=True)

    def test_accueil_propose_la_connexion_admin(self):
        body = self._home()
        self.assertIn('>Connexion<', body.replace('\n', ''))
        self.assertIn('/admin/login', body)
        self.assertIn('next=/', body)
        self.assertNotIn('Déconnexion', body)

    def test_accueil_montre_la_deconnexion_une_fois_connecte(self):
        body = self.admin.get('/').get_data(as_text=True)
        # Une seule règle : la pastille de compte de l'en-tête.
        self.assertIn('lz-compte-pastille', body)
        self.assertIn('Quitter le poste', body)
        self.assertIn('data-fs-quitter-poste', body)
        self.assertIn('/admin/logout', body)
        self.assertIn('>admin<', body)
        self.assertNotIn('lz-connexion', body)
        self.assertNotIn('fs-profil-barre', body)

    def test_raccourci_console_keycloak_connecte_dans_l_entete(self):
        with patch('keycloak_comptes.url_console',
                   return_value='http://192.168.1.65:8080'):
            body = html.unescape(
                self.admin.get('/').get_data(as_text=True))
        self.assertIn('Console Keycloak', body)
        self.assertIn('lz-kc-console', body)
        self.assertIn('href="http://192.168.1.65:8080"', body)
        self.assertIn('target="_blank"', body)
        self.assertIn('rel="noopener noreferrer"', body)
        self.assertNotIn('lz-connexion-wrap', body)
        self.assertNotIn('lz-connexion-menu', body)

    def test_console_keycloak_deconnecte_dans_le_menu_connexion(self):
        with patch('keycloak_comptes.url_console',
                   return_value='http://192.168.1.65:8080'):
            body = html.unescape(self._home())
        self.assertIn('lz-connexion-wrap', body)
        self.assertIn('data-lz-connexion-toggle', body)
        self.assertIn('data-lz-connexion-menu', body)
        self.assertIn('aria-controls="lz-connexion-menu"', body)
        self.assertIn('role="menu"', body)
        self.assertIn('Console Keycloak', body)
        self.assertIn('lz-connexion-console', body)
        self.assertIn('href="http://192.168.1.65:8080"', body)
        self.assertIn('target="_blank"', body)
        self.assertIn('rel="noopener noreferrer"', body)
        # Le bouton Connexion reste un lien direct vers la connexion.
        self.assertIn('<a class="lz-connexion" href="/admin/login', body)
        self.assertNotIn('lz-kc-console', body)

    def test_console_keycloak_deconnecte_absente_sans_adresse(self):
        with patch('keycloak_comptes.url_console', return_value=''):
            body = self._home()
        self.assertNotIn('Console Keycloak', body)
        self.assertNotIn('data-lz-connexion-toggle', body)
        self.assertIn('<a class="lz-connexion" href="/admin/login', body)

    def test_console_keycloak_deconnecte_suit_l_issuer_oidc(self):
        with patch.dict(os.environ, {
            'FABSUITE_OIDC_ISSUER':
                'https://auth.exemple.test:8443/realms/fabsuite',
        }):
            body = html.unescape(self._home())
        self.assertIn('href="https://auth.exemple.test:8443"', body)
        self.assertEqual(body.count('Console Keycloak'), 1)

    def test_bouton_edition_reserve_a_l_admin(self):
        body = self._home(client=self.admin)
        self.assertIn('data-lz-edit-toggle', body)
        self.assertIn('aria-pressed="false"', body)
        self.assertIn('Mode édition', body)
        self.assertTrue({'btn', 'btn-sm', 'lz-edit-toggle',
                         'btn-outline-secondary'} <= _toggle_classes(body))
        self.assertNotIn('data-lz-editbar', body)

        anonyme = self._home()
        self.assertNotIn('data-lz-edit-toggle', anonyme)
        self.assertNotIn('data-lz-editbar', anonyme)
        self.assertNotIn('Mode édition', anonyme)

    def test_bascule_du_mode_edition_pour_l_admin(self):
        body = html.unescape(
            self.admin.get('/?edition=1').get_data(as_text=True))
        self.assertIn('data-lz-edit-toggle', body)
        self.assertIn('aria-pressed="true"', body)
        self.assertTrue({'btn', 'btn-sm', 'lz-edit-toggle',
                         'btn-primary'} <= _toggle_classes(body))
        self.assertIn("Terminer l'édition", body)
        self.assertIn('data-lz-editbar', body)
        self.assertIn('MODE ÉDITION', body.upper())
        self.assertIn('href="/outils"', body)
        self.assertIn('href="/raccourcis"', body)
        # 4 apps de la Suite + la carte Annuaire réservée aux admins.
        self.assertEqual(body.count('launchpad-app-item'), 5)
        self.assertNotIn('Pronote vie scolaire', body)

        normal = self._home(client=self.admin)
        self.assertIn('aria-pressed="false"', normal)
        self.assertNotIn('data-lz-editbar', normal)

    def test_mode_edition_ignore_pour_un_visiteur(self):
        body = html.unescape(
            self.client.get('/?edition=1').get_data(as_text=True))
        self.assertNotIn('data-lz-edit-toggle', body)
        self.assertNotIn('data-lz-editbar', body)
        self.assertNotIn("Terminer l'édition", body)
        self.assertIn('<h1 class="lz-greet" id="lz-greet">Bonjour</h1>', body)
        self.assertNotIn('Steven', body)

    def test_connexion_passe_par_le_sso_quand_il_est_configure(self):
        with patch('routes.launcher.oidc.configuration_depuis_env',
                   return_value=object()):
            body = self._home()
        # Le bouton « Connexion » de l'en-tête mène au SSO.
        ancre = re.search(
            r'<a class="lz-connexion" href="([^"]+)"', body)
        self.assertIsNotNone(ancre)
        self.assertIn('/oidc/login', ancre.group(1))
        # Aucun second contrôle de connexion dans la page.
        self.assertNotIn('fs-profil-barre', body)


    def test_feuille_de_controles_partagee(self):
        self.assertIn('suite-controls.css', self._home())
        self.assertIn('suite-controls.css',
                      self.admin.get('/raccourcis').get_data(as_text=True))
        self.assertIn('suite-controls.css',
                      self.admin.get('/tableau-de-bord').get_data(as_text=True))


    # ── Cartes photo des outils ───────────────────────────

    def _register_tool(self, app_id, version='1.2.3', color='#6c757d',
                       icon=None):
        for app in self.models.get_suite_apps():
            if (app.get('app_id') or '') == app_id:
                self.models.delete_suite_app(app['id'])
        manifest = {
            'app': app_id, 'name': app_id.title(), 'version': version,
            'suite_version': '1.0.0', 'description': 'Outil',
            'color': color,
        }
        if icon:
            manifest['icon'] = icon
        self.models.create_suite_app(f'https://{app_id}.tools.test', manifest)
        self.addCleanup(self._delete_tool, app_id)
        return self.models.get_suite_app_by_app_id(app_id)

    def _delete_tool(self, app_id):
        for app in self.models.get_suite_apps():
            if (app.get('app_id') or '') == app_id:
                self.models.delete_suite_app(app['id'])

    def test_carte_annuaire_visible_seulement_pour_l_admin(self):
        from routes import APP_VERSION

        body = self._home(client=self.admin)
        card = body.split('data-tool-app="annuaire"', 1)[1].split('</li>', 1)[0]
        self.assertIn('launchpad-app', card)
        self.assertIn('launchpad-app-link', card)
        self.assertIn('href="/annuaire"', card)
        self.assertIn('aria-label="Ouvrir Annuaire"', card)
        self.assertIn('bi-journal-address', card)
        self.assertIn(f'v{APP_VERSION}', card)
        self.assertNotIn('fabsuite-annuaire', card)
        self.assertNotIn('data-suite-tab="annuaire"', card)
        self.assertIn('Admin', card)

        anonyme = self._home()
        self.assertNotIn('data-tool-app="annuaire"', anonyme)
        self.assertNotIn('aria-label="Ouvrir Annuaire"', anonyme)

    def test_icone_de_la_carte_suit_le_manifeste_enregistre(self):
        self._register_tool('fabinventory', version='2.26.0',
                            icon='bi-pc-display')
        body = self._home()
        card = body.split('data-tool-app="fabinventory"', 1)[1].split('</li>', 1)[0]
        self.assertIn('bi bi-pc-display', card)
        self.assertNotIn('bi-database', card)

    def test_les_quatre_outils_sont_des_cartes_photo(self):
        body = self._home()
        self.assertEqual(body.count('launchpad-app-item'), 4)
        for app_id in ('pretgo', 'fabtrack', 'fabboard', 'fabinventory'):
            self.assertIn(f'/static/img/apps/{app_id}.webp', body)
        self.assertIn('Ouvrir', body)
        self.assertIn('--launchpad-app-blur: 3px', body)
        self.assertIn('--launchpad-app-vignette: 0.8', body)
        self.assertIn('--launchpad-app-tint: 0.25', body)
        self.assertIn('launchpad-app-media', body)
        self.assertIn('launchpad-app-icon', body)
        self.assertIn('launchpad-app-footer', body)
        self.assertIn('launchpad-app-open-label', body)
        self.assertIn('data-tool-uptodate', body)
        self.assertIn('data-tool-online="0"', body)
        self.assertIn('bi-pc-display', body)
        self.assertNotIn('bi-database', body)
        tools = body.split('launchpad-apps', 1)[1].split('MES RACCOURCIS', 1)[0]
        self.assertNotIn('lz-tool-icon', tools)

    def test_badge_a_jour_reste_masque_avant_la_verification(self):
        body = self._home()
        badge = re.search(
            r'<span class="launchpad-app-update"[^>]*data-tool-uptodate[^>]*>',
            body)
        self.assertIsNotNone(badge)
        self.assertIn('hidden', badge.group(0))
        with open(os.path.join(_APP_DIR, 'static', 'js', 'launcher.js'),
                  encoding='utf-8') as stream:
            script = stream.read()
        self.assertIn("status === 'up_to_date'", script)
        self.assertIn("status === 'update_available'", script)
        self.assertIn("badge.textContent = 'À jour'", script)
        self.assertIn("badge.textContent = 'Mise à jour disponible'", script)

    def test_seule_une_app_en_ligne_affiche_sa_pastille(self):
        app = self._register_tool('pretgo', version='2.17.0')
        body = self._home()
        self.assertIn('launchpad-status-success', body)
        self.assertIn('data-tool-online="1"', body)
        self.assertIn('En ligne', body)
        self.models.update_suite_app_status(app['id'], 'unreachable', 'timeout')
        body = self._home()
        card = body.split('data-tool-app="pretgo"', 1)[1].split('</li>', 1)[0]
        self.assertIn('launchpad-status-offline', body)
        self.assertIn('Hors ligne', card)
        self.assertIn('data-tool-online="0"', card)

    def test_accents_et_parametres_des_cartes(self):
        fabboard = self._register_tool('fabboard', version='3.1.1')
        self.models.update_suite_app_background(
            fabboard['id'], 'https://images.test/fabboard.jpg')
        self._register_tool('fabtrack', version='2.17.0', color='#123456')
        body = self._home()
        # Accent clair de la charte, propre a chaque app.
        self.assertIn('--launchpad-app-color: #caade5', body)
        self.assertIn('--launchpad-app-color: #99e38a', body)
        self.assertIn('--launchpad-app-color: #fea087', body)
        self.assertIn('--launchpad-app-accent-fort: #9a3412', body)
        self.assertNotIn('--launchpad-app-color: #123456', body)
        self.assertIn('https://fabboard.tools.test/parametres', body)
        settings = re.search(
            r'<a class="launchpad-app-settings"[^>]*href="([^"]+)"[^>]*>', body)
        self.assertIsNotNone(settings)
        self.assertIn('fabboard.tools.test/parametres', settings.group(1))
        self.assertIn('launchpad-app-link', body)
        self.assertIn('aria-label="Ouvrir FabBoard"', body)

    def test_icone_carree_de_fabhome_pour_l_onglet_et_ios(self):
        body = self._home()
        self.assertIn('img/icon-256.png', body)
        self.assertIn('rel="apple-touch-icon"', body)
        image = self.client.get('/apple-touch-icon.png')
        self.assertEqual(image.status_code, 200)
        self.assertEqual(image.mimetype, 'image/png')
        self.assertTrue(image.data.startswith(b'\x89PNG'))

    def test_une_carte_outil_suit_les_reglages_de_son_app(self):
        app = self._register_tool('pretgo', version='2.17.0', color='#123456')
        self.models.update_suite_app_background(
            app['id'], 'https://images.test/pretgo.jpg',
            opacity=35, blur=7, vignette=12, color='#123456')
        body = self._home()
        self.assertIn('https://images.test/pretgo.jpg', body)
        self.assertIn('--launchpad-app-blur: 7px', body)
        self.assertIn('--launchpad-app-vignette: 0.12', body)
        self.assertIn('--launchpad-app-bg-opacity: 0.35', body)
        self.assertIn('--launchpad-app-tint: 0.35', body)
        self.assertIn('--launchpad-app-veil: #123456', body)
        self.assertIn('v2.17.0', body)

    def test_le_voile_porte_la_couleur_et_garde_un_minimum(self):
        app = self._register_tool('pretgo')
        self.models.update_suite_app_background(
            app['id'], 'https://images.test/pretgo.jpg',
            opacity=0, color='#ff0000')
        card = self._home().split(
            'data-tool-app="pretgo"', 1)[1].split('</li>', 1)[0]
        self.assertIn('--launchpad-app-veil: #ff0000', card)
        self.assertIn('--launchpad-app-tint: 0;', card)
        self.models.update_suite_app_background(
            app['id'], 'https://images.test/pretgo.jpg',
            opacity=10, color='#0000ff')
        card = self._home().split(
            'data-tool-app="pretgo"', 1)[1].split('</li>', 1)[0]
        self.assertIn('--launchpad-app-veil: #0000ff', card)
        self.assertIn('--launchpad-app-tint: 0.25', card)

    def test_photo_introuvable_revient_a_la_carte_couleur(self):
        app = self._register_tool('fabtrack')
        self.models.update_suite_app_background(
            app['id'], '/static/img/apps/absente.webp')
        body = self._home()
        self.assertNotIn('absente.webp', body)
        self.assertEqual(body.count('launchpad-app-item'), 4)
        card = body.split('data-tool-app="fabtrack"', 1)[1].split('</li>', 1)[0]
        self.assertIn('--launchpad-app-bg: none', card)
        self.assertIn('--launchpad-app-color:', card)
        self.assertIn('bi-bookmark', card)

    def test_reinscription_et_rafraichissement_conservent_le_fond(self):
        app = self._register_tool('pretgo')
        self.models.update_suite_app_background(
            app['id'], 'https://images.test/pretgo.jpg',
            opacity=40, blur=7, vignette=55, color='#123456')
        self.models.create_suite_app('https://pretgo.tools.test', {
            'app': 'pretgo', 'name': 'PretGo', 'version': '2.17.0',
            'suite_version': '1.0.0', 'description': 'Outil',
            'color': '#abcdef',
        })
        refreshed = self.models.get_suite_app_by_app_id('pretgo')
        self.assertEqual(refreshed['background_url'],
                         'https://images.test/pretgo.jpg')
        self.assertEqual(refreshed['background_blur'], 7)
        self.assertEqual(refreshed['background_vignette'], 55)
        self.assertEqual(refreshed['background_opacity'], 40)
        self.assertEqual(refreshed['background_color'], '#123456')
        self.models.update_suite_app_manifest(refreshed['id'], {
            'name': 'PretGo', 'version': '2.18.0', 'color': '#654321',
        })
        after = self.models.get_suite_app_by_app_id('pretgo')
        self.assertEqual(after['color'], '#654321')
        self.assertEqual(after['background_color'], '#123456')
        self.assertEqual(after['background_blur'], 7)
        body = self._home()
        self.assertIn('--launchpad-app-blur: 7px', body)
        self.assertIn('--launchpad-app-vignette: 0.55', body)
        self.assertIn('--launchpad-app-bg-opacity: 0.4', body)
        self.assertIn('--launchpad-app-tint: 0.4', body)
        self.assertIn('--launchpad-app-veil: #123456', body)

    def test_les_anciennes_valeurs_globales_sont_reprises(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'old-global.db')
            conn = sqlite3.connect(path)
            conn.execute("""
                CREATE TABLE settings (
                    profile_id INTEGER NOT NULL DEFAULT 1,
                    key TEXT NOT NULL,
                    value TEXT NOT NULL DEFAULT '',
                    PRIMARY KEY (profile_id, key)
                )
            """)
            conn.executemany(
                'INSERT INTO settings (profile_id, key, value) VALUES (1, ?, ?)',
                [('launchpad_blur', '7'),
                 ('launchpad_vignette', '35'),
                 ('launchpad_tint', '42')])
            conn.execute("""
                CREATE TABLE suite_apps (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    url TEXT NOT NULL UNIQUE,
                    app_id TEXT NOT NULL DEFAULT '',
                    background_url TEXT NOT NULL DEFAULT '',
                    background_opacity INTEGER NOT NULL DEFAULT 20,
                    background_blur INTEGER,
                    background_vignette INTEGER,
                    background_color TEXT,
                    color TEXT NOT NULL DEFAULT '#6c757d'
                )
            """)
            conn.execute(
                "INSERT INTO suite_apps (url, app_id, background_url, "
                "background_opacity, color) VALUES "
                "('http://ancien.test', 'ancien', '/uploads/suite-bg/a.png', "
                "20, '#abcdef')")
            conn.execute(
                "INSERT INTO suite_apps (url, app_id, background_opacity, "
                "background_blur, background_vignette, background_color, color) "
                "VALUES ('http://regle.test', 'regle', 25, 4, 9, "
                "'#112233', '#445566')")
            conn.execute('PRAGMA user_version = 2026120601')
            conn.commit()
            conn.close()
            old_path = self.models.DB_PATH
            self.models.DB_PATH = path
            try:
                self.models.init_db()
                conn = sqlite3.connect(path)
                conn.row_factory = sqlite3.Row
                rows = {row['app_id']: row for row in conn.execute(
                    'SELECT app_id, background_blur, background_vignette, '
                    'background_opacity, background_color FROM suite_apps')}
                conn.close()
                self.models.init_db()
                conn = sqlite3.connect(path)
                conn.row_factory = sqlite3.Row
                again = {row['app_id']: row for row in conn.execute(
                    'SELECT app_id, background_blur, background_vignette, '
                    'background_opacity, background_color FROM suite_apps')}
                conn.close()
            finally:
                self.models.DB_PATH = old_path
        self.assertEqual(rows['ancien']['background_blur'], 7)
        self.assertEqual(rows['ancien']['background_vignette'], 35)
        self.assertEqual(rows['ancien']['background_opacity'], 20)
        self.assertEqual(rows['ancien']['background_color'], '#abcdef')
        self.assertEqual(rows['regle']['background_blur'], 4)
        self.assertEqual(rows['regle']['background_vignette'], 9)
        self.assertEqual(rows['regle']['background_opacity'], 25)
        self.assertEqual(rows['regle']['background_color'], '#112233')
        self.assertEqual(
            [tuple(row) for row in again.values()],
            [tuple(row) for row in rows.values()])

    def test_le_flou_par_defaut_est_3px_sur_un_profil_neuf(self):
        app = self._register_tool('pretgo')
        self.assertIsNone(app['background_blur'])
        body = self._home()
        self.assertIn('--launchpad-app-blur: 3px', body)
        reglages = self.admin.get('/outils').get_data(as_text=True)
        self.assertIn('value="3"', reglages)
        self.assertIn('3 px', reglages)

    def test_la_migration_du_flou_ne_touche_pas_une_valeur_choisie(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'blur-default.db')
            conn = sqlite3.connect(path)
            conn.execute("""
                CREATE TABLE suite_apps (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    url TEXT NOT NULL UNIQUE,
                    app_id TEXT NOT NULL DEFAULT '',
                    background_url TEXT NOT NULL DEFAULT '',
                    background_opacity INTEGER NOT NULL DEFAULT 20,
                    background_blur INTEGER,
                    background_vignette INTEGER,
                    background_color TEXT,
                    color TEXT NOT NULL DEFAULT '#6c757d'
                )
            """)
            conn.executemany(
                "INSERT INTO suite_apps (url, app_id, background_blur) "
                "VALUES (?, ?, ?)",
                [('http://absent.test', 'absent', None),
                 ('http://zero.test', 'zero', 0),
                 ('http://regle.test', 'regle', 4)])
            conn.execute('PRAGMA user_version = 2026120701')
            conn.commit()
            conn.close()

            old_path = self.models.DB_PATH
            self.models.DB_PATH = path
            try:
                self.models.init_db()
                conn = sqlite3.connect(path)
                conn.row_factory = sqlite3.Row
                first = {row['app_id']: row['background_blur']
                         for row in conn.execute(
                             'SELECT app_id, background_blur FROM suite_apps')}
                # Un 0 explicitement choisi APRES la migration doit survivre
                # à un redémarrage : la migration n'est pas rejouée.
                conn.execute(
                    'UPDATE suite_apps SET background_blur=0 '
                    "WHERE app_id='regle'")
                conn.commit()
                conn.close()
                self.models.init_db()
                conn = sqlite3.connect(path)
                conn.row_factory = sqlite3.Row
                second = {row['app_id']: row['background_blur']
                          for row in conn.execute(
                              'SELECT app_id, background_blur FROM suite_apps')}
                conn.close()
            finally:
                self.models.DB_PATH = old_path

        self.assertEqual(first, {'absent': 3, 'zero': 3, 'regle': 4})
        self.assertEqual(second, {'absent': 3, 'zero': 3, 'regle': 0})

    def test_les_colonnes_de_rendu_sont_nullables_et_migrent(self):
        app = self._register_tool('fabboard')
        self.assertIsNone(app['background_blur'])
        self.assertIsNone(app['background_vignette'])
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'old-tools.db')
            conn = sqlite3.connect(path)
            conn.execute("""
                CREATE TABLE suite_apps (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    url TEXT NOT NULL UNIQUE,
                    app_id TEXT NOT NULL DEFAULT '',
                    background_url TEXT NOT NULL DEFAULT '',
                    background_opacity INTEGER NOT NULL DEFAULT 20,
                    color TEXT NOT NULL DEFAULT '#6c757d'
                )
            """)
            conn.execute(
                "INSERT INTO suite_apps (url, app_id, background_url, "
                "background_opacity, color) VALUES "
                "('http://old.test', 'old', '/uploads/suite-bg/a.png', 25, '#abcdef')")
            conn.commit()
            conn.close()
            old_path = self.models.DB_PATH
            self.models.DB_PATH = path
            try:
                self.models.init_db()
                conn = sqlite3.connect(path)
                conn.row_factory = sqlite3.Row
                columns = [row[1] for row in
                           conn.execute('PRAGMA table_info(suite_apps)')]
                migrated = conn.execute(
                    'SELECT background_url, background_opacity, color, '
                    'background_blur, background_vignette FROM suite_apps'
                ).fetchone()
                conn.close()
            finally:
                self.models.DB_PATH = old_path
        self.assertIn('background_blur', columns)
        self.assertIn('background_vignette', columns)
        self.assertEqual(migrated['background_url'], '/uploads/suite-bg/a.png')
        self.assertEqual(migrated['background_opacity'], 25)
        self.assertEqual(migrated['color'], '#abcdef')
        self.assertEqual(migrated['background_blur'], 3)
        self.assertIsNone(migrated['background_vignette'])

    # ── Écran de réglages des outils ──────────────────────

    def test_ecran_des_outils_reserve_a_ladmin(self):
        response = self.client.get('/outils')
        self.assertEqual(response.status_code, 302)
        self.assertIn('/admin/login', response.headers['Location'])
        body = self.admin.get('/outils').get_data(as_text=True)
        self.assertIn('Réglages des outils', body)
        for name in ('PretGo', 'FabTrack', 'FabBoard', 'FabInventory'):
            self.assertIn(f'>{name}</h2>', body)
        self.assertIn('data-bg-blur', body)
        self.assertIn('data-bg-vignette', body)
        self.assertIn('data-bg-veil', body)
        self.assertIn('data-bg-color', body)
        self.assertIn('APERÇU', body)
        self.assertIn('lz-tool-facts', body)
        self.assertIn('En base', body)
        self.assertIn('Appliqué', body)
        self.assertIn('js/tools.js', body)

    def test_le_lanceur_lie_les_reglages_pour_ladmin(self):
        body = self.admin.get('/').get_data(as_text=True)
        self.assertIn('href="/outils"', body)
        anonyme = self._home()
        self.assertNotIn('href="/outils"', anonyme)

    def test_les_reglages_dun_outil_sont_enregistres(self):
        app = self._register_tool('fabinventory')
        response = self.admin.post('/outils/fabinventory', data={
            'background_library': '/static/img/apps/fabboard.webp',
            'background_url': '',
            'blur': '9', 'vignette': '15', 'opacity': '40',
            'color': '#112233',
        }, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        updated = self.models.get_suite_app_by_app_id('fabinventory')
        self.assertEqual(updated['id'], app['id'])
        self.assertEqual(updated['background_url'],
                         '/static/img/apps/fabboard.webp')
        self.assertEqual(updated['background_blur'], 9)
        self.assertEqual(updated['background_vignette'], 15)
        self.assertEqual(updated['background_opacity'], 40)
        self.assertEqual(updated['color'], '#112233')
        body = self._home()
        self.assertIn('/static/img/apps/fabboard.webp', body)
        self.assertIn('--launchpad-app-blur: 9px', body)
        self.assertIn('--launchpad-app-tint: 0.4', body)
        reglages = self.admin.get('/outils').get_data(as_text=True)
        reglages = html.unescape(reglages)
        self.assertIn('9 px', reglages)
        self.assertIn('15 %', reglages)
        self.assertIn('40 %', reglages)
        self.assertIn('#112233', reglages)
        self.assertIn('/static/img/apps/fabboard.webp', reglages)

    def test_une_adresse_invalide_est_refusee(self):
        app = self._register_tool('fabboard')
        self.models.update_suite_app_background(
            app['id'], '/static/img/apps/fabboard.webp')
        response = self.admin.post('/outils/fabboard', data={
            'background_url': 'javascript:alert(1)',
            'blur': '4', 'vignette': '20', 'opacity': '20',
            'color': '#6c757d',
        }, follow_redirects=True)
        self.assertIn("L'adresse de l'image",
                      html.unescape(response.get_data(as_text=True)))
        unchanged = self.models.get_suite_app_by_app_id('fabboard')
        self.assertEqual(unchanged['background_url'],
                         '/static/img/apps/fabboard.webp')
        self.assertIsNone(unchanged['background_blur'])

    def test_import_dune_photo_pour_un_outil(self):
        self._register_tool('fabtrack')
        png = b'\x89PNG\r\n\x1a\n' + b'0' * 32
        response = self.admin.post('/outils/fabtrack', data={
            'background_file': (io.BytesIO(png), 'photo.png'),
            'blur': '2', 'vignette': '25', 'opacity': '20',
            'color': '#e67e22',
        }, content_type='multipart/form-data', follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        updated = self.models.get_suite_app_by_app_id('fabtrack')
        self.assertTrue(updated['background_url'].startswith(
            '/uploads/suite-bg/'))
        path = os.path.join(
            os.environ['FABHOME_DATA'], updated['background_url'].lstrip('/'))
        self.assertTrue(os.path.isfile(path))
        self.assertIn(updated['background_url'], self._home())
        os.remove(path)


if __name__ == '__main__':
    unittest.main()
