"""Contrat d'authentification administrateur commun à la suite.

Vérifie que les quatre applications qui embarquent ``fabsuite_core`` utilisent
le même module, le même compte de base et le même parcours de première
connexion, et que chaque application isole son cookie de session.

Exécution (depuis FabHome/, ou via la découverte de sa suite) :
    python3 -m unittest discover -s tests -p 'test_auth_common.py' -v
"""

import hashlib
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

from flask import Flask, jsonify
from werkzeug.security import generate_password_hash

ROOT = Path(__file__).resolve().parents[2]
APPS = ("Fabtrack", "FabBoard", "PretGo", "FabHome")

from fabsuite_core.auth import (  # noqa: E402
    AUTH_FILENAME,
    DEFAULT_ADMIN_PASSWORD,
    DEFAULT_ADMIN_USERNAME,
    AdminAuth,
    admin_required,
    init_admin_auth,
)


def _make_app(
    tmpdir, app_name="testapp", login_redirect="/", base_secret="test-secret-key"
):
    app = Flask(__name__)
    app.secret_key = base_secret
    app.config["TESTING"] = True

    @app.route("/")
    def home():
        return "home"

    @app.route("/admin/only")
    @admin_required
    def only():
        return "admin-ok"

    @app.route("/api/admin")
    @admin_required
    def api_only():
        return jsonify(ok=True)

    init_admin_auth(
        app,
        data_dir=tmpdir,
        app_name=app_name,
        brand="Test",
        login_redirect=login_redirect,
    )
    return app


class CoreAuthCopiesTests(unittest.TestCase):
    def test_les_copies_de_auth_sont_identiques(self):
        reference = hashlib.sha256(
            (ROOT / APPS[0] / "fabsuite_core" / "auth.py").read_bytes()
        ).hexdigest()
        for app in APPS[1:]:
            with self.subTest(app=app):
                digest = hashlib.sha256(
                    (ROOT / app / "fabsuite_core" / "auth.py").read_bytes()
                ).hexdigest()
                self.assertEqual(
                    digest, reference, f"{app}/fabsuite_core/auth.py diverge"
                )


class AdminAuthStoreTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.data_dir = self._tmp.name
        self.store = AdminAuth(self.data_dir)

    def tearDown(self):
        self._tmp.cleanup()

    def test_compte_de_base_cree_avec_mot_de_passe_hache(self):
        self.store.ensure_account()
        path = os.path.join(self.data_dir, AUTH_FILENAME)
        self.assertTrue(os.path.isfile(path))
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)

        self.assertEqual(data["username"], DEFAULT_ADMIN_USERNAME)
        # Le hash scrypt peut contenir « 1234 » par hasard : vérifier qu'il
        # n'est pas le mot de passe en clair et qu'il authentifie bien le compte.
        self.assertNotEqual(data["password_hash"], DEFAULT_ADMIN_PASSWORD)
        self.assertTrue(
            self.store.verify(DEFAULT_ADMIN_USERNAME, DEFAULT_ADMIN_PASSWORD))
        self.assertTrue(data["must_change_password"])
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)

    def test_identifiants_par_defaut(self):
        self.store.ensure_account()
        self.assertTrue(self.store.verify("admin", "1234"))
        self.assertTrue(self.store.verify("ADMIN", "1234"))
        self.assertFalse(self.store.verify("admin", "12345"))
        self.assertFalse(self.store.verify("autre", "1234"))

    def test_changement_de_mot_de_passe(self):
        self.store.ensure_account()
        ok, _ = self.store.change_password("faux", "nouveau-mdp")
        self.assertFalse(ok)
        ok, _ = self.store.change_password("1234", "1234")
        self.assertFalse(ok)
        ok, _ = self.store.change_password("1234", "abc")
        self.assertFalse(ok)
        ok, message = self.store.change_password("1234", "nouveau-mdp")
        self.assertTrue(ok, message)
        self.assertFalse(self.store.must_change_password())
        self.assertFalse(self.store.verify("admin", "1234"))
        self.assertTrue(self.store.verify("admin", "nouveau-mdp"))

    def test_changement_local_efface_le_marqueur_suite(self):
        self.store.ensure_account()
        path = os.path.join(self.data_dir, AUTH_FILENAME)
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        data["suite_credential_id"] = "marqueur-commun"
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        ok, message = self.store.change_password("1234", "nouveau-mdp")
        self.assertTrue(ok, message)
        with open(path, encoding="utf-8") as handle:
            self.assertNotIn("suite_credential_id", json.load(handle))

        data["suite_credential_id"] = "marqueur-commun"
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        ok, message = self.store.reset_password("autre-mdp-solide")
        self.assertTrue(ok, message)
        with open(path, encoding="utf-8") as handle:
            self.assertNotIn("suite_credential_id", json.load(handle))

    def test_reprise_d_un_hash_werkzeug_existant(self):
        legacy = generate_password_hash("ancien-mot-de-passe")
        self.store.ensure_account(legacy_hash=legacy, legacy_must_change=False)
        self.assertTrue(self.store.verify("admin", "ancien-mot-de-passe"))
        self.assertFalse(self.store.must_change_password())

    def test_ancien_hash_non_verifiable_retombe_sur_le_defaut(self):
        self.store.ensure_account(
            legacy_hash="a" * 64, legacy_must_change=False
        )
        self.assertTrue(self.store.verify("admin", "1234"))
        self.assertTrue(self.store.must_change_password())

    def test_le_compte_existant_n_est_pas_ecrase(self):
        self.store.ensure_account()
        self.store.change_password("1234", "conserve-moi")
        self.store.ensure_account(legacy_hash=generate_password_hash("autre"))
        self.assertTrue(self.store.verify("admin", "conserve-moi"))

    def test_suppression_a_chaud_reinitialise_le_compte(self):
        self.store.ensure_account()
        self.store.change_password("1234", "nouveau-mdp")
        os.remove(os.path.join(self.data_dir, AUTH_FILENAME))
        self.assertTrue(self.store.verify("admin", "1234"))
        self.assertTrue(os.path.isfile(os.path.join(self.data_dir, AUTH_FILENAME)))

    def test_fichier_invalide_signale_une_erreur_explicite(self):
        path = os.path.join(self.data_dir, AUTH_FILENAME)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("{ pas du json")
        with self.assertRaises(RuntimeError):
            self.store.ensure_account()


class AdminAuthBlueprintTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.app = _make_app(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_premiere_connexion_impose_le_changement(self):
        client = self.app.test_client()
        page = client.get("/admin/login")
        self.assertEqual(page.status_code, 200)
        self.assertIn("Première connexion", page.get_data(as_text=True))

        login = client.post(
            "/admin/login",
            data={"username": "admin", "password": "1234"},
        )
        self.assertEqual(login.status_code, 302)
        self.assertIn("/admin/password", login.headers["Location"])

        # Tant que le mot de passe par défaut reste en place, toute page
        # d'administration renvoie vers l'écran de changement.
        blocked = client.get("/admin/only")
        self.assertEqual(blocked.status_code, 302)
        self.assertIn("/admin/password", blocked.headers["Location"])

        # Mode SSO : ce changement ne touche que le compte de secours local.
        # Le parcours « un changement, cinq applications » a son propre test
        # (FabHome/tests/test_password_suite.py), avec l'agent local.
        os.environ["FABSUITE_OIDC_ENABLED"] = "1"
        self.addCleanup(os.environ.pop, "FABSUITE_OIDC_ENABLED", None)
        change = client.post(
            "/admin/password",
            data={
                "current_password": "1234",
                "new_password": "mon-mot-de-passe",
                "confirm_password": "mon-mot-de-passe",
            },
        )
        # Le succès reste sur l'écran pour dire que les sessions des cinq
        # applications sont fermées ; la page d'administration repasse ensuite.
        self.assertEqual(change.status_code, 200)
        self.assertIn("Mot de passe enregistré", change.get_data(as_text=True))
        self.assertEqual(client.get("/admin/only").status_code, 200)
        self.assertTrue(client.get("/admin/only").data == b"admin-ok")

    def test_compte_de_secours_avec_identifiant_personnalise(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            (data_dir / AUTH_FILENAME).write_text(
                json.dumps(
                    {
                        "username": "secours.fablab",
                        "password_hash": generate_password_hash("1234"),
                        "must_change_password": False,
                        "session_version": 1,
                    }
                ),
                encoding="utf-8",
            )
            app = _make_app(tmp)
            client = app.test_client()

            login = client.post(
                "/admin/login",
                data={"username": "secours.fablab", "password": "1234"},
            )
            self.assertEqual(login.status_code, 302)
            self.assertEqual(client.get("/admin/only").status_code, 200)

            client.get("/admin/logout")
            ancien = client.post(
                "/admin/login",
                data={"username": "admin", "password": "1234"},
            )
            self.assertEqual(ancien.status_code, 200)
            self.assertIn(
                "incorrect", ancien.get_data(as_text=True).lower()
            )

    def test_mauvais_mot_de_passe_refuse(self):
        client = self.app.test_client()
        response = client.post(
            "/admin/login",
            data={"username": "admin", "password": "faux"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "incorrect", response.get_data(as_text=True).lower()
        )
        self.assertEqual(client.get("/admin/only").status_code, 302)

    def test_api_non_connectee_repond_401_json(self):
        client = self.app.test_client()
        response = client.get("/api/admin")
        self.assertEqual(response.status_code, 401)
        self.assertIn("error", response.get_json())

    def test_deconnexion_ferme_la_session(self):
        client = self.app.test_client()
        client.post(
            "/admin/login",
            data={"username": "admin", "password": "1234"},
        )
        client.get("/admin/logout")
        self.assertEqual(client.get("/admin/only").status_code, 302)

    def test_cookie_isole_par_application(self):
        other_tmp = tempfile.TemporaryDirectory()
        self.addCleanup(other_tmp.cleanup)
        other = _make_app(other_tmp.name, app_name="autre")
        self.assertEqual(
            self.app.config["SESSION_COOKIE_NAME"],
            "fabsuite_testapp_session",
        )
        self.assertEqual(
            other.config["SESSION_COOKIE_NAME"],
            "fabsuite_autre_session",
        )


class SessionIsolationTests(unittest.TestCase):
    """Même secret partagé : un cookie PretGo n'ouvre pas FabInventory."""

    SHARED_SECRET = "secret-partage-suite-0123456789abcdef"

    def setUp(self):
        self._tmp_pretgo = tempfile.TemporaryDirectory()
        self._tmp_fabinventory = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp_pretgo.cleanup)
        self.addCleanup(self._tmp_fabinventory.cleanup)
        self.pretgo = _make_app(
            self._tmp_pretgo.name,
            app_name="pretgo",
            base_secret=self.SHARED_SECRET,
        )
        self.fabinventory = _make_app(
            self._tmp_fabinventory.name,
            app_name="fabinventory",
            base_secret=self.SHARED_SECRET,
        )

    def _mint(self, secret, payload):
        probe = Flask("probe")
        probe.secret_key = secret
        serializer = probe.session_interface.get_signing_serializer(probe)
        return serializer.dumps(payload)

    def _send_to_fabinventory(self, value):
        client = self.fabinventory.test_client()
        client.set_cookie("fabsuite_fabinventory_session", value)
        return client.get("/admin/only")

    def test_les_deux_applications_derivent_des_cles_differentes(self):
        self.assertNotEqual(self.pretgo.secret_key, self.fabinventory.secret_key)
        self.assertNotEqual(self.pretgo.secret_key, self.SHARED_SECRET)
        self.assertNotEqual(self.fabinventory.secret_key, self.SHARED_SECRET)

    def test_cookie_pretgo_copie_refuse_par_fabinventory(self):
        pretgo_client = self.pretgo.test_client()
        login = pretgo_client.post(
            "/admin/login", data={"username": "admin", "password": "1234"}
        )
        self.assertEqual(login.status_code, 302)
        stolen = pretgo_client.get_cookie("fabsuite_pretgo_session")
        self.assertIsNotNone(stolen)

        response = self._send_to_fabinventory(stolen.value)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login", response.headers["Location"])

    def test_cookie_signe_avec_le_secret_partage_refuse(self):
        value = self._mint(
            self.SHARED_SECRET,
            {
                "admin_logged_in": True,
                "admin_username": "admin",
                "admin_role": "admin",
            },
        )
        response = self._send_to_fabinventory(value)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login", response.headers["Location"])

    def test_cookie_fabinventory_valide_reste_accepte(self):
        value = self._mint(
            self.fabinventory.secret_key,
            {
                "admin_logged_in": True,
                "admin_username": "admin",
                "admin_role": "admin",
            },
        )
        response = self._send_to_fabinventory(value)
        self.assertEqual(response.status_code, 200)


class AdminAuthWiringTests(unittest.TestCase):
    def test_chaque_application_initialise_le_compte_admin(self):
        for app in APPS:
            with self.subTest(app=app):
                source = (ROOT / app / "app.py").read_text(encoding="utf-8")
                self.assertIn("init_admin_auth(", source)
                self.assertIn(f"app_name='{app.lower()}'", source)


if __name__ == "__main__":
    unittest.main()
