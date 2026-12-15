import os
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path

import app as app_module
import models
from auth_support import access_headers, login_admin


class MissionStepsApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._orig_data_dir = models.DATA_DIR
        cls._orig_db_path = models.DB_PATH
        cls._tmpdir = tempfile.mkdtemp(prefix="fabtrack-steps-tests-")
        models.DATA_DIR = cls._tmpdir
        models.DB_PATH = os.path.join(cls._tmpdir, "fabtrack_test.db")
        models.init_db()
        app_module.app.config.update(TESTING=True)
        app_module._db_initialized = True
        cls.client = app_module.app.test_client()
        login_admin(cls.client)

    @classmethod
    def tearDownClass(cls):
        models.DATA_DIR = cls._orig_data_dir
        models.DB_PATH = cls._orig_db_path
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def _mission(self):
        r = self.client.post("/missions/api/create", json={"titre": "M", "statut": "en_cours"})
        self.assertEqual(r.status_code, 201, r.data)
        return int(r.get_json()["data"]["id"])

    def test_steps_crud_and_last_step_in_list(self):
        mid = self._mission()
        r = self.client.post(f"/missions/api/{mid}/steps", json={"texte": "Pièce commandée", "created_at": "2025-01-02T09:30"})
        self.assertEqual(r.status_code, 201, r.data)
        first = r.get_json()["data"]
        self.assertEqual(first["created_at"], "2025-01-02 09:30:00")

        r = self.client.post(f"/missions/api/{mid}/steps", json={"texte": "Pièce reçue"})
        self.assertEqual(r.status_code, 201, r.data)
        second = r.get_json()["data"]
        self.assertTrue(second["created_at"])

        steps = self.client.get(f"/missions/api/{mid}/steps").get_json()["data"]
        self.assertEqual([s["texte"] for s in steps], ["Pièce commandée", "Pièce reçue"])

        mission = next(m for m in self.client.get("/missions/api/list").get_json()["data"] if m["id"] == mid)
        self.assertEqual(mission["derniere_etape_texte"], "Pièce reçue")
        self.assertEqual(mission["nb_etapes"], 2)

        r = self.client.put(f"/missions/api/steps/{first['id']}", json={"texte": "Commande passée", "created_at": "2099-01-01T08:00"})
        self.assertEqual(r.status_code, 200, r.data)
        mission = next(m for m in self.client.get("/missions/api/list").get_json()["data"] if m["id"] == mid)
        self.assertEqual(mission["derniere_etape_texte"], "Commande passée")

        r = self.client.delete(
            f"/missions/api/steps/{first['id']}",
            headers=access_headers(app_module.app, "fabtrack.mission.delete"),
        )
        self.assertEqual(r.status_code, 200)
        steps = self.client.get(f"/missions/api/{mid}/steps").get_json()["data"]
        self.assertEqual(len(steps), 1)

    def _preparateur(self, nom, image=''):
        r = self.client.post(
            '/api/preparateurs',
            json={'nom': nom, 'image_path': image},
            headers=access_headers(app_module.app, 'fabtrack.ref.manage'),
        )
        self.assertEqual(r.status_code, 200, r.data)
        body = r.get_json()
        self.assertTrue(body.get('success'), body)
        return int(body['id'])

    def test_auteur_enregistre_et_expose_sur_la_liste(self):
        mid = self._mission()
        nom = f'Ada Lovelace {self._testMethodName}'
        image = '/static/uploads/ada.png'
        prep_id = self._preparateur(nom, image)

        r = self.client.post(
            f'/missions/api/{mid}/steps',
            json={'texte': 'Pièce commandée', 'auteur_id': prep_id},
        )
        self.assertEqual(r.status_code, 201, r.data)
        etape = r.get_json()['data']
        self.assertEqual(etape['auteur_id'], prep_id)
        self.assertEqual(etape['auteur_nom'], nom)
        self.assertEqual(etape['auteur_image'], image)

        etapes = self.client.get(f'/missions/api/{mid}/steps').get_json()['data']
        self.assertEqual(etapes[0]['auteur_nom'], nom)
        self.assertEqual(etapes[0]['auteur_image'], image)

        mission = next(m for m in self.client.get('/missions/api/list').get_json()['data'] if m['id'] == mid)
        self.assertEqual(mission['derniere_etape_auteur_nom'], nom)
        self.assertEqual(mission['derniere_etape_auteur_image'], image)

        # Renommer le préparateur met à jour l'affichage (jointure par id).
        nouveau_nom = nom + ' (renommée)'
        r = self.client.put(
            f'/api/preparateurs/{prep_id}',
            json={'nom': nouveau_nom, 'image_path': image},
            headers=access_headers(app_module.app, 'fabtrack.ref.manage'),
        )
        self.assertEqual(r.status_code, 200, r.data)
        mission = next(m for m in self.client.get('/missions/api/list').get_json()['data'] if m['id'] == mid)
        self.assertEqual(mission['derniere_etape_auteur_nom'], nouveau_nom)

        # Modifier le texte d'une étape ne change pas son auteur.
        r = self.client.put(
            f"/missions/api/steps/{etape['id']}",
            json={'texte': 'Commande passée'},
        )
        self.assertEqual(r.status_code, 200, r.data)
        modifiee = r.get_json()['data']
        self.assertEqual(modifiee['auteur_id'], prep_id)
        self.assertEqual(modifiee['auteur_nom'], nouveau_nom)

    def test_auteur_inconnu_refuse_sans_creer_etape(self):
        mid = self._mission()
        before = len(self.client.get(f'/missions/api/{mid}/steps').get_json()['data'])
        for valeur in (999999, 'abc', -1):
            r = self.client.post(
                f'/missions/api/{mid}/steps',
                json={'texte': 'Étape refusée', 'auteur_id': valeur},
            )
            self.assertEqual(r.status_code, 400, r.data)
            self.assertEqual(r.get_json()['error'], 'Utilisateur inconnu')
        after = len(self.client.get(f'/missions/api/{mid}/steps').get_json()['data'])
        self.assertEqual(after, before)

    def test_etape_sans_auteur_reste_compatible(self):
        mid = self._mission()
        r = self.client.post(f'/missions/api/{mid}/steps', json={'texte': 'Étape historique'})
        self.assertEqual(r.status_code, 201, r.data)
        etape = r.get_json()['data']
        self.assertIsNone(etape['auteur_id'])
        self.assertEqual(etape['auteur_nom'], '')
        self.assertEqual(etape['auteur_image'], '')

        mission = next(m for m in self.client.get('/missions/api/list').get_json()['data'] if m['id'] == mid)
        self.assertEqual(mission['derniere_etape_auteur_nom'], '')
        self.assertEqual(mission['derniere_etape_auteur_image'], '')

    def test_history_search_matches_steps(self):
        mid = self.client.post(
            "/missions/api/create", json={"titre": "Zébulon", "statut": "termine"}
        ).get_json()["data"]["id"]
        self.client.post(f"/missions/api/{mid}/steps", json={"texte": "Joint remplacé"})
        res = self.client.get("/missions/api/history", query_string={"q": "joint rempl"})
        titles = [r["titre"] for r in res.get_json()["data"]]
        self.assertIn("Zébulon", titles)

    def test_validation_and_cascade(self):
        mid = self._mission()
        self.assertEqual(self.client.post(f"/missions/api/{mid}/steps", json={"texte": "  "}).status_code, 400)
        self.assertEqual(self.client.post(f"/missions/api/{mid}/steps", json={"texte": "x", "created_at": "nope"}).status_code, 400)
        self.assertEqual(self.client.post("/missions/api/999999/steps", json={"texte": "x"}).status_code, 404)

        self.client.post(f"/missions/api/{mid}/steps", json={"texte": "a"})
        self.client.delete(
            f"/missions/api/{mid}",
            headers=access_headers(app_module.app, "fabtrack.mission.delete"),
        )
        db = models.get_db()
        try:
            n = db.execute("SELECT COUNT(*) FROM mission_steps WHERE mission_id = ?", (mid,)).fetchone()[0]
        finally:
            db.close()
        self.assertEqual(n, 0)


class MissionAvatarTemplateTests(unittest.TestCase):
    """Garde-fous du rendu de la pastille d'auteur dans la timeline."""

    TEMPLATE = Path(__file__).resolve().parents[1] / 'templates' / 'missions' / 'index.html'

    def _avatar_block(self):
        source = self.TEMPLATE.read_text(encoding='utf-8')
        debut = source.index('function avatarHtml')
        fin = source.index('function cardHtml', debut)
        return source[debut:fin]

    def test_photo_chargee_meme_masquee_et_attributs_echappes(self):
        bloc = self._avatar_block()
        image = next(ligne for ligne in bloc.splitlines() if '<img ' in ligne)
        # `loading="lazy"` sur une image `display:none` ne déclenche jamais
        # onload : la photo resterait invisible, même assez grande.
        self.assertNotIn('loading="lazy"', image)
        self.assertIn('onload=', image)
        self.assertIn('escapeAttr(image)', image)
        self.assertIn('escapeAttr(`Ajoutée par ${nom}`)', bloc)


class MissionStepsLegacySchemaTests(unittest.TestCase):
    """Migration d'une table mission_steps antérieure à l'auteur des étapes."""

    def setUp(self):
        self._orig_data_dir = models.DATA_DIR
        self._orig_db_path = models.DB_PATH
        self._tmpdir = tempfile.mkdtemp(prefix='fabtrack-steps-legacy-')
        models.DATA_DIR = self._tmpdir
        models.DB_PATH = os.path.join(self._tmpdir, 'fabtrack_legacy.db')

        conn = sqlite3.connect(models.DB_PATH)
        conn.execute(
            '''CREATE TABLE mission_steps (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                mission_id INTEGER NOT NULL,
                texte TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
            )'''
        )
        conn.commit()
        conn.close()

    def tearDown(self):
        models.DATA_DIR = self._orig_data_dir
        models.DB_PATH = self._orig_db_path
        shutil.rmtree(self._tmpdir, ignore_errors=True)

    def test_init_db_ajoute_les_colonnes_auteur(self):
        models.init_db()
        db = models.get_db()
        try:
            colonnes = [r[1] for r in db.execute('PRAGMA table_info(mission_steps)').fetchall()]
            for colonne in ('auteur_id', 'auteur_nom', 'auteur_image'):
                self.assertIn(colonne, colonnes)

            # Rejouer la migration ne duplique rien et reste idempotent.
            models._ensure_mission_steps_schema(db)
            models._ensure_mission_steps_schema(db)
            db.commit()
            colonnes_apres = [r[1] for r in db.execute('PRAGMA table_info(mission_steps)').fetchall()]
            self.assertEqual(colonnes, colonnes_apres)
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
