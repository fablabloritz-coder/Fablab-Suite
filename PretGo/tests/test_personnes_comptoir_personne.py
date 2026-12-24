"""Pièce 3b PretGo : consultation des personnes et barre « Je suis… ».

- L'écran Personnes consulte la base et renvoie vers la correspondance ;
  aucune création, modification ni suppression n'est plus possible.
- Le fichier local de noms libres est neutralisé et laissé en place.
- La barre « Je suis… » lit l'Annuaire selon ``pretgo.comptoir_personne``
  (défaut : profil Administrateur) et mémorise le choix par fiche stable.
"""

import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_ROOT = os.path.dirname(_APP_DIR)
for _chemin in (_APP_DIR, _ROOT):
    if _chemin not in sys.path:
        sys.path.insert(0, _chemin)

os.environ['TESTING'] = '1'

import annuaire_personnes  # noqa: E402
import comptoir_admin  # noqa: E402
import correspondance_annuaire as corr  # noqa: E402
import database  # noqa: E402
from fabsuite_core import poste as poste_module  # noqa: E402


class PersonnesComptoirTests(unittest.TestCase):
    ADMIN_PASSWORD = 'PretGo-Test-Admin-2026!'

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix='pretgo-personnes-comptoir-')
        cls._orig_db = database.DATABASE_PATH
        cls._orig_data = database.DATA_DIR
        database.DATA_DIR = cls._tmpdir
        database.DATABASE_PATH = os.path.join(cls._tmpdir, 'test.db')
        database.init_db()
        cls.comptoir = os.path.join(cls._tmpdir, 'comptoir')

        cls._env_patcher = patch.dict(os.environ, {
            'FABHOME_URL': 'http://fabhome.exemple:3101',
            'PRETGO_API_TOKEN': '',
            'FABSUITE_ACCESS_POLICY_FILE': os.path.join(
                cls._tmpdir, 'access_policy.json'
            ),
        })
        cls._env_patcher.start()

        cls.humains = [
            {
                'id': 'h-9101', 'nom': 'Dupont', 'prenom': 'Élodie',
                'type_code': 'personnel', 'type_libelle': 'Personnel',
                'profil_code': 'administrateur', 'classe': '', 'statut': 'actif',
            },
            {
                'id': 'h-9102', 'nom': 'Martin', 'prenom': 'Claire',
                'type_code': 'enseignant', 'type_libelle': 'Enseignant',
                'profil_code': 'enseignant', 'classe': '3A', 'statut': 'actif',
            },
            {
                'id': 'h-9103', 'nom': 'Administrateur', 'prenom': '',
                'type_code': 'personnel', 'type_libelle': 'Personnel',
                'profil_code': 'administrateur', 'classe': '', 'statut': 'actif',
            },
            {
                'id': 'h-9105', 'nom': 'Leroy', 'prenom': 'Marc',
                'type_code': 'personnel', 'type_libelle': 'Personnel',
                'profil_code': 'administrateur', 'classe': '', 'statut': 'actif',
            },
            {
                'id': 'h-9106', 'nom': 'Ancien', 'prenom': 'Paul',
                'type_code': 'personnel', 'type_libelle': 'Personnel',
                'profil_code': 'administrateur', 'classe': '', 'statut': 'archive',
            },
        ]
        cls.fiches, cls.ignorees = corr.normaliser_fiches(cls.humains)
        corr.ecrire_snapshot(
            corr.chemin_snapshot(database.DATA_DIR),
            cls.fiches,
            source='test',
        )

        import app as app_module
        cls.app = app_module.app
        cls.app.config.update(TESTING=True, SECRET_KEY='test-personnes-comptoir')
        cls.app.config[poste_module.ENV_COMPTOIR] = cls.comptoir
        store = cls.app.extensions['fabsuite_auth']
        cls._orig_store = (store.data_dir, store.path)
        store.data_dir = cls._tmpdir
        store.path = os.path.join(cls._tmpdir, 'admin_auth.json')
        ok, message = store.reset_password(cls.ADMIN_PASSWORD)
        if not ok:
            raise RuntimeError(message)
        with open(store.path, encoding='utf-8') as handle:
            data = json.load(handle)
        data['session_version'] = 0
        data.pop('password_changed_at', None)
        with open(store.path, 'w', encoding='utf-8') as handle:
            json.dump(data, handle)
        cls.client = cls.app.test_client()

        conn = database.get_db()
        try:
            cls.personne_reliee = conn.execute(
                "INSERT INTO personnes (nom, prenom, email, categorie, actif) "
                "VALUES ('Dupont', 'Élodie', 'elodie@example.org', "
                "'non_enseignant', 1)"
            ).lastrowid
            cls.personne_a_confirmer = conn.execute(
                "INSERT INTO personnes (nom, prenom, email, categorie, actif) "
                "VALUES ('Martin', 'Claire', 'claire@example.org', "
                "'enseignant', 1)"
            ).lastrowid
            cls.personne_sans_fiche = conn.execute(
                "INSERT INTO personnes (nom, prenom, email, categorie, actif) "
                "VALUES ('Anonyme', 'Inconnu', 'inconnu@example.org', "
                "'eleve', 1)"
            ).lastrowid
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        store = cls.app.extensions['fabsuite_auth']
        store.data_dir, store.path = cls._orig_store
        cls._env_patcher.stop()
        database.DATA_DIR = cls._orig_data
        database.DATABASE_PATH = cls._orig_db
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        os.makedirs(self.comptoir, exist_ok=True)
        try:
            os.remove(os.path.join(self.comptoir, poste_module.FICHIER_REGISTRE))
        except OSError:
            pass
        poste_module._CACHE.clear()
        self.poste = comptoir_admin.ajouter(self.comptoir, 'Comptoir prêts')
        annuaire_personnes.reinitialiser_cache()

        with self.app.app_context():
            noms_cookies = (
                poste_module.nom_cookie_poste(),
                poste_module.nom_cookie_personne(),
                'pg_poste_personne',
            )
        for nom in noms_cookies:
            self.client.delete_cookie(nom)
        with self.client.session_transaction() as session:
            session.clear()

        # Table de correspondance déterministe : un lien confirmé, un
        # candidat à confirmer, aucun candidat.
        chemin_table = corr.chemin_table(database.DATA_DIR)
        try:
            corr.ecrire_table(chemin_table, corr.table_vide())
        except OSError:
            pass
        corr.enregistrer_decision(
            chemin_table,
            {'id': self.personne_reliee, 'nom': 'Dupont', 'prenom': 'Élodie',
             'categorie': 'non_enseignant', 'classe': '', 'annuaire_id': '',
             'annuaire_nom': ''},
            'rattacher', 'h-9101', maintenant='2026-12-24T10:00:00',
        )
        corr.reinitialiser_cache_classements()

        self._reseau = [
            patch.object(
                corr, 'recuperer_annuaire_fabhome',
                side_effect=corr.CorrespondanceErreur('FabHome hors ligne'),
            ),
            patch.object(corr, 'recuperer_classements_fabhome', return_value={}),
        ]
        for patcher in self._reseau:
            patcher.start()

        conn = database.get_db()
        try:
            conn.execute('DELETE FROM poste_personnes_recentes')
            conn.commit()
        finally:
            conn.close()

    def tearDown(self):
        for patcher in self._reseau:
            patcher.stop()

    # ── Helpers ──────────────────────────────────────────────

    def _login_admin(self):
        with self.client.session_transaction() as session:
            session['admin_logged_in'] = True
            session['must_change_password'] = False

    def _activer_poste(self):
        return self.client.get(
            poste_module.CHEMIN_ACTIVATION,
            query_string={'poste': self.poste['id'], 'code': self.poste['secret']},
        )

    def _choisir(self, fiche_id):
        return self.client.post(
            '/comptoir/je-suis', data={'fiche_id': fiche_id, 'next': '/'}
        )

    def _confirmer_acces(self, action_id='pretgo.people.manage'):
        return self.client.post(
            '/acces-admin/api/confirmer',
            json={'action_id': action_id, 'password': self.ADMIN_PASSWORD},
        )

    # ── Écran Personnes : consultation seule ─────────────────

    def test_personnes_consultation_pastilles_et_renvoi_annuaire(self):
        self._login_admin()
        reponse = self.client.get('/personnes')
        self.assertEqual(reponse.status_code, 200)
        page = reponse.get_data(as_text=True)

        # Consultation : pastilles vers la correspondance, bouton de lot,
        # phrase et renvoi vers l'ajout dans l'Annuaire.
        self.assertIn('Relancer le rapprochement', page)
        self.assertIn("Une nouvelle personne s'ajoute d'abord dans l'Annuaire FabHome", page)
        self.assertIn('http://fabhome.exemple:3101/annuaire/ajouter', page)
        self.assertIn('href="/correspondance-annuaire?', page)
        self.assertIn('fs-rattachement--relie', page)
        self.assertIn('fs-rattachement--a_confirmer', page)
        self.assertIn('fs-rattachement--sans_fiche', page)
        self.assertEqual(page.count('<a class="fs-rattachement'), 3)
        self.assertNotIn('/personnes/ajouter', page)
        self.assertNotIn('/personnes/modifier/', page)
        self.assertNotIn('/personnes/supprimer/', page)

        # Les routes retirées n'existent plus.
        self.assertEqual(
            self.client.get(f'/personnes/modifier/{self.personne_reliee}').status_code,
            404,
        )
        self.assertEqual(
            self.client.post('/personnes/ajouter', data={}).status_code, 404
        )
        self.assertEqual(
            self.client.post(
                f'/personnes/supprimer/{self.personne_reliee}', data={}
            ).status_code,
            404,
        )

        # Les personnes et leur historique restent accessibles.
        self.assertEqual(
            self.client.get(
                f'/personnes/historique/{self.personne_reliee}'
            ).status_code,
            200,
        )
        conn = database.get_db()
        try:
            total = conn.execute('SELECT COUNT(*) FROM personnes').fetchone()[0]
        finally:
            conn.close()
        self.assertEqual(total, 3)

        # Raccourci « Personnes » dans Accès rapide des réglages.
        reglages = self.client.get('/admin/reglages').get_data(as_text=True)
        self.assertIn('Accès rapide', reglages)
        self.assertIn('href="/personnes"', reglages)

    def test_relancer_rapprochement_appelle_le_moteur_existant(self):
        self._login_admin()
        resultat = {
            'confirmes': 2,
            'compteurs': {
                'reliees': 3, 'a_confirmer': 1, 'sans_fiche': 4,
            },
        }
        page = self.client.get('/personnes').get_data(as_text=True)
        jeton = re.search(
            r'name="csrf-token" content="([^"]+)"', page
        ).group(1)
        # Action « cochée » : la confirmation admin débloque l'écriture,
        # comme le fait la fenêtre du composant partagé dans le navigateur.
        confirmation = self._confirmer_acces()
        self.assertEqual(
            confirmation.status_code, 200, confirmation.get_data(as_text=True)
        )
        with patch.object(
            annuaire_personnes, 'synchroniser', return_value=resultat
        ) as moteur:
            reponse = self.client.post(
                '/personnes/relancer-rapprochement',
                data={'_csrf_token': jeton},
            )
        self.assertEqual(reponse.status_code, 302, reponse.get_data(as_text=True))
        self.assertTrue(reponse.headers['Location'].endswith('/personnes'))
        moteur.assert_called_once_with(confirmer_surs=True)
        page = self.client.get('/personnes').get_data(as_text=True)
        self.assertIn('Rapprochement relancé : 2 lien(s) sûr(s) confirmé(s)', page)
        self.assertIn('3 relié(s), 1 à confirmer, 4 sans fiche', page)

    # ── Barre « Je suis… » branchée sur l'Annuaire ───────────

    def test_barre_filtree_par_profil_administrateur_et_choix_memorise(self):
        self._activer_poste()
        html = self.client.get('/').get_data(as_text=True)
        self.assertIn('id="jeSuisBar"', html)
        self.assertIn('Je suis…', html)
        self.assertIn('id="jeSuisRecherche"', html)
        self.assertIn('Aucune personne choisie', html)
        barre = html.split('id="jeSuisBar"', 1)[1].split('</section>', 1)[0]
        self.assertIn('Élodie Dupont', barre)
        self.assertIn('Marc Leroy', barre)
        self.assertNotIn('Claire Martin', barre)
        self.assertNotIn('Administrateur', barre)
        self.assertNotIn('Paul Ancien', barre)

        # La règle du comptoir ne propose que les fiches administrateur.
        import poste_personne
        socle = {p['cle']: p['nom'] for p in poste_personne.personnes_socle()}
        self.assertEqual(
            socle,
            {'fiche:h-9101': 'Élodie Dupont', 'fiche:h-9105': 'Marc Leroy'},
        )

        # Fiche hors règle ou inconnue refusée.
        self.assertEqual(self._choisir('h-9102').status_code, 400)
        self.assertEqual(self._choisir('h-9999').status_code, 400)

        # Choix en un clic : cookie durable par fiche + cookie du socle.
        choix = self._choisir('h-9101')
        self.assertEqual(choix.status_code, 302)
        cookies = choix.headers.getlist('Set-Cookie')
        self.assertTrue(any(c.startswith('pg_poste_personne=') for c in cookies))
        self.assertTrue(any('Max-Age=31536000' in c for c in cookies))
        self.assertTrue(any(c.startswith('fabsuite_poste_personne_pretgo=')
                            for c in cookies))
        html = self.client.get('/').get_data(as_text=True)
        self.assertIn('Personne active :', html)
        self.assertIn('<strong>Élodie Dupont</strong>', html)
        self.assertIn('fiche h-9101', html)
        self.assertIn('data-fiche-id="h-9101"', html)

        # Le cookie durable suffit même sans le cookie de session du socle.
        self.client.delete_cookie(poste_module.nom_cookie_personne())
        html = self.client.get('/').get_data(as_text=True)
        self.assertIn('<strong>Élodie Dupont</strong>', html)

        # Changement en un clic vers une autre fiche autorisée.
        self.assertEqual(self._choisir('h-9105').status_code, 302)
        html = self.client.get('/').get_data(as_text=True)
        self.assertIn('<strong>Marc Leroy</strong>', html)
        self.assertIn('fiche h-9105', html)

        # Fiche supprimée de l'Annuaire : le cookie ne garde pas l'ancien nom.
        import poste_personne
        with self.app.app_context():
            valeur = poste_personne._serialiseur(
                poste_personne.SEL_DURABLE
            ).dumps({
                'p': self.poste['id'], 'f': 'h-9999',
                'n': 'Ancien Nom Fige', 't': 1,
            })
        self.client.set_cookie(poste_personne.COOKIE_DURABLE, valeur)
        reponse = self.client.get('/')
        html = reponse.get_data(as_text=True)
        self.assertIn('Fiche absente', html)
        self.assertIn('h-9999', html)
        self.assertNotIn('Ancien Nom Fige', html)
        self.assertIn(
            'pg_poste_personne=;', reponse.headers.get('Set-Cookie', '')
        )
        self.assertIsNone(poste_personne._resoudre_cle(
            'fiche:h-9999', 'Ancien Nom Fige'
        ))

        # Habitués du poste : les deux fiches, la plus récente d'abord.
        habitues = poste_personne.habitudes(self.poste['id'])
        self.assertEqual(
            [h['fiche_id'] for h in habitues], ['h-9105', 'h-9101']
        )
        self.assertIn('Habitués du poste', html)
        self.assertIn('title="Choisir Marc Leroy"', html)
        self.assertIn('title="Choisir Élodie Dupont"', html)


if __name__ == '__main__':
    unittest.main()
