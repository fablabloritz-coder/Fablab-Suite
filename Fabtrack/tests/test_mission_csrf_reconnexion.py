"""Parcours signalé : visiteur, connexion admin, brouillon restauré, validation.

Le contrôle CSRF reste actif (`TESTING=False`), comme en production. La session
partagée de la suite est activée : sur le serveur, une autre application ouverte
dans le navigateur peut supprimer le cookie commun. La validation en cours doit
alors demander la connexion (401 / redirection) au lieu de répondre « Jeton CSRF
manquant ou invalide », puis aboutir avec le jeton frais de la nouvelle session.
"""

import os
import re
import shutil
import tempfile
import unittest
from unittest.mock import patch

import app as app_module
import models
from fabsuite_core.auth import (
    AdminAuth,
    init_shared_admin_session,
    shared_session_cookie_name,
    shared_session_enabled,
)

SECRET = "secret-session-partagee-test"


def _enregistrer_session_partagee():
    """Enregistre la garde commune avant la première requête de l'application.

    Flask refuse before_request une fois l'application lancée ; ce module est
    importé avant les tests. La garde ne fait rien sans secret : le secret
    n'est posé que le temps de l'enregistrement, puis pendant les tests de
    cette classe.
    """
    deja = any(
        getattr(fonction, "__name__", "") == "_sync_shared_admin"
        for fonction in app_module.app.before_request_funcs.get(None, [])
    )
    if not deja and not shared_session_enabled():
        os.environ["FABSUITE_SESSION_SECRET"] = SECRET
        try:
            init_shared_admin_session(app_module.app, app_name="fabtrack")
        finally:
            os.environ.pop("FABSUITE_SESSION_SECRET", None)
    # En production, init_admin_auth enregistre la session partagée avant la
    # garde CSRF ; on replace la garde au même endroit.
    fonctions = app_module.app.before_request_funcs.get(None, [])
    noms = [getattr(fonction, "__name__", "") for fonction in fonctions]
    if "_sync_shared_admin" in noms and "_protect_csrf" in noms:
        synchro = fonctions.pop(noms.index("_sync_shared_admin"))
        noms = [getattr(fonction, "__name__", "") for fonction in fonctions]
        fonctions.insert(noms.index("_protect_csrf"), synchro)


_enregistrer_session_partagee()


def _meta(html):
    match = re.search(r'name="csrf-token" content="([^"]+)"', html)
    return match.group(1) if match else ""


def _jeton_formulaire(html):
    match = re.search(r'name="_csrf_token" value="([^"]+)"', html)
    return match.group(1) if match else ""


class MissionCsrfReconnexionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._orig_data_dir = models.DATA_DIR
        cls._orig_db_path = models.DB_PATH
        cls._orig_testing = app_module.app.config.get("TESTING", False)
        cls._orig_db_flag = app_module._db_initialized
        cls._orig_auth_ext = app_module.app.extensions.get("fabsuite_auth")
        cls._tmpdir = tempfile.mkdtemp(prefix="fabtrack-csrf-")
        cls._env = None

        models.DATA_DIR = cls._tmpdir
        models.DB_PATH = os.path.join(cls._tmpdir, "fabtrack_test.db")
        models.init_db()
        models.apply_starter_pack("empty")

        store = AdminAuth(cls._tmpdir)
        store.ensure_account()
        store.reset_password("test1234")
        app_module.app.extensions["fabsuite_auth"] = store
        app_module.app.config.update(TESTING=False)
        app_module._db_initialized = True
        cls.app = app_module.app

        cls._env = patch.dict(os.environ, {"FABSUITE_SESSION_SECRET": SECRET})
        cls._env.start()

    @classmethod
    def tearDownClass(cls):
        if cls._env is not None:
            cls._env.stop()
        app_module.app.config["TESTING"] = cls._orig_testing
        if cls._orig_auth_ext is not None:
            app_module.app.extensions["fabsuite_auth"] = cls._orig_auth_ext
        else:
            app_module.app.extensions.pop("fabsuite_auth", None)
        app_module._db_initialized = cls._orig_db_flag
        models.DATA_DIR = cls._orig_data_dir
        models.DB_PATH = cls._orig_db_path
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        self.client = self.app.test_client()

    def _connexion(self, client, next_url="/missions/"):
        """Parcourt le vrai formulaire de connexion, jeton CSRF compris."""
        page = client.get("/admin/login", query_string={"next": next_url})
        self.assertEqual(page.status_code, 200)
        jeton = _jeton_formulaire(page.get_data(as_text=True))
        self.assertTrue(jeton)
        response = client.post(
            "/admin/login",
            data={
                "username": "admin",
                "password": "test1234",
                "_csrf_token": jeton,
                "next": next_url,
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith(next_url))

    def _missions_titrees(self, titre):
        db = models.get_db()
        try:
            return db.execute(
                "SELECT COUNT(*) AS n FROM missions WHERE titre = ?", (titre,)
            ).fetchone()["n"]
        finally:
            db.close()

    def test_visiteur_connexion_puis_validation_avec_csrf_actif(self):
        """Visiteur → 401 → connexion → page fraîche → validation 201."""
        page = self.client.get("/missions/")
        self.assertEqual(page.status_code, 200)
        jeton_anonyme = _meta(page.get_data(as_text=True))
        self.assertTrue(jeton_anonyme)

        refus = self.client.post(
            "/missions/api/create",
            json={"titre": "Mission parcours CSRF", "description": "x"},
            headers={"X-CSRF-Token": jeton_anonyme},
        )
        self.assertEqual(refus.status_code, 401)
        self.assertEqual(self._missions_titrees("Mission parcours CSRF"), 0)

        self._connexion(self.client)

        page = self.client.get("/missions/")
        self.assertEqual(page.status_code, 200)
        jeton_session = _meta(page.get_data(as_text=True))
        self.assertTrue(jeton_session)
        self.assertNotEqual(jeton_session, jeton_anonyme)

        # La protection CSRF reste stricte : un mauvais jeton est refusé.
        mauvais = self.client.post(
            "/missions/api/create",
            json={"titre": "Mission mauvais jeton", "description": "x"},
            headers={"X-CSRF-Token": "jeton-invalide"},
        )
        self.assertEqual(mauvais.status_code, 403)
        self.assertEqual(
            mauvais.get_json()["error"], "Jeton CSRF manquant ou invalide"
        )
        self.assertEqual(self._missions_titrees("Mission mauvais jeton"), 0)

        valide = self.client.post(
            "/missions/api/create",
            json={"titre": "Mission parcours CSRF", "description": "x"},
            headers={"X-CSRF-Token": jeton_session},
        )
        self.assertEqual(valide.status_code, 201)
        self.assertEqual(self._missions_titrees("Mission parcours CSRF"), 1)

    def test_epingle_exige_le_jeton_csrf(self):
        """L'épinglage est une écriture POST : jeton CSRF strict, comme le reste."""
        self._connexion(self.client)
        page = self.client.get("/missions/")
        jeton = _meta(page.get_data(as_text=True))
        self.assertTrue(jeton)

        creation = self.client.post(
            "/missions/api/create",
            json={"titre": "Mission épingle CSRF"},
            headers={"X-CSRF-Token": jeton},
        )
        self.assertEqual(creation.status_code, 201, creation.data)
        mission_id = creation.get_json()["data"]["id"]

        sans_jeton = self.client.post(
            f"/missions/api/{mission_id}/epingle", json={"epingle": 1}
        )
        self.assertEqual(sans_jeton.status_code, 403)
        self.assertEqual(
            sans_jeton.get_json()["error"], "Jeton CSRF manquant ou invalide"
        )

        mauvais = self.client.post(
            f"/missions/api/{mission_id}/epingle",
            json={"epingle": 1},
            headers={"X-CSRF-Token": "jeton-invalide"},
        )
        self.assertEqual(mauvais.status_code, 403)

        valide = self.client.post(
            f"/missions/api/{mission_id}/epingle",
            json={"epingle": 1},
            headers={"X-CSRF-Token": jeton},
        )
        self.assertEqual(valide.status_code, 200, valide.data)
        self.assertEqual(valide.get_json()["data"]["epingle"], 1)

    def test_cookie_partage_supprime_puis_reconnexion_et_validation(self):
        """Cookie commun supprimé par une autre app : 401, reconnexion, 201."""
        self._connexion(self.client)
        page = self.client.get("/missions/")
        jeton = _meta(page.get_data(as_text=True))
        self.assertTrue(jeton)
        self.assertIsNotNone(self.client.get_cookie(shared_session_cookie_name()))

        # Une autre application de la suite a supprimé le cookie commun.
        self.client.delete_cookie(shared_session_cookie_name())

        refus = self.client.post(
            "/missions/api/create",
            json={"titre": "Mission session partagée", "description": "x"},
            headers={"X-CSRF-Token": jeton},
        )
        # Demande de connexion, jamais un faux refus « jeton CSRF invalide ».
        self.assertEqual(refus.status_code, 401)
        self.assertIn("Authentification administrateur requise",
                      refus.get_json()["error"])
        self.assertEqual(self._missions_titrees("Mission session partagée"), 0)

        self._connexion(self.client)
        page = self.client.get("/missions/")
        jeton_frais = _meta(page.get_data(as_text=True))
        self.assertTrue(jeton_frais)

        valide = self.client.post(
            "/missions/api/create",
            json={"titre": "Mission session partagée", "description": "x"},
            headers={"X-CSRF-Token": jeton_frais},
        )
        self.assertEqual(valide.status_code, 201)
        self.assertEqual(self._missions_titrees("Mission session partagée"), 1)


if __name__ == "__main__":
    unittest.main()
